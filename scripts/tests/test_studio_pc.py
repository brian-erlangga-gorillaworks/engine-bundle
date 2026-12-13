from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timezone


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine_studio_pc import CodexPcError, read_pc_snapshot


ROOT = "00000000-0000-0000-0000-000000000001"
CHILD = "00000000-0000-0000-0000-000000000002"
GRANDCHILD = "00000000-0000-0000-0000-000000000003"
UNRELATED = "00000000-0000-0000-0000-000000000004"
ARCHIVED = "00000000-0000-0000-0000-000000000005"
PEER = "00000000-0000-0000-0000-000000000006"
PROJECT = "00000000-0000-0000-0000-000000000101"
OTHER_PROJECT = "00000000-0000-0000-0000-000000000102"
NOW = datetime(2026, 1, 5, 12, tzinfo=timezone.utc)
EPOCH = int(NOW.timestamp())


def make_store(home: Path):
    state = home / "state_5.sqlite"
    history = home / "thread_history_1.sqlite"
    with closing(sqlite3.connect(state)) as conn, conn:
        conn.executescript("""
            CREATE TABLE threads (
                id TEXT PRIMARY KEY, agent_path TEXT, model TEXT, updated_at INTEGER,
                archived INTEGER, project_id TEXT, title TEXT
            );
            CREATE TABLE thread_spawn_edges (parent_thread_id TEXT, child_thread_id TEXT);
        """)
        conn.executemany(
            "INSERT INTO threads VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (ROOT, "/root", "gpt-6.2-sol", EPOCH, 0, PROJECT, "Private unselected title"),
                (CHILD, "/root/studio-ui", "gpt-6.2-astra", EPOCH, 0, None, "Private unselected title"),
                (GRANDCHILD, "/root/studio-ui/review", None, EPOCH, 0, None, "Title from outside scope"),
                (UNRELATED, "/root/unrelated-branch", None, EPOCH, 0, OTHER_PROJECT, "Private unrelated"),
                (ARCHIVED, "/root/archived", None, EPOCH, 1, PROJECT, "Private archived"),
                (PEER, "/root/standalone", None, EPOCH, 0, PROJECT, "Private explicit-project"),
            ],
        )
        conn.executemany(
            "INSERT INTO thread_spawn_edges VALUES (?, ?)",
            [(ROOT, CHILD), (CHILD, GRANDCHILD), (GRANDCHILD, CHILD), (ROOT, ARCHIVED)],
        )
    with closing(sqlite3.connect(history)) as conn, conn:
        conn.execute("""
            CREATE TABLE thread_turns (
                thread_id TEXT, turn_id TEXT, rollout_ordinal INTEGER, status TEXT,
                started_at INTEGER, completed_at INTEGER, ciphertext TEXT
            )
        """)
    return state, history


class StudioPcTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.state, self.history = make_store(self.home)
        self.add_turn(ROOT, "root-old", 1, "completed", EPOCH - 1200, EPOCH - 1000)
        self.add_turn(ROOT, "root-active", 5, "inProgress", EPOCH - 10)
        self.add_turn(CHILD, "child-failed", 4, "failed", EPOCH - 200, EPOCH - 100)
        self.add_turn(GRANDCHILD, "child-stale", 3, "inProgress", EPOCH - 3000)
        self.add_turn(UNRELATED, "unrelated-turn", 4, "inProgress", EPOCH - 1)

    def add_turn(self, thread, turn, ordinal, status, starts, ends=None):
        with closing(sqlite3.connect(self.history)) as conn, conn:
            conn.execute(
                "INSERT INTO thread_turns VALUES (?, ?, ?, ?, ?, ?, ?)",
                (thread, turn, ordinal, status, starts, ends, "Private turn data"),
            )

    def snapshot(self, **kwargs):
        return read_pc_snapshot(ROOT, codex_home=self.home, now=NOW, **kwargs)

    def test_root_uses_recorded_turns_and_hides_unselected_data(self):
        before = {p.name: p.read_bytes() for p in self.home.iterdir()}
        data = self.snapshot()
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.home.iterdir()})
        workers = {worker["name"]: worker for worker in data["workers"]}
        self.assertEqual(set(workers), {"Coordinator", "studio-ui", "review"})
        self.assertEqual(workers["Coordinator"]["status"], "active")
        self.assertEqual(workers["studio-ui"]["status"], "failed")
        self.assertEqual(workers["studio-ui"]["model"], "gpt-6.2-astra")
        self.assertEqual(workers["review"]["status"], "stale")
        self.assertEqual(workers["review"]["recordedStatus"], "inProgress")
        self.assertEqual(data["pc"]["activeCount"], 1)
        dumped = json.dumps(data)
        for internal in ("Private", str(self.home), ROOT, CHILD, "root-active", "/root/", "unrelated", "archived"):
            self.assertNotIn(internal, dumped)

    def test_turn_update_changes_status_and_retains_the_start_event_id(self):
        before = self.snapshot()
        with closing(sqlite3.connect(self.history)) as conn, conn:
            conn.execute(
                "UPDATE thread_turns SET status = ?, completed_at = ? WHERE turn_id = ?",
                ("completed", EPOCH - 1, "root-active"),
            )
        after = self.snapshot()
        original = next(worker for worker in before["workers"] if worker["name"] == "Coordinator")
        updated = next(worker for worker in after["workers"] if worker["name"] == "Coordinator")
        self.assertEqual(original["id"], updated["id"])
        self.assertEqual(updated["status"], "completed")
        self.assertEqual(after["pc"]["activeCount"], 0)
        prior_ids = {event["id"] for event in before["events"]}
        now_ids = {event["id"] for event in after["events"]}
        self.assertEqual(len(now_ids - prior_ids), 1)
        self.assertFalse(prior_ids - now_ids)
        new_event = next(event for event in after["events"] if event["id"] not in prior_ids)
        self.assertEqual(new_event["status"], "completed")
        self.assertEqual(new_event["workerId"], updated["id"])

    def test_optional_assignment_only_decorates_matching_workers(self):
        assignments = self.home / "assignments.json"
        assignments.write_text(json.dumps({"version": 1, "assignments": {
            CHILD: {"alias": "Studio UI", "task": "Render the Studio floor", "role": "Designer",
                    "department": "Frontend", "issue": "DEMO-42"},
            UNRELATED: {"alias": "Unrelated assignment"},
        }}), encoding="utf-8")
        data = self.snapshot(assignments=assignments)
        worker = next(row for row in data["workers"] if row["name"] == "Studio UI")
        self.assertEqual((worker["task"], worker["role"], worker["department"], worker["issue"]),
                         ("Render the Studio floor", "Designer", "Frontend", "DEMO-42"))
        self.assertTrue(any(row["issue"] == "DEMO-42" for row in data["events"]))
        self.assertNotIn("Unrelated assignment", json.dumps(data))

    def test_project_adds_registered_standalone_and_unassigned_descendants(self):
        with closing(sqlite3.connect(self.state)) as conn, conn:
            conn.execute("INSERT INTO thread_spawn_edges VALUES (?, ?)", (ROOT, UNRELATED))
        data = read_pc_snapshot(project_id=PROJECT, codex_home=self.home, now=NOW)
        names = {row["name"] for row in data["workers"]}
        self.assertTrue({"standalone", "studio-ui", "review"}.issubset(names))
        self.assertEqual(sum(name.startswith("Codex agent ") for name in names), 1)
        self.assertEqual(len(names), 4)
        self.assertEqual(data["pc"]["workerCount"], 4)
        self.assertEqual(data["pc"]["projectRegisteredCount"], 3)
        self.assertEqual(data["pc"]["projectArchivedCount"], 1)

    def test_unavailable_store_or_schema_yields_safe_error_without_initializing(self):
        nonexistent = self.home / "missing"
        with self.assertRaisesRegex(CodexPcError, "^Could not read the local Codex metadata databases.$"):
            read_pc_snapshot(ROOT, codex_home=nonexistent, now=NOW)
        self.assertFalse(nonexistent.exists())
        with closing(sqlite3.connect(self.history)) as conn, conn:
            conn.execute("ALTER TABLE thread_turns RENAME TO changed_schema")
        with self.assertRaisesRegex(CodexPcError, "unsupported local metadata schema"):
            self.snapshot()

    def test_unknown_turn_uses_no_live_claim_and_future_events_are_omitted(self):
        self.add_turn(ROOT, "future", 6, "inProgress", EPOCH + 20)
        data = self.snapshot()
        root = next(row for row in data["workers"] if row["name"] == "Coordinator")
        self.assertEqual(root["status"], "unknown")
        self.assertIsNone(root["updatedAt"])
        self.assertEqual(data["pc"]["activeCount"], 0)

    def test_no_root_or_root_plus_project_rejected(self):
        with self.assertRaisesRegex(CodexPcError, "exactly one"):
            read_pc_snapshot(codex_home=self.home, now=NOW)
        with self.assertRaisesRegex(CodexPcError, "exactly one"):
            self.snapshot(project_id=PROJECT)


if __name__ == "__main__":
    unittest.main()
