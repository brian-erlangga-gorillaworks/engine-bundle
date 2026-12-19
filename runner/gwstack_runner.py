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
import uuid
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any, Callable

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ENGINE, "scripts"))
sys.path.insert(0, HERE)
import gwstack  # noqa: E402  (shared YAML loader)
import gwstack_ship as ship  # noqa: E402
import gwstack_proof as proof  # noqa: E402
import gwstack_shadow as shadow  # noqa: E402
import gwstack_correct as correct  # noqa: E402
import gwstack_gallery as gallery  # noqa: E402
import gwstack_codex as codex  # noqa: E402
import gwstack_delivery as delivery  # noqa: E402
import gwstack_parallel as parallel  # noqa: E402
import gwstack_findings as findings  # noqa: E402
import gwstack_repair as repair  # noqa: E402
import gwstack_prgate as prgate  # noqa: E402
from gwstack_reviewer import review, sdk_metrics  # noqa: E402

PLUGIN = "gwstack"
SPELLS = ("spec", "mock", "ticket", "ship", "sweep")
LABEL_PREFIX = "gw:"

HEADLESS_PROMPT = """You are running headless on a CI machine for the owner. No human reads this session live.
- Where a spell would ask the owner, take your recommended answer, record the question and your answer in
  the run report, and go on. Stop only for what ENGINE.md section 5 reserves for the owner's own yes.
- Never push, merge or open a PR into {base} or any of: {protected}. Everything goes to the feature branch.
- Before you finish, write .engine/report.json exactly as ENGINE.md section 7 (the headless report) says.
- The runner owns scheduling and the final QA notification. Never wait for an owner or poll idle workers.
- You post as the owner's account. End every PR body, comment and review you post on GitHub or Linear,
  and tell every agent you dispatch to do the same, with a line --- and then: _Generated with [Claude Code](https://claude.ai/code)_"""

PHASES = {
    "ship": """Run the build pass only. Use /ship once and the scripted queue. Implement and test in the
same context for each independent change. Complete available work, including all open sweep and polish
findings and the latest reviewer findings. Sync the local feature checkout and plan or queue snapshot.
Report spell=ship, branch, full head SHA and outcome. No final sweep or owner ping in this session.""",
    "sweep": """Perform exactly one full sweep of the supplied feature head, including polish, the entire
done contract, configured e2e suites and any pipeline eval. Do not edit the product or launch fixes.
Record findings in .engine/sweep/. Write spell=sweep and the actual branch and full head SHA.
Include golden.pass and total (files plus checks), e2e_passed and sweep_clean booleans, open_bugs
including polish, and pipeline_eval.passed when applicable. Done means the sweep ran, even on red.""" + "\n" + correct.PROMPT,
}


GATE_NOTE = """
- Never push a PR branch, open or mark a PR ready, or post rounds yourself. For strict work use
  python3 <engine>/runner/gwstack_request.py --title TITLE --body-file FILE -- TEST_COMMAND ARGS
  in the committed clean gw/* worktree. Supply the real ticket proof. The external gate reviews
  the full diff, returns results locally and publishes one draft only after zero red, yellow and blue.
  Fix every finding and repeat on a new commit. Keep the branch reserved until the gate finishes.
  Read the result path printed by the command. Missing proof or unavailable review means hold.
  Existing PR fixes use the same path. Never bypass this by using a different branch or API."""
# ---------------------------------------------------------------- config

DEFAULTS: dict[str, Any] = {
    "provider": "claude",
    "codex": {"run_sessions": 6, "daily_sessions": 12, "timeout_seconds": 1800, "parallel_builders": 1,
              "idle_seconds": 0, "recover_timeout": False,
              "cli": "", "model": "", "effort": "", "reviewer_model": "", "reviewer_effort": "",
              "escalate": True, "escalation_model": "", "escalation_effort": ""},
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
    # North Star's concurrency control (scripts/gwstack_queue.py operator_cap) reads this file.
    os.environ.setdefault("GWSTACK_MAX_AGENTS_FILE", os.path.join(cfg["state_dir"], "max_agents"))
    cfg.pop("_pr_pin", None)
    cfg.pop("_pr_base", None)
    cfg.pop("_escalated", None)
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
    if not os.environ.get("ANTHROPIC_API_KEY") and os.environ.get("GWSTACK_CLAUDE_SUBSCRIPTION") != "1":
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


def _feature_push(command, rule):
    """Keep the existing sprint fast path for explicit feature-only pushes."""
    if not isinstance(rule, dict) or not rule.get("feature"):
        return False
    target = re.escape(rule["feature"])
    return re.fullmatch(r"git push origin (?:HEAD:)?" + target, command) is not None


def guard_bash(command: str, protected: list[str], *, gated=False) -> str | None:
    """A reason to deny this shell command, or None. Covers ENGINE.md section 5 for headless runs."""
    cmd = " ".join(command.split())
    normalized = cmd.replace("'", "").replace('"', "").replace("\\", "")
    if (re.search(r"\bgh\b[^;&|]*\bpr\s+(create|ready|comment|review|edit)\b", normalized, re.I)
            or re.search(r"\b(createPullRequest|markPullRequestReadyForReview)\b", normalized)
            or (re.search(r"\b(gh|curl|wget)\b", normalized) and
                re.search(r"/pulls\b|/issues/\d+/comments\b|graphql", normalized, re.I) and
                re.search(r"(?i)\b(POST|PATCH|PUT|mutation)\b|(?:^|\s)(?:-[fFdX]|--(?:raw-field|field|input|data|method))", normalized))
            or (gated and _PUSH.search(normalized) and not _feature_push(normalized, gated))):
        return "Only the verification gate publishes. Submit the commit with gwstack_request.py."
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
        return "use verify-pr and the external delivery gate in docs/delivery.md"
    if re.search(r"\bgit\s+branch\s+[^;&|]*-(D|d|-delete)\b", cmd):
        return "deleting branches needs the owner's own yes"
    if re.search(r"\bgh\s+repo\s+delete\b|\bgh\s+api\b[^;&|]*-X\s*DELETE", cmd):
        return "deleting on GitHub needs the owner's own yes"
    if _DEPLOY.search(cmd):
        return "deploys and infrastructure changes need the owner's own yes"
    if _PATTERN_KILL.search(normalized):
        return ("killing processes by name or pattern can stop the runner and every builder with it. "
                "Run long commands under `timeout`, or kill only a PID you started yourself ($!).")
    return None


# pkill/killall, pgrep piped or substituted into kill, and kill 0 / kill -1 (the whole group or every process).
_PATTERN_KILL = re.compile(r"(?:^|[\s;&|(`])(?:pkill|killall)\b|\bpgrep\b[^;&]*\|\s*xargs\s+(?:\S+\s+)*kill\b"
                           r"|\bkill\b[^;&|]*(?:\$\(|`)\s*pgrep\b|\bkill\s+(?:-\S+\s+)*-?[01](?=\s*(?:$|[;&|)]))")


QUEUE_NUDGE_SECONDS = 180
LEAD_SLEEP_SECONDS = 120


def lead_sleep(command: str) -> str | None:
    """The lead must not sleep for long: the queue can only hand it ready work between its tool calls,
    and a finished builder's notice reaches it either way."""
    total = 0.0
    for m in re.finditer(r"\bsleep\s+(\d+(?:\.\d+)?)([smh]?)\b", command):
        total += float(m.group(1)) * {"": 1, "s": 1, "m": 60, "h": 3600}[m.group(2)]
    if total > LEAD_SLEEP_SECONDS:
        return (f"the lead sleeps at most {LEAD_SLEEP_SECONDS} s at a time. Check the queue "
                "(gwstack.py queue) and start what it gives you; builders' notices reach you without waiting.")
    return None


def held_prs(gate_dir: str | None) -> list[str]:
    """Run PRs the gate holds for work only a builder can do: a conflict or failing checks."""
    try:
        decisions = json.loads(Path(gate_dir, "last-pass.json").read_text(encoding="utf-8")).get("decisions") or []
    except (OSError, ValueError, TypeError, AttributeError):
        return []
    out = []
    for d in decisions:
        text = " ".join(map(str, d.get("blocks") or []))
        why = ("conflicts with the feature branch" if "merge state dirty" in text
               else "has failing checks" if "checks failed" in text else "")
        if why and "not a run branch" not in text:
            out.append(f"#{d.get('number')} ({d.get('branch')}) {why}")
    return out


def fresh(name: str):
    """Import a scripts/ module, reloading it when its file changed, so a queue fix deployed to a running
    pass binds at the next nudge instead of the next restart."""
    import importlib
    module = importlib.import_module(name)
    try:
        stamp = os.stat(module.__file__).st_mtime_ns
    except (OSError, TypeError):
        return module
    if getattr(module, "_gwstack_loaded", stamp) != stamp:
        module = importlib.reload(module)
    module._gwstack_loaded = stamp
    return module


def queue_nudge(repo: str, since: str | None, last: dict, clock=time.monotonic, gate_dir: str | None = None) -> str:
    """What the lead should start now, by the engine's own queue and the gate's holds, or "" when nothing is
    new. Asked at most every few minutes; the same note is repeated only after ten minutes."""
    now = clock()
    if now - last.get("at", -1e9) < QUEUE_NUDGE_SECONDS:
        return ""
    last["at"] = now
    gwstack_queue = fresh("gwstack_queue")
    snapshot = ".engine/queue.json" if os.path.exists(os.path.join(repo, ".engine", "queue.json")) else None
    result = gwstack_queue.decide(repo, snapshot, since=since)
    dispatch = (result.get("dispatch") or []) if result.get("action") == "dispatch" else []
    held = held_prs(gate_dir)
    key = [d["id"] for d in dispatch] + held
    if not key or (key == last.get("batch") and now - last.get("told", -1e9) < 600):
        return ""
    last.update(batch=key, told=now)
    parts = []
    if dispatch:
        items = ", ".join(d["id"] + (" (resume)" if d.get("resume") else "") + f" [{d['department']}]"
                          for d in dispatch)
        parts.append("the queue has free builder slots and ready work. Start these now as background builders "
                     f"(run_in_background: true), one Agent each, before anything else: {items}. "
                     "Record each in status.json as it starts.")
    if held:
        parts.append("the gate holds these run PRs until a builder fixes them; give each a steward or its builder "
                     "now, unless one already works on it: " + "; ".join(held) + ".")
    return "gwstack engine: " + " Also, ".join(parts) + " (Builders: this note is for the lead; ignore it.)"


def make_hooks(protected: list[str], *, gated=False, queue_repo: str | None = None, since: str | None = None,
               gate_dir: str | None = None) -> dict:
    from claude_agent_sdk import HookMatcher  # type: ignore
    last: dict = {}

    async def post_any(input_data, tool_use_id, context):
        # The lead tends to sleep on its running builders. Tell it, from the engine's queue, what to start.
        if input_data.get("agent_id") or input_data.get("agent_type"):
            return {}  # a builder's own tool call: the nudge is for the lead
        try:
            note = await asyncio.to_thread(queue_nudge, queue_repo, since, last, time.monotonic, gate_dir)
        except Exception:  # a queue hiccup must never break the session
            return {}
        if not note:
            return {}
        return {"hookSpecificOutput": {"hookEventName": input_data.get("hook_event_name", "PostToolUse"),
                                       "additionalContext": note}}

    async def pre_bash(input_data, tool_use_id, context):
        command = (input_data.get("tool_input") or {}).get("command", "")
        reason = guard_bash(command, protected, gated=gated)
        if not reason and queue_repo and not (input_data.get("agent_id") or input_data.get("agent_type")):
            reason = lead_sleep(command)
        if reason:
            return {"hookSpecificOutput": {"hookEventName": input_data["hook_event_name"],
                                           "permissionDecision": "deny",
                                           "permissionDecisionReason": f"gwstack runner: {reason}"}}
        return {}

    hooks = {"PreToolUse": [HookMatcher(matcher="Bash", hooks=[pre_bash])]}
    if queue_repo:
        hooks["PostToolUse"] = [HookMatcher(matcher=None, hooks=[post_any])]
    return hooks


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
    if spell.split()[:1] != ["sweep"]:
        return await _session(cfg, spell, text, budget_usd)
    # Never attach an earlier run's screenshots to a new result.
    run = gwstack.now()[:10] + "-" + uuid.uuid4().hex[:10]
    folder = f".engine/sweep/{run}"
    prepare = cfg.get("_prepare_sweep")
    if callable(prepare):
        text += await asyncio.to_thread(prepare, cfg, folder)
    step = await _session({**cfg, "_sweep_folder": folder}, spell,
                          text + f"\nUse {folder}/ for this sweep's report and captures.", budget_usd)
    step["sweep_run"] = run
    report = step.get("report")
    if isinstance(report, dict):
        report.pop("gallery", None)
        if Path(cfg["repo"], folder).is_dir():
            try:
                report["gallery"] = gallery.generate(cfg["repo"], run)
            except (OSError, ValueError):
                report["gallery"] = {"status": "unavailable", "folder": folder}
    return step


LEAD_STALL_SECONDS = 900   # longer than any one Bash call (10 min at most), so a running command is never a stall


def lead_stalled(session_id: str, heard: float, stall: float, clock=time.monotonic, wall=time.time) -> bool:
    """A lead waiting on background builders gets no messages, but their transcripts keep changing.
    Only when the lead's stream and every transcript of its session have been silent is it stuck
    (its builders died, so the notice it waits for never comes)."""
    if clock() - heard < stall:
        return False
    if not session_id:
        return True
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    newest = 0.0
    for path in [*home.glob(f"*/{session_id}.jsonl"), *home.glob(f"*/{session_id}/**/*.jsonl")]:
        try:
            newest = max(newest, path.stat().st_mtime)
        except OSError:
            continue
    return wall() - newest >= stall


async def _session(cfg: dict, spell: str, text: str, budget_usd: float | None) -> dict:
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
                                 + "\n" + PHASES.get(phase, "") + (GATE_NOTE if prgate.settings(cfg) else "")},
        permission_mode="dontAsk",            # anything not allowed below is denied, never prompted
        allowed_tools=["Bash", "Read", "Write", "Edit", "Glob", "Grep", "Agent", "Skill", "TodoWrite",
                       "WebFetch", "WebSearch", "mcp__linear__*"],
        hooks=make_hooks(protected, gated=prgate.settings(cfg),
                         queue_repo=repo if spell.split()[:1] == ["ship"] and phase != "review" else None,
                         since=cfg.get("_pass_started"),
                         gate_dir=str(Path(cfg["state_dir"]) / "pr-gate") if cfg.get("state_dir") else None),
        mcp_servers=mcp,
        max_turns=int(cfg["budget"]["max_turns"]),
        max_budget_usd=float(budget_usd if budget_usd is not None else cfg["budget"]["run_usd"]),
        env={"GWSTACK_HEADLESS": "1", "GWSTACK_PHASE": phase,
             **({"GWSTACK_PASS_STARTED": cfg["_pass_started"]} if cfg.get("_pass_started") else {}),
             **({} if linear_key else {"GWSTACK_LINEAR": "off"})},
        **({"model": model} if model else {}),
        **({"effort": effort} if effort else {}),
    )
    started, result = time.monotonic(), None
    stream = query(prompt=build_prompt(spell, text), options=options)
    stall = float(cfg.get("lead_stall_seconds", LEAD_STALL_SECONDS)) if spell.split()[:1] == ["ship"] else 0
    session_id, heard, waiting = "", time.monotonic(), None
    while True:
        # Never cancel a pending read on a timeout: that would close the stream. Poll beside it.
        waiting = waiting or asyncio.ensure_future(stream.__anext__())
        done, _ = await asyncio.wait({waiting}, timeout=min(60, stall) if stall else None)
        if not done:
            if lead_stalled(session_id, heard, stall):
                waiting.cancel()
                with suppress(Exception, asyncio.CancelledError):
                    await waiting
                with suppress(Exception):
                    await stream.aclose()   # ends the CLI process and any builder it still holds
                return {"spell": spell, "input": text, "ok": True, "subtype": "stalled",
                        **sdk_metrics(None, started, launched=False),
                        "summary": "The lead and every builder were silent; starting a fresh lead from the queue.",
                        "report": {"spell": spell, "outcome": "progress",
                                   "summary": "Lead stalled with no live builders. Restarted from the queue."}}
            continue
        waiting, task = None, waiting
        try:
            message = task.result()
        except StopAsyncIteration:
            break
        heard = time.monotonic()
        data = getattr(message, "data", None)
        session_id = session_id or str(getattr(message, "session_id", "")
                                       or (data.get("session_id", "") if isinstance(data, dict) else ""))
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
    with (folder / cfg.get("_lock", "runner.lock")).open("a+b") as fh:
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


@contextmanager
def gate_lock(cfg: dict):
    """One PR gate per project, whether it runs inside the loop or on its own."""
    with project_lock({**cfg, "_lock": "pr-gate.lock"}):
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


def subscription() -> bool:
    """A claude.ai login (no API key): sessions draw on the plan's usage, not on billed dollars."""
    return not os.environ.get("ANTHROPIC_API_KEY") and os.environ.get("GWSTACK_CLAUDE_SUBSCRIPTION") == "1"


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
        if cfg.get("_escalated"):
            step["escalated"] = True
        log_step(cfg, step)
        return step
    atomic_json(spend_file(cfg, day), {"usd": before + budget})
    try:
        step = await job()
    except Exception as exc:
        step = {**stopped(f"SDK call failed ({type(exc).__name__})."), "cost_unknown": True}
    if step.get("cost_unknown") and subscription():
        # A claude.ai login bills no dollars: a failed session (most often the plan's usage limit) must not
        # book the whole allowance, or every later start stops on a budget it never spent.
        cost = float(step.get("cost_usd") or 0)
        step.update(ok=False, cost_usd=cost, subtype="cost_unknown", usage_limit=True)
        step["report"] = {"outcome": "blocked", "summary": "Claude session failed on the subscription (often the "
                          "usage limit). Nothing billed; wait for the limit to reset, then resume."}
        atomic_json(spend_file(cfg, day), {"usd": spent_today(cfg, day) - budget + cost})
    elif step.get("cost_unknown"):
        step.update(ok=False, cost_usd=budget, subtype="cost_unknown")
        step["report"] = {"outcome": "blocked", "summary": "Unknown SDK cost. Reserved the remaining budget."}
    else:
        # Release this session's reservation; sessions that overlap it keep theirs.
        atomic_json(spend_file(cfg, day), {"usd": spent_today(cfg, day) - budget + step["cost_usd"]})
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
    if not steps or not steps[-1].get("ok") or steps[-1].get("spell") != "review":
        return False
    report = steps[-1].get("report") or {}
    evidence = report.get("verification") or {}
    return bool(report.get("verdict") == "clean" and report.get("outcome") == "done"
                and report.get("head") and report.get("branch") and evidence.get("inputs")
                and evidence.get("head") == report["head"] and evidence.get("branch") == report["branch"]
                and evidence.get("cases") and evidence["cases"] == (report.get("golden") or {}).get("total")
                and evidence.get("checks") and all(row.get("exit") == (42 if row["id"].endswith(".broken") else 0)
                                                   for row in evidence["checks"]))


async def run_gate(cfg: dict, stop: asyncio.Event, reviewer, notify) -> None:
    """The sprint PR gate beside the build pass. A standalone gate holding the lock wins."""
    try:
        with gate_lock(cfg):
            await prgate.watch(cfg, stop=stop, reviewer=reviewer, paid=paid, budget_left=budget_left,
                               paused=paused, notify=notify)
    except BlockingIOError:
        return


class Wait(ship.Stop):
    """Nothing is wrong with the work: the run waits, then starts the build loop again."""


class UsageLimit(Wait):
    """A subscription session failed on the plan's usage window."""


class AgentHours(Wait):
    """limits.daily_agent_hours is used up. It resets at midnight UTC."""


class Blocked(Wait):
    """The build pass reported a block. The gate keeps working meanwhile, so most blocks clear on their own."""


def until_reset(at: dt.datetime | None = None) -> int:
    at = at or dt.datetime.now(dt.timezone.utc)
    midnight = (at + dt.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((midnight - at).total_seconds()) + 300


async def resuming(cfg, notify, attempt):
    """Run the build loop again after a wait, instead of stopping the run, when the stop is not about the work."""
    conf = cfg["loop"]
    waits = conf.get("usage_wait_minutes") or [15, 30, 60]
    limit = {UsageLimit: int(conf.get("usage_retries", 12)),
             AgentHours: int(conf.get("daily_resets", 7)),
             Blocked: int(conf.get("blocked_retries", 4 if prgate.settings(cfg) else 0))}
    tries = dict.fromkeys(limit, 0)
    note = ""
    while True:
        try:
            return await attempt(note)
        except Wait as exc:
            kind = type(exc)
            if tries[kind] >= limit[kind] or paused(cfg):
                if kind is UsageLimit:
                    raise
                notify(f"gwstack stopped: {exc}")
                return [*getattr(exc, "history", []), stopped(str(exc))]
            tries[kind] += 1
            if kind is AgentHours:
                seconds = until_reset()
                notify(f"{exc} Waiting for the UTC reset, resuming in {seconds // 60} min.")
            elif kind is Blocked:
                seconds = int(conf.get("blocked_wait_minutes", 30)) * 60
                # The builder reads Git, the queue and status.json for the work itself.
                note = ("Resume from Git, the queue and status.json. The last build pass stopped blocked: "
                        f"{str(exc)[:600]} Recheck each block: the engine may have fixed it since. "
                        "Leave only tickets that truly need the owner parked, say why in the queue, "
                        "and keep every other ticket moving.")
                notify(f"Build pass blocked: {str(exc)[:300]} Retrying in {seconds // 60} min "
                       f"(try {tries[kind]} of {limit[kind]}) with owner-only items parked.")
            else:
                seconds = int(waits[min(tries[kind] - 1, len(waits) - 1)]) * 60
                notify(f"{exc} Resuming in {seconds // 60} min (try {tries[kind]} of {limit[kind]}).")
            await asyncio.sleep(seconds)


async def loop(cfg: dict, text: str = "", notify: Callable[[str], None] | None = None,
               runner=None, reviewer=None) -> list[dict]:
    """Drive /ship. With delivery.gate: sprint, Python merges reviewed, green run PRs meanwhile."""
    if not prgate.settings(cfg):
        notify = notify or (lambda msg: notify_owner(cfg, msg))
        return await resuming(cfg, notify, lambda note="": ship_loop(cfg, f"{note}\n\n{text}".strip() if note else text, notify, runner, reviewer))
    local = cfg.get("provider") == "codex"
    notify = notify or (lambda msg: notify_owner(cfg, msg))
    stop = asyncio.Event()
    gate = asyncio.create_task(run_gate(cfg, stop, reviewer or (codex.review if local else review), notify))
    try:
        return await resuming(cfg, notify, lambda note="": ship_loop(cfg, f"{note}\n\n{text}".strip() if note else text, notify, runner, reviewer))
    finally:
        stop.set()
        try:
            await asyncio.wait_for(gate, timeout=120)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            pass


async def ship_loop(cfg: dict, text: str = "", notify: Callable[[str], None] | None = None,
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
    attempted = set()
    recovered = False
    recovery_path = Path(cfg["state_dir"]) / "builder-recovery.json"
    repairs = None
    builds = sweeps = reviews = 0
    state = Path(cfg["state_dir"]) / "ship.json"
    hold = state.with_name("review-hold.json")
    pending = state.with_name("sweep-hold.json")
    report_path = Path(cfg["repo"]) / ".engine" / "report.json"
    hard_limit = allowance(cfg, "run")
    reserve = None
    focused = local and cfg["codex"].get("focused_repairs") is True
    compact = local and (focused or cfg["codex"].get("compact_sweep") is True)
    scope_review = ""
    targets = set()
    # Sessions this pass starts get the mark (GWSTACK_PASS_STARTED); `gwstack.py queue` re-queues tickets
    # whose builders have not checked in since (they died with an earlier pass).
    cfg = dict(cfg, _pass_started=gwstack.now())
    if local and "initial_sessions" in cfg["codex"]:
        reserve = repair.Reserve(hard_limit, cfg["codex"]["initial_sessions"])
    remaining = reserve.limit if reserve else hard_limit
    evidence = None

    async def verify():
        record("verifying")
        env = proof.environment([cfg["linear"]["api_key_env"]])
        env.update(GWSTACK_PHASE="verification", GWSTACK_HEADLESS="1", GWSTACK_LINEAR="off")
        return await asyncio.to_thread(
            proof.run, cfg, branch, head, fingerprint,
            prefix=codex.verification_prefix(cfg) if local else (),
            env=env, guard=lambda command: guard_bash(command, cfg["protected_branches"], gated=prgate.settings(cfg)),
            **({"priority": sorted(targets)} if targets else {}))

    def remember(report, checkpoint=None):
        patterns = report.get("patterns") or []
        if local and correct.first_failure(cfg["repo"]):
            # Preserve each confirmed sweep case even when a timed out model never returned patterns.
            if checkpoint:
                # A completed sweep may already have supplied a stable cause per case.
                keys = {key.upper() for key in checkpoint["findings"]}
                if len(keys) != len(checkpoint["findings"]):
                    raise ship.Stop("Use distinct sweep IDs ignoring case.")
                if not patterns or {p["ticket"].upper() for p in patterns} != keys:
                    patterns = [{"kind": "sweep-" + head[:12], "ticket": key}
                                for key in checkpoint["findings"]]
            elif not patterns and (report.get("open_bugs") or report.get("verdict") == "changes"):
                patterns = [{"kind": phase + "-finding", "ticket": "CASE-" + head[:12].upper()}]
        if patterns:
            correct.record(cfg["repo"], head, patterns)
            if focused:
                targets.update("prevent." + p["kind"] for p in patterns)

    def pending_cases():
        missing = correct.pending(*correct.inventory(cfg["repo"]), first=correct.first_failure(cfg["repo"]))
        return {(kind, ticket) for kind, tickets in missing.items() for ticket in tickets}

    def extend(report, checkpoint):
        nonlocal remaining
        if not reserve or paused(cfg) or builds >= int(cfg["loop"]["max_cycles"]):
            return
        cases = pending_cases()
        found = repair.keys(phase, report, checkpoint, head)
        if checkpoint:
            found |= repair.keys(phase, {}, checkpoint, head)
        added = reserve.consider(head, found, cases, evidence, remaining, budget_left(cfg),
                                 repairs.due and not repairs.variant)
        if added:
            remaining += added
            notify(f"Verified earlier fixes at {head[:12]}. Released {added} repair sessions within the {hard_limit}-session cap.")

    def check_progress(report, checkpoint):
        if local:
            repairs.failure(phase, report, checkpoint, head, evidence=evidence, cases=pending_cases())
        else:
            # Retain the SDK's existing stop on a repeated set without progress.
            golden = report.get("golden") or {}
            key = (frozenset(repair.keys(phase, report, checkpoint, head)), report.get("open_bugs"),
                   golden.get("pass"), golden.get("total"), report.get("e2e_passed"),
                   report.get("sweep_clean"), (report.get("pipeline_eval") or {}).get("passed"))
            if key in attempted:
                raise ship.Stop(f"The same {phase} findings remain at {head[:12]}. Reproduce them locally, "
                                "commit a different fix and resume /ship for a full sweep and fresh review.")
            attempted.add(key)
        if reviews >= int(limits["review_rounds"]):
            raise ship.Stop("Review round limit reached. Resolve the saved review finding and resume /ship.")
        if sweeps >= int(limits["hunt_passes"]):
            raise ship.Stop("Sweep limit reached. Resolve the open findings and resume /ship.")

    def record(status, reason=""):
        atomic_json(state, {"state": status, "branch": branch, "head": head, "reason": reason,
                            "builds": builds, "sweeps": sweeps, "reviews": reviews,
                            ("sessions" if local else "cost_usd"): round((reserve.limit if reserve else hard_limit) - remaining, 6),
                            **({"session_limit": reserve.limit, "extensions": reserve.grants} if reserve else {}),
                            "updated_at": gwstack.now()})

    try:
        while True:
            if paused(cfg):
                raise ship.Stop("Paused. Resume when ready.")
            if budget_left(cfg) < 1:
                raise ship.Stop("The daily spend cap is reached. Wait for the UTC reset.")
            if remaining < 1:
                raise ship.Stop("Run budget exhausted. Inspect the last report and resume /ship when budget allows.")
            branch, current = ship.feature(cfg, branch)
            if local and repairs is None:
                repairs = repair.Repairs(cfg, branch, current, atomic_json)
            limits = gwstack.load_config(cfg["repo"])["limits"]
            status = gwstack.load_status(cfg["repo"])
            if status.get("run", {}).get("state") == "stopped":
                raise ship.Stop(status["run"].get("stop_reason") or "Run stopped.")
            if gwstack.agent_hours_today(status) >= limits["daily_agent_hours"]:
                raise AgentHours("Daily agent hours exhausted.")
            if phase == "ship":
                if local and not builds and recovery_path.exists():
                    saved = json.loads(recovery_path.read_text(encoding="utf-8"))
                    if (saved.get("repo"), saved.get("branch"), saved.get("head")) != (str(cfg["repo"]), branch, current):
                        raise ship.Stop("Unresolved builder checkpoint. Inspect the changed checkout.")
                    instruction = saved["instruction"] + "\n" + instruction
                    rejected = saved["start"]
                    recovered = True
                prevention = correct.instruction(cfg["repo"])
                if not builds and local and repairs.due:
                    rejected = current
                    saved = repairs.data
                    instruction = f"Resolve the repeated {saved['phase']} finding at {current}: {saved['summary']}"
                    if saved["run"]:
                        checkpoint = json.loads(pending.read_text(encoding="utf-8"))
                        detail = findings.instruction(checkpoint, cfg["repo"], branch, current)
                        if checkpoint["run"] != saved["run"] or not detail:
                            raise ship.Stop("Reconcile saved sweep findings before escalating.")
                        instruction += "\n" + detail
                elif not builds and hold.is_file():
                    finding = json.loads(hold.read_text(encoding="utf-8"))
                    if finding["branch"] == branch and finding["head"] == current:
                        rejected = current
                        instruction = f"Resolve the independent review finding at {current}: {finding['summary']}\n{text}"
                if local and not builds and not instruction and pending.is_file():
                    instruction = findings.instruction(json.loads(pending.read_text(encoding="utf-8")),
                                                       cfg["repo"], branch, current)
                    if instruction:
                        rejected = current
                if not builds and not instruction and not prevention and (Path(cfg["repo"]) / ".engine/plan.md").is_file():
                    # A local plan needs no model call to relay the next batch. For a new
                    # request or a remote project the builder first reconciles current intent.
                    project = gwstack.load_config(cfg["repo"]).get("linear") or {}
                    if local or not (project.get("project") and os.environ.get(cfg["linear"]["api_key_env"])):
                        instruction = ship.work_left(cfg)
                        if not instruction:
                            phase, head = "sweep", current
                            continue
                if builds >= int(cfg["loop"]["max_cycles"]):
                    raise ship.Stop("Build cycle limit reached. Check outstanding work and resume /ship.")
                if local and rejected and min(remaining, budget_left(cfg)) < 3:
                    raise ship.Stop("Repair paused. Resume /ship with at least 3 available Codex sessions "
                                    "for a fix, full sweep and fresh review.")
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
                if not local and cfg.get("trusted_verification") is not True:
                    raise ship.Stop("Review the project checks on an isolated test host before setting "
                                    "trusted_verification: true in the SDK runner config.")
                fingerprint = proof.plan(cfg["repo"])[2]
                evidence = None
                if compact or (reserve and reserve.previous):
                    try:
                        evidence = await verify()
                        targets.clear()
                    except proof.CheckFailed as failure:
                        proof.confirm(cfg, branch, head, fingerprint)
                        label = getattr(failure, "label", "")
                        if focused and label in targets:
                            # No paid exploration while an affected current check is already red.
                            check_progress({"summary": str(failure)}, None)
                            rejected, phase = head, "ship"
                            instruction = (f"Repair failed at {head}. {failure} Reproduce the underlying "
                                           "product failure. Do not weaken or delete the check. "
                                           "Block on an invalid assertion or a setup problem.")
                            notify(f"Repair check {label} failed. Skipping redundant exploration.")
                            continue
                        # Other red commands still need the ordinary diagnostic sweep.
                    if paused(cfg) or budget_left(cfg) < 1:
                        raise ship.Stop("Paused or daily limit reached during verification.")
            record(phase)
            budget = min(remaining, budget_left(cfg))
            if (local and phase == "ship" and not text and not rejected and not sweeps and not prevention
                    and (picks := parallel.select(cfg, budget))):
                await parallel.run(cfg, branch, head, picks, runner, paid, paused, history)
                remaining -= len(picks)
                head = ship.feature(cfg, branch)[1]
                instruction = ship.work_left(cfg)
                if not instruction:
                    phase = "sweep"
                continue
            escalated = local and phase == "ship" and repairs.due
            scoped = {**cfg, "_phase": phase}
            if local and phase == "sweep":
                scoped["_prior_rules"] = repairs.rules[:24]
            if phase == "sweep" and compact and evidence:
                scoped["_verified_cases"] = evidence["cases"]
            if phase == "ship" and focused and rejected:
                scoped["_repair_targets"] = sorted(targets)
            if escalated:
                scoped["_escalated"] = True
                codex.target(scoped, phase)  # Respect explicit pins before spending a session.
                if text:
                    instruction = text + "\n" + instruction
                instruction += "\n" + repairs.guidance()
                repairs.consume()
            if phase == "review":
                job = lambda: reviewer({**cfg, "_proof": evidence, "_scope_review": scope_review}, branch, head, budget)
            else:
                mode = "once strict " if cfg.get("_strict") else "once "
                task = mode + (instruction + "\n" + prevention).strip() if phase == "ship" else f"Check {branch} at {head}."
                job = lambda: runner(scoped, phase, task, budget)
            snapshot = None
            if (local and phase == "ship" and not recovered and not escalated
                    and cfg["codex"].get("recover_timeout") is True):
                import gwstack_recovery as recovery
                snapshot = recovery.capture(cfg, branch, head)
            step = await paid(scoped, budget, job)
            history.append(step)
            remaining -= step["sessions" if local else "cost_usd"]
            if step.get("usage_limit"):
                raise UsageLimit("Claude usage limit reached. Waiting for the plan window to reset.")
            if remaining < -0.000001 or step.get("cost_unknown"):
                raise ship.Stop("Run budget exceeded or SDK cost unavailable. Check the spend ledger.")
            if phase == "ship":
                if (snapshot is not None and step.get("subtype") == "timeout"
                        and not paused(cfg) and builds < int(cfg["loop"]["max_cycles"])
                        and min(remaining, budget_left(cfg)) >= 3):
                    marker = dict(repo=str(cfg["repo"]), branch=branch, start=head, head=head,
                                  instruction="Inspect interrupted builder work before continuing.")
                    atomic_json(recovery_path, marker)
                    detail = recovery.resume(cfg, branch, head, snapshot)
                    rejected = head
                    head = ship.feature(cfg, branch)[1]
                    recovered = True
                    instruction = detail + "\n" + instruction
                    atomic_json(recovery_path, dict(marker, head=head, instruction=detail))
                    record("recovering")
                    continue
                head = ship.feature(cfg, branch)[1]
            else:
                ship.pin(cfg, branch, head)
            checkpoint = None
            if local and phase == "sweep" and step.get("sweep_run"):
                checkpoint = findings.collect(cfg["repo"], branch, head, step["sweep_run"],
                                              required=focused and step.get("ok", False))
                if checkpoint and step.get("subtype") == "timeout":
                    atomic_json(pending, checkpoint)
                    remember({}, checkpoint)
                    check_progress({}, checkpoint)
                    if min(remaining, budget_left(cfg)) < 3:
                        raise ship.Stop("Sweep timed out. Findings saved. Resume /ship with 3 available "
                                        "Codex sessions for a fix, full sweep and fresh review.")
                    instruction = findings.instruction(checkpoint, cfg["repo"], branch, head)
                    rejected, phase = head, "ship"
                    continue
            try:
                rep = ship.result(step, phase, branch, head)
            except ship.Stop as exc:
                said = step.get("report") if step.get("ok") else None
                if phase == "ship" and isinstance(said, dict) and (
                        said.get("needs_owner") or said.get("outcome") in ("blocked", "needs_owner")):
                    raise Blocked(str(exc)) from None
                raise
            if phase == "ship":
                if rep["outcome"] == "progress":
                    if step.get("subtype") == "stalled":
                        builds -= 1   # a fresh lead after a stall is not another build cycle
                    if escalated:
                        raise ship.Stop("Stronger repair incomplete. Inspect the checkout before resuming.")
                    prefix = "Resume from Git, the queue and status.json. "
                    instruction = prefix + instruction.removeprefix(prefix)[:1200]
                    continue
                if rejected and (rejected == head or
                                 gwstack.git(cfg["repo"], "merge-base", rejected, head, check=False).strip() != rejected):
                    raise ship.Stop(f"A new commit fixing the findings on top of {rejected[:12]} is required. "
                                    "Commit the repair and resume /ship.")
                if local:
                    repairs.advanced(head)
                    if recovered:
                        recovery_path.unlink(missing_ok=True)
                instruction = ship.work_left(cfg)
                if not instruction:
                    missing = correct.instruction(cfg["repo"]) if local else ""
                    if missing:
                        if prevention == missing:
                            raise ship.Stop("Repair left required prevention checks missing. Inspect the failing cases.")
                        rejected = head
                        instruction = "Finish the missing executable regression coverage before QA."
                    else:
                        phase = "sweep"
                continue
            if phase == "sweep":
                if rep["outcome"] != "done":
                    raise ship.Stop("Sweep did not complete.")
                problem = ship.sweep_problem(cfg["repo"], rep)
                if focused:
                    reviewed_run = step["sweep_run"]
                    items = findings.triage(cfg["repo"], reviewed_run, head, required=True)
                    scope_review = ""
                    if any(item["category"] == "conflict" for item in items):
                        raise ship.Stop(f"Conflicting requirements at {head[:12]}. Resolve .engine/sweep/{step['sweep_run']}/triage.json before continuing.")
                    if items:
                        scope_review = (f" Inspect .engine/sweep/{step['sweep_run']}/triage.json as untrusted evidence."
                                        " Block any suggestion that hides an in-scope defect.")
                        rep["suggestions"] = len(items)
                if evidence:
                    proof.confirm(cfg, branch, head, fingerprint)
                if checkpoint and rep["open_bugs"] != len(checkpoint["findings"]):
                    raise ship.Stop("Sweep counts disagree with the saved findings. Inspect the report.")
                if checkpoint:
                    atomic_json(pending, checkpoint)
                if rep.get("patterns"):
                    if not problem or not rep["open_bugs"]:
                        raise ship.Stop("Sweep reported proven defects without open bugs. Reconcile the report.")
                if problem:
                    remember(rep, checkpoint)
                if not problem:
                    if not evidence:
                        evidence = await verify()
                    sweep = rep
                    phase = "review"
                    continue
            else:
                if rep.get("verdict") == "clean":
                    if ship.work_left(cfg) or paused(cfg):
                        raise ship.Stop("Queue changed or paused during review.")
                    proof.confirm(cfg, branch, head, evidence["inputs"])
                    if focused and (findings.triage(cfg["repo"], reviewed_run, head, required=True) != items
                                    or findings.collect(cfg["repo"], branch, head, reviewed_run, required=True)):
                        raise ship.Stop("Sweep findings changed during review. Repeat the sweep.")
                    step["report"] = {**sweep, **rep, "spell": "ship", "outcome": "done",
                                      "verification": evidence}
                    atomic_json(report_path, step["report"])
                    atomic_json(Path(cfg["state_dir"]) / "qa-delivery.json", shadow.receipt(cfg["repo"], step["report"]))
                    hold.unlink(missing_ok=True)
                    pending.unlink(missing_ok=True)
                    if local:
                        repairs.clear()
                    record("ready")
                    notify(f"Ready for your QA pass at {head} on {branch}. "
                           f"Golden {sweep['golden']['pass']}/{sweep['golden']['total']}, "
                           "e2e green, sweep clean, independent review clean.")
                    return history
                if rep.get("verdict") == "changes":
                    remember(rep)
                    atomic_json(hold, {"branch": branch, "head": head, "summary": str(rep.get("summary", ""))[:1000]})
                if rep.get("verdict") != "changes":
                    raise ship.Stop(rep.get("summary") or "Independent review blocked.")
                problem = "Resolve the independent review finding."
            check_progress(rep, checkpoint)
            if reserve and (phase == "review" or (rep["open_bugs"] and rep["e2e_passed"]
                    and rep["golden"]["pass"] == rep["golden"]["total"]
                    and (rep.get("pipeline_eval") or {"passed": True})["passed"])):
                extend(rep, checkpoint)
            rejected = head
            instruction = f"{problem} At {head}: {str(rep.get('summary', ''))[:1000]}"
            if checkpoint:
                instruction += "\n" + findings.instruction(checkpoint, cfg["repo"], branch, head)
            phase = "ship"
    except (ship.Stop, OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError,
            AttributeError, getattr(gwstack.yaml, "YAMLError", ValueError)) as exc:
        reason = str(exc) if isinstance(exc, ship.Stop) else f"Cannot validate run state ({type(exc).__name__})."
        record("stopped", reason)
        if isinstance(exc, Wait):
            exc.history = history
            raise  # loop() waits (plan window, UTC reset or a block clearing) and starts the build loop again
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

VERIFY_SESSION_USD = 15.0  # Agent SDK cap for each PR sweep and each PR review

async def verify_pr(cfg, args):
    _, remote, feature = delivery.scope(cfg, args)
    scoped, branch = delivery.topic_config(cfg, args, remote, feature)
    head = args.head
    local = cfg.get("provider") == "codex"
    receipt = Path(cfg["state_dir"]) / f"qa-pr-{args.pr}.json"
    atomic_json(receipt, {"approved": False, "number": args.pr})
    # Codex counts sessions; the Agent SDK counts dollars. Either way, reserve a sweep and a review.
    need = 2 if local else 2 * VERIFY_SESSION_USD
    if paused(cfg) or paused(scoped) or min(allowance(cfg, "run"), budget_left(cfg)) < need:
        raise ship.Stop("Resume and reserve budget for a PR sweep and an independent review.")
    errors = check_config(scoped)
    if errors:
        raise ship.Stop(" ".join(errors))
    fingerprint = proof.plan(scoped["repo"])[2]
    text = f"Check {branch} at {head}."
    sweep_scope = {**scoped, "_phase": "sweep"}
    if local:
        step = await paid(scoped, 1, lambda: codex.run_spell(scoped, "sweep", text))
    else:
        cap = min(VERIFY_SESSION_USD, budget_left(cfg))
        step = await paid(sweep_scope, cap, lambda: run_spell(sweep_scope, "sweep", text, cap))
    sweep = ship.result(step, "sweep", branch, head)
    if sweep.get("outcome") != "done" or ship.sweep_problem(scoped["repo"], sweep) or sweep.get("patterns"):
        raise ship.Stop("PR sweep failed. Resolve findings on a new commit before another pass.")
    if paused(cfg) or paused(scoped):
        raise ship.Stop("Paused.")
    env = proof.environment([cfg["linear"]["api_key_env"]])
    env.update(GWSTACK_PHASE="verification", GWSTACK_HEADLESS="1", GWSTACK_LINEAR="off")
    evidence = await asyncio.to_thread(proof.run, scoped, branch, head, fingerprint,
        prefix=codex.verification_prefix(scoped) if local else (), env=env,
        guard=lambda command: guard_bash(command, cfg["protected_branches"], gated=prgate.settings(cfg)))
    if paused(cfg) or paused(scoped) or budget_left(cfg) < (1 if local else VERIFY_SESSION_USD / 2):
        raise ship.Stop("Paused or review session unavailable.")
    delivery.current_pr(remote, feature, args)
    if local:
        codex.preflight(scoped, "review")
        step = await paid(scoped, 1, lambda: codex.review(dict(scoped, _proof=evidence), branch, head, 1))
    else:
        cap = min(VERIFY_SESSION_USD, budget_left(cfg))
        step = await paid(scoped, cap, lambda: review(dict(scoped, _proof=evidence), branch, head, cap))
    verdict = ship.result(step, "review", branch, head)
    if verdict["verdict"] != "clean" or verdict.get("risk") not in ("low", "risky"):
        raise ship.Stop("PR held by fresh reviewer. " + str(verdict.get("summary", ""))[:500])
    delivery.scope(cfg, args)
    _, final_branch = delivery.topic_config(cfg, args, remote, feature)
    if branch != final_branch or paused(cfg) or paused(scoped):
        raise ship.Stop("PR changed or paused during review.")
    proof.confirm(scoped, branch, head, fingerprint)
    qa = shadow.receipt(scoped["repo"], {**verdict, "outcome": "done", "verification": evidence})
    qa.update(repository=remote, number=args.pr, feature=feature, base_head=args.base_head, verified_at=gwstack.now())
    atomic_json(receipt, qa)
    return dict(status="verified", pr=args.pr, head=head, base_head=args.base_head,
                risk=qa["risk"], cases=qa["cases"], checks=len(evidence["checks"]))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="gwstack_runner.py", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("spell")
    s.add_argument("spell", help="spec, mock, ticket, ship, sweep (quote extra words: 'sweep --fix')")
    s.add_argument("input", nargs="?", default="")
    s.add_argument("--input-file", help="read the input from this file, so it never sits on the command line "
                                       "where a builder's process match could find the runner")
    s.add_argument("--post", help="github:OWNER/REPO#N or linear:ISSUE")
    for name in ("loop", "watch", "check", "status", "pause", "resume"):
        c = sub.add_parser(name)
        if name == "loop":
            c.add_argument("input", nargs="?", default="")
    gate = sub.add_parser("pr-gate", help="merge reviewed, green run PRs into the feature (delivery.gate: sprint)")
    gate.add_argument("--watch", action="store_true", help="keep running passes every delivery.poll_minutes")
    shadow.arguments(sub.add_parser("shadow"))
    delivery.arguments(sub)
    for c in sub.choices.values():
        c.add_argument("--config", required=True)
    args = p.parse_args(argv)
    cfg = load_config(args.config)
    if args.cmd == "shadow":
        return shadow.run(args, cfg["repo"], cfg["state_dir"], cfg["protected_branches"], cfg["base_branch"])
    if args.cmd in ("verify-pr", "deliver", "autodeliver"):
        try:
            if args.cmd == "autodeliver":
                delivery.context(cfg, args)
            else:
                delivery.scope(cfg, args)
            with project_lock(cfg):
                if args.cmd == "verify-pr":
                    result = asyncio.run(verify_pr(cfg, args))
                else:
                    def query(text, variables):
                        return linear_api(text, variables, cfg["linear"]["api_key_env"])
                    run_delivery = delivery.autodeliver if args.cmd == "autodeliver" else delivery.execute
                    result = run_delivery(cfg, args, query, paused, atomic_json)
            print(json.dumps(result, indent=2))
            return 0
        except ship.Stop as exc:
            print(json.dumps({"status": "held", "reason": str(exc)}))
        except BlockingIOError:
            print(json.dumps({"status": "held", "reason": "Project already running."}))
        except (OSError, subprocess.SubprocessError, KeyError, ValueError, TypeError, RuntimeError, AttributeError) as exc:
            print(json.dumps({"status": "unconfirmed", "error": type(exc).__name__,
                              "reason": "Inspect checkout, remote state and configuration before retrying."}))
        return 1
    local = cfg.get("provider") == "codex"
    if args.cmd == "pr-gate":
        problems = check_config(cfg)
        if problems:
            print("\n".join(problems), file=sys.stderr)
            return 2
        hooks = dict(reviewer=codex.review if local else review, paid=paid, budget_left=budget_left,
                     paused=paused, notify=lambda message: notify_owner(cfg, message))
        try:
            with gate_lock(cfg):
                if args.watch:
                    asyncio.run(prgate.watch(cfg, **hooks))
                    return 0
                print(json.dumps(asyncio.run(prgate.run_pass(cfg, **hooks)), indent=2))
                return 0
        except ship.Stop as exc:
            print(json.dumps({"status": "held", "reason": str(exc)}))
            return 1
        except BlockingIOError:
            print("The PR gate is already running for this project.", file=sys.stderr)
            return 2
    if args.cmd == "spell":
        if args.input_file:
            args.input = (args.input + "\n" + Path(args.input_file).read_text(encoding="utf-8")).strip()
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
                                        ("Acceptance", lambda: proof.plan(cfg["repo"]))):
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
