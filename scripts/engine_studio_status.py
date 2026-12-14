#!/usr/bin/env python3
"""Read the coordinator's live `.engine/status.json` for Feature Studio HQ.

The coordinator rewrites this file as agents start, wait, hand off and end:

    {"updated_at": "2026-12-14T02:00:00Z",
     "run": {"feature": "...", "branch": "...", "linear_project": "...", "mode": "...",
             "state": "running|paused|done|stopped", "stop_reason": "..."},
     "agents": [{"id": "fe-1", "role": "owner", "department": "Frontend", "ticket": "DEMO-42",
                 "model": "...", "state": "working|waiting|done|failed",
                 "started_at": "...", "updated_at": "...", "note": "..."}],
     "tickets": [{"id": "DEMO-42", "title": "...", "department": "Frontend", "state": "In Review",
                  "round": 2, "pr": "https://github.com/<org>/<repo>/pull/12"}]}

Agents become desks in their department, tickets become the review gallery. An agent still marked
working after the stall window shows as offline, so a dead coordinator cannot leave desks lit.
Every worktree of the repo is read and merged. Read-only; a missing file is not an error. Unknown fields are ignored.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import subprocess

from engine_studio_pc import ISSUE_REFERENCE
from engine_studio_snapshot import ISSUE, safe_url, text, timestamp, utc

PATH = ".engine/status.json"
MAX_BYTES = 512 * 1024
HANDLE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,47}")
STATES = {"working": "active", "waiting": "waiting", "done": "done", "failed": "failed",
          "review": "review", "blocked": "blocked", "ready": "ready"}
RUN_STATES = {"running", "paused", "done", "stopped"}


def worktrees(repo: Path) -> list[Path]:
    """This checkout first, then every other worktree of the same repository."""
    repo = Path(repo).resolve()
    found = [repo]
    try:
        out = subprocess.run(["git", "-C", str(repo), "worktree", "list", "--porcelain"],
                             capture_output=True, text=True, timeout=10, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return found
    for line in out.splitlines():
        if line.startswith("worktree "):
            path = Path(line[len("worktree "):]).resolve()
            if path not in found:
                found.append(path)
    return found


ACTIVE_TREES = 12


def _git_dir(tree: Path) -> Path:
    """The worktree's own git directory: `.git` itself, or the folder a linked worktree's `.git` file names."""
    dot = tree / ".git"
    try:
        if dot.is_file():
            line = dot.read_text(encoding="utf-8", errors="replace").strip()
            if line.startswith("gitdir:"):
                found = Path(line[len("gitdir:"):].strip())
                return found if found.is_absolute() else (tree / found).resolve()
    except OSError:
        pass
    return dot


def _last_touched(tree: Path) -> float:
    """When the worktree last changed, from files that cost one stat each: its index, its HEAD, its status.json."""
    git_dir = _git_dir(tree)
    newest = 0.0
    for path in (git_dir / "index", git_dir / "HEAD", tree / PATH):
        try:
            newest = max(newest, path.stat().st_mtime)
        except OSError:
            continue
    return newest


def active_worktrees(repo: Path, limit: int = ACTIVE_TREES) -> list[Path]:
    """This checkout first, then the `limit` other worktrees touched most recently.

    A repository can hold over a hundred worktrees, and one `git diff` on a large one takes seconds, so the
    Git-backed desks read only the worktrees in use now. Ranking costs a few stats per worktree, no Git call.
    """
    trees = worktrees(repo)
    others = sorted(trees[1:], key=_last_touched, reverse=True)
    return trees[:1] + others[:max(0, limit)]


def read_status(repo: Path, mapping: dict[str, str], *, now: datetime, stall_minutes: int) -> dict | None:
    """Merge `.engine/status.json` from this checkout and every worktree of the repo.

    Agents record themselves from whatever worktree they run in, so one file per worktree is normal.
    An agent or ticket seen in several files keeps its newest entry; the run state comes from the
    most recently updated file that has one. None when no worktree has the file.
    """
    parts = []
    for tree in worktrees(repo):
        part = read_one(tree, mapping, now=now, stall_minutes=stall_minutes)
        if part is not None:
            parts.append(part)
    if not parts:
        return None
    parts.sort(key=lambda part: part["updated"] or "")
    workers, items, events, run_state, followups = {}, {}, [], "", {}
    for part in parts:
        for worker in part["workers"]:
            old = workers.get(worker["id"])
            if old is None or (worker["updatedAt"] or "") >= (old["updatedAt"] or ""):
                workers[worker["id"]] = worker
        for item in part["items"]:
            items[item["id"]] = item
        events.extend(part["events"])
        for row in part["followups"]:
            followups[(str(row.get("text")), str(row.get("at")))] = row
        run_state = part["runState"] or run_state
    evidence = parts[-1]["evidence"]
    if len(parts) > 1:
        evidence = [{"label": "Coordinator status", "value":
                     f"{len(parts)} worktrees have {PATH}; newest: {evidence[0]['value']}"}]
    return {"workers": list(workers.values()), "items": list(items.values()), "events": events,
            "evidence": evidence, "runState": run_state, "followups": list(followups.values())}


def read_one(repo: Path, mapping: dict[str, str], *, now: datetime, stall_minutes: int) -> dict | None:
    """Workers, items, events and evidence from one checkout's status file, or None when it has none."""
    path = (Path(repo) / PATH).resolve()
    if not path.is_relative_to(Path(repo).resolve()) or not path.is_file():
        return None
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError()
        data = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError()
    except (OSError, ValueError, UnicodeError, RecursionError):
        raise ValueError(f"{PATH} is not valid JSON") from None

    def dept(value: object) -> str:
        return mapping.get(text(value, limit=60).casefold(), "Unassigned")

    cutoff = now - timedelta(minutes=stall_minutes) if stall_minutes else None
    workers, events = [], []
    for row in data.get("agents") or []:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not HANDLE.fullmatch(row["id"]):
            continue
        state = STATES.get(text(row.get("state"), limit=20).casefold(), "unknown")
        updated = timestamp(row.get("updated_at"))
        if state in {"active", "review", "ready"} and cutoff is not None and (updated is None or not cutoff <= updated <= now):
            state = "offline"
        ticket = text(row.get("ticket"), limit=24).upper()
        ticket = ticket if ISSUE_REFERENCE.fullmatch(ticket) else ""
        role = text(row.get("role"), "worker", limit=40)
        worker = {"id": f"status-agent:{row['id']}", "name": row["id"], "role": "QA" if role.casefold() == "qa" else role[:1].upper() + role[1:],
                  "department": dept(row.get("department")), "status": state, "issue": ticket,
                  "updatedAt": utc(updated) if updated else None, "model": text(row.get("model"), limit=60),
                  "task": text(row.get("note"), limit=120), "source": "coordinator status"}
        workers.append(worker)
        started = timestamp(row.get("started_at"))
        for at, title in ((started, f"{row['id']} started"), (updated, f"{row['id']} is {text(row.get('state'), 'unknown', limit=20)}")):
            if at is not None and at <= now:
                events.append({"at": utc(at), "title": title, "issue": ticket, "role": worker["role"],
                               "department": worker["department"], "status": state})
    items = []
    for row in data.get("tickets") or []:
        ident = text(row.get("id"), limit=24).upper() if isinstance(row, dict) else ""
        if not ISSUE.fullmatch(ident):
            continue
        rnd = row.get("round")
        status = text(row.get("state"), "Unknown", limit=40)
        if type(rnd) is int and rnd > 0:
            status += f" · round {rnd}"
        items.append({"id": ident, "title": text(row.get("title"), ident), "department": dept(row.get("department")),
                      "status": status, "owner": "", "url": safe_url(row.get("pr"))})
    run = data.get("run") if isinstance(data.get("run"), dict) else {}
    run_state = text(run.get("state"), limit=20).casefold()
    evidence = [{"label": "Coordinator status", "value":
                 f"{PATH} updated {utc(at) if (at := timestamp(data.get('updated_at'))) else 'at an unknown time'}"
                 + (f"; run {run_state}" if run_state in RUN_STATES else "")
                 + (f": {reason}" if (reason := text(run.get("stop_reason"))) else "")}]
    updated = timestamp(data.get("updated_at"))
    followups = [row for row in data.get("followups") or [] if isinstance(row, dict)][-100:]
    return {"workers": workers, "items": items, "events": events, "evidence": evidence, "followups": followups,
            "runState": run_state if run_state in RUN_STATES else "", "updated": utc(updated) if updated else ""}
