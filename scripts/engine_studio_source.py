#!/usr/bin/env python3
"""Source desk and Build & QA data for Feature Studio HQ, read from Git and the run's QA files.

Source desk: files changed in the last 48 hours on each active worktree's branch, plus uncommitted changes in
each active worktree (this checkout and the 12 touched most recently; engine_studio_status.active_worktrees), each with its department (from `owns` in .engine/departments.yaml), +/- line counts and
age. `file_diff` returns one file's diff for the code view.

Build & QA: three cards (last commit on the feature branch, the newest verify-harness session under
artifacts/verify/, the run state from status.json), the newest QA screenshot, and Reports & logs: agents
that finished or failed, and the follow-ups the coordinator recorded.

Read-only. Nothing here runs the app or writes to the repo. Files that look like secrets, gwstack's
golden samples and anything untracked are never listed or diffed.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from fnmatch import fnmatch
import hashlib
import os
from pathlib import Path
import re
import subprocess
import time

from engine_studio_snapshot import text, timestamp, utc
from engine_studio_status import active_worktrees

WINDOW_HOURS = 48
CACHE_SECONDS = 30  # the board polls every 2 s; Git is read again at most this often
_cache: dict[str, tuple[float, list[dict]]] = {}
MAX_FILES = 100
MAX_DIFF_BYTES = 96 * 1024
MAX_SHOT_BYTES = 8 * 1024 * 1024
MAX_SCAN = 4000
SHOT = re.compile(r"\.(png|jpe?g|webp)$", re.I)
HIDDEN = re.compile(r"(^|/)(\.env[^/]*|.*secret.*|.*credential.*|.*\.pem|.*\.key|id_rsa.*)$|^\.engine/", re.I)
ENV = {key: value for key, value in os.environ.items() if key not in {"GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE"}}


def git(tree: Path, *args: str) -> str:
    try:
        return subprocess.run(["git", "-C", str(tree), *args], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=15, check=True, env=ENV).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def file_id(tree: Path, path: str) -> str:
    return hashlib.sha256(f"{tree}\0{path}".encode()).hexdigest()[:16]


def department_of(path: str, departments: list[dict]) -> str:
    for row in departments:
        for pattern in row.get("owns", []):
            if fnmatch(path, pattern) or fnmatch(path, pattern.rstrip("*").rstrip("/") + "/*"):
                return row["name"]
    return "Unassigned"


def numstat(line: str) -> tuple[int, int, str] | None:
    parts = line.split("\t")
    if len(parts) != 3:
        return None
    added, removed, path = parts
    if " => " in path:  # a rename: keep the new name
        path = re.sub(r"\{([^{}]*) => ([^{}]*)\}", r"\2", path).split(" => ")[-1]
    return (int(added) if added.isdigit() else 0, int(removed) if removed.isdigit() else 0, path)


def changed_files(repo: Path, departments: list[dict], now: datetime) -> list[dict]:
    """changed_files_now, reused for CACHE_SECONDS: a scan runs Git in every active worktree."""
    key = f"{Path(repo).resolve()}\0{departments!r}"
    hit = _cache.get(key)
    if hit is not None and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    rows = changed_files_now(repo, departments, now)
    _cache[key] = (time.monotonic(), rows)
    return rows


def changed_files_now(repo: Path, departments: list[dict], now: datetime) -> list[dict]:
    """Newest change per (worktree, path): uncommitted first, then commits in the window."""
    found: dict[tuple[str, str], dict] = {}
    since = (now - timedelta(hours=WINDOW_HOURS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for tree in active_worktrees(repo):
        branch = git(tree, "branch", "--show-current").strip() or "detached"
        for line in git(tree, "diff", "--numstat", "HEAD").splitlines():
            row = numstat(line)
            if row is None or HIDDEN.search(row[2]):
                continue
            try:
                at = datetime.fromtimestamp((tree / row[2]).stat().st_mtime, timezone.utc)
            except OSError:
                at = now
            found.setdefault((str(tree), row[2]), {"tree": tree, "path": row[2], "added": row[0], "removed": row[1],
                                                   "at": at, "commit": "", "branch": branch, "state": "uncommitted"})
        commit, at = "", now
        for line in git(tree, "log", f"--since={since}", "--numstat", "--format=@%H %ct", "-n", "200").splitlines():
            if line.startswith("@"):
                sha, _, seconds = line[1:].partition(" ")
                commit, at = sha, datetime.fromtimestamp(int(seconds), timezone.utc) if seconds.isdigit() else now
                continue
            row = numstat(line)
            if row is None or HIDDEN.search(row[2]) or (str(tree), row[2]) in found:
                continue
            found[(str(tree), row[2])] = {"tree": tree, "path": row[2], "added": row[0], "removed": row[1],
                                          "at": at, "commit": commit, "branch": branch, "state": "committed"}
    # One row per path: the newest change wins across worktrees.
    newest: dict[str, dict] = {}
    for entry in found.values():
        if entry["path"] not in newest or entry["at"] > newest[entry["path"]]["at"]:
            newest[entry["path"]] = entry
    rows = sorted(newest.values(), key=lambda entry: entry["at"], reverse=True)[:MAX_FILES]
    for entry in rows:
        entry["department"] = department_of(entry["path"], departments)
    return rows


def source_snapshot(repo: Path, departments: list[dict], now: datetime) -> dict:
    rows = changed_files(repo, departments, now)
    watched = len([line for line in git(repo, "ls-files").splitlines() if line])
    return {"watched": watched, "files": [{
        "id": file_id(entry["tree"], entry["path"]), "path": entry["path"], "name": entry["path"].rsplit("/", 1)[-1],
        "department": entry["department"], "added": entry["added"], "removed": entry["removed"],
        "at": utc(entry["at"]), "state": entry["state"], "branch": text(entry["branch"], limit=80),
    } for entry in rows]}


def file_diff(repo: Path, departments: list[dict], ident: str, now: datetime) -> str | None:
    """The diff behind one Source desk row, or None when the id is not a current row."""
    for entry in changed_files(repo, departments, now):
        if file_id(entry["tree"], entry["path"]) != ident:
            continue
        if entry["state"] == "uncommitted":
            out = git(entry["tree"], "diff", "HEAD", "--", entry["path"])
        else:
            out = git(entry["tree"], "show", "--format=", entry["commit"], "--", entry["path"])
        if len(out.encode()) > MAX_DIFF_BYTES:
            out = out.encode()[:MAX_DIFF_BYTES].decode(errors="ignore") + "\n… diff cut at 96 KB\n"
        return out
    return None


def screenshots(repo: Path) -> list[tuple[Path, Path, float]]:
    """(worktree, file, mtime) for QA screenshots under each worktree's artifacts/verify, newest first."""
    shots, scanned = [], 0
    for tree in active_worktrees(repo):
        root = tree / "artifacts" / "verify"
        if not root.is_dir():
            continue
        for folder, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for name in files:
                scanned += 1
                if scanned > MAX_SCAN:
                    break
                if SHOT.search(name):
                    path = Path(folder) / name
                    try:
                        shots.append((tree, path, path.stat().st_mtime))
                    except OSError:
                        continue
    return sorted(shots, key=lambda shot: shot[2], reverse=True)


def shot_bytes(repo: Path, ident: str) -> tuple[bytes, str] | None:
    for tree, path, _ in screenshots(repo)[:20]:
        if file_id(tree, str(path)) == ident:
            if path.stat().st_size > MAX_SHOT_BYTES:
                return None
            kind = {"png": "image/png", "webp": "image/webp"}.get(path.suffix.lower().lstrip("."), "image/jpeg")
            return path.read_bytes(), kind
    return None


def verify_session(repo: Path) -> dict | None:
    newest = None
    for tree in active_worktrees(repo):
        root = tree / "artifacts" / "verify"
        if not root.is_dir():
            continue
        for run in root.iterdir():
            if run.is_dir():
                mtime = run.stat().st_mtime
                if newest is None or mtime > newest[1]:
                    newest = (run, mtime)
    if newest is None:
        return None
    run, mtime = newest
    live = any(run.glob(".daemon-*.port"))
    logs = len(list((run / "logs").glob("*.log"))) if (run / "logs").is_dir() else 0
    return {"title": "App session", "value": "running" if live else "stopped", "tone": "pass" if live else "",
            "detail": f"{text(run.name, 'verify run', limit=40)} · {logs} log{'s' if logs != 1 else ''}",
            "at": utc(datetime.fromtimestamp(mtime, timezone.utc))}


def qa_snapshot(repo: Path, status: dict | None, now: datetime) -> dict:
    cards = []
    head = git(repo, "log", "-1", "--format=%ct%x00%s").strip()
    if "\0" in head:
        seconds, subject = head.split("\0", 1)
        cards.append({"title": "Last commit", "value": text(git(repo, "branch", "--show-current").strip(), "detached", limit=40),
                      "detail": text(subject, limit=90), "tone": "",
                      "at": utc(datetime.fromtimestamp(int(seconds), timezone.utc)) if seconds.isdigit() else ""})
    if session := verify_session(repo):
        cards.append(session)
    if status is not None:
        state = status.get("runState") or "running"
        cards.append({"title": "Run", "value": state, "detail": "from .engine/status.json",
                      "tone": {"running": "pass", "done": "pass", "paused": "review", "stopped": "fail"}.get(state, ""), "at": ""})
    shot = None
    if shots := screenshots(repo):
        tree, path, mtime = shots[0]
        shot = {"id": file_id(tree, str(path)), "name": text(path.name, "screenshot", limit=80),
                "at": utc(datetime.fromtimestamp(mtime, timezone.utc))}
    reports = []
    for worker in (status or {}).get("workers", []):
        if worker["status"] in {"done", "failed"}:
            passed = worker["status"] == "done"
            reports.append({"title": f"{worker['name']} · {worker['role']}", "detail": worker.get("task") or worker.get("issue") or "",
                            "badge": ("Passed" if worker["role"] == "QA" else "Done") if passed else "Failed",
                            "tone": "pass" if passed else "fail", "at": worker.get("updatedAt") or ""})
    for item in (status or {}).get("followups", []):
        if body := text(item.get("text"), limit=160):
            at = timestamp(item.get("at"))
            reports.append({"title": text(item.get("ticket"), "Follow-up", limit=24) or "Follow-up", "detail": body,
                            "badge": "Notes", "tone": "notes", "at": utc(at) if at else ""})
    reports.sort(key=lambda row: row["at"], reverse=True)
    return {"cards": cards, "shot": shot, "reports": reports[:40]}
