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

from engine_studio_gallery import ID as SCREENSHOT_ID, read_gallery
from engine_studio_loops import build_loops
from engine_studio_pc import ISSUE_REFERENCE
from engine_studio_departments import label_map, load_departments, public
from engine_studio_status import read_status
from engine_studio_snapshot import build_snapshot, project_keys, safe_url, read_run, v2_run, repo_file, text, timestamp, utc


BOARD = Path(__file__).resolve().parents[1] / "board" / "studio.html"
ROLES = ("auditor", "builder", "coordinator", "designer", "engineer", "formal-verifier",
         "operator", "planner", "qa", "qa-regression", "researcher", "reviewer",
         "specialist", "tester", "verifier", "worker")
DEPARTMENTS = ("Frontend", "Backend", "Design", "QA", "Coordination", "Unassigned")
STATUSES = ("ready", "active", "review", "waiting", "blocked", "done", "offline")
MAX_EVENTS = 100
RUN_SLUG = r"(?=.{1,64}$)[a-z0-9]+(?:[-_][a-z0-9]+)*"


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


def feature_label(value: object) -> str:
    label = text(value, limit=100)
    return label if label.isprintable() else ""


def feature_name(value: str) -> str:
    if label := feature_label(value):
        return label
    raise argparse.ArgumentTypeError("use a plain feature name of 1–100 characters")


def humanize_slug(value: str) -> str:
    return " ".join(word[:1].upper() + word[1:] for word in re.split(r"[-_]+", value) if word)


def discover_runs(repo: Path) -> list[str]:
    try:
        directory = repo_file(repo, ".engine/runs")
    except ValueError:
        return []
    v2 = v2_run(repo)
    if not directory.is_dir():
        return [v2[0]] if v2 else []
    runs = [v2[0]] if v2 else []
    for entry in directory.iterdir():
        if not re.fullmatch(RUN_SLUG, entry.name, re.ASCII):
            continue
        try:
            read_run(repo, entry.name)
        except ValueError:
            continue
        runs.append(entry.name)
    return sorted(runs)


def pickup_object(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate field")
    return result


def pickup_id(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Z][0-9A-Z]{0,15}-[0-9]{1,12}", value, re.ASCII):
        raise ValueError("invalid issue identifier")
    return value


def pickup_list(value: object) -> list:
    if not isinstance(value, list):
        raise ValueError("invalid pickup list")
    return value


def load_pickup(path: Path, run: str, repo: str, branch: object) -> dict:
    """Verify a saved canonical ledger's run scope and expose only pickup fields."""
    PICKUP_PREFLIGHT = [
        "Confirm the plan/adoption gate, current readiness, and complete dependency evidence in Linear.",
        "Verify current path fences against all claimed work and proposed peers; serialize contract changes.",
        "Keep a separate independent verifier for each dispatched ticket.",
    ]

    limit = 1024 * 1024
    error = "Pickup metadata must be a local Engine Ledger JSON report."
    try:
        if str(path).startswith(("//", "\\")) or not path.is_file():
            raise ValueError()
        with path.open("rb") as stream:
            raw = stream.read(limit + 1)
        if len(raw) > limit:
            raise ValueError()
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=pickup_object)
        pickup = data["pickup"]
        scope = pickup["scope"]
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        raise LiveSourceError(error) from None

    repo_id = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
    if (not isinstance(scope, dict) or scope.get("feature") != run
            or not isinstance(scope.get("repo"), str) or not repo_id.fullmatch(repo)
            or scope["repo"].casefold() != repo.casefold()
            or not isinstance(branch, str) or not branch or scope.get("branch") != branch):
        raise LiveSourceError("Pickup metadata does not match this Engine run, repository and branch.")

    statuses = {"state-unavailable", "paused", "phase-held", "pull-requests-unavailable", "slots-full", "needs-preflight"}
    try:
        status, slots = pickup["status"], pickup["freeSlots"]
        if (status not in statuses or (slots is not None and (type(slots) is not int or slots < 0))):
            raise ValueError()
        ranked = []
        for row in pickup_list(pickup["ranked"]):
            rank, basis, state = row["rank"], row["basis"], row["status"]
            if (type(rank) is not int or rank != len(ranked) + 1 or basis not in {"claimed", "ready-label"}
                    or state not in {"recorded-hold", "needs-preflight"}):
                raise ValueError()
            ranked.append({
                "id": pickup_id(row["id"]), "rank": rank, "basis": basis, "status": state,
                "recordedReason": text(row.get("recordedReason")) or None,
                "openBlockers": [pickup_id(issue) for issue in pickup_list(row["openBlockers"])],
                "unverifiedBlockers": [pickup_id(issue) for issue in pickup_list(row["unverifiedBlockers"])],
            })
        waiting = [
            {"id": pickup_id(row["id"]), "recordedReason": text(row.get("recordedReason")) or None}
            for row in pickup_list(pickup["waiting"])
        ]
        captured = timestamp(pickup["capturedAt"])
        if captured is None:
            raise ValueError()
        return {
            "source": "saved-engine-ledger", "run": run, "capturedAt": utc(captured),
            "status": status, "phase": text(pickup.get("phase"), limit=40) or None, "freeSlots": slots,
            "runHold": text(pickup.get("runHold")) or None, "ranked": ranked, "waiting": waiting,
            "foldCandidates": [pickup_id(issue) for issue in pickup_list(pickup["foldCandidates"])],
            "preflight": [step for step in pickup_list(pickup["preflight"]) if step in PICKUP_PREFLIGHT],
        }
    except (KeyError, TypeError, ValueError, AttributeError):
        raise LiveSourceError(error) from None


def gallery_manifest(args) -> Path | None:
    if getattr(args,"gallery",None) is not None:
        return args.gallery
    if args.run is not None:
        return args.repo / ".engine" / "runs" / args.run / "studio" / "screenshots.json"
    return None


def manifest_project_url(config: dict) -> str | None:
    linear = config.get("linear")
    project = linear.get("project") if isinstance(linear, dict) else None
    url = safe_url(project.get("url") if isinstance(project, dict) else project)
    return url if any(key.startswith("url:") for key in project_keys(url)) else None


def live_snapshot(args, database: Path | None) -> dict:
    local_workers, local_events = read_overlay(database) if database is not None else ([], [])
    now = datetime.now(timezone.utc)
    stall_minutes = 45
    selected_id = args.codex_root or args.codex_project
    if args.run is not None:
        config, primary, stall_minutes = read_run(args.repo, args.run)
        snapshot = build_snapshot(args.repo, args.run, issues=args.issues, state=args.state, now=now,
                                  brief_context=getattr(args, "brief_context", None))
        snapshot["projectUrl"] = manifest_project_url(config)
        if getattr(args, "pickup", None):
            snapshot["pickup"] = load_pickup(args.pickup, args.run, snapshot["repo"], primary.get("feature_branch"))
        feature = config["feature"]
        default_title = (feature_label(feature.get("name")) or feature_label(feature.get("label"))
                         or humanize_slug(args.run))
        snapshot["evidence"].append({"label": "Local check-ins", "value":
            "CLI reports only. Active, review and ready go offline after the run's stall window (45 minutes by default, 0 disables)."})
    else:
        snapshot = {
            "repo": text(args.repo.name, "Local repository"),
            "feature": args.feature_name or "Feature not linked", "asOf": utc(now),
            "workers": [], "items": [], "events": [], "evidence": [],
        }
        default_title = humanize_slug(snapshot["repo"])
    for row in snapshot["evidence"]:
        if row.get("label") == "Freshness":
            row["value"] = "Live. Re-read every 2 seconds from this checkout's files and every worktree's .engine/status.json."
    snapshot["dashboardMode"] = "run" if args.run is not None else "pc"
    snapshot["displayName"] = args.feature_name or default_title or "Feature not linked"
    try:
        departments = load_departments(args.repo)
        status = read_status(args.repo, label_map(departments), now=now, stall_minutes=stall_minutes)
    except ValueError as error:
        raise LiveSourceError(str(error)) from None
    snapshot["departments"] = public(departments)
    snapshot["events"].extend(local_events)
    if status is not None:
        known = {item["id"] for item in snapshot["items"]}
        snapshot["items"].extend(item for item in status["items"] if item["id"] not in known)
        snapshot["events"].extend(status["events"])
        snapshot["evidence"].extend(status["evidence"])
    if args.paused or (status is not None and status["runState"] == "paused"):
        saved_count = len(snapshot["workers"])
        snapshot["runState"] = "paused"
        snapshot["workers"] = []
        snapshot["evidence"].extend([
            {"label": "Run state", "value": "Paused by the owner for this run view." if args.paused
             else "Paused, as the coordinator's status file reports."},
            {"label": "Historical worker records", "value":
             f"Saved reports: {saved_count}. Local check-ins: {len(local_workers)}."},
        ])
    elif selected_id is None and not args.codex_pc:
        if stall_minutes:
            cutoff = now - timedelta(minutes=stall_minutes)
            for worker in local_workers:
                seen = timestamp(worker["updatedAt"])
                if worker["status"] in {"active", "ready", "review"} and (seen is None or not cutoff <= seen <= now):
                    worker["status"] = "offline"
        snapshot["workers"].extend(local_workers)
        if status is not None:
            snapshot["workers"].extend(status["workers"])
    else:
        from engine_studio_pc import CodexPcError, read_pc_snapshot
        try:
            pc = read_pc_snapshot(args.codex_root, project_id=args.codex_project, pc_wide=args.codex_pc,
                                  codex_home=args.codex_home,
                                  assignments=args.codex_assignments, now=now, stale_minutes=min(stall_minutes or 45, 1440))
        except CodexPcError as error:
            raise LiveSourceError(str(error)) from None
        if args.run is not None:
            imported = len(snapshot["workers"])
            snapshot["evidence"].append({"label": "Worker floor", "value":
                f"Native Codex only. {imported} saved and {len(local_workers)} local worker reports excluded from the floor."})
        snapshot["workers"] = pc["workers"]
        for key in ("events", "evidence"):
            snapshot[key].extend(pc[key])
        snapshot["pc"] = pc["pc"]
        if selected_id is not None:
            scope_key = "rootThreadId" if args.codex_root else "projectId"
            snapshot["pc"] = {**pc["pc"], scope_key: selected_id}
    snapshot["events"].sort(
        key=lambda event: timestamp(event["at"]) or datetime.min.replace(tzinfo=timezone.utc), reverse=True,
    )
    pc_connected = "pc" in snapshot
    snapshot["loops"] = build_loops(
        snapshot["workers"] if pc_connected else [],
        state_path=args.state if args.run is not None else None,
        paused=args.paused, pc_connected=pc_connected, run=args.run,
    )
    from engine_studio_source import qa_snapshot, source_snapshot
    snapshot["source"] = source_snapshot(args.repo, departments, now)
    snapshot["qa"] = qa_snapshot(args.repo, status, now)
    snapshot["proofs"] = []
    if args.proofs is not None:
        from engine_studio_proofs import load_proofs
        snapshot["proofs"] = load_proofs(args.proofs)
    gallery = read_gallery(gallery_manifest(args))
    snapshot["gallery"] = [entry.metadata for entry in gallery.images.values()]
    if getattr(args,"gallery",None) is not None and not gallery.available:
        snapshot["evidence"].append({"label": "Screenshots", "value": "The explicit gallery manifest is unavailable."})
    if gallery.ignored:
        snapshot["evidence"].append({"label": "Screenshots", "value": f"{gallery.ignored} gallery entries could not be loaded."})
    from engine_studio_brief import build_brief
    snapshot["brief"] = build_brief(snapshot)
    return snapshot


def serve(args, database, *, on_ready=None):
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
                elif self.path == "/studio-loops.js":
                    self.respond(200, "text/javascript; charset=utf-8", BOARD.with_name("studio-loops.js").read_bytes())
                elif self.path.startswith("/api/diff?id=") or self.path.startswith("/api/shot?id="):
                    from engine_studio_source import file_diff, shot_bytes
                    ident = self.path.split("=", 1)[1]
                    if not re.fullmatch(r"[0-9a-f]{16}", ident):
                        self.respond(400, "text/plain", b"Bad id.\n")
                    elif self.path.startswith("/api/diff"):
                        diff = file_diff(args.repo, load_departments(args.repo), ident, datetime.now(timezone.utc))
                        if diff is None:
                            self.respond(404, "text/plain", b"Not a current Source desk file.\n")
                        else:
                            self.respond(200, "text/plain; charset=utf-8", diff.encode("utf-8"))
                    else:
                        shot = shot_bytes(args.repo, ident)
                        if shot is None:
                            self.respond(404, "text/plain", b"Not a current QA screenshot.\n")
                        else:
                            self.respond(200, shot[1], shot[0])
                elif self.path == "/studio-desk.js":
                    self.respond(200, "text/javascript; charset=utf-8", BOARD.with_name("studio-desk.js").read_bytes())
                elif self.path == "/studio-overview.js":
                    self.respond(200, "text/javascript; charset=utf-8", BOARD.with_name("studio-overview.js").read_bytes())
                elif self.path == "/studio-overview.css":
                    self.respond(200, "text/css; charset=utf-8", BOARD.with_name("studio-overview.css").read_bytes())
                elif self.path == "/api/snapshot":
                    snapshot = live_snapshot(args, database)
                    self.respond(200, "application/json; charset=utf-8", json.dumps(snapshot).encode("utf-8"))
                elif self.path.startswith("/api/screenshots/"):
                    self.screenshot(self.path.removeprefix("/api/screenshots/"))
                else:
                    self.respond(404, "text/plain", b"Not found.\n")
            except LiveSourceError as error:
                body = json.dumps({"error": str(error)}).encode("utf-8")
                self.respond(503, "application/json; charset=utf-8", body)
            except (BrokenPipeError, ConnectionResetError):
                return
            except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError):
                self.respond(503, "text/plain", b"Studio snapshot or board is unavailable.\n")

        def screenshot(self, ident):
            if SCREENSHOT_ID.fullmatch(ident):
                entry = read_gallery(gallery_manifest(args)).images.get(ident)
                if entry is not None:
                    try:
                        body = entry.read()
                    except (OSError, ValueError):
                        pass
                    else:
                        self.respond(200, entry.mime, body, same_origin=True)
                        return
            self.respond(404, "text/plain", b"Not found.\n")

        def respond(self, status, content_type, body, *, same_origin=False):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if same_origin:
                self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        print(url, flush=True)
        if on_ready is not None:
            on_ready(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def main(argv=None, *, on_ready=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    view = commands.add_parser("serve", help="Serve the board and its read-only snapshot on loopback")
    check_in = commands.add_parser("check-in", help="Record a worker status in the Git-local Studio database")
    for command in (view, check_in):
        command.add_argument("--repo", default=Path("."), type=Path, help="Git worktree root (default: current directory)")
        command.add_argument("--run", required=command is check_in, type=identifier(RUN_SLUG, "use a lowercase run slug"))
    view.add_argument("--port", type=int, default=8765)
    view.add_argument("--feature-name", type=feature_name, help="Human-readable dashboard title")
    view.add_argument("--paused", action="store_true", help="Show this Engine run as paused without changing its state")
    view.add_argument("--issues", type=Path, help="Opt-in local issue export")
    view.add_argument("--state", type=Path, help="Opt-in local Engine state document")
    view.add_argument("--brief-context", type=Path, help="Opt-in local owner brief context")
    view.add_argument("--proofs", type=Path, help="Opt-in local proof feed")
    view.add_argument("--gallery", type=Path, help="Local screenshot manifest; a run can discover its own gallery")
    view.add_argument("--pickup", type=Path, help="Saved Engine Ledger JSON from --explain-pickup --json with matching run scope")
    scope = view.add_mutually_exclusive_group()
    codex_id = identifier(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", "use a lowercase UUID")
    scope.add_argument("--codex-root", type=codex_id, help="Read local Codex metadata for this root thread")
    scope.add_argument("--codex-project", type=codex_id, help="Read local Codex metadata for this exact project")
    scope.add_argument("--codex-pc", action="store_true", help="Read recent local Codex metadata across this PC")
    view.add_argument("--codex-assignments", type=Path, help="Opt-in agent department and role mapping")
    view.add_argument("--codex-home", type=Path, help="Use an explicit Codex directory instead of the current user's home")
    check_in.add_argument("--worker", required=True, type=identifier(
        r"[a-z0-9][a-z0-9-]{0,31}", "use a lowercase worker handle of 1–32 characters",
    ))
    check_in.add_argument("--role", required=True, type=named_value(ROLES), help=", ".join(ROLES))
    check_in.add_argument("--department", required=True, type=identifier(
        r"[A-Za-z][A-Za-z0-9 &+/-]{0,31}", "use a department name from .engine/departments.yaml",
    ), help="A department from the repo's .engine/departments.yaml (default: " + ", ".join(DEPARTMENTS) + ")")
    check_in.add_argument("--status", required=True, type=named_value(STATUSES), help=", ".join(STATUSES))
    check_in.add_argument("--issue", default=None, type=identifier(
        ISSUE_REFERENCE.pattern, "use an issue such as DEMO-42 or #42",
    ))
    args = parser.parse_args(argv)
    if args.command == "serve":
        if not 0 <= args.port <= 65535:
            parser.error("--port must be between 0 and 65535")
        codex_scope = args.codex_pc or args.codex_root or args.codex_project
        if args.paused and codex_scope:
            parser.error("--paused is a run-only view and cannot be combined with a Codex scope")
        if (args.issues or args.state or args.pickup or args.brief_context) and codex_scope and not args.run:
            parser.error("--issues, --state, --pickup and --brief-context require --run")
        if (args.codex_home or args.codex_assignments) and not codex_scope:
            parser.error("--codex-home and --codex-assignments require an explicit Codex scope")
    try:
        args.repo = args.repo.resolve(strict=True)
        common = git_common_dir(args.repo)
        if args.command == "serve" and not (args.run or codex_scope):
            runs = discover_runs(args.repo)
            if not runs:
                parser.error("no valid Engine run manifests in .engine/runs; select an explicit Codex scope")
            if len(runs) > 1:
                parser.error("multiple Engine runs found; choose --run from: " + ", ".join(runs))
            args.run = runs[0]
        database = None
        if args.run is not None:
            read_run(args.repo, args.run)
            database = run_storage(common, args.run)
        if args.command == "check-in":
            names = {row["name"].casefold(): row["name"] for row in load_departments(args.repo)}
            if args.department.casefold() not in names:
                parser.error("--department: choose from " + ", ".join(names.values()))
            args.department = names[args.department.casefold()]
        if args.command == "serve":
            serve(args, database, on_ready=on_ready)
        else:
            record_check_in(database, args.worker, args.role, args.department, args.status, args.issue or "")
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError):
        parser.exit(1, "Studio could not open the local repository, database, or server.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
