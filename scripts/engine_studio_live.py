#!/usr/bin/env python3
"""Serve a read-only local Studio board and record explicit worker check-ins."""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

from engine_studio_snapshot import build_snapshot, read_run, text, timestamp, utc


BOARD = Path(__file__).resolve().parents[1] / "board" / "studio.html"
ROLES = ("auditor", "builder", "coordinator", "designer", "engineer", "formal-verifier",
         "operator", "planner", "qa", "qa-regression", "researcher", "reviewer",
         "specialist", "tester", "verifier", "worker")
DEPARTMENTS = ("Frontend", "Backend", "Design", "QA", "Coordination", "Unassigned")
STATUSES = ("ready", "active", "review", "waiting", "blocked", "done", "offline")
MAX_EVENTS = 100


def identifier(pattern, description):
    def parse(value):
        if not re.fullmatch(pattern, value, re.ASCII):
            raise argparse.ArgumentTypeError(description)
        return value
    return parse


def named_value(allowed):
    names = {value.casefold(): value for value in allowed}

    def parse(value):
        if value.casefold() not in names:
            raise argparse.ArgumentTypeError(f"choose from {', '.join(allowed)}")
        return names[value.casefold()]
    return parse


class LiveSourceError(ValueError):
    """Fixed, safe text for a temporarily unavailable live source."""


def git_common_dir(repo: Path) -> Path:
    env = {key: value for key, value in os.environ.items()
           if key not in {"GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE"}}
    result = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-common-dir"],
        check=True, capture_output=True, text=True, encoding="utf-8", timeout=10, env=env,
    )
    root, common = result.stdout.splitlines()
    if Path(root).resolve() != repo:
        raise ValueError("select the Git worktree root")
    return Path(common).resolve(strict=True)


def run_storage(common: Path, run: str) -> Path:
    directory = common / "engine-studio"
    database = directory / f"run-{run}.sqlite3"
    if directory.is_symlink() or database.is_symlink() or database.resolve() != database:
        raise ValueError("Studio storage must stay in the repository's Git directory.")
    return database


def record_check_in(database: Path, worker, role, department, status, issue):
    database.parent.mkdir(mode=0o700, exist_ok=True)
    with closing(sqlite3.connect(database, timeout=10)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS workers (
                id TEXT PRIMARY KEY, role TEXT NOT NULL, department TEXT NOT NULL,
                status TEXT NOT NULL, issue TEXT NOT NULL, updated_at TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS check_ins (
                seq INTEGER PRIMARY KEY, at TEXT NOT NULL, worker TEXT NOT NULL,
                status TEXT NOT NULL, issue TEXT NOT NULL, role TEXT NOT NULL, department TEXT NOT NULL
            )
        """)
        at = datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
        connection.execute("""
            INSERT INTO workers (id, role, department, status, issue, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET role=excluded.role, department=excluded.department,
                status=excluded.status, issue=excluded.issue, updated_at=excluded.updated_at
        """, (worker, role, department, status, issue, at))
        connection.execute(
            "INSERT INTO check_ins (at, worker, status, issue, role, department) VALUES (?, ?, ?, ?, ?, ?)",
            (at, worker, status, issue, role, department),
        )
        connection.execute("""
            DELETE FROM check_ins WHERE seq <= (
                SELECT seq FROM check_ins ORDER BY seq DESC LIMIT 1 OFFSET ?
            )
        """, (MAX_EVENTS,))


def read_overlay(database: Path) -> tuple[list[dict], list[dict]]:
    if not database.is_file():
        return [], []
    with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True, timeout=10)) as connection:
        connection.execute("BEGIN")
        # A first check-in may have opened the file before committing the tables.
        if not connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='workers'").fetchone():
            return [], []
        workers = [
            dict(id=f"local-worker:{worker}", name=worker, role=role, department=department,
                 status=status, issue=issue, updatedAt=at, source="local check-in")
            for worker, role, department, status, issue, at in connection.execute("""
                SELECT id, role, department, status, issue, updated_at FROM workers ORDER BY id
            """)
        ]
        events = [
            dict(at=at, title=f"{worker} checked in as {status}", issue=issue, role=role, department=department)
            for at, worker, status, issue, role, department in connection.execute("""
                SELECT at, worker, status, issue, role, department FROM check_ins ORDER BY seq DESC LIMIT ?
            """, (MAX_EVENTS,))
        ]
    return workers, events


def live_snapshot(args, database: Path | None) -> dict:
    local_workers, local_events = read_overlay(database) if database is not None else ([], [])
    now = datetime.now(timezone.utc)
    stall_minutes = 45
    codex_scope = args.codex_root or args.codex_project
    if args.run is not None:
        _, _, stall_minutes = read_run(args.repo, args.run)
        snapshot = build_snapshot(args.repo, args.run, issues=args.issues, state=args.state, now=now)
        snapshot["evidence"].append({"label": "Local check-ins", "value":
            "CLI reports only. Active, review and ready go offline after the run's stall window (45 minutes by default, 0 disables)."})
    else:
        snapshot = {
            "repo": text(args.repo.name, "Local repository"),
            "feature": f"Codex {'root' if args.codex_root else 'project'} {codex_scope}", "asOf": utc(now),
            "workers": [], "items": [], "events": [], "evidence": [],
        }
    if stall_minutes:
        cutoff = now - timedelta(minutes=stall_minutes)
        for worker in local_workers:
            seen = timestamp(worker["updatedAt"])
            if worker["status"] in {"active", "ready", "review"} and (seen is None or not cutoff <= seen <= now):
                worker["status"] = "offline"
    snapshot["workers"].extend(local_workers)
    snapshot["events"].extend(local_events)

    if codex_scope is not None:
        from engine_studio_pc import CodexPcError, read_pc_snapshot
        try:
            pc = read_pc_snapshot(args.codex_root, project_id=args.codex_project, codex_home=args.codex_home,
                                  assignments=args.codex_assignments, now=now, stale_minutes=min(stall_minutes or 45, 1440))
        except CodexPcError as error:
            raise LiveSourceError(str(error)) from None
        for key in ("workers", "events", "evidence"):
            snapshot[key].extend(pc[key])
        scope_key = "rootThreadId" if args.codex_root else "projectId"
        snapshot["pc"] = {**pc["pc"], scope_key: codex_scope}
    snapshot["events"].sort(
        key=lambda event: timestamp(event["at"]) or datetime.min.replace(tzinfo=timezone.utc), reverse=True,
    )
    snapshot["proofs"] = []
    if args.proofs is not None:
        from engine_studio_proofs import load_proofs
        snapshot["proofs"] = load_proofs(args.proofs)
    return snapshot


def serve(args, database):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            port = self.server.server_port
            if self.headers.get("Host") not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
                self.respond(400, "text/plain", b"Studio requires a loopback host.\n")
                return
            try:
                if self.path in {"/", "/studio.html", "/?demo=1", "/studio.html?demo=1"}:
                    self.respond(200, "text/html; charset=utf-8", BOARD.read_bytes())
                elif self.path == "/studio.css":
                    self.respond(200, "text/css; charset=utf-8", BOARD.with_suffix(".css").read_bytes())
                elif self.path == "/studio.js":
                    self.respond(200, "text/javascript; charset=utf-8", BOARD.with_suffix(".js").read_bytes())
                elif self.path == "/api/snapshot":
                    snapshot = live_snapshot(args, database)
                    self.respond(200, "application/json; charset=utf-8", json.dumps(snapshot).encode("utf-8"))
                else:
                    self.respond(404, "text/plain", b"Not found.\n")
            except LiveSourceError as error:
                body = json.dumps({"error": str(error)}).encode("utf-8")
                self.respond(503, "application/json; charset=utf-8", body)
            except (BrokenPipeError, ConnectionResetError):
                return
            except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError):
                self.respond(503, "text/plain", b"Studio snapshot or board is unavailable.\n")

        def respond(self, status, content_type, body):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    view = commands.add_parser("serve", help="Serve the board and its read-only snapshot on loopback")
    check_in = commands.add_parser("check-in", help="Record a worker status in the Git-local Studio database")
    for command in (view, check_in):
        command.add_argument("--repo", required=True, type=Path)
        command.add_argument("--run", required=command is check_in, type=identifier(r"(?=.{1,64}$)[a-z0-9]+(?:[-_][a-z0-9]+)*", "use a lowercase run slug"))
    view.add_argument("--port", type=int, default=8765)
    view.add_argument("--issues", type=Path, help="Opt-in local issue export")
    view.add_argument("--state", type=Path, help="Opt-in local Engine state document")
    view.add_argument("--proofs", type=Path, help="Opt-in local proof feed")
    scope = view.add_mutually_exclusive_group()
    codex_id = identifier(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", "use a lowercase UUID")
    scope.add_argument("--codex-root", type=codex_id, help="Read local Codex metadata for this root thread")
    scope.add_argument("--codex-project", type=codex_id, help="Read local Codex metadata for this exact project")
    view.add_argument("--codex-assignments", type=Path, help="Opt-in agent department and role mapping")
    view.add_argument("--codex-home", type=Path, help="Use an explicit Codex directory instead of the current user's home")
    check_in.add_argument("--worker", required=True, type=identifier(
        r"[a-z0-9][a-z0-9-]{0,31}", "use a lowercase worker handle of 1–32 characters",
    ))
    check_in.add_argument("--role", required=True, type=named_value(ROLES), help=", ".join(ROLES))
    check_in.add_argument("--department", required=True, type=named_value(DEPARTMENTS), help=", ".join(DEPARTMENTS))
    check_in.add_argument("--status", required=True, type=named_value(STATUSES), help=", ".join(STATUSES))
    check_in.add_argument("--issue", default="", type=identifier(
        r"(?:[A-Z][0-9A-Z]{1,11}-[1-9][0-9]{0,8}|#[1-9][0-9]{0,8})", "use an issue such as DEMO-42 or #42",
    ))
    args = parser.parse_args(argv)
    if args.command == "serve":
        if not 0 <= args.port <= 65535:
            parser.error("--port must be between 0 and 65535")
        codex_scope = args.codex_root or args.codex_project
        if not (args.run or codex_scope):
            parser.error("serve requires --run, --codex-root or --codex-project")
        if (args.issues or args.state) and not args.run:
            parser.error("--issues and --state require --run")
        if (args.codex_home or args.codex_assignments) and not codex_scope:
            parser.error("--codex-home and --codex-assignments require an explicit Codex scope")
    try:
        args.repo = args.repo.resolve(strict=True)
        common = git_common_dir(args.repo)
        database = None
        if args.run is not None:
            read_run(args.repo, args.run)
            database = run_storage(common, args.run)
        if args.command == "serve":
            serve(args, database)
        else:
            record_check_in(database, args.worker, args.role, args.department, args.status, args.issue)
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError):
        parser.exit(1, "Studio could not open the local repository, database, or server.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
