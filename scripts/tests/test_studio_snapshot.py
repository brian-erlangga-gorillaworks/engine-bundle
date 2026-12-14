"""Tests for the offline Studio exporter. Run: python -m unittest discover -s scripts/tests."""
from contextlib import redirect_stderr
from datetime import datetime, timezone
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine_studio_snapshot import build_snapshot, main  # noqa: E402


LINEAR = "https://linear.app"
GITHUB = "https://github.com"
PROJECT = f"{LINEAR}/example/project/the-feature"
ISSUE_URL = f"{LINEAR}/example/issue"
REVIEWER_ADDRESS = "reviewer" + "@" + "example.invalid"

RUN_YAML = f"""engine:
  version: v1.15.0
feature:
  slug: feature-example
linear:
  project: {PROJECT}
repos:
  - url: {GITHUB}/Example/Attached
    feature_branch: feature/example
    primary: true
overrides:
  flow:
    stall_minutes: 30
"""
STATE = f"""# Engine state: feature-example
**Run:** feature/example · updated 2026-12-13T11:51:00Z
## Workers
| Title | Role | Ticket | Platform | Link | State | Tokens |
|---|---|---|---|---|---|---|
| Builder DEMO-1 | Builder | DEMO-1 | codex | https://threads.example.invalid/thread-private | running, last report 2026-12-13T11:00:00Z | 300 |
| Builder DEMO-1 | Builder | DEMO-1 | codex | https://threads.example.invalid/other-thread | running, last report 2026-12-13T11:55:00Z | unknown |
| {REVIEWER_ADDRESS} | Verifier | DEMO-2 | codex | | ended | unknown |
| QA DEMO-3 | QA | DEMO-3 | codex | | running | unknown |

## In flight
| Ticket | Next step, owner |
|---|---|
| DEMO-1 | waiting: private context |

## Dispatch lines
| Ticket | Role | Line | At (UTC, ISO-8601) |
|---|---|---|---|
| DEMO-1 | Builder | do not export this dispatch | 2026-12-13T10:15:00+00:00 |
| DEMO-2 | Verifier | do not export future events | 2026-12-14T00:00:00Z |
"""
NOW = datetime(2026, 12, 13, 12, tzinfo=timezone.utc)


class StudioSnapshotTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / "worktree"
        self.run_yaml = self.repo / ".engine" / "runs" / "feature-example" / "run.yaml"
        self.run_yaml.parent.mkdir(parents=True)
        self.run_yaml.write_text(RUN_YAML, encoding="utf-8")
        (self.repo / ".engine" / "config.yaml").write_text("flow: {stall_minutes: 90}\n", encoding="utf-8")
        self.state = self.root / "saved-state.md"
        self.state.write_text(STATE, encoding="utf-8")
        self.issues = self.root / "saved-issues.json"
        self.issues.write_text(json.dumps({"nodes": [
            {"identifier": "DEMO-1", "title": "An example issue", "status": "In Review",
             "labels": ["department:QA"], "department": "Frontend", "assignee": {"displayName": "Fixture Reviewer"},
             "url": f"{ISSUE_URL}/DEMO-1", "updatedAt": "2026-12-13T10:17:03Z",
             "description": "private body", "comments": ["private comments"]},
            {"id": "DEMO-2", "title": f"Contact {REVIEWER_ADDRESS}", "state": {"name": "Done"},
             "labels": {"nodes": [{"name": "department:QA"}]}, "url": f"{ISSUE_URL}/DEMO-2?token=private"},
        ], "pageInfo": {"hasNextPage": False}}), encoding="utf-8")
        self.output = self.root / "snapshot.json"
        self.args = ["--repo", str(self.repo), "--run", "feature-example", "--output", str(self.output)]

    def test_snapshot_allowlist_preserves_scope_and_uncertainty(self):
        snapshot = build_snapshot(self.repo, "feature-example", issues=self.issues, state=self.state, now=NOW)
        self.assertEqual(set(snapshot), {"repo", "feature", "asOf", "departments", "workers", "items", "events", "evidence"})
        self.assertEqual((snapshot["repo"], snapshot["feature"], snapshot["asOf"]),
                         ("Example/Attached", "feature-example", "2026-12-13T12:00:00Z"))
        first, second = snapshot["items"]
        self.assertEqual(first, {"id": "DEMO-1", "title": "An example issue", "department": "Frontend",
                                 "owner": "Fixture Reviewer", "status": "In Review",
                                 "url": f"{ISSUE_URL}/DEMO-1"})
        self.assertEqual((second["title"], second["department"], second["owner"], second["url"]),
                         ("DEMO-2", "QA", "Unassigned", ""))
        workers = snapshot["workers"]
        self.assertEqual([worker["status"] for worker in workers], ["stale", "running", "ended", "unknown"])
        self.assertEqual([worker["department"] for worker in workers], ["Frontend", "Frontend", "QA", "Unassigned"])
        self.assertEqual(len({worker["id"] for worker in workers}), 4)
        self.assertIsNone(workers[3]["updatedAt"])
        self.assertEqual([event["title"] for event in snapshot["events"]], ["Issue updated", "Dispatched Builder"])
        evidence = {item["label"]: item["value"] for item in snapshot["evidence"]}
        self.assertIn("Unverified", evidence["Issue project scope"])
        self.assertIn("Unknown", evidence["Issue export captured"])
        self.assertEqual(evidence["Saved state updated"], "2026-12-13T11:51:00Z")
        exported = json.dumps(snapshot)
        for private in (REVIEWER_ADDRESS, "private body", "private comments", "thread-private",
                        "private context", "do not export", "token=private"):
            self.assertNotIn(private, exported)

    def test_repo_only_and_state_only_are_explicit(self):
        self.assertEqual(main(self.args), 0)
        snapshot = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual((snapshot["workers"], snapshot["items"], snapshot["events"]), ([], [], []))
        self.assertTrue(any("Unavailable" in data["value"] for data in snapshot["evidence"]))
        state_only = build_snapshot(self.repo, "feature-example", state=self.state, now=NOW)
        self.assertEqual([(item["id"], item["status"]) for item in state_only["items"]], [("DEMO-1", "Waiting")])

    def test_project_binding_and_capture_time(self):
        envelope = {
            "project": {"url": PROJECT, "id": "abc-project-id"},
            "capturedAt": "2026-12-13 11:35:00 UTC",
            "issues": [{"id": "DEMO-1", "projectId": "abc-project-id", "labels": ["UI", "Tests"]}],
        }
        self.issues.write_text(json.dumps(envelope), encoding="utf-8")
        snapshot = build_snapshot(self.repo, "feature-example", issues=self.issues, now=NOW)
        evidence = {item["label"]: item["value"] for item in snapshot["evidence"]}
        self.assertEqual(snapshot["items"][0]["department"], "Unassigned")
        self.assertEqual(evidence["Issue project scope"], "Verified against the saved issue-list project")
        self.assertEqual(evidence["Issue export captured"], "2026-12-13T11:35:00Z")
        self.assertEqual(snapshot["asOf"], "2026-12-13T12:00:00Z")

        envelope["issues"][0]["projectId"] = "other-project-id"
        self.issues.write_text(json.dumps(envelope), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "saved issue row project"):
            build_snapshot(self.repo, "feature-example", issues=self.issues, now=NOW)

        envelope["project"]["url"] = f"{LINEAR}/other/project/the-feature"
        self.issues.write_text(json.dumps(envelope), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "saved issue list project"):
            build_snapshot(self.repo, "feature-example", issues=self.issues, now=NOW)

    def test_linked_worker_id_survives_same_title_row_removal(self):
        full = build_snapshot(self.repo, "feature-example", state=self.state, now=NOW)
        remaining = "\n".join(line for line in STATE.splitlines() if "thread-private" not in line)
        self.state.write_text(remaining, encoding="utf-8")
        partial = build_snapshot(self.repo, "feature-example", state=self.state, now=NOW)
        self.assertEqual(full["workers"][1]["id"], partial["workers"][0]["id"])
        self.assertNotEqual(full["workers"][0]["id"], partial["workers"][0]["id"])

        self.state.write_text(STATE.replace("other-thread", "thread-private"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "repeats the same worker link"):
            build_snapshot(self.repo, "feature-example", state=self.state, now=NOW)

    def test_bad_or_missing_inputs_leave_prior_output_intact(self):
        self.output.write_text("previous output", encoding="utf-8")
        cases = [
            (["--issues", str(self.root / "missing.json")], "saved issues JSON"),
            (["--state", str(self.root / "missing.md")], "saved state document"),
            (["--run", "../feature-example"], "run slug"),
            (["--run", "missing"], "cannot read the selected"),
        ]
        for extra, message in cases:
            with self.subTest(extra=extra), redirect_stderr(StringIO()) as stderr:
                self.assertEqual(main(self.args + extra), 2)
                self.assertIn(message, stderr.getvalue())
                self.assertEqual(self.output.read_text(encoding="utf-8"), "previous output")
        for content, message in [
            ('{"nodes":[],"hasNextPage":true}', "incomplete"),
            ('["bad row"]', "list of issue objects"),
            ('[{"identifier":"DEMO-1"},{"identifier":"DEMO-1"}]', "duplicate"),
        ]:
            self.issues.write_text(content, encoding="utf-8")
            with self.subTest(content=content), redirect_stderr(StringIO()) as stderr:
                self.assertEqual(main(self.args + ["--issues", str(self.issues)]), 2)
                self.assertIn(message, stderr.getvalue())

    def test_wrong_run_and_malformed_state(self):
        self.state.write_text("# Engine state: other\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "selected Engine run"):
            build_snapshot(self.repo, "feature-example", state=self.state, now=NOW)
        self.state.write_text(STATE.replace("| Role | Ticket |", "| Wrong | Ticket |", 1), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "unexpected Workers columns"):
            build_snapshot(self.repo, "feature-example", state=self.state, now=NOW)


if __name__ == "__main__":
    unittest.main()
