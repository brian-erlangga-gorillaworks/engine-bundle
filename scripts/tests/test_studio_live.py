"""Exercise the Studio board and explicit local check-ins through their actual CLI."""
from __future__ import annotations

from argparse import Namespace
from datetime import datetime, timedelta, timezone
import json
import sqlite3
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener


SCRIPT = Path(__file__).resolve().parents[1] / "engine_studio_live.py"
sys.path.insert(0, str(SCRIPT.parent))

import engine_studio_live as live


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
                    with opener.open(f"{origin}/studio-loops.js", timeout=10) as loop_script:
                        self.assertEqual(loop_script.headers["Content-Type"], "text/javascript; charset=utf-8")
                        self.assertTrue(loop_script.read())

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
                    self.assertEqual(initial["loops"], [])
                    self.assertEqual(initial["displayName"], "Studio Demo")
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

                    subprocess.run(self.check_in(linked, "studio-demo", "worker-one", "active", "#44"),
                                   check=True, capture_output=True, timeout=15)
                    seen = snapshot()
                    self.assertEqual(seen["items"], initial["items"])
                    self.assertEqual(seen["evidence"], initial["evidence"])
                    worker = next(worker for worker in seen["workers"] if worker["id"] == "local-worker:worker-one")
                    self.assertEqual((worker["role"], worker["department"], worker["status"], worker["issue"]),
                                     ("builder", "Backend", "active", "#44"))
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
                    check_in_events = [
                        event for event in current["events"] if event["issue"] in {"#44", "DEMO-42"}
                    ]
                    self.assertEqual({(event["issue"], event["title"]) for event in check_in_events}, {
                        ("#44", "worker-one checked in as active"),
                        ("DEMO-42", "worker-one checked in as done"),
                        ("DEMO-42", "worker-two checked in as active"),
                    })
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


    def test_read_only_codex_scopes_without_an_engine_run(self):
        root = "00000000-0000-0000-0000-000000000001"
        child = "00000000-0000-0000-0000-000000000002"
        sibling = "00000000-0000-0000-0000-000000000003"
        project = "00000000-0000-0000-0000-000000000004"
        missing = "00000000-0000-0000-0000-000000000005"
        old = "00000000-0000-0000-0000-000000000006"
        standalone = "00000000-0000-0000-0000-000000000007"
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
                    (old, "root", "model-test", now - 7200, 0, None),
                    (standalone, "root", "model-test", now, 0, None),
                ])
                db.execute("INSERT INTO thread_spawn_edges VALUES (?, ?)", (root, child))
            db.close()
            history = home / "thread_history_1.sqlite"
            with sqlite3.connect(history) as db:
                db.execute("CREATE TABLE thread_turns (thread_id TEXT, turn_id TEXT, rollout_ordinal INTEGER,"
                           " status TEXT, started_at INTEGER, completed_at INTEGER)")
                db.executemany("INSERT INTO thread_turns VALUES (?, ?, ?, ?, ?, ?)", [
                    (child, "sample-turn", 1, "inProgress", now - 2, None),
                    (standalone, "separate-turn", 1, "completed", now - 130, now - 110),
                    (old, "old-turn", 1, "completed", now - 7260, now - 7200),
                ])
            db.close()
            assignment = home / "assignments.json"
            assignment.write_text(json.dumps({"version": 1, "assignments": {child: {
                "alias": "Studio verifier", "role": "Verifier", "department": "Frontend",
            }}}), encoding="utf-8")
            before = state.read_bytes(), history.read_bytes()
            opener = build_opener(ProxyHandler({}))
            clash = subprocess.run(
                [sys.executable, "-B", str(SCRIPT), "serve", "--repo", str(repo),
                 "--codex-pc", "--codex-root", root],
                capture_output=True, timeout=15,
            )
            self.assertEqual(clash.returncode, 2)
            for flag, selection, scope_key, workers in (
                ("--codex-root", root, "rootThreadId", 2),
                ("--codex-project", project, "projectId", 3),
                ("--codex-pc", None, None, 2),
                ("--codex-root", missing, "rootThreadId", None),
            ):
                with self.subTest(scope=flag, expected=workers):
                    command = [sys.executable, "-B", str(SCRIPT), "serve", "--repo", str(repo), "--port", "0",
                               flag]
                    if selection is not None:
                        command.append(selection)
                    command.extend(("--codex-home", str(home), "--codex-assignments", str(assignment)))
                    if flag == "--codex-project":
                        command.extend(("--feature-name", "Feature Studio HQ · Engine upgrade"))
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
                            expected_title = "Feature Studio HQ · Engine upgrade" if flag == "--codex-project" else "Studio Dev"
                            self.assertEqual(payload["displayName"], expected_title)
                            self.assertEqual(payload["feature"], expected_title if flag == "--codex-project" else "Feature not linked")
                            if scope_key is not None:
                                self.assertEqual(payload["pc"][scope_key], selection)
                            else:
                                self.assertEqual(payload["pc"]["scope"], "whole PC")
                                self.assertEqual(payload["pc"]["recentWindowMinutes"], 60)
                                self.assertEqual(payload["pc"]["discoveredCount"], 2)
                                self.assertFalse(payload["pc"]["truncated"])
                                self.assertNotIn("rootThreadId", payload["pc"])
                                self.assertNotIn("projectId", payload["pc"])
                            self.assertEqual(payload["pc"]["workerCount"], workers)
                            self.assertEqual(payload["pc"]["activeCount"], 1)
                            self.assertEqual(payload["proofs"], [])
                            self.assertEqual(payload["items"], [])
                            verifier = next(worker for worker in payload["workers"] if worker["name"] == "Studio verifier")
                            self.assertEqual((verifier["department"], verifier["status"]), ("Frontend", "active"))
                            self.assertTrue(any(event["workerId"] == verifier["id"] for event in payload["events"]))
                            self.assertEqual(len(payload["loops"]), 1)
                            loop = payload["loops"][0]
                            self.assertTrue(loop["active"])
                            self.assertIsNone(loop["issue"])
                            self.assertEqual([seat["id"] for seat in loop["seats"] if seat["active"]], [verifier["id"]])
                        finally:
                            server.terminate()
                            server.wait(timeout=10)
            self.assertEqual((state.read_bytes(), history.read_bytes()), before)
            self.assertFalse((repo / ".git" / "engine-studio").exists())


    def test_combined_scope_keeps_only_native_workers_and_preserves_history(self):
        at = "2026-01-01T00:00:00Z"
        item = {"id": "DEMO-42"}
        saved_event = {"at": at, "title": "Dispatched builder"}
        local_event = {"at": at, "title": "builder checked in as active"}
        native_event = {"at": at, "title": "builder turn started"}
        native = {"id": "native-builder", "name": "builder", "status": "active"}
        exported = {"repo": "Demo/Fixture", "workers": [{"id": "saved-builder", "name": "builder"}], "items": [item],
                    "events": [saved_event], "evidence": []}
        local = [{"id": "local-worker:builder", "name": "builder"}]
        pc = {"workers": [native], "events": [native_event], "evidence": [], "pc": {"workerCount": 1}}
        args = Namespace(repo=Path("fixture"), run="studio-demo", issues=None, state=None, pickup=None, feature_name=None, paused=False,
                         proofs=Path("proofs.json"), codex_root="selected", codex_project=None, codex_pc=False,
                         codex_home=None, codex_assignments=None)
        proof = {"issue": "DEMO-42", "status": "proven"}
        with (patch.object(live, "read_overlay", return_value=(local, [local_event])),
              patch.object(live, "read_run", return_value=({"feature": {}}, {}, 45)),
              patch.object(live, "build_snapshot", return_value=exported),
              patch("engine_studio_pc.read_pc_snapshot", return_value=pc),
              patch("engine_studio_proofs.load_proofs", return_value=[proof])):
            snapshot = live.live_snapshot(args, Path("reports.sqlite3"))
        self.assertEqual(snapshot["workers"], [native])
        self.assertEqual(snapshot["loops"], [])
        self.assertEqual(snapshot["events"], [saved_event, local_event, native_event])
        self.assertEqual(snapshot["items"], [item])
        self.assertEqual(snapshot["proofs"], [proof])


    def test_pickup_projects_actual_ledger_report_and_rejects_wrong_run(self):
        capture = "2026-01-01T00:00:00Z"
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            self.git(repo, "init", "--quiet")
            manifest = repo / ".engine" / "runs" / "studio-demo" / "run.yaml"
            manifest.parent.mkdir(parents=True)
            config = repo / ".engine" / "config.yaml"
            config.write_text("flow: {max_parallel_tickets: 2}\n", encoding="utf-8")
            manifest.write_text(
                "feature:\n  slug: studio-demo\nrepos:\n  - primary: true\n"
                "    url: https://github." "com/demo-owner/demo-repo\n    feature_branch: feature/studio-demo\n",
                encoding="utf-8",
            )
            issues = repo / "issues.json"
            issues.write_text(json.dumps([{
                "identifier": "DEMO-42", "status": "Todo", "labels": ["agent-ready"],
                "projectMilestone": {"name": "Example milestone"},
            }]), encoding="utf-8")
            state = repo / "state.md"
            state.write_text(
                "# Engine state: studio-demo\n\n**Phase:** build\n\n## In flight\n\n"
                "| Ticket | Builder | Verifier | Branch | Last sha | Round | Open red / amber | Next step, owner |\n"
                "|---|---|---|---|---|---|---|---|\n",
                encoding="utf-8",
            )
            ledger = subprocess.run(
                [sys.executable, "-B", str(SCRIPT.with_name("engine_ledger.py")),
                 "--run", str(manifest), "--issues", str(issues), "--state", str(state),
                 "--now", capture, "--slots-only", "--explain-pickup", "--json"],
                capture_output=True, timeout=15,
            )
            self.assertIn(ledger.returncode, (0, 1), ledger.stderr.decode())
            payload = json.loads(ledger.stdout)
            self.assertEqual(payload["pickup"]["ranked"][0]["id"], "DEMO-42")
            payload["findings"] = ["opaque-ledger-note"]
            payload["pickup"]["ranked"][0]["opaque"] = "opaque-rank-note"
            payload["pickup"]["ranked"][0]["recordedReason"] = "password: private-fixture-value"
            pickup = repo / "pickup.json"
            pickup.write_text(json.dumps(payload), encoding="utf-8")
            opener = build_opener(ProxyHandler({}))
            command = self.cli("serve", repo, "studio-demo", "--port", "0", "--pickup", str(pickup))
            with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  text=True) as server:
                try:
                    assert server.stdout is not None
                    origin = server.stdout.readline().strip()
                    self.assertRegex(origin, r"^http://127\.0\.0\.1:\d+$")
                    endpoint = f"{origin}/api/snapshot"
                    with opener.open(endpoint, timeout=10) as response:
                        raw = response.read()
                    self.assertNotIn(b"opaque-", raw)
                    self.assertNotIn(b"private-fixture-value", raw)
                    section = json.loads(raw)["pickup"]
                    self.assertEqual((section["source"], section["run"], section["capturedAt"]),
                                     ("saved-engine-ledger", "studio-demo", capture))
                    self.assertEqual((section["ranked"][0]["id"], section["ranked"][0]["rank"]),
                                     ("DEMO-42", 1))
                    self.assertIsNone(section["ranked"][0]["recordedReason"])
                    for key, wrong in (("feature", "other-run"), ("repo", "other-org/other-repo"),
                                       ("branch", "feature/other-run")):
                        with self.subTest(scope_key=key):
                            wrong_scope = dict(payload["pickup"]["scope"], **{key: wrong})
                            pickup.write_text(json.dumps(dict(payload, pickup=dict(payload["pickup"], scope=wrong_scope))),
                                              encoding="utf-8")
                            with self.assertRaises(HTTPError) as failure:
                                opener.open(endpoint, timeout=10)
                            with failure.exception as unavailable:
                                self.assertEqual(unavailable.code, 503)
                                self.assertIn("does not match this Engine run", json.load(unavailable)["error"])
                finally:
                    server.terminate()
                    server.wait(timeout=10)


    def test_paused_run_autoselects_single_manifest_and_preserves_history(self):
        opener = build_opener(ProxyHandler({}))
        at = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            self.git(repo, "init", "--quiet")
            command = [sys.executable, "-B", str(SCRIPT), "serve", "--port", "0", "--paused"]
            no_run = subprocess.run(command, cwd=repo, capture_output=True, timeout=15)
            self.assertEqual(no_run.returncode, 2)
            self.assertIn(b"no valid Engine run manifests", no_run.stderr)
            conflict = subprocess.run([*command, "--codex-pc"], cwd=repo, capture_output=True, timeout=15)
            self.assertEqual(conflict.returncode, 2)
            self.assertIn(b"--paused is a run-only view", conflict.stderr)

            runs = repo / ".engine" / "runs"
            manifest = runs / "studio-demo" / "run.yaml"
            invalid = runs / "invalid" / "run.yaml"
            manifest.parent.mkdir(parents=True)
            invalid.parent.mkdir()
            document = ("feature:\n  slug: studio-demo\n  name: Product name\n  label: Fallback name\nrepos:\n"
                        "  - primary: true\n    feature_branch: feature/studio-demo\n")
            manifest.write_text(document, encoding="utf-8")
            invalid.write_text(document, encoding="utf-8")
            state = repo / "history.md"
            state.write_text(
                "# Engine state: studio-demo\n\n## Workers\n\n"
                "| Title | Role | Ticket | State |\n|---|---|---|---|\n"
                f"| Previous report | Builder | DEMO-42 | running, last report {at} |\n\n"
                "## In flight\n\n| Ticket | Builder | Verifier | Last sha | Round | Open red / amber | Next step, owner |\n"
                "|---|---|---|---|---|---|---|\n"
                "| DEMO-42 | previous-builder | previous-verifier | 1d906a65a7 | 2 | 1 red / 2 amber | waiting: owner |\n\n"
                "## Dispatch lines\n\n| Ticket | Role | At |\n|---|---|---|\n"
                f"| DEMO-42 | Builder | {at} |\n",
                encoding="utf-8",
            )
            proofs = repo / "proofs.json"
            proof = {"title": "Prior UI proof", "kind": "ui-workflow", "issue": "DEMO-42",
                     "revision": "1d906a65a7", "status": "proven"}
            proofs.write_text(json.dumps([proof]), encoding="utf-8")
            subprocess.run(self.check_in(repo, "studio-demo", "previous-builder", "active"),
                           check=True, capture_output=True, timeout=15)
            private = repo / ".git" / "engine-studio" / "run-studio-demo.sqlite3"
            before = private.read_bytes()
            with subprocess.Popen(
                [*command, "--state", str(state), "--proofs", str(proofs)],
                cwd=repo, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            ) as server:
                try:
                    assert server.stdout is not None
                    origin = server.stdout.readline().strip()
                    self.assertRegex(origin, r"^http://127\.0\.0\.1:\d+$")
                    endpoint = f"{origin}/api/snapshot"
                    with opener.open(endpoint, timeout=10) as response:
                        snapshot = json.load(response)
                    self.assertEqual(snapshot["runState"], "paused")
                    self.assertEqual(snapshot["feature"], "studio-demo")
                    self.assertEqual(snapshot["displayName"], "Product name")
                    self.assertEqual(snapshot["workers"], [])
                    self.assertEqual(len(snapshot["loops"]), 1)
                    loop = snapshot["loops"][0]
                    self.assertEqual((loop["issue"], loop["round"], loop["sha"], loop["reds"], loop["ambers"]),
                                     ("DEMO-42", 2, "1d906a65a7", 1, 2))
                    self.assertFalse(loop["active"])
                    self.assertFalse(any(seat["active"] for seat in loop["seats"]))
                    self.assertEqual([item["id"] for item in snapshot["items"]], ["DEMO-42"])
                    self.assertEqual(snapshot["proofs"], [dict(proof, url=None)])
                    self.assertEqual({event["title"] for event in snapshot["events"]},
                                     {"Dispatched Builder", "previous-builder checked in as active"})
                    tally = next(entry["value"] for entry in snapshot["evidence"]
                                 if entry["label"] == "Historical worker records")
                    self.assertEqual(tally, "Saved reports: 1. Local check-ins: 1.")
                    manifest.write_text(document.replace("  name: Product name\n", ""), encoding="utf-8")
                    with opener.open(endpoint, timeout=10) as response:
                        self.assertEqual(json.load(response)["displayName"], "Fallback name")
                    self.assertEqual(private.read_bytes(), before)
                finally:
                    server.terminate()
                    server.wait(timeout=10)
            second = runs / "other-run" / "run.yaml"
            second.parent.mkdir()
            second.write_text(document.replace("studio-demo", "other-run"), encoding="utf-8")
            ambiguous = subprocess.run(command, cwd=repo, capture_output=True, timeout=15)
            self.assertEqual(ambiguous.returncode, 2)
            self.assertIn(b"choose --run from: other-run, studio-demo", ambiguous.stderr)


if __name__ == "__main__":
    unittest.main()
