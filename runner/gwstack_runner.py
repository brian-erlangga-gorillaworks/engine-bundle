#!/usr/bin/env python3
"""gwstack headless runner: fire the spells with the Claude Agent SDK on a CI machine (a Mac mini).

  gwstack_runner.py spell SPELL [INPUT] --config runner.yaml [--post github:OWNER/REPO#N | linear:ISSUE]
  gwstack_runner.py loop  --config runner.yaml          /ship until ready for manual QA (resumed in fresh sessions), then ping
  gwstack_runner.py watch --config runner.yaml          run forever: pick up Linear issues labelled gw:<spell>
  gwstack_runner.py check --config runner.yaml          validate the config and print what would run

One machine runs one project. The spells are the same skills you type in Claude Code: the runner loads
this engine repo as a plugin and sends `/gwstack:<spell> <input>`. Nothing is forked for headless use.

Needs: Python 3.10+, `pip install claude-agent-sdk`, ANTHROPIC_API_KEY, git credentials that can push to
the feature branch, and LINEAR_API_KEY for Linear. See runner/README.md.
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import os
import re
import shlex
import subprocess
import sys
import time
import urllib.request
from typing import Any, Callable

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ENGINE, "scripts"))
import gwstack  # noqa: E402  (shared YAML loader)

PLUGIN = "gwstack"
SPELLS = ("spec", "mock", "ticket", "ship", "sweep")
LABEL_PREFIX = "gw:"

HEADLESS_PROMPT = """You are running headless on a CI machine for the owner. No human reads this session live.
- Where a spell would ask the owner, take your recommended answer, record the question and your answer in
  the run report, and go on. Stop only for what ENGINE.md section 5 reserves for the owner's own yes.
- Never push, merge or open a PR into {base} or any of: {protected}. Everything goes to the feature branch.
- Before you finish, write .engine/report.json exactly as ENGINE.md section 7 (the headless report) says."""


# ---------------------------------------------------------------- config

DEFAULTS: dict[str, Any] = {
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
    cfg["repo"] = os.path.abspath(os.path.expanduser(str(cfg["repo"] or ".")))
    cfg["engine"] = os.path.abspath(os.path.expanduser(str(cfg["engine"])))
    cfg["state_dir"] = os.path.expanduser(str(cfg["state_dir"]))
    return cfg


def check_config(cfg: dict) -> list[str]:
    out = []
    if not os.path.isdir(os.path.join(cfg["repo"], ".git")):
        out.append(f"repo: {cfg['repo']} is not a git checkout")
    if not os.path.isdir(os.path.join(cfg["engine"], "skills", "ship")):
        out.append(f"engine: {cfg['engine']} has no skills/ship (point it at this engine-bundle checkout)")
    if not os.environ.get("ANTHROPIC_API_KEY"):
        out.append("ANTHROPIC_API_KEY is not set (the Agent SDK uses API keys, not a claude.ai login)")
    if cfg["linear"].get("team") and not os.environ.get(cfg["linear"]["api_key_env"]):
        out.append(f"linear.team is set but {cfg['linear']['api_key_env']} is not")
    b = cfg["budget"]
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
    if spell.split()[0] not in SPELLS:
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
            value = json.load(fh)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


async def run_spell(cfg: dict, spell: str, text: str = "", budget_usd: float | None = None) -> dict:
    """Run one spell to its end. Returns the metrics and the spell's own report."""
    from claude_agent_sdk import ClaudeAgentOptions, ResultMessage, query  # type: ignore

    repo, protected = cfg["repo"], list(cfg["protected_branches"]) + [cfg["base_branch"]]
    try:
        os.remove(os.path.join(repo, ".engine", "report.json"))
    except OSError:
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
                       "append": HEADLESS_PROMPT.format(base=cfg["base_branch"], protected=", ".join(protected))},
        permission_mode="dontAsk",            # anything not allowed below is denied, never prompted
        allowed_tools=["Bash", "Read", "Write", "Edit", "Glob", "Grep", "Agent", "Skill", "TodoWrite",
                       "WebFetch", "WebSearch", "mcp__linear__*"],
        hooks=make_hooks(protected),
        mcp_servers=mcp,
        max_turns=int(cfg["budget"]["max_turns"]),
        max_budget_usd=float(budget_usd if budget_usd is not None else cfg["budget"]["run_usd"]),
        env={"GWSTACK_HEADLESS": "1", **({} if linear_key else {"GWSTACK_LINEAR": "off"})},
        **({"model": model} if model else {}),
        **({"effort": effort} if effort else {}),
    )
    started, result = time.monotonic(), None
    async for message in query(prompt=build_prompt(spell, text), options=options):
        if isinstance(message, ResultMessage):
            result = message
    usage = (getattr(result, "usage", None) or {}) if result else {}
    return {
        "spell": spell,
        "input": text,
        "ok": bool(result) and not result.is_error and result.subtype == "success",
        "subtype": getattr(result, "subtype", "no_result"),
        "seconds": round(time.monotonic() - started, 1),
        "cost_usd": float(getattr(result, "total_cost_usd", 0) or 0),
        "tokens_in": int(usage.get("input_tokens", 0)) + int(usage.get("cache_read_input_tokens", 0))
                     + int(usage.get("cache_creation_input_tokens", 0)),
        "tokens_out": int(usage.get("output_tokens", 0)),
        "turns": int(getattr(result, "num_turns", 0) or 0),
        "session_id": getattr(result, "session_id", ""),
        "summary": (getattr(result, "result", "") or "")[-2000:],
        "report": read_report(repo),
    }


# ---------------------------------------------------------------- spend

def spend_file(cfg: dict, day: str | None = None) -> str:
    day = day or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    return os.path.join(cfg["state_dir"], f"spend-{day}.json")


def spent_today(cfg: dict) -> float:
    try:
        with open(spend_file(cfg), encoding="utf-8") as fh:
            return float(json.load(fh).get("usd", 0))
    except (OSError, ValueError):
        return 0.0


def add_spend(cfg: dict, usd: float) -> float:
    os.makedirs(cfg["state_dir"], exist_ok=True)
    total = spent_today(cfg) + usd
    with open(spend_file(cfg), "w", encoding="utf-8") as fh:
        json.dump({"usd": round(total, 4)}, fh)
    return total


def budget_left(cfg: dict) -> float:
    return max(0.0, float(cfg["budget"]["daily_usd"]) - spent_today(cfg))


# ---------------------------------------------------------------- the loop

def ready_for_owner(report: dict) -> bool:
    """Ready for the owner's manual QA: golden flows and pipeline eval pass, and no bug left open."""
    golden = report.get("golden") or {}
    pipeline = report.get("pipeline_eval") or {}
    return (report.get("outcome") == "done"
            and golden.get("total", 0) > 0 and golden.get("pass") == golden.get("total")
            and pipeline.get("passed", True) is True
            and int(report.get("open_bugs", 0)) == 0)


def next_step(history: list[dict], max_cycles: int = 6) -> str | None:
    """The next spell for the loop, or None to stop.

    /ship itself loops (build, sweep, fix, polish) until the work is ready for manual QA. The runner only
    starts it again, in a fresh session, when a session ended before that (out of turns, budget or context)
    and nothing needs the owner. Each fresh /ship resumes from .engine/status.json and Linear."""
    if not history:
        return "ship"
    rep = history[-1].get("report") or {}
    if ready_for_owner(rep) or rep.get("outcome") in ("blocked", "needs_owner"):
        return None
    if history[-1].get("subtype") == "error_max_budget_usd":
        return None
    if len(history) >= max_cycles:
        return None
    return "ship"


async def loop(cfg: dict, text: str = "", notify: Callable[[str], None] | None = None,
               runner=run_spell) -> list[dict]:
    notify = notify or (lambda msg: notify_owner(cfg, msg))
    history: list[dict] = []
    while True:
        spell = next_step(history, int(cfg["loop"]["max_cycles"]))
        if spell is None:
            break
        left = budget_left(cfg)
        if left < 1:
            notify(f"gwstack paused: the daily spend cap (${cfg['budget']['daily_usd']}) is reached. "
                   f"Raise budget.daily_usd or wait for tomorrow (UTC).")
            return history
        step = await runner(cfg, spell, text if not history else "resume",
                            min(left, float(cfg["budget"]["run_usd"])))
        add_spend(cfg, step["cost_usd"])
        history.append(step)
        log_step(cfg, step)
    last = history[-1] if history else {}
    rep = last.get("report") or {}
    if history and ready_for_owner(rep):
        notify(f"Ready for your QA pass at {rep.get('head', '?')} on {rep.get('branch', 'the feature branch')}. "
               f"Golden {rep['golden']['pass']}/{rep['golden']['total']}, pipeline eval "
               f"{(rep.get('pipeline_eval') or {}).get('summary', 'n/a')}, 0 open bugs. "
               f"File what you find in Linear with the label bug and it goes back into the loop.")
    elif history:
        notify(f"gwstack stopped after {last['spell']}: {rep.get('outcome') or last.get('subtype')}. "
               f"{rep.get('needs_owner') or last.get('summary', '')[:500]}")
    return history


def log_step(cfg: dict, step: dict) -> None:
    os.makedirs(cfg["state_dir"], exist_ok=True)
    with open(os.path.join(cfg["state_dir"], "runs.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                             "repo": cfg["repo"], **{k: v for k, v in step.items() if k != "summary"}}) + "\n")


# ---------------------------------------------------------------- posting back

def format_result(step: dict) -> str:
    rep = step.get("report") or {}
    lines = [f"**gwstack /{step['spell']}**: {rep.get('outcome') or step['subtype']}",
             rep.get("summary") or step.get("summary", "")[:1500]]
    if rep.get("golden"):
        lines.append(f"Golden {rep['golden'].get('pass')}/{rep['golden'].get('total')}")
    if rep.get("pipeline_eval"):
        lines.append(f"Pipeline eval: {rep['pipeline_eval'].get('summary', rep['pipeline_eval'])}")
    if "open_bugs" in rep:
        lines.append(f"Open bugs: {rep['open_bugs']}")
    lines.append(f"{step['seconds'] / 60:.0f} min, ${step['cost_usd']:.2f}, {step['turns']} turns")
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
    linear_api("mutation($i:String!,$b:String!){commentCreate(input:{issueId:$i,body:$b}){success}}",
               {"i": issue, "b": body}, key_env)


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

ISSUES_QUERY = """query($team:String!,$label:String!){issues(first:20,filter:{team:{key:{eq:$team}},
labels:{name:{eq:$label}},state:{type:{nin:["completed","canceled"]}}}){nodes{id identifier title url
labels{nodes{id name}}}}}"""


def spell_for_labels(names: list[str]) -> str | None:
    for name in names:
        if name.startswith(LABEL_PREFIX):
            spell = name[len(LABEL_PREFIX):]
            if spell in SPELLS or spell == "loop":
                return spell
    return None


def _label_id(name: str, key_env: str) -> str | None:
    data = linear_api("query($n:String!){issueLabels(filter:{name:{eq:$n}}){nodes{id}}}", {"n": name}, key_env)
    nodes = data["issueLabels"]["nodes"]
    return nodes[0]["id"] if nodes else None


def swap_label(issue_id: str, old_id: str, new_name: str, key_env: str) -> None:
    linear_api("mutation($i:String!,$l:String!){issueRemoveLabel(id:$i,labelId:$l){success}}",
               {"i": issue_id, "l": old_id}, key_env)
    new_id = _label_id(new_name, key_env)
    if new_id:
        linear_api("mutation($i:String!,$l:String!){issueAddLabel(id:$i,labelId:$l){success}}",
                   {"i": issue_id, "l": new_id}, key_env)


async def watch(cfg: dict) -> None:
    """Forever: run the oldest Linear issue labelled gw:<spell>, comment the result, relabel it gw:done
    or gw:failed. An issue labelled with a retrigger label (bug, feedback) restarts the loop."""
    team, key_env = cfg["linear"]["team"], cfg["linear"]["api_key_env"]
    if not team:
        raise SystemExit("watch needs linear.team in the config")
    while True:
        picked = None
        for label in [f"{LABEL_PREFIX}{s}" for s in SPELLS + ("loop",)]:
            nodes = linear_api(ISSUES_QUERY, {"team": team, "label": label}, key_env)["issues"]["nodes"]
            if nodes:
                picked = (nodes[0], label)
                break
        if picked is None and cfg["linear"].get("retrigger_labels") and _has_new_bugs(cfg):
            await loop(cfg, "fix the open bugs and feedback in Linear")
        if picked:
            issue, label = picked
            old = next(n["id"] for n in issue["labels"]["nodes"] if n["name"] == label)
            spell = label[len(LABEL_PREFIX):]
            text = f"{issue['identifier']} {issue['title']} ({issue['url']})"
            try:
                if spell == "loop":
                    steps = await loop(cfg, text)
                    ok = bool(steps) and ready_for_owner(steps[-1].get("report") or {})
                    body = "\n\n---\n\n".join(format_result(s) for s in steps) or "nothing ran"
                else:
                    step = await run_spell(cfg, spell, text, min(budget_left(cfg), float(cfg["budget"]["run_usd"])))
                    add_spend(cfg, step["cost_usd"])
                    log_step(cfg, step)
                    ok, body = step["ok"], format_result(step)
            except Exception as exc:
                ok, body = False, f"gwstack runner error: {exc}"
            post_linear(issue["id"], body, key_env)
            swap_label(issue["id"], old, f"{LABEL_PREFIX}{'done' if ok else 'failed'}", key_env)
            continue
        await asyncio.sleep(int(cfg["poll_minutes"]) * 60)


def _has_new_bugs(cfg: dict) -> bool:
    """Open, unstarted issues with a retrigger label in the team, created since the last loop."""
    marker = os.path.join(cfg["state_dir"], "last-loop")
    since = open(marker).read().strip() if os.path.exists(marker) else "1970-01-01T00:00:00Z"
    q = """query($team:String!,$labels:[String!],$since:DateTimeOrDuration!){issues(first:1,filter:{team:{key:{eq:$team}},
    labels:{name:{in:$labels}},state:{type:{in:["unstarted","backlog","triage"]}},createdAt:{gt:$since}}){nodes{id}}}"""
    nodes = linear_api(q, {"team": cfg["linear"]["team"], "labels": cfg["linear"]["retrigger_labels"],
                           "since": since}, cfg["linear"]["api_key_env"])["issues"]["nodes"]
    if nodes:
        os.makedirs(cfg["state_dir"], exist_ok=True)
        with open(marker, "w") as fh:
            fh.write(dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    return bool(nodes)


# ---------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="gwstack_runner.py", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("spell")
    s.add_argument("spell", help="spec, mock, ticket, ship, sweep (quote extra words: 'sweep --fix')")
    s.add_argument("input", nargs="?", default="")
    s.add_argument("--post", help="github:OWNER/REPO#N or linear:ISSUE")
    for name in ("loop", "watch", "check"):
        c = sub.add_parser(name)
        if name == "loop":
            c.add_argument("input", nargs="?", default="")
    for c in sub.choices.values():
        c.add_argument("--config", required=True)
    args = p.parse_args(argv)
    cfg = load_config(args.config)

    if args.cmd == "check":
        problems = check_config(cfg)
        print("\n".join(problems) or f"ok: {cfg['repo']} with the spells from {cfg['engine']}")
        print(f"spent today: ${spent_today(cfg):.2f} of ${cfg['budget']['daily_usd']}")
        return 1 if problems else 0
    problems = check_config(cfg)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 2
    if args.cmd == "spell":
        build_prompt(args.spell)  # validate before spending
        if budget_left(cfg) < 1:
            print("daily spend cap reached", file=sys.stderr)
            return 1
        step = asyncio.run(run_spell(cfg, args.spell, args.input,
                                     min(budget_left(cfg), float(cfg["budget"]["run_usd"]))))
        add_spend(cfg, step["cost_usd"])
        log_step(cfg, step)
        print(json.dumps({k: v for k, v in step.items() if k != "summary"}, indent=2))
        if args.post:
            post(args.post, format_result(step), cfg)
        return 0 if step["ok"] else 1
    if args.cmd == "loop":
        steps = asyncio.run(loop(cfg, args.input))
        return 0 if steps and ready_for_owner(steps[-1].get("report") or {}) else 1
    if args.cmd == "watch":
        asyncio.run(watch(cfg))
    return 0


if __name__ == "__main__":
    sys.exit(main())
