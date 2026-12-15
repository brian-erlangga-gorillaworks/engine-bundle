#!/usr/bin/env python3
"""gwstack headless runner for local Codex CLI or Claude Agent SDK sessions.

  gwstack_runner.py spell SPELL [INPUT] --config runner.yaml [--post github:OWNER/REPO#N | linear:ISSUE]
  gwstack_runner.py loop  --config runner.yaml          /ship until ready for manual QA (resumed in fresh sessions), then ping
  gwstack_runner.py watch --config runner.yaml          run forever: pick up Linear issues labelled gw:<spell>
  gwstack_runner.py status|pause|resume --config runner.yaml   local controls without an SDK call
  gwstack_runner.py check --config runner.yaml          validate the config and print what would run

Use provider: codex for local feature work with saved Codex login. See runner/README.md.
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import math
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ENGINE, "scripts"))
sys.path.insert(0, HERE)
import gwstack  # noqa: E402  (shared YAML loader)
import gwstack_ship as ship  # noqa: E402
import gwstack_codex as codex  # noqa: E402
from gwstack_reviewer import review, sdk_metrics  # noqa: E402

PLUGIN = "gwstack"
SPELLS = ("spec", "mock", "ticket", "ship", "sweep")
LABEL_PREFIX = "gw:"

HEADLESS_PROMPT = """You are running headless on a CI machine for the owner. No human reads this session live.
- Where a spell would ask the owner, take your recommended answer, record the question and your answer in
  the run report, and go on. Stop only for what ENGINE.md section 5 reserves for the owner's own yes.
- Never push, merge or open a PR into {base} or any of: {protected}. Everything goes to the feature branch.
- Before you finish, write .engine/report.json exactly as ENGINE.md section 7 (the headless report) says.
- The runner owns scheduling and the final QA notification. Never wait for an owner or poll idle workers."""

PHASES = {
    "ship": """Run the build pass only. Use /ship once and the scripted queue. Implement and test in the
same context for each independent change. Complete available work, including all open sweep and polish
findings and the latest reviewer findings. Sync the local feature checkout and plan or queue snapshot.
Report spell=ship, branch, full head SHA and outcome. No final sweep or owner ping in this session.""",
    "sweep": """Perform exactly one full sweep of the supplied feature head, including polish, the entire
done contract, configured e2e suites and any pipeline eval. Do not edit the product or launch fixes.
Record findings in .engine/sweep/. Write spell=sweep and the actual branch and full head SHA.
Include golden.pass and total (files plus checks), e2e_passed and sweep_clean booleans, open_bugs
including polish, and pipeline_eval.passed when applicable. Done means the sweep ran, even on red.""",
}


# ---------------------------------------------------------------- config

DEFAULTS: dict[str, Any] = {
    "provider": "claude",
    "codex": {"run_sessions": 6, "daily_sessions": 12, "timeout_seconds": 1800,
              "cli": "", "model": "", "effort": "", "reviewer_model": "", "reviewer_effort": ""},
    "repo": "",
    "engine": ENGINE,
    "model": "",                   # empty: the lead runs on .engine/config.yaml models.<mode>.coordinator
    "effort": "",
    "base_branch": "main",
    "protected_branches": ["main", "master", "production", "release/*"],
    "budget": {"run_usd": 50.0, "daily_usd": 200.0, "max_turns": 400},
    "loop": {"max_cycles": 6},
    "linear": {"team": "", "project": "", "api_key_env": "LINEAR_API_KEY", "retrigger_labels": ["bug", "feedback"]},
    "notify": {"linear_issue": "", "github": "", "command": ""},
    "poll_minutes": 5,
    "state_dir": "~/.gwstack-runner",
}


def load_config(path: str) -> dict:
    raw = gwstack.read_yaml(path) or {}
    cfg = json.loads(json.dumps(DEFAULTS))
    for key, value in raw.items():
        if isinstance(value, dict) and isinstance(cfg.get(key), dict):
            cfg[key].update(value)
        else:
            cfg[key] = value
    if cfg["provider"] == "codex" and raw.get("budget"):
        cfg["_usd_configured"] = True
    cfg["repo"] = os.path.abspath(os.path.expanduser(str(cfg["repo"] or ".")))
    cfg["engine"] = os.path.abspath(os.path.expanduser(str(cfg["engine"])))
    cfg["state_dir"] = os.path.expanduser(str(cfg["state_dir"]))
    return cfg


def check_config(cfg: dict) -> list[str]:
    out = []
    if not os.path.exists(os.path.join(cfg["repo"], ".git")):
        out.append(f"repo: {cfg['repo']} is not a git checkout")
    if not os.path.isdir(os.path.join(cfg["engine"], "skills", "ship")):
        out.append(f"engine: {cfg['engine']} has no skills/ship (point it at this engine-bundle checkout)")
    if cfg.get("provider") == "codex":
        return out + codex.check(cfg)
    if cfg.get("provider") != "claude":
        return out + ["provider must be claude or codex"]
    if not os.environ.get("ANTHROPIC_API_KEY"):
        out.append("ANTHROPIC_API_KEY is not set (the Agent SDK uses API keys, not a claude.ai login)")
    if cfg["linear"].get("team") and not os.environ.get(cfg["linear"]["api_key_env"]):
        out.append(f"linear.team is set but {cfg['linear']['api_key_env']} is not")
    b = cfg["budget"]
    if any(not math.isfinite(float(b[k])) or float(b[k]) < 1 for k in ("run_usd", "daily_usd")):
        out.append("budget caps must be finite and at least $1")
    if min(int(b["max_turns"]), int(cfg["loop"]["max_cycles"]), int(cfg["poll_minutes"])) < 1:
        out.append("turns, build cycles and poll minutes must be positive")
    if float(b["run_usd"]) > float(b["daily_usd"]):
        out.append("budget.run_usd is more than budget.daily_usd")
    return out


# ---------------------------------------------------------------- the safety floor, enforced in code

_PUSH = re.compile(r"\bgit\b[^;&|]*\bpush\b(?P<rest>[^;&|]*)")
_DEPLOY = re.compile(r"\b(vercel\b[^;&|]*--prod|fly\s+deploy|flyctl\s+deploy|kubectl\s+(apply|delete|rollout)|"
                     r"terraform\s+(apply|destroy)|pulumi\s+(up|destroy)|eas\s+submit|fastlane\s+\w*(release|deliver)|"
                     r"heroku\s+[^;&|]*(releases|ps:scale)|aws\s+[^;&|]*\b(deploy|delete|terminate))")


def _branch_matches(name: str, patterns: list[str]) -> bool:
    import fnmatch
    name = name.removeprefix("refs/heads/")
    return any(fnmatch.fnmatch(name, p) for p in patterns)


def guard_bash(command: str, protected: list[str]) -> str | None:
    """A reason to deny this shell command, or None. Covers ENGINE.md section 5 for headless runs."""
    cmd = " ".join(command.split())
    for m in _PUSH.finditer(cmd):
        rest = m.group("rest")
        if re.search(r"(^|\s)(--force|-f|--force-with-lease\S*|--mirror|--delete|-d)(\s|$)", rest) or re.search(r"\s:\S", rest):
            return "force pushes, mirror pushes and branch deletes need the owner's own yes"
        for tok in rest.split():
            if tok.startswith("-"):
                continue
            target = tok.split(":", 1)[1] if ":" in tok else tok
            target = target.lstrip("+")
            if _branch_matches(target, protected):
                return f"pushing to {target} needs the owner's own yes; push to the feature branch"
    if re.search(r"\bgh\s+pr\s+merge\b", cmd) or re.search(r"\bgh\s+api\b[^;&|]*/pulls/\d+/merge\b", cmd):
        return "merge through scripts/gwstack_review.py merge, the review gate (it never merges into the base branch)"
    if re.search(r"\bgit\s+branch\s+[^;&|]*-(D|d|-delete)\b", cmd):
        return "deleting branches needs the owner's own yes"
    if re.search(r"\bgh\s+repo\s+delete\b|\bgh\s+api\b[^;&|]*-X\s*DELETE", cmd):
        return "deleting on GitHub needs the owner's own yes"
    if _DEPLOY.search(cmd):
        return "deploys and infrastructure changes need the owner's own yes"
    return None


def make_hooks(protected: list[str]) -> dict:
    from claude_agent_sdk import HookMatcher  # type: ignore

    async def pre_bash(input_data, tool_use_id, context):
        reason = guard_bash((input_data.get("tool_input") or {}).get("command", ""), protected)
        if reason:
            return {"hookSpecificOutput": {"hookEventName": input_data["hook_event_name"],
                                           "permissionDecision": "deny",
                                           "permissionDecisionReason": f"gwstack runner: {reason}"}}
        return {}

    return {"PreToolUse": [HookMatcher(matcher="Bash", hooks=[pre_bash])]}


# ---------------------------------------------------------------- one spell

def build_prompt(spell: str, text: str = "") -> str:
    if not spell.strip() or spell.split()[0] not in SPELLS:
        raise ValueError(f"unknown spell {spell!r}: one of {', '.join(SPELLS)}")
    return f"/{PLUGIN}:{spell} {text}".strip()


def lead_model(cfg: dict) -> tuple[str, str]:
    """The lead's model and effort: runner.yaml `model` wins, else the product repo's
    .engine/config.yaml models.<mode>.coordinator (claude id and effort)."""
    if cfg.get("model"):
        return str(cfg["model"]), str(cfg.get("effort") or "")
    path = os.path.join(cfg["repo"], ".engine", "config.yaml")
    if not os.path.exists(path):
        return "", ""
    eng = gwstack.read_yaml(path) or {}
    entry = ((eng.get("models") or {}).get(eng.get("mode", "lite")) or {}).get("coordinator") or {}
    return str(entry.get("claude") or ""), str(entry.get("effort") or "")


def read_report(repo: str) -> dict:
    path = os.path.join(repo, ".engine", "report.json")
    try:
        with open(path, encoding="utf-8") as fh:
            value = json.loads(fh.read(32_769))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


async def run_spell(cfg: dict, spell: str, text: str = "", budget_usd: float | None = None) -> dict:
    """Run one spell to its end. Returns the metrics and the spell's own report."""
    if cfg.get("provider") == "codex":
        return await codex.run_spell(cfg, spell, text)
    from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query  # type: ignore

    repo, protected = cfg["repo"], list(cfg["protected_branches"]) + [cfg["base_branch"]]
    phase = cfg.get("_phase", "")
    try:
        os.remove(os.path.join(repo, ".engine", "report.json"))
    except FileNotFoundError:
        pass
    linear_key = os.environ.get(cfg["linear"]["api_key_env"], "")
    mcp = {"linear": {"type": "http", "url": "https://mcp.linear.app/mcp",
                      "headers": {"Authorization": f"Bearer {linear_key}"}}} if linear_key else {}
    model, effort = lead_model(cfg)
    options = ClaudeAgentOptions(
        cwd=repo,
        plugins=[{"type": "local", "path": cfg["engine"]}],
        setting_sources=["project"],          # the product repo's CLAUDE.md and .claude/ settings
        system_prompt={"type": "preset", "preset": "claude_code",
                       "append": HEADLESS_PROMPT.format(base=cfg["base_branch"], protected=", ".join(protected))
                                 + "\n" + PHASES.get(phase, "")},
        permission_mode="dontAsk",            # anything not allowed below is denied, never prompted
        allowed_tools=["Bash", "Read", "Write", "Edit", "Glob", "Grep", "Agent", "Skill", "TodoWrite",
                       "WebFetch", "WebSearch", "mcp__linear__*"],
        hooks=make_hooks(protected),
        mcp_servers=mcp,
        max_turns=int(cfg["budget"]["max_turns"]),
        max_budget_usd=float(budget_usd if budget_usd is not None else cfg["budget"]["run_usd"]),
        env={"GWSTACK_HEADLESS": "1", "GWSTACK_PHASE": phase,
             **({} if linear_key else {"GWSTACK_LINEAR": "off"})},
        **({"model": model} if model else {}),
        **({"effort": effort} if effort else {}),
    )
    started, result = time.monotonic(), None
    async for message in query(prompt=build_prompt(spell, text), options=options):
        if isinstance(message, ResultMessage):
            result = message
    return {
        "spell": spell,
        "input": text,
        "ok": bool(result) and not result.is_error and result.subtype == "success",
        "subtype": getattr(result, "subtype", "no_result"),
        **sdk_metrics(result, started),
        "summary": (getattr(result, "result", "") or "")[-2000:],
        "report": read_report(repo),
    }


# ---------------------------------------------------------------- spend

def spend_file(cfg: dict, day: str | None = None) -> str:
    day = day or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    ledger = "sessions" if cfg.get("provider") == "codex" else "spend"
    return os.path.join(cfg["state_dir"], f"{ledger}-{day}.json")


def atomic_json(path, data: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as fh:
        json.dump(data, fh, allow_nan=False)
    os.replace(fh.name, path)


@contextmanager
def project_lock(cfg: dict):
    """Serialize watch, workflow and manual runs. The OS releases the lock after a crash."""
    folder = Path(cfg["state_dir"])
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "runner.lock").open("a+b") as fh:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            try:
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise BlockingIOError from exc
        else:
            import fcntl
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def paused(cfg: dict) -> bool:
    return (Path(cfg["state_dir"]) / "paused").exists() or (
        gwstack.load_status(cfg["repo"]).get("run", {}).get("state") == "paused")


def spent_today(cfg: dict, day: str | None = None) -> float:
    try:
        with open(spend_file(cfg, day), encoding="utf-8") as fh:
            used = float(json.load(fh)["sessions" if cfg.get("provider") == "codex" else "usd"])
    except FileNotFoundError:
        return 0.0
    if not math.isfinite(used) or used < 0:
        raise ValueError("Invalid spend ledger. Check it before dispatch.")
    return used


def add_spend(cfg: dict, usd: float) -> float:
    total = spent_today(cfg) + usd
    atomic_json(spend_file(cfg), {"usd": total})
    return total


def allowance(cfg: dict, period: str) -> float:
    if cfg.get("provider") == "codex":
        return int(cfg["codex"][period + "_sessions"])
    return float(cfg["budget"][period + "_usd"])


def budget_left(cfg: dict) -> float:
    left = max(0, allowance(cfg, "daily") - spent_today(cfg))
    return int(left) if cfg.get("provider") == "codex" else left


def stopped(reason: str) -> dict:
    return {"spell": "ship", "ok": False, "subtype": "stopped", "cost_usd": 0, "turns": 0,
            "seconds": 0, "report": {"spell": "ship", "outcome": "blocked", "summary": reason}}


async def paid(cfg, budget, job):
    """Reserve before launching. A crash or unknown SDK bill cannot replenish the allowance."""
    day = dt.datetime.now(dt.timezone.utc).date().isoformat()
    before = spent_today(cfg, day)
    if cfg.get("provider") == "codex":
        atomic_json(spend_file(cfg, day), {"sessions": int(before) + 1})
        try:
            step = await job()
        except Exception as exc:
            step = stopped(f"Codex call failed ({type(exc).__name__}). Inspect local changes before retrying.")
        step.pop("cost_usd", None)
        step.update(provider="codex", sessions=1)
        log_step(cfg, step)
        return step
    atomic_json(spend_file(cfg, day), {"usd": before + budget})
    try:
        step = await job()
    except Exception as exc:
        step = {**stopped(f"SDK call failed ({type(exc).__name__})."), "cost_unknown": True}
    if step.get("cost_unknown"):
        step.update(ok=False, cost_usd=budget, subtype="cost_unknown")
        step["report"] = {"outcome": "blocked", "summary": "Unknown SDK cost. Reserved the remaining budget."}
    else:
        atomic_json(spend_file(cfg, day), {"usd": before + step["cost_usd"]})
    log_step(cfg, step)
    return step


async def run_once(cfg, spell, text):
    budget = min(budget_left(cfg), allowance(cfg, "run"))
    if paused(cfg) or budget < 1:
        return None
    if cfg.get("provider") == "codex":
        codex.preflight(cfg, spell)
    step = await paid(cfg, budget, lambda: run_spell(cfg, spell, text, budget))
    if cfg.get("provider") == "codex":
        atomic_json(Path(cfg["state_dir"]) / ("last-" + spell.split()[0] + ".json"), step)
    rep = step.get("report") or {}
    step["ok"] = bool(step["ok"] and rep.get("spell") == spell.split()[0]
                      and rep.get("outcome") == "done" and not rep.get("needs_owner"))
    return step


def ship_summary(steps):
    step = {**steps[-1], "spell": "ship"}
    metric_name = "sessions" if "sessions" in step else "cost_usd"
    for metric in ("seconds", metric_name, "turns", "tokens_in", "tokens_out",
                   "tokens_cache_read", "tokens_cache_creation"):
        step[metric] = sum(s.get(metric, 0) for s in steps)
    return step


def completed(steps: list[dict]) -> bool:
    return bool(steps and steps[-1].get("ok") and steps[-1].get("spell") == "review"
                and steps[-1].get("report", {}).get("verdict") == "clean"
                and steps[-1]["report"].get("outcome") == "done")


async def loop(cfg: dict, text: str = "", notify: Callable[[str], None] | None = None,
               runner=None, reviewer=None) -> list[dict]:
    """Drive /ship between events. Only substantive work starts a model session."""
    local = cfg.get("provider") == "codex"
    runner, reviewer = runner or run_spell, reviewer or (codex.review if local else review)
    notify = notify or (lambda msg: notify_owner(cfg, msg))
    history = []
    branch = head = ""
    phase = "ship"
    instruction = text
    rejected = None
    builds = sweeps = reviews = 0
    state = Path(cfg["state_dir"]) / "ship.json"
    hold = state.with_name("review-hold.json")
    report_path = Path(cfg["repo"]) / ".engine" / "report.json"
    remaining = allowance(cfg, "run")

    def record(status, reason=""):
        atomic_json(state, {"state": status, "branch": branch, "head": head, "reason": reason,
                            "builds": builds, "sweeps": sweeps, "reviews": reviews,
                            ("sessions" if local else "cost_usd"): round(allowance(cfg, "run") - remaining, 6),
                            "updated_at": gwstack.now()})

    try:
        while True:
            if paused(cfg):
                raise ship.Stop("Paused. Resume when ready.")
            if budget_left(cfg) < 1:
                raise ship.Stop("The daily spend cap is reached. Wait for the UTC reset.")
            if remaining < 1:
                raise ship.Stop("Run budget exhausted.")
            branch, current = ship.feature(cfg, branch)
            limits = gwstack.load_config(cfg["repo"])["limits"]
            status = gwstack.load_status(cfg["repo"])
            if status.get("run", {}).get("state") == "stopped":
                raise ship.Stop(status["run"].get("stop_reason") or "Run stopped.")
            if gwstack.agent_hours_today(status) >= limits["daily_agent_hours"]:
                raise ship.Stop("Daily agent hours exhausted.")
            if phase == "ship":
                if not builds and hold.is_file():
                    finding = json.loads(hold.read_text(encoding="utf-8"))
                    if finding["branch"] == branch and finding["head"] == current:
                        rejected = current
                        instruction = f"Resolve the independent review finding at {current}: {finding['summary']}\n{text}"
                if not builds and not instruction and (Path(cfg["repo"]) / ".engine/plan.md").is_file():
                    # A local plan needs no model call to relay the next batch. For a new
                    # request or a remote project the builder first reconciles current intent.
                    project = gwstack.load_config(cfg["repo"]).get("linear") or {}
                    if local or not (project.get("project") and os.environ.get(cfg["linear"]["api_key_env"])):
                        instruction = ship.work_left(cfg)
                        if not instruction:
                            phase, head = "sweep", current
                            continue
                if builds >= int(cfg["loop"]["max_cycles"]):
                    raise ship.Stop("Build cycle limit reached.")
                builds += 1
                head = current
            else:
                ship.pin(cfg, branch, head)
            if phase == "sweep":
                sweeps += 1
            if phase == "review":
                reviews += 1
            if local:
                codex.preflight(cfg, phase)
                if phase == "sweep":
                    ship.contract_size(cfg["repo"])
            record(phase)
            budget = min(remaining, budget_left(cfg))
            if phase == "review":
                job = lambda: reviewer(cfg, branch, head, budget)
            else:
                mode = "once strict " if cfg.get("_strict") else "once "
                task = mode + instruction if phase == "ship" else f"Check {branch} at {head}."
                job = lambda: runner({**cfg, "_phase": phase}, phase, task, budget)
            step = await paid(cfg, budget, job)
            history.append(step)
            remaining -= step["sessions" if local else "cost_usd"]
            if remaining < -0.000001 or step.get("cost_unknown"):
                raise ship.Stop("Run budget exceeded or SDK cost unavailable. Check the spend ledger.")
            if phase == "ship":
                head = ship.feature(cfg, branch)[1]
            else:
                ship.pin(cfg, branch, head)
            rep = ship.result(step, phase, branch, head)
            if phase == "ship":
                if rep["outcome"] == "progress":
                    prefix = "Resume from Git, the queue and status.json. "
                    instruction = prefix + instruction.removeprefix(prefix)[:1200]
                    continue
                if rejected == head:
                    raise ship.Stop("Review requested changes. A new commit is required before re-review.")
                instruction = ship.work_left(cfg)
                if not instruction:
                    phase = "sweep"
                continue
            if phase == "sweep":
                if rep["outcome"] != "done":
                    raise ship.Stop("Sweep did not complete.")
                problem = ship.sweep_problem(cfg["repo"], rep)
                if not problem:
                    sweep = rep
                    phase = "review"
                    continue
            else:
                if rep.get("verdict") == "clean":
                    if ship.work_left(cfg) or paused(cfg):
                        raise ship.Stop("Queue changed or paused during review.")
                    ship.pin(cfg, branch, head)
                    step["report"] = {**sweep, **rep, "spell": "ship", "outcome": "done"}
                    atomic_json(report_path, step["report"])
                    hold.unlink(missing_ok=True)
                    record("ready")
                    notify(f"Ready for your QA pass at {head} on {branch}. "
                           f"Golden {sweep['golden']['pass']}/{sweep['golden']['total']}, "
                           "e2e green, sweep clean, independent review clean.")
                    return history
                if rep.get("verdict") == "changes":
                    atomic_json(hold, {"branch": branch, "head": head, "summary": str(rep.get("summary", ""))[:1000]})
                if rep.get("verdict") != "changes" or reviews >= int(limits["review_rounds"]):
                    raise ship.Stop(rep.get("summary") or "Independent review blocked.")
                problem = "Resolve the independent review finding."
                rejected = head
            if sweeps >= int(limits["hunt_passes"]):
                raise ship.Stop("Sweep limit reached. " + problem)
            instruction = f"{problem} At {head}: {str(rep.get('summary', ''))[:1000]}"
            phase = "ship"
    except (ship.Stop, OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError,
            getattr(gwstack.yaml, "YAMLError", ValueError)) as exc:
        reason = str(exc) if isinstance(exc, ship.Stop) else f"Cannot validate run state ({type(exc).__name__})."
        record("stopped", reason)
        notify(f"gwstack stopped: {reason}")
        if history or not isinstance(exc, ship.Stop) or not (paused(cfg) or budget_left(cfg) < 1):
            stop = stopped(reason)
            if local:
                stop.pop("cost_usd")
                stop.update(provider="codex", sessions=0)
            if history and report_path.parent.is_dir():
                stop["report"].update(branch=branch, head=head)
                atomic_json(report_path, stop["report"])
            history.append(stop)
        return history


def log_step(cfg: dict, step: dict) -> None:
    os.makedirs(cfg["state_dir"], exist_ok=True)
    with open(os.path.join(cfg["state_dir"], "runs.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                             "repo": cfg["repo"], **{k: v for k, v in step.items() if k not in ("summary", "input")}}) + "\n")


# ---------------------------------------------------------------- posting back

def format_result(step: dict) -> str:
    rep = step.get("report") or {}
    outcome = rep.get("outcome") if step.get("ok") else "blocked"
    lines = [f"**gwstack /{step['spell']}**: {outcome or step['subtype']}",
             str(rep.get("needs_owner") or rep.get("summary") or step.get("summary", ""))[:1500]]
    if isinstance(rep.get("golden"), dict):
        lines.append(f"Golden {rep['golden'].get('pass')}/{rep['golden'].get('total')}")
    if isinstance(rep.get("pipeline_eval"), dict):
        lines.append(f"Pipeline eval: {rep['pipeline_eval'].get('summary', rep['pipeline_eval'])}")
    if "open_bugs" in rep:
        lines.append(f"Open bugs: {rep['open_bugs']}")
    charge = f"{step['sessions']} Codex sessions" if "sessions" in step else f"${step['cost_usd']:.2f}"
    lines.append(f"{step['seconds'] / 60:.0f} min, {charge}, {step['turns']} turns")
    return "\n\n".join(x for x in lines if x)


def post_github(target: str, body: str) -> None:
    repo, _, number = target.partition("#")
    subprocess.run(["gh", "api", f"repos/{repo}/issues/{number}/comments", "-f", f"body={body}"], check=True,
                   capture_output=True)


def linear_api(query_text: str, variables: dict, key_env: str = "LINEAR_API_KEY") -> dict:
    req = urllib.request.Request(
        "https://api.linear.app/graphql",
        data=json.dumps({"query": query_text, "variables": variables}).encode(),
        headers={"Content-Type": "application/json", "Authorization": os.environ[key_env]},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        out = json.load(resp)
    if out.get("errors"):
        raise RuntimeError(f"Linear: {out['errors'][0].get('message')}")
    return out["data"]


def post_linear(issue: str, body: str, key_env: str = "LINEAR_API_KEY") -> None:
    data = linear_api("mutation($i:String!,$b:String!){commentCreate(input:{issueId:$i,body:$b}){success}}",
                      {"i": issue, "b": body}, key_env)
    if not data["commentCreate"]["success"]:
        raise RuntimeError("Linear did not accept the comment.")


def post(target: str, body: str, cfg: dict) -> None:
    kind, _, where = target.partition(":")
    if kind == "github":
        post_github(where, body)
    elif kind == "linear":
        post_linear(where, body, cfg["linear"]["api_key_env"])
    else:
        raise ValueError(f"--post must be github:OWNER/REPO#N or linear:ISSUE, not {target!r}")


def notify_owner(cfg: dict, message: str) -> None:
    n = cfg["notify"]
    print(message, flush=True)
    try:
        if n.get("linear_issue"):
            post_linear(n["linear_issue"], message, cfg["linear"]["api_key_env"])
        if n.get("github"):
            post_github(n["github"], message)
        if n.get("command"):
            subprocess.run(shlex.split(n["command"]) + [message], check=False)
    except Exception as exc:  # a failed ping must not kill the runner
        print(f"notify failed: {exc}", file=sys.stderr)


# ---------------------------------------------------------------- watch Linear

ISSUES_QUERY = """query($team:String!, $commands:IssueFilter!, $feedback:IssueFilter!,
    $enabled:Boolean!, $after:String) {
  commands:issues(last:1, filter:$commands) {
    nodes { id identifier title url labels(first:100) { nodes { id name } } }
  }
  feedback:issues(first:100, after:$after, filter:$feedback) @include(if:$enabled) {
    nodes { id identifier } pageInfo { hasNextPage endCursor }
  }
  issueLabels(filter:{name:{in:["gw:done","gw:failed"]},
                      or:[{team:{key:{eq:$team}}},{team:{null:true}}]}) { nodes { id name } }
}"""

UPDATE_LABELS = """mutation($id:String!, $input:IssueUpdateInput!) {
  issueUpdate(id:$id, input:$input) { success }
}"""


def spell_for_labels(names: list[str]) -> str | None:
    return next((s for s in SPELLS + ("loop",) if LABEL_PREFIX + s in names), None)


def _linear_work(linear: dict) -> tuple[dict | None, dict, dict]:
    """Fetch the oldest explicit request or a complete snapshot of open feedback."""
    scope = {"team": {"key": {"eq": linear["team"]}}}
    project = linear.get("project")
    if project:
        field = "id" if re.fullmatch(r"(?i)[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", project) else "name"
        scope["project"] = {field: {"eq": project}}
    labels = linear.get("retrigger_labels") or []
    variables = {
        "team": linear["team"], "enabled": bool(labels),
        "commands": {**scope, "state": {"type": {"nin": ["completed", "canceled"]}},
                     "labels": {"name": {"in": [LABEL_PREFIX + s for s in SPELLS + ("loop",)]}}},
        "feedback": {**scope, "state": {"type": {"in": ["unstarted", "backlog", "triage"]}},
                     "or": [{"labels": {"name": {"eqIgnoreCase": name}}} for name in labels]},
    }
    feedback = {}
    while True:
        data = linear_api(ISSUES_QUERY, variables, linear["api_key_env"])
        commands = data["commands"]["nodes"]
        if commands:
            return commands[0], {n["name"]: n["id"] for n in data["issueLabels"]["nodes"]}, {}
        if not labels:
            return None, {}, {}
        feedback.update((n["id"], n["identifier"]) for n in data["feedback"]["nodes"])
        page = data["feedback"]["pageInfo"]
        if not page["hasNextPage"]:
            return None, {}, feedback
        variables["after"] = page["endCursor"]


def _publish_result(path: str, state: dict, key_env: str) -> None:
    """Checkpoint each successful write so retries never dispatch another SDK session."""
    pending = state["pending"]
    if "body" in pending:
        post_linear(pending["id"], pending["body"], key_env)
        del pending["body"]
        atomic_json(path, state)
    if not linear_api(UPDATE_LABELS, pending, key_env)["issueUpdate"]["success"]:
        raise RuntimeError("Linear rejected the label update")
    del state["pending"]
    atomic_json(path, state)


async def watch_once(cfg: dict) -> bool:
    """Handle one request or retry a pending reply. Return False when the watcher should sleep."""
    if paused(cfg):
        return False
    linear = cfg["linear"]
    path = os.path.join(cfg["state_dir"], "watch.json")
    scope = [linear["team"], linear.get("project")]
    try:
        with open(path, encoding="utf-8") as fh:
            state = json.load(fh)
    except FileNotFoundError:
        state = {"seen": []}
    if "pending" in state:
        if state["scope"] != scope:
            raise RuntimeError("Pending Linear reply for a different team/project. Check state_dir.")
        _publish_result(path, state, linear["api_key_env"])
        return True
    if budget_left(cfg) < 1:
        return False

    issue, results, feedback = _linear_work(linear)
    if not issue:
        # Only remember currently active issues. A new label on an older issue still counts.
        seen = set(state["seen"])
        fresh = [identifier for uid, identifier in feedback.items() if uid not in seen]
        if fresh and not await loop(cfg, "Fix these Linear bugs and feedback: " + ", ".join(fresh)):
            return False
        if seen != feedback.keys():
            state["seen"] = sorted(feedback)
            atomic_json(path, state)
        return bool(fresh)

    names = {n["name"]: n["id"] for n in issue["labels"]["nodes"]}
    spell = spell_for_labels(list(names))
    if not spell:
        return False
    text = f"{issue['identifier']} {issue['title']} ({issue['url']})"
    if spell in ("ship", "loop"):
        steps = await loop(cfg, text)
        if not steps:
            return False
        ok = completed(steps)
        step = ship_summary(steps)
        triggers = {"gw:ship", "gw:loop"}
    else:
        step = await run_once(cfg, spell, text)
        if not step:
            return False
        ok = step["ok"]
        triggers = {LABEL_PREFIX + spell}

    # A manual request on a bug also consumes that feedback trigger.
    retriggers = {s.casefold() for s in linear.get("retrigger_labels") or []}
    if any(name.casefold() in retriggers for name in names):
        state["seen"] = sorted(set(state["seen"]) | {issue["id"]})
    result = "gw:done" if ok else "gw:failed"
    triggers.add("gw:failed" if ok else "gw:done")
    changes = {"removedLabelIds": [uid for name, uid in names.items() if name in triggers]}
    if result in results and result not in names:
        changes["addedLabelIds"] = [results[result]]
    state["scope"] = scope
    state["pending"] = {"id": issue["id"], "input": changes, "body": format_result(step)}
    atomic_json(path, state)
    _publish_result(path, state, linear["api_key_env"])
    return True


async def watch(cfg: dict) -> None:
    if not cfg["linear"]["team"]:
        raise SystemExit("watch needs linear.team in the config")
    while True:
        try:
            with project_lock(cfg):
                if await watch_once(cfg):
                    continue
        except BlockingIOError:  # another runner is working on this project
            pass
        except Exception as exc:
            print(f"watch: {exc}", file=sys.stderr, flush=True)
        await asyncio.sleep(int(cfg["poll_minutes"]) * 60)


# ---------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="gwstack_runner.py", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("spell")
    s.add_argument("spell", help="spec, mock, ticket, ship, sweep (quote extra words: 'sweep --fix')")
    s.add_argument("input", nargs="?", default="")
    s.add_argument("--post", help="github:OWNER/REPO#N or linear:ISSUE")
    for name in ("loop", "watch", "check", "status", "pause", "resume"):
        c = sub.add_parser(name)
        if name == "loop":
            c.add_argument("input", nargs="?", default="")
    for c in sub.choices.values():
        c.add_argument("--config", required=True)
    args = p.parse_args(argv)
    cfg = load_config(args.config)
    local = cfg.get("provider") == "codex"
    if args.cmd == "spell":
        words = (args.spell + " " + args.input).split()
        if len(words) == 2 and words[0] == "ship" and words[1] in ("status", "pause", "resume", "help"):
            args.cmd = words[1]
    if args.cmd == "help":
        print(gwstack.modes_text())
        return 0

    if args.cmd in ("status", "pause", "resume"):
        root = Path(cfg["state_dir"])
        marker = root / "paused"
        if args.cmd == "pause":
            root.mkdir(parents=True, exist_ok=True)
            marker.touch()
        if args.cmd == "resume":
            marker.unlink(missing_ok=True)
        state = root / "ship.json"
        info = json.loads(state.read_text(encoding="utf-8")) if state.exists() else {"state": "idle"}
        key = "daily_sessions_left" if local else "daily_usd_left"
        print(json.dumps({**info, "paused": paused(cfg), key: budget_left(cfg)}, indent=2))
        return 0
    if args.cmd == "check":
        problems = check_config(cfg)
        print("\n".join(problems) or f"ok: {cfg['repo']} with the spells from {cfg['engine']}")
        if local:
            if (Path(cfg["repo"]) / ".engine").is_dir():
                for label, validate in (("Local queue", lambda: ship.work_left(cfg)),
                                        ("Acceptance", lambda: ship.contract_size(cfg["repo"]))):
                    try:
                        validate()
                    except ship.Stop as exc:
                        print(f"{label} before /ship: {exc}")
            if not problems:
                print(f"Codex sessions today: {int(spent_today(cfg))} of {allowance(cfg, 'daily')}")
        else:
            print(f"spent today: ${spent_today(cfg):.2f} of ${cfg['budget']['daily_usd']}")
        return 1 if problems else 0
    problems = check_config(cfg)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 2
    if local and (args.cmd == "watch" or getattr(args, "post", None)):
        print("Codex local mode does not post or watch Linear.", file=sys.stderr)
        return 2
    if args.cmd == "watch":
        asyncio.run(watch(cfg))
        return 0
    try:
        with project_lock(cfg):
            words = getattr(args, "spell", "ship").split()
            if words[:1] == ["ship"] and words != ["ship", "once"]:
                cfg["_strict"] = words[1:2] == ["strict"]
                request = " ".join(words[2 if cfg["_strict"] else 1:] + [args.input]).strip()
                steps = asyncio.run(loop(cfg, request))
                if not steps:
                    return 1
                step, ok = ship_summary(steps), completed(steps)
            else:
                build_prompt(args.spell)
                step = asyncio.run(run_once(cfg, args.spell, args.input))
                if step is None:
                    print("paused or daily spend cap reached", file=sys.stderr)
                    return 1
                ok = step["ok"]
            print(json.dumps({k: v for k, v in step.items() if k not in ("input", "summary")}, indent=2))
            if getattr(args, "post", None):
                post(args.post, format_result(step), cfg)
            return 0 if ok else 1
    except ship.Stop as exc:
        print(f"gwstack stopped: {exc}", file=sys.stderr)
        return 1
    except BlockingIOError:
        print("gwstack is already running for this project", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
