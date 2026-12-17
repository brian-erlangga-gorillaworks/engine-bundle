#!/usr/bin/env python3
"""gwstack helper: set up .engine/, check it, print dispatch lines, and keep status.json current.

  gwstack.py help                                         the spells and commands, and what done means for each
  gwstack.py init     [--repo PATH]                       copy the templates into PATH/.engine/ (never overwrites)
  gwstack.py check    [--repo PATH]                       validate config, departments, plan and status
  gwstack.py --repo PATH reconcile [--mock ENTRY]         local read-only comparison of the approved map and current inputs
  gwstack.py --repo PATH queue [--snapshot FILE]          next safe ticket batch as JSON, without changing the run
  gwstack.py dispatch ROLE|sweeper [--department NAME] [--platform claude|codex] [--escalate] [--repo PATH]
  gwstack.py status   agent ID --role R [--department D] [--ticket T] [--model M] [--state S] [--note N]
  gwstack.py status   ticket ID [--title T] [--department D] [--state S] [--round N] [--pr URL]
  gwstack.py status   run --state S [--stop-reason TEXT]
  gwstack.py status   followup TEXT [--ticket T]
  gwstack.py hours    [--repo PATH]                       agent hours used today (UTC), against limits.daily_agent_hours
  gwstack.py pr-size  --base REF [--repo PATH]            changed non-test lines on HEAD since REF, against limits.pr_max_lines
  gwstack.py commit-size [--rev REV] [--repo PATH]        changed non-test lines in one commit (default HEAD), against limits.commit_lines
  gwstack.py worktree path|ensure DEPT [--slot N]         one reused worktree per department (sprint and strict flow alike)
  gwstack.py worktree list|prune [--apply]                list worktrees; prune removes clean, pushed, unused ones (dry run unless --apply)
  gwstack.py scan-v1  [--repo PATH]                       list gwstack v1 files in a repo: what to remove and what to keep

Uses PyYAML when installed; otherwise a small loader for the YAML subset the templates use.
Exit 0 ok, 1 problems found, 2 usage error.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES = os.path.join(ROOT, "templates", "engine")
TEMPLATE_FILES = ["config.yaml", "lead.md", "project.md", "departments.yaml", "status.json", "golden/golden.yaml", "golden/.gitignore"]

ROLES = ("planner", "coordinator", "owner", "qa")
MODES = ("lite", "full")
FLOWS = ("sprint", "strict")
ROOMS = ("design", "code", "art", "qa", "ops", "data")
AGENT_STATES = ("working", "waiting", "done", "failed")
RUN_STATES = ("running", "paused", "done", "stopped")
TICKET_STATES = ("todo", "ready", "in_progress", "in_review", "done", "parked", "cancelled")
HANDLE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
DEFAULT_LIMITS = {"pr_lines": 300, "pr_max_lines": 600, "review_rounds": 4, "stall_hours": 2, "daily_agent_hours": 24, "hunt_passes": 6, "fix_lines": 150,
                  "commit_lines": 150, "linear_sync_hours": 2}

# What gwstack v1 left in a product repo. "remove" goes in the cleanup commit after the owner's yes;
# "keep" is reused by v2; "ask" is the owner's call because v1 only added it on their yes.
V1_PATHS = [
    (".engine/runs", "remove", "v1 run files (run.yaml, DECISIONS.md); v2 keeps the run in .engine/config.yaml"),
    (".engine/roles", "remove", "v1 specialist role pages"),
    (".engine/lessons", "remove", "v1 lessons; carry any still-true rule into .engine/project.md House rules"),
    (".engine/feature-map", "remove", "v1 feature map; the verify harness and project.md replace it"),
    (".engine/design", "remove", "v1 design direction; keep its text in project.md if a design department needs it"),
    (".engine/RULES.md", "remove", "v1 team rules; still-true lines move to project.md House rules"),
    (".engine/CONTRACT.md", "remove", "v1 greenfield contract"),
    (".engine/studio-seats.json", "remove", "v1 dashboard seats; the dashboard reads departments.yaml and status.json"),
    (".engine/verify", "keep", "the verify harness: v2 uses it as is (skills/verify-harness)"),
    (".github/workflows/engine-checks.yml", "ask", "v1 CI checks added on the owner's yes; changing CI needs the owner's yes"),
]
MAX_PARALLEL = 3
CHECK_KINDS = ("flow", "states", "scenario", "eval", "redteam", "command", "ux", "regression")

try:  # pragma: no cover - depends on the environment
    import yaml  # type: ignore

    def load_yaml(text: str) -> Any:
        return yaml.safe_load(text) or {}
except ImportError:  # pragma: no cover
    yaml = None

    def load_yaml(text: str) -> Any:
        return _SubsetLoader(text).load()


def _strip_comment(line: str) -> str:
    out, quote = [], None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            break
        out.append(ch)
    return "".join(out).rstrip()


def _scalar(tok: str) -> Any:
    tok = tok.strip()
    if tok == "" or tok in ("~", "null"):
        return None if tok else ""
    if (tok[0] == tok[-1]) and tok[0] in "\"'" and len(tok) >= 2:
        return tok[1:-1]
    if tok in ("true", "false"):
        return tok == "true"
    if re.fullmatch(r"-?\d+", tok):
        return int(tok)
    if re.fullmatch(r"-?\d+\.\d+", tok):
        return float(tok)
    if tok.startswith("{") or tok.startswith("["):
        return _inline(tok)
    return tok


def _split_top(body: str) -> list[str]:
    parts, depth, cur, quote = [], 0, [], None
    for ch in body:
        if quote:
            cur.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append("".join(cur))
            cur = []
            continue
        cur.append(ch)
    if "".join(cur).strip():
        parts.append("".join(cur))
    return parts


def _inline(tok: str) -> Any:
    tok = tok.strip()
    body = tok[1:-1]
    if tok.startswith("["):
        return [_scalar(p) for p in _split_top(body)]
    result = {}
    for part in _split_top(body):
        key, _, val = part.partition(":")
        result[key.strip()] = _scalar(val)
    return result


class _SubsetLoader:
    def __init__(self, text: str) -> None:
        self.lines = []
        for raw in text.splitlines():
            line = _strip_comment(raw)
            if line.strip():
                self.lines.append((len(line) - len(line.lstrip(" ")), line.strip()))
        self.i = 0

    def load(self) -> Any:
        return self._block(0) if self.lines else {}

    def _block(self, indent: int) -> Any:
        if self.lines[self.i][1].startswith("- "):
            items = []
            while self.i < len(self.lines) and self.lines[self.i][0] == indent and self.lines[self.i][1].startswith("- "):
                item = self.lines[self.i][1][2:].strip()
                if re.match(r"^[^\s\"'{\[][^:]*:(\s|$)", item):
                    # A list of maps: re-read "- key: val" as a map whose keys sit two columns in.
                    self.lines[self.i] = (indent + 2, item)
                    items.append(self._block(indent + 2))
                else:
                    items.append(_scalar(item))
                    self.i += 1
            return items
        result: dict[str, Any] = {}
        while self.i < len(self.lines):
            ind, text = self.lines[self.i]
            if ind < indent:
                break
            if ind > indent:
                raise ValueError(f"unexpected indent at: {text}")
            key, _, val = text.partition(":")
            self.i += 1
            if val.strip():
                result[key.strip()] = _scalar(val)
            elif self.i < len(self.lines) and self.lines[self.i][0] > ind:
                result[key.strip()] = self._block(self.lines[self.i][0])
            else:
                result[key.strip()] = None
        return result


# ---------------------------------------------------------------- reading

def now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_time(value: str) -> dt.datetime:
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def engine_dir(repo: str) -> str:
    return os.path.join(repo, ".engine")


def read_yaml(path: str) -> Any:
    with open(path, encoding="utf-8") as fh:
        return load_yaml(fh.read())


def eval_command(cmd: str, **paths: str) -> tuple[str, dict[str, str]]:
    """Expand path placeholders as quoted shell arguments, including paths with spaces or &."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(
        ("OPENAI_", "CODEX_", "CLAUDE_", "ANTHROPIC_", "AZURE_OPENAI_"))}
    if os.name == "nt":
        # python3 can be the Microsoft Store alias even when Python is installed.
        cmd = re.sub(r"^\s*python3(?=\s|$)", "{python}", cmd)
        paths["python"] = sys.executable
    for key, path in paths.items():
        var = f"GWSTACK_EVAL_{key.upper()}"
        env[var] = path
        cmd = cmd.replace("{" + key + "}", f'"%{var}%"' if os.name == "nt" else f'"${{{var}}}"')
    return cmd, env


def load_config(repo: str) -> dict:
    path = os.path.join(engine_dir(repo), "config.yaml")
    cfg = read_yaml(path) if os.path.exists(path) else read_yaml(os.path.join(TEMPLATES, "config.yaml"))
    cfg = cfg or {}
    cfg["limits"] = {**DEFAULT_LIMITS, **(cfg.get("limits") or {})}
    return cfg


def load_departments(repo: str) -> list[dict]:
    path = os.path.join(engine_dir(repo), "departments.yaml")
    if not os.path.exists(path):
        return []
    data = read_yaml(path) or {}
    return data.get("departments") or []


def status_path(repo: str) -> str:
    return os.path.join(engine_dir(repo), "status.json")


def load_status(repo: str) -> dict:
    path = status_path(repo)
    if not os.path.exists(path):
        with open(os.path.join(TEMPLATES, "status.json"), encoding="utf-8") as fh:
            return json.load(fh)
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def save_status(repo: str, status: dict) -> None:
    status["updated_at"] = now()
    os.makedirs(engine_dir(repo), exist_ok=True)
    fh = tempfile.NamedTemporaryFile("w", dir=engine_dir(repo), prefix="status-", suffix=".tmp",
                                     encoding="utf-8", delete=False)
    try:
        with fh:
            json.dump(status, fh, indent=2)
            fh.write("\n")
        # Keep the last complete status readable during brief Windows sharing violations.
        for delay in (0.02, 0.05, 0.1, 0.2, None):
            try:
                os.replace(fh.name, status_path(repo))
                return
            except PermissionError as exc:
                if delay is None or getattr(exc, "winerror", None) not in (5, 32, 33):
                    raise
                time.sleep(delay)
    except BaseException:
        Path(fh.name).unlink(missing_ok=True)
        raise


# ---------------------------------------------------------------- checks

def check_config(cfg: dict) -> list[str]:
    out = []
    if cfg.get("version") != 2:
        out.append("config: version must be 2")
    if cfg.get("mode") not in MODES:
        out.append(f"config: mode must be one of {', '.join(MODES)}")
    if cfg.get("flow", "sprint") not in FLOWS:
        out.append(f"config: flow must be one of {', '.join(FLOWS)}")
    if "ci" in cfg:
        from gwstack_pr_ci import workload
        if not isinstance(cfg["ci"], dict):
            out.append("config: ci must be a mapping")
        else:
            try:
                workload(cfg)
            except ValueError as exc:
                out.append(f"config: {exc}")
    max_agents = (cfg.get("swarm") or {}).get("max_agents", 6)
    if max_agents != "auto" and (type(max_agents) is not int or max_agents < 1):
        out.append("config: swarm.max_agents must be auto or a positive integer")
    strict = cfg.get("strict_paths", [])
    if not isinstance(strict, list) or not all(isinstance(x, str) and x for x in strict):
        out.append("config: strict_paths must be a list of globs")
    for key, value in cfg["limits"].items():
        if not isinstance(value, int) or value < 1:
            out.append(f"config: limits.{key} must be a whole number of 1 or more")
    rounds = cfg["limits"]["review_rounds"]
    if type(rounds) is int and rounds > 6:
        out.append("config: limits.review_rounds over 6 exceeds the review cap")
    models = cfg.get("models") or {}
    for mode in MODES:
        for role in ROLES:
            if not (models.get(mode) or {}).get(role):
                out.append(f"config: models.{mode}.{role} is missing")
    return out


def check_departments(deps: list[dict], cfg: dict) -> list[str]:
    out, names = [], set()
    if not deps:
        return ["departments: none defined"]
    for d in deps:
        name = d.get("name") or ""
        if not HANDLE.match(name):
            out.append(f"departments: name {name!r} must be lowercase letters, digits and dashes")
        if name in names:
            out.append(f"departments: {name} is listed twice")
        names.add(name)
        if d.get("room") not in ROOMS:
            out.append(f"departments: {name} room must be one of {', '.join(ROOMS)}")
        aliases = d.get("labels", [])
        if not isinstance(aliases, list) or any(not isinstance(v, str) or not v.strip() for v in aliases):
            out.append(f"departments: {name} labels must be a list of legacy aliases")
        par = d.get("parallel", 1)
        if not isinstance(par, int) or not 1 <= par <= MAX_PARALLEL:
            out.append(f"departments: {name} parallel must be 1 to {MAX_PARALLEL}")
        if d.get("model", "owner") not in ROLES:
            out.append(f"departments: {name} model must be a role: {', '.join(ROLES)}")
        if name == "unassigned":
            out.append("departments: unassigned is added by the dashboard; do not list it")
    if not any(d.get("room") == "qa" for d in deps):
        out.append("departments: QA is always a department (one entry with room: qa)")
    building = [d for d in deps if d.get("room") != "qa"]
    cap = 2 if cfg.get("mode") == "lite" else 5
    if len(building) > cap:
        out.append(f"departments: {len(building)} building departments; {cfg.get('mode')} mode allows {cap}")
    return out


TICKET_ROW = re.compile(r"^\|\s*([A-Za-z]+-?\d+)\s*\|")


def plan_tickets(text: str, *, strict: bool = False, include_tracker: bool = False) -> list[dict]:
    tickets, milestone = [], None
    touches_col = tracker_col = None
    for line in text.splitlines():
        m = re.match(r"^## Milestone (\d+)", line)
        if m:
            milestone = int(m.group(1))
            touches_col = tracker_col = None
            continue
        if line.startswith("## "):
            milestone = None
            continue
        if milestone is None:
            continue
        header = re.match(r"^\|\s*id\s*\|", line, re.I)
        if not header and not TICKET_ROW.match(line):
            if strict and line.lstrip().startswith("|") and not re.match(r"^\|\s*:?-+\s*:?\s*\|", line):
                raise ValueError(f"Invalid ticket row in milestone {milestone}")
            continue
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip()[1:].removesuffix("|"))]
        if header:
            # Older plans can have an extra Linear ID, which is not evidence of disjoint paths.
            touches_col = next((i for i, cell in enumerate(cells) if cell.lower() == "touches"), None)
            tracker_col = next((i for i, cell in enumerate(cells) if cell.lower() in ("linear", "linear id")), None)
            continue
        touches = cells[touches_col] if touches_col is not None and touches_col < len(cells) else ""
        blockers = cells[3] if len(cells) > 3 else ""
        tickets.append({"id": cells[0], "milestone": milestone,
                        "department": cells[2] if len(cells) > 2 else "",
                        "blocked_by": [] if blockers.lower() in ("", "none", "-") else re.split(r"[,\s]+", blockers),
                        "touches": [path.strip(" ") for path in touches.split(",")] if touches else [],
                        "state": cells[4] if len(cells) > 4 else ""})
        if include_tracker:
            cell = cells[0] if tracker_col is None else (cells[tracker_col] if tracker_col < len(cells) else "")
            ids = set(re.findall(r"\b[A-Z][0-9A-Z]*-\d+\b", cell.upper()))
            tickets[-1]["tracker_id"] = next(iter(ids)) if len(ids) == 1 else None

    # Legacy plans hyphenate milestone dependencies but declare compact ticket IDs.
    declared = {t["id"] for t in tickets}
    for ticket in tickets:
        for i, blocker in enumerate(ticket["blocked_by"]):
            if re.fullmatch(r"M\d+-\d{2}", blocker) and blocker.replace("-", "") in declared:
                ticket["blocked_by"][i] = blocker.replace("-", "")
    return tickets


def plan_bindings(text: str, issues: list[str]) -> dict[str, dict]:
    """Resolve approved tracker IDs to unique plan rows. Unrelated parked rows may be unmapped."""
    if (not isinstance(issues, list) or not issues or
            any(not isinstance(key, str) or not re.fullmatch(r"[A-Z][0-9A-Z]*-[1-9][0-9]*", key)
                for key in issues) or len(set(issues)) != len(issues)):
        raise ValueError("Expected distinct tracker IDs.")
    index = {}
    for row in plan_tickets(text, strict=True, include_tracker=True):
        for key in {row["id"].upper(), row["tracker_id"]} - {None}:
            index.setdefault(key, []).append(row)
    result = {}
    for issue in issues:
        matches = index.get(issue, [])
        if (len(matches) != 1 or matches[0]["tracker_id"] != issue
                or len(index[matches[0]["id"].upper()]) != 1):
            raise ValueError(f"Missing or ambiguous plan binding for {issue}.")
        result[issue] = matches[0]
    return result


def check_plan(text: str, deps: list[dict], cfg: dict) -> list[str]:
    out = []
    tickets = plan_tickets(text)
    names = {d.get("name") for d in deps}
    if not any(t["milestone"] == 0 for t in tickets):
        out.append("plan: milestone 0 (the walking skeleton) has no tickets")
    seen = set()
    for t in tickets:
        if t["id"] in seen:
            out.append(f"plan: {t['id']} is listed twice")
        seen.add(t["id"])
        if names and t["department"] and t["department"] not in names:
            out.append(f"plan: {t['id']} department {t['department']!r} is not in departments.yaml")
        if t["state"] and t["state"] not in TICKET_STATES:
            out.append(f"plan: {t['id']} state {t['state']!r} must be one of {', '.join(TICKET_STATES)}")
    return out


def check_status(status: dict) -> list[str]:
    out = []
    run = status.get("run") or {}
    if run.get("state") not in RUN_STATES:
        out.append(f"status: run.state must be one of {', '.join(RUN_STATES)}")
    if run.get("state") == "stopped" and not run.get("stop_reason"):
        out.append("status: a stopped run needs run.stop_reason")
    for a in status.get("agents") or []:
        if not HANDLE.match(str(a.get("id", ""))):
            out.append(f"status: agent id {a.get('id')!r} must be a short handle (lowercase, digits, dashes)")
        if a.get("role") not in ROLES:
            out.append(f"status: agent {a.get('id')} role must be one of {', '.join(ROLES)}")
        if a.get("state") not in AGENT_STATES:
            out.append(f"status: agent {a.get('id')} state must be one of {', '.join(AGENT_STATES)}")
        for key in ("started_at", "updated_at"):
            try:
                parse_time(a.get(key, ""))
            except ValueError:
                out.append(f"status: agent {a.get('id')} {key} must be an ISO 8601 UTC time")
    for t in status.get("tickets") or []:
        if t.get("state") not in TICKET_STATES:
            out.append(f"status: ticket {t.get('id')} state must be one of {', '.join(TICKET_STATES)}")
    return out


def check_golden(repo: str) -> list[str]:
    path = os.path.join(engine_dir(repo), "golden", "golden.yaml")
    if not os.path.exists(path):
        return ["golden: no .engine/golden/golden.yaml (the owner's sample files are the acceptance set)"]
    data = read_yaml(path) or {}
    files, checks = data.get("files") or [], data.get("checks") or []
    if not files and not checks:
        return ["golden: golden.yaml lists no files and no checks (the done contract is empty)"]
    out = []
    for c in checks:
        name = c.get("check") or "?"
        if c.get("kind") not in CHECK_KINDS:
            out.append(f"golden: check {name!r} kind must be one of {', '.join(CHECK_KINDS)}")
        elif c["kind"] in ("flow", "states", "scenario") and not c.get("path") and not c.get("run"):
            out.append(f"golden: check {name!r} has no path to drive")
        elif c["kind"] == "regression" and not (c.get("broken_run") and c.get("run")):
            out.append(f"golden: regression {name!r} needs broken_run and run")
        elif c["kind"] in ("eval", "redteam", "command") and not c.get("run"):
            out.append(f"golden: check {name!r} has no run command")
    ignore = os.path.join(engine_dir(repo), "golden", ".gitignore")
    ignored = []
    if os.path.exists(ignore):
        with open(ignore, encoding="utf-8") as fh:
            ignored = fh.read().split()
    for f in files:
        name = f.get("file") or ""
        if not name and f.get("scenario"):
            if not f.get("path"):
                out.append(f"golden: scenario {f['scenario']!r} has no path to drive")
            continue
        if not name:
            out.append("golden: an entry has no file or scenario")
            continue
        if not os.path.exists(os.path.join(engine_dir(repo), "golden", name)):
            out.append(f"golden: {name} is listed but not in .engine/golden/")
        if f.get("real", True) and not any(name.startswith(g.rstrip("*")) for g in ignored):
            out.append(f"golden: {name} is a real file outside the gitignored folder (keep real files in files/)")
        if not f.get("path"):
            out.append(f"golden: {name} has no path to drive")
    return out


def run_check(repo: str) -> list[str]:
    if not os.path.exists(os.path.join(engine_dir(repo), "config.yaml")):
        return [f"no .engine/config.yaml in {repo}: run init first"]
    cfg = load_config(repo)
    deps = load_departments(repo)
    problems = check_config(cfg) + check_departments(deps, cfg) + check_golden(repo)
    plan = os.path.join(engine_dir(repo), "plan.md")
    if os.path.exists(plan):
        with open(plan, encoding="utf-8") as fh:
            problems += check_plan(fh.read(), deps, cfg)
    elif not (cfg.get("linear") or {}).get("project"):
        problems.append("plan: no Linear project and no .engine/plan.md")
    if os.path.exists(status_path(repo)):
        problems += check_status(load_status(repo))
    return problems


# ---------------------------------------------------------------- dispatch

CODEX_ACTIONS = {"spec": "planner", "mock": "planner", "reconcile": "planner", "ticket": "planner",
                 "fix": "owner", "ship": "owner", "sweep": "sweeper", "review": "qa"}


def codex_target(action: str, engine=ROOT) -> dict:
    """Shared action defaults for chat requests and local CLI sessions, even on older projects."""
    tiers = read_yaml(Path(engine) / "templates/engine/config.yaml")["models"]
    tier = tiers["lite" if action == "fix" else "full"][CODEX_ACTIONS[action]]
    return {"model": tier["codex"], "effort": tier.get("codex_effort", tier["effort"])}


def dispatch(cfg: dict, deps: list[dict], role: str, department: str | None,
             platform: str | None, escalate: bool) -> str:
    mode = cfg.get("mode", "lite")
    platforms = (cfg.get("models") or {}).get("platforms") or ["claude"]
    tiers = (cfg.get("models") or {}).get(mode) or {}
    tier_role = role
    if department:
        match = [d for d in deps if d.get("name") == department]
        if not match:
            raise SystemExit(f"gwstack: no department {department!r} in departments.yaml")
        tier_role = match[0].get("model", "qa" if match[0].get("room") == "qa" else "owner")
    because = f"{mode} mode, {tier_role}"
    if platform is None:
        platform = platforms[0]
        if tier_role == "qa" and len(platforms) > 1:
            platform = platforms[1]
            because += ", QA on the other platform"
    if tier_role == "sweeper" and not tiers.get("sweeper"):
        tier_role, because = "qa", because + " (no sweeper tier set: using qa)"
    entry = tiers.get(tier_role) or {}
    effort = entry.get(platform + "_effort", entry.get("effort", "medium"))
    if escalate:
        entry = tiers.get("planner") or entry
        effort = "high"
        because += ", escalated after the same check failed twice"
    model = entry.get(platform)
    if not model:
        raise SystemExit(f"gwstack: models.{mode}.{tier_role} has no {platform} model")
    dep = f" department={department}" if department else ""
    return f"role={role}{dep} platform={platform} model={model} effort={effort} because {because}"


# ---------------------------------------------------------------- status

def upsert(items: list[dict], key: str, value: str) -> dict:
    for item in items:
        if item.get(key) == value:
            return item
    item = {key: value}
    items.append(item)
    return item


def agent_hours_today(status: dict, at: dt.datetime | None = None) -> float:
    at = at or dt.datetime.now(dt.timezone.utc)
    midnight = at.replace(hour=0, minute=0, second=0, microsecond=0)
    total = 0.0
    for a in status.get("agents") or []:
        try:
            start = max(parse_time(a["started_at"]), midnight)
            end = at if a.get("state") in ("working", "waiting") else parse_time(a["updated_at"])
        except (KeyError, ValueError):
            continue
        if end > start:
            total += (end - start).total_seconds() / 3600
    return round(total, 2)


def scan_v1(repo: str) -> list[tuple[str, str, str]]:
    found = [(p, a, w) for p, a, w in V1_PATHS if os.path.exists(os.path.join(repo, p))]
    cfg = os.path.join(engine_dir(repo), "config.yaml")
    if os.path.exists(cfg) and (read_yaml(cfg) or {}).get("version") != 2:
        found.insert(0, (".engine/config.yaml", "remove", "v1 team config; setup writes the v2 one from it"))
    return found


NOT_COUNTED = re.compile(
    r"(^|/)(tests?|__tests__|spec|e2e|fixtures?|testdata|snapshots?|__snapshots__|\.engine)/"
    r"|(\.|_)(test|spec)\.[a-z0-9]+$|_test\.[a-z0-9]+$|\.snap$"
    r"|(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|Cargo\.lock|go\.sum|packages\.lock\.json)$"
    r"|(^|/)(locales?|i18n|translations?)/|\.(resx|po|xlf)$|\.(min\.js|map|svg|png|jpg|pdf)$"
)


def size_config(repo: str) -> dict:
    """Use only explicit Node test entries in the project's acceptance manifest."""
    project = load_config(repo)
    manifest = Path(engine_dir(repo)) / "golden/golden.yaml"
    project["_test_drivers"] = []
    if manifest.is_file() and not manifest.is_symlink():
        for check in (read_yaml(manifest) or {}).get("checks") or []:
            if not isinstance(check, dict) or check.get("kind") != "command":
                continue
            match = re.fullmatch(r"node --test (?:\./)?([\w-]+-checks/[\w.-]+\.[cm]?js)", str(check.get("run")))
            if match:
                project["_test_drivers"].append(match[1])
    return project


def counts_for_size(path: str, project: dict | None = None) -> bool:
    """Exclude test code from size only. All paths still go through risk and scope checks."""
    path = path.replace("\\", "/")
    if NOT_COUNTED.search(path) or path in (project or {}).get("_test_drivers", ()):
        return False
    # Only treat root-level verify scripts as test drivers when the project
    # already runs that directory and script type as its browser harness.
    script = re.fullmatch(r"verify/[\w.-]+\.(cjs|mjs|js)", path)
    if script:
        commands = (project or {}).get("commands") or {}
        for key in ("e2e", "e2e_full"):
            driver = re.match(r"^node\s+(?:\./)?verify/[\w.-]+\.(cjs|mjs|js)(?:\s|$)",
                              str(commands.get(key) or "").strip())
            if driver and driver[1] == script[1]:
                return False
    return True


def counted_lines(numstat: str, project: dict | None = None) -> tuple[int, int]:
    """Changed lines (added + removed) from `git diff --numstat`: (counted, not counted)."""
    counted = skipped = 0
    for line in numstat.splitlines():
        parts = line.split("\t")
        if len(parts) < 3 or parts[0] == "-":
            continue
        n = int(parts[0]) + int(parts[1])
        if not counts_for_size(parts[2], project):
            skipped += n
        else:
            counted += n
    return counted, skipped



# ---------------------------------------------------------------- worktrees

def clone_conversion(repo):
    """Keep frozen verifier bytes identical when Windows checkouts override the user's Git defaults."""
    if os.name == "nt":
        eol = git(repo, "config", "--get", "core.autocrlf", check=False).strip().lower()
        if eol in ("false", "true", "input"):
            return ["--config", "core.autocrlf=" + eol]
    return []


def git(repo: str, *args: str, check: bool = True) -> str:
    import subprocess
    return subprocess.run(["git", "-C", repo, *args], check=check, capture_output=True, encoding="utf-8").stdout


def worktree_root(repo: str, cfg: dict) -> str:
    """Where department worktrees live: worktrees.root, else <parent>/<repo name>-gw beside the main checkout."""
    root = (cfg.get("worktrees") or {}).get("root") or ""
    if root:
        return os.path.abspath(os.path.join(repo, root))
    main = main_checkout(repo)
    return os.path.join(os.path.dirname(main), os.path.basename(main) + "-gw")


def main_checkout(repo: str) -> str:
    common = os.path.normpath(git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip())
    return os.path.dirname(common) if os.path.basename(common) == ".git" else common


def worktree_slots(repo: str, cfg: dict, deps: list[dict]) -> dict[str, str]:
    """Every allowed worktree: one per department slot (parallel), plus the lead's. name -> path."""
    root = worktree_root(repo, cfg)
    slots = {"lead": os.path.join(root, "lead")}
    for d in deps:
        name = str(d.get("name", ""))
        for n in range(1, int(d.get("parallel", 1) or 1) + 1):
            slot = name if n == 1 else f"{name}-{n}"
            slots[slot] = os.path.join(root, slot)
    return slots


def list_worktrees(repo: str) -> list[dict]:
    out, cur = [], {}
    for line in git(repo, "worktree", "list", "--porcelain").splitlines() + [""]:
        if not line:
            if cur:
                out.append(cur)
            cur = {}
            continue
        key, _, value = line.partition(" ")
        cur[key] = os.path.normpath(value) if key == "worktree" else value or True
    return out


def worktree_verdict(path: str) -> str:
    """Why a worktree must stay, or "" when it is clean and everything in it is pushed."""
    if not os.path.isdir(path):
        return ""
    if git(path, "status", "--porcelain", check=False).strip():
        return "uncommitted changes"
    head = git(path, "rev-parse", "HEAD", check=False).strip()
    if head and not git(path, "branch", "-r", "--contains", head, check=False).strip():
        return "commits not on any remote branch"
    return ""


def norm(path: str) -> str:
    return os.path.normcase(os.path.realpath(path))

# ---------------------------------------------------------------- cli

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="gwstack.py", description=__doc__.splitlines()[0])
    p.add_argument("--repo", default=".")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("help")
    sub.add_parser("init")
    sub.add_parser("check")
    comparison = sub.add_parser("reconcile")
    comparison.add_argument("--mock")
    comparison.add_argument("--report-only", action="store_true", help="Always read-only")
    sub.add_parser("queue").add_argument("--snapshot", help="repo-relative JSON list of Linear tickets")
    sub.add_parser("hours")
    sub.add_parser("scan-v1")
    ps = sub.add_parser("pr-size")
    ps.add_argument("--base", required=True)
    cs = sub.add_parser("commit-size")
    cs.add_argument("--rev", default="HEAD")
    w = sub.add_parser("worktree")
    w.add_argument("action", choices=("path", "ensure", "list", "prune"))
    w.add_argument("department", nargs="?")
    w.add_argument("--slot", type=int, default=1)
    w.add_argument("--apply", action="store_true")
    d = sub.add_parser("dispatch")
    d.add_argument("role", choices=ROLES + ("sweeper",))
    d.add_argument("--department")
    d.add_argument("--platform", choices=("claude", "codex"))
    d.add_argument("--escalate", action="store_true")
    s = sub.add_parser("status")
    s.add_argument("kind", choices=("agent", "ticket", "run", "followup"))
    s.add_argument("id", nargs="?")
    for flag in ("role", "department", "ticket", "model", "state", "note", "title", "pr", "stop-reason"):
        s.add_argument(f"--{flag}")
    s.add_argument("--round", type=int)
    args = p.parse_args(argv)
    repo = os.path.abspath(args.repo)

    if args.cmd == "help":
        print(modes_text())
        return 0

    if args.cmd == "reconcile":
        import gwstack_reconcile
        return gwstack_reconcile.emit(repo, mock=args.mock)

    if args.cmd == "init":
        os.makedirs(os.path.join(engine_dir(repo), "golden", "files"), exist_ok=True)
        for name in TEMPLATE_FILES:
            dest = os.path.join(engine_dir(repo), name)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            if os.path.exists(dest):
                print(f"kept {dest}")
            else:
                shutil.copy(os.path.join(TEMPLATES, name), dest)
                print(f"wrote {dest}")
        return 0

    if args.cmd == "check":
        problems = run_check(repo)
        for line in problems:
            print(line)
        print("gwstack check: ok" if not problems else f"gwstack check: {len(problems)} problem(s)")
        return 1 if problems else 0

    if args.cmd == "queue":
        import gwstack_queue
        result = gwstack_queue.decide(repo, args.snapshot)
        print(json.dumps(result))
        return int(result.get("error", False))

    if args.cmd == "dispatch":
        print(dispatch(load_config(repo), load_departments(repo), args.role,
                       args.department, args.platform, args.escalate))
        return 0

    if args.cmd == "pr-size":
        import subprocess
        try:
            numstat = subprocess.run(["git", "-C", repo, "diff", "--numstat", f"{args.base}...HEAD"],
                                     check=True, capture_output=True, text=True).stdout
        except (subprocess.CalledProcessError, FileNotFoundError) as exc:
            print(f"gwstack: git diff failed: {getattr(exc, 'stderr', exc)}", file=sys.stderr)
            return 2
        cfg = size_config(repo)
        counted, skipped = counted_lines(numstat, cfg)
        target, cap = cfg["limits"]["pr_lines"], cfg["limits"]["pr_max_lines"]
        verdict = "split it" if counted > cap else ("ok" if counted <= target else "over target, under the limit")
        print(f"pr-size: {counted} counted lines (target {target}, limit {cap}); {skipped} test, fixture or generated lines not counted: {verdict}")
        return 1 if counted > cap else 0

    if args.cmd == "commit-size":
        import subprocess
        try:
            numstat = subprocess.run(["git", "-C", repo, "show", "--numstat", "--format=", args.rev],
                                     check=True, capture_output=True, text=True).stdout
        except (subprocess.CalledProcessError, FileNotFoundError) as exc:
            print(f"gwstack: git show failed: {getattr(exc, 'stderr', exc)}", file=sys.stderr)
            return 2
        cfg = size_config(repo)
        counted, skipped = counted_lines(numstat, cfg)
        cap = cfg["limits"]["commit_lines"]
        verdict = "ok" if counted <= cap else "split it into smaller commits"
        print(f"commit-size: {counted} counted lines (limit {cap}); {skipped} test, fixture or generated lines not counted: {verdict}")
        return 1 if counted > cap else 0

    if args.cmd == "worktree":
        return worktree_cmd(p, args, repo)

    if args.cmd == "scan-v1":
        found = scan_v1(repo)
        if not found:
            print("no gwstack v1 files found")
            return 0
        for action in ("remove", "keep", "ask"):
            for path, why in [(p, w) for p, a, w in found if a == action]:
                print(f"{action:6} {path}  # {why}")
        return 0

    if args.cmd == "hours":
        cfg, status = load_config(repo), load_status(repo)
        used, cap = agent_hours_today(status), cfg["limits"]["daily_agent_hours"]
        print(f"agent hours today: {used} of {cap}")
        return 1 if used >= cap else 0

    status = load_status(repo)
    if args.kind in ("agent", "ticket", "followup") and not args.id:
        p.error(f"status {args.kind} needs an id or text")
    if args.kind == "agent":
        if not HANDLE.match(args.id):
            p.error("agent id must be a short handle: lowercase letters, digits and dashes")
        agent = upsert(status.setdefault("agents", []), "id", args.id)
        stamp = now()
        agent.setdefault("started_at", stamp)
        agent["updated_at"] = stamp
        for key in ("role", "department", "ticket", "model", "state", "note"):
            if getattr(args, key) is not None:
                agent[key] = getattr(args, key)
        agent.setdefault("state", "working")
    elif args.kind == "ticket":
        ticket = upsert(status.setdefault("tickets", []), "id", args.id)
        for key in ("title", "department", "state", "round", "pr"):
            if getattr(args, key) is not None:
                ticket[key] = getattr(args, key)
        ticket.setdefault("state", "todo")
    elif args.kind == "run":
        run = status.setdefault("run", {})
        if args.state:
            run["state"] = args.state
        if args.stop_reason is not None:
            run["stop_reason"] = args.stop_reason
    else:
        status.setdefault("followups", []).append({"text": args.id, "ticket": args.ticket or "", "at": now()})
    problems = check_status(status)
    if problems:
        for line in problems:
            print(line, file=sys.stderr)
        return 1
    save_status(repo, status)
    return 0


def modes_text() -> str:
    """The run-mode cheat sheet: the README section between the modes markers."""
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
        text = fh.read()
    start, end = text.index("<!-- modes:start -->"), text.index("<!-- modes:end -->")
    return "gwstack commands\n" + text[start + len("<!-- modes:start -->"):end].strip()


def worktree_cmd(p: argparse.ArgumentParser, args: argparse.Namespace, repo: str) -> int:
    import subprocess
    cfg, deps = load_config(repo), load_departments(repo)
    try:
        slots = worktree_slots(repo, cfg, deps)
        if args.action in ("path", "ensure"):
            if not args.department:
                p.error(f"worktree {args.action} needs a department (or lead)")
            slot = args.department if args.slot == 1 else f"{args.department}-{args.slot}"
            if slot not in slots:
                p.error(f"no worktree slot {slot!r}: use lead, or a department in departments.yaml "
                        "with --slot up to its parallel count")
            path = slots[slot]
            if args.action == "path":
                print(path)
                return 0
            known = {norm(w["worktree"]) for w in list_worktrees(repo)}
            if norm(path) in known:
                print(f"reused {path}")
                return 0
            feature = (cfg.get("branch") or {}).get("feature") or ""
            if not feature:
                print("gwstack: config branch.feature is empty", file=sys.stderr)
                return 2
            git(repo, "fetch", "--quiet", "origin", feature, check=False)
            start = f"origin/{feature}" if git(repo, "rev-parse", "--verify", "--quiet", f"origin/{feature}", check=False).strip() else feature
            os.makedirs(os.path.dirname(path), exist_ok=True)
            git(repo, "worktree", "add", "-B", f"gw/{slot}", path, start)
            print(f"created {path} on gw/{slot} from {start}")
            return 0

        main = norm(main_checkout(repo))
        wanted = {norm(x) for x in slots.values()}
        protected = {main, norm(repo)}
        cwd = norm(os.getcwd())
        trees = [w for w in list_worktrees(repo) if norm(w["worktree"]) not in protected]
        removed = kept = 0
        for w in trees:
            path = w["worktree"]
            branch = str(w.get("branch", "detached")).replace("refs/heads/", "")
            if norm(path) in wanted:
                print(f"in use  {path}  [{branch}]")
                continue
            if w.get("locked"):
                why = "locked worktree"
            elif cwd == norm(path) or cwd.startswith(norm(path) + os.sep):
                why = "current working directory"
            else:
                why = worktree_verdict(path)
            if args.action == "list":
                print(f"{'keep' if why else 'spare':7} {path}  [{branch}]" + (f"  # {why}" if why else ""))
            elif why:
                kept += 1
                print(f"keep    {path}  # {why}")
            elif args.apply:
                try:
                    git(repo, "worktree", "remove", path)
                except subprocess.CalledProcessError as exc:
                    kept += 1
                    print(f"keep    {path}  # could not remove: {(exc.stderr or str(exc)).strip()}")
                    continue
                removed += 1
                print(f"removed {path}")
            else:
                removed += 1
                print(f"would remove {path}  [{branch}]")
        if args.action == "prune":
            if args.apply:
                git(repo, "worktree", "prune")
            done = "removed" if args.apply else "would remove (dry run; --apply after the owner's yes)"
            print(f"worktree prune: {removed} {done}, {kept} kept with work in them; branches are never deleted")
        return 0
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        print(f"gwstack: git failed: {getattr(exc, 'stderr', exc)}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
