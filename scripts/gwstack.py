#!/usr/bin/env python3
"""gwstack helper: set up .engine/, check it, print dispatch lines, and keep status.json current.

  gwstack.py init     [--repo PATH]                       copy the templates into PATH/.engine/ (never overwrites)
  gwstack.py check    [--repo PATH]                       validate config, departments, plan and status
  gwstack.py dispatch ROLE [--department NAME] [--platform claude|codex] [--escalate] [--repo PATH]
  gwstack.py status   agent ID --role R [--department D] [--ticket T] [--model M] [--state S] [--note N]
  gwstack.py status   ticket ID [--title T] [--department D] [--state S] [--round N] [--pr URL]
  gwstack.py status   run --state S [--stop-reason TEXT]
  gwstack.py status   followup TEXT [--ticket T]
  gwstack.py hours    [--repo PATH]                       agent hours used today (UTC), against limits.daily_agent_hours
  gwstack.py pr-size  --base REF [--repo PATH]            changed non-test lines on HEAD since REF, against limits.pr_max_lines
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
from typing import Any

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES = os.path.join(ROOT, "templates", "engine")
TEMPLATE_FILES = ["config.yaml", "project.md", "departments.yaml", "status.json", "golden/golden.yaml", "golden/.gitignore"]

ROLES = ("planner", "coordinator", "owner", "qa")
MODES = ("lite", "full")
ROOMS = ("design", "code", "art", "qa", "ops", "data")
AGENT_STATES = ("working", "waiting", "done", "failed")
RUN_STATES = ("running", "paused", "done", "stopped")
TICKET_STATES = ("todo", "ready", "in_progress", "in_review", "done", "parked", "cancelled")
HANDLE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
DEFAULT_LIMITS = {"pr_lines": 300, "pr_max_lines": 600, "review_rounds": 2, "stall_hours": 2, "daily_agent_hours": 24, "hunt_passes": 3, "fix_lines": 150}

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
    tmp = status_path(repo) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(status, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, status_path(repo))


# ---------------------------------------------------------------- checks

def check_config(cfg: dict) -> list[str]:
    out = []
    if cfg.get("version") != 2:
        out.append("config: version must be 2")
    if cfg.get("mode") not in MODES:
        out.append(f"config: mode must be one of {', '.join(MODES)}")
    for key, value in cfg["limits"].items():
        if not isinstance(value, int) or value < 1:
            out.append(f"config: limits.{key} must be a whole number of 1 or more")
    if cfg["limits"].get("review_rounds", 2) > 3:
        out.append("config: limits.review_rounds over 3 turns review into a loop that does not end")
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
        if f"department:{name}" not in (d.get("labels") or []):
            out.append(f"departments: {name} labels must include department:{name}")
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


def plan_tickets(text: str) -> list[dict]:
    tickets, milestone = [], None
    for line in text.splitlines():
        m = re.match(r"^## Milestone (\d+)", line)
        if m:
            milestone = int(m.group(1))
            continue
        if line.startswith("## "):
            milestone = None
            continue
        if milestone is None:
            continue
        row = TICKET_ROW.match(line)
        if row:
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            tickets.append({"id": cells[0], "milestone": milestone,
                            "department": cells[2] if len(cells) > 2 else "",
                            "state": cells[4] if len(cells) > 4 else ""})
    return tickets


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
        if names and t["department"] not in names:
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
    files = (read_yaml(path) or {}).get("files") or []
    if not files:
        return ["golden: golden.yaml lists no files"]
    out = []
    ignore = os.path.join(engine_dir(repo), "golden", ".gitignore")
    ignored = []
    if os.path.exists(ignore):
        with open(ignore, encoding="utf-8") as fh:
            ignored = fh.read().split()
    for f in files:
        name = f.get("file") or ""
        if not name:
            out.append("golden: an entry has no file")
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
    entry = tiers.get(tier_role) or {}
    effort = entry.get("effort", "medium")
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


def counted_lines(numstat: str) -> tuple[int, int]:
    """Changed lines (added + removed) from `git diff --numstat`: (counted, not counted)."""
    counted = skipped = 0
    for line in numstat.splitlines():
        parts = line.split("\t")
        if len(parts) < 3 or parts[0] == "-":
            continue
        n = int(parts[0]) + int(parts[1])
        if NOT_COUNTED.search(parts[2].replace("\\", "/")):
            skipped += n
        else:
            counted += n
    return counted, skipped


# ---------------------------------------------------------------- cli

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="gwstack.py", description=__doc__.splitlines()[0])
    p.add_argument("--repo", default=".")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    sub.add_parser("check")
    sub.add_parser("hours")
    sub.add_parser("scan-v1")
    ps = sub.add_parser("pr-size")
    ps.add_argument("--base", required=True)
    d = sub.add_parser("dispatch")
    d.add_argument("role", choices=ROLES)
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
        cfg = load_config(repo)
        counted, skipped = counted_lines(numstat)
        target, cap = cfg["limits"]["pr_lines"], cfg["limits"]["pr_max_lines"]
        verdict = "split it" if counted > cap else ("ok" if counted <= target else "over target, under the limit")
        print(f"pr-size: {counted} counted lines (target {target}, limit {cap}); {skipped} test, fixture or generated lines not counted: {verdict}")
        return 1 if counted > cap else 0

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


if __name__ == "__main__":
    sys.exit(main())
