"""Exercise the Studio board and explicit local check-ins through their actual CLI."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import sqlite3
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener


SCRIPT = Path(__file__).resolve().parents[1] / "engine_studio_live.py"


class StudioLiveTest(unittest.TestCase):
    def git(self, repo, *args):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, timeout=15)

    def cli(self, command, repo, run, *args):
        return [sys.executable, "-B", str(SCRIPT), command, "--repo", str(repo), "--run", run, *args]

    def check_in(self, repo, run, worker, status, issue="DEMO-42"):
        return self.cli("check-in", repo, run, "--worker", worker, "--role", "builder",
                        "--department", "Backend", "--status", status, "--issue", issue)

    def test_board_refreshes_after_local_check_ins_from_another_worktree(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp) / "target"
            repo.mkdir()
            self.git(repo, "init", "--quiet", "--initial-branch=main")
            run_path = repo / ".engine" / "runs" / "studio-demo" / "run.yaml"
            run_path.parent.mkdir(parents=True)
            run_path.write_text(
                "feature:\n  slug: studio-demo\nrepos:\n  - primary: true\n"
                "    feature_branch: feature/studio-demo\noverrides:\n  flow:\n    stall_minutes: 1\n",
                encoding="utf-8",
            )
            other_run = run_path.parent.parent / "other-run" / "run.yaml"
            other_run.parent.mkdir()
            other_run.write_text(run_path.read_text(encoding="utf-8").replace("studio-demo", "other-run"),
                                 encoding="utf-8")
            self.git(repo, "add", ".engine")
            self.git(repo, "-c", "user.name=Studio Test", "-c", "user.email=studio@localhost",
                     "-c", "commit.gpgsign=false", "commit", "--allow-empty", "--quiet", "-m", "initial")
            linked = Path(temp) / "linked"
            self.git(repo, "worktree", "add", "--quiet", "--detach", str(linked))
            private = repo / ".git" / "engine-studio"
            opener = build_opener(ProxyHandler({}))
            proofs = Path(temp) / "proofs.json"
            proof = {"title": "UI test receipt", "kind": "ui-workflow", "issue": "DEMO-42",
                     "revision": "1d906a65a7", "status": "proven"}
            proofs.write_text(json.dumps([proof]), encoding="utf-8")
            with subprocess.Popen(
                self.cli("serve", repo, "studio-demo", "--proofs", str(proofs), "--port", "0"),
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            ) as server:
                try:
                    assert server.stdout is not None
                    origin = server.stdout.readline().strip()
                    self.assertRegex(origin, r"^http://127\.0\.0\.1:\d+$")
                    with opener.open(origin, timeout=10) as board:
                        self.assertEqual(board.headers["Content-Type"], "text/html; charset=utf-8")
                        html = board.read()
                        self.assertIn(b"Studio", html)
                    with opener.open(f"{origin}/?demo=1", timeout=10) as demo:
                        self.assertEqual(demo.read(), html)
                    with opener.open(f"{origin}/studio.css", timeout=10) as stylesheet:
                        self.assertEqual(stylesheet.headers["Content-Type"], "text/css; charset=utf-8")
                        self.assertIn(b"{", stylesheet.read())
                    with opener.open(f"{origin}/studio.js", timeout=10) as script:
                        self.assertEqual(script.headers["Content-Type"], "text/javascript; charset=utf-8")
                        self.assertIn(b"/api/snapshot", script.read())

                    def snapshot():
                        with opener.open(f"{origin}/api/snapshot", timeout=10) as response:
                            self.assertEqual(response.headers["Cache-Control"], "no-store")
                            return json.load(response)

                    with self.assertRaises(HTTPError) as refused:
                        opener.open(Request(f"{origin}/api/snapshot", headers={"Host": "unrelated.invalid"}), timeout=10)
                    self.assertEqual(refused.exception.code, 400)
                    refused.exception.close()
                    self.assertFalse(private.exists())
                    initial = snapshot()
                    self.assertEqual(initial["repo"], "target")
                    self.assertEqual(initial["feature"], "studio-demo")
                    self.assertIn({"label": "Feature branch", "value": "feature/studio-demo"}, initial["evidence"])
                    self.assertEqual(initial["proofs"], [dict(proof, url=None)])
                    self.assertIn("asOf", initial)
                    self.assertNotIn("local-worker:worker-one", {worker["id"] for worker in initial["workers"]})
                    self.assertFalse(private.exists())

                    invalid = subprocess.run(
                        self.check_in(linked, "studio-demo", "worker-one", "active", "free text"),
                        capture_output=True, timeout=15,
                    )
                    self.assertEqual(invalid.returncode, 2)
                    undeclared = subprocess.run(
                        self.check_in(linked, "undeclared-run", "worker-one", "active"),
                        capture_output=True, timeout=15,
                    )
                    self.assertEqual(undeclared.returncode, 1)
                    nested = subprocess.run(
                        self.check_in(repo / ".engine", "studio-demo", "worker-one", "active"),
                        capture_output=True, timeout=15,
                    )
                    self.assertEqual(nested.returncode, 1)
                    self.assertFalse(private.exists())

                    subprocess.run(self.check_in(linked, "studio-demo", "worker-one", "active"),
                                   check=True, capture_output=True, timeout=15)
                    seen = snapshot()
                    self.assertEqual(seen["items"], initial["items"])
                    self.assertEqual(seen["evidence"], initial["evidence"])
                    worker = next(worker for worker in seen["workers"] if worker["id"] == "local-worker:worker-one")
                    self.assertEqual((worker["role"], worker["department"], worker["status"], worker["issue"]),
                                     ("builder", "Backend", "active", "DEMO-42"))
                    self.assertRegex(worker["updatedAt"], r"T.*Z$")

                    with subprocess.Popen(self.check_in(linked, "studio-demo", "worker-one", "done")) as first:
                        with subprocess.Popen(self.check_in(repo, "studio-demo", "worker-two", "active")) as second:
                            self.assertEqual(first.wait(timeout=15), 0)
                            self.assertEqual(second.wait(timeout=15), 0)
                    subprocess.run(self.check_in(repo, "other-run", "other-worker", "active"),
                                   check=True, capture_output=True, timeout=15)
                    current = snapshot()
                    workers = {worker["id"]: worker for worker in current["workers"]}
                    self.assertEqual(workers["local-worker:worker-one"]["status"], "done")
                    self.assertEqual(workers["local-worker:worker-two"]["status"], "active")
                    self.assertNotIn("local-worker:other-worker", workers)
                    titles = {item["title"] for item in current["events"] if item["issue"] == "DEMO-42"}
                    self.assertEqual(titles, {"worker-one checked in as active", "worker-one checked in as done",
                                              "worker-two checked in as active"})
                    check_in_events = [event for event in current["events"] if event["issue"] == "DEMO-42"]
                    self.assertTrue(all(event["role"] == "builder" and event["department"] == "Backend"
                                        for event in check_in_events))
                    database = private / "run-studio-demo.sqlite3"
                    stale_at = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat().replace("+00:00", "Z")
                    with sqlite3.connect(database) as connection:
                        connection.execute("UPDATE workers SET updated_at = ? WHERE id = ?", (stale_at, "worker-two"))
                    connection.close()
                    before_poll = database.read_bytes()
                    stale = {worker["id"]: worker for worker in snapshot()["workers"]}
                    self.assertEqual(stale["local-worker:worker-two"]["status"], "offline")
                    self.assertEqual(stale["local-worker:worker-two"]["updatedAt"], stale_at)
                    self.assertEqual(database.read_bytes(), before_poll)
                    self.assertEqual(sorted(path.name for path in private.iterdir()),
                                     ["run-other-run.sqlite3", "run-studio-demo.sqlite3"])
                    proofs.write_text('{"invalid": "unknown-local-text"}', encoding="utf-8")
                    with self.assertRaises(HTTPError) as failure:
                        snapshot()
                    with failure.exception as unavailable:
                        self.assertEqual(unavailable.code, 503)
                        self.assertNotIn(b"unknown-local-text", unavailable.read())
                finally:
                    server.terminate()
                    server.wait(timeout=10)


    def test_read_only_codex_root_and_project_without_an_engine_run(self):
        root = "00000000-0000-0000-0000-000000000001"
        child = "00000000-0000-0000-0000-000000000002"
        sibling = "00000000-0000-0000-0000-000000000003"
        project = "00000000-0000-0000-0000-000000000004"
        missing = "00000000-0000-0000-0000-000000000005"
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            repo = home / "studio-dev"
            repo.mkdir()
            self.git(repo, "init", "--quiet")
            now = int(datetime.now(timezone.utc).timestamp())
            state = home / "state_5.sqlite"
            with sqlite3.connect(state) as db:
                db.execute("CREATE TABLE threads (id TEXT PRIMARY KEY, agent_path TEXT, model TEXT,"
                           " updated_at INTEGER, archived INTEGER, project_id TEXT)")
                db.execute("CREATE TABLE thread_spawn_edges (parent_thread_id TEXT, child_thread_id TEXT)")
                db.executemany("INSERT INTO threads VALUES (?, ?, ?, ?, ?, ?)", [
                    (root, "root", "model-test", now, 0, project),
                    (child, "root/builder", "model-test", now, 0, None),
                    (sibling, "root", "model-test", now, 0, project),
                ])
                db.execute("INSERT INTO thread_spawn_edges VALUES (?, ?)", (root, child))
            db.close()
            history = home / "thread_history_1.sqlite"
            with sqlite3.connect(history) as db:
                db.execute("CREATE TABLE thread_turns (thread_id TEXT, turn_id TEXT, rollout_ordinal INTEGER,"
                           " status TEXT, started_at INTEGER, completed_at INTEGER)")
                db.execute("INSERT INTO thread_turns VALUES (?, ?, ?, ?, ?, ?)",
                           (child, "sample-turn", 1, "inProgress", now - 2, None))
            db.close()
            assignment = home / "assignments.json"
            assignment.write_text(json.dumps({"version": 1, "assignments": {child: {
                "alias": "Studio builder", "role": "Builder", "department": "Frontend", "issue": "DEMO-42",
            }}}), encoding="utf-8")
            before = state.read_bytes(), history.read_bytes()
            opener = build_opener(ProxyHandler({}))
            for flag, selection, scope_key, workers in (
                ("--codex-root", root, "rootThreadId", 2),
                ("--codex-project", project, "projectId", 3),
                ("--codex-root", missing, "rootThreadId", None),
            ):
                with self.subTest(scope=flag, expected=workers):
                    command = [sys.executable, "-B", str(SCRIPT), "serve", "--repo", str(repo), "--port", "0",
                               flag, selection, "--codex-home", str(home), "--codex-assignments", str(assignment)]
                    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                          text=True) as server:
                        try:
                            assert server.stdout is not None
                            origin = server.stdout.readline().strip()
                            self.assertRegex(origin, r"^http://127\.0\.0\.1:\d+$")
                            endpoint = f"{origin}/api/snapshot"
                            if workers is None:
                                with self.assertRaises(HTTPError) as failure:
                                    opener.open(endpoint, timeout=10)
                                with failure.exception as unavailable:
                                    self.assertEqual(unavailable.code, 503)
                                    self.assertIn("not registered", json.load(unavailable)["error"])
                                continue
                            with opener.open(endpoint, timeout=10) as response:
                                payload = json.load(response)
                            self.assertEqual(payload["repo"], repo.name)
                            self.assertIn(selection, payload["feature"])
                            self.assertEqual(payload["pc"][scope_key], selection)
                            self.assertEqual(payload["pc"]["workerCount"], workers)
                            self.assertEqual(payload["pc"]["activeCount"], 1)
                            self.assertEqual(payload["proofs"], [])
                            self.assertEqual(payload["items"], [])
                            builder = next(worker for worker in payload["workers"] if worker["name"] == "Studio builder")
                            self.assertEqual((builder["department"], builder["status"]), ("Frontend", "active"))
                            self.assertTrue(any(event["issue"] == "DEMO-42" for event in payload["events"]))
                        finally:
                            server.terminate()
                            server.wait(timeout=10)
            self.assertEqual((state.read_bytes(), history.read_bytes()), before)
            self.assertFalse((repo / ".git" / "engine-studio").exists())


if __name__ == "__main__":
    unittest.main()
