"""Tests for saved-state and native Codex review loop evidence."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine_studio_loops import build_loops  # noqa: E402
from engine_studio_pc import SOURCE  # noqa: E402


STATE = """# Engine state: feature-example

## In flight
| Ticket | Builder | Verifier | Last sha | Round | Open red / amber | Next step, owner |
|---|---|---|---|---|---|---|
| DEMO-1 | Private Builder Name | Private Verifier Name | 012345abc | 3 (failed runs: 1) | 2 / 1 | builder fixes the private findings |
| DEMO-2 | | | unknown | | 1 red / unknown | waiting: CI, private note |
| DEMO-3 | | recorded | | | 3 | verifier round 1, private notes |
| DEMO-4 | | Named reviewer fixture | | | | customer asks to verify |
"""


def worker(suffix: str, role: str, issue: str | None, **overrides) -> dict:
    return {"id": "pc-worker-" + suffix * 24, "name": "Private worker name", "role": role, "issue": issue,
            "source": SOURCE, "status": "active", "recordedStatus": "inProgress", **overrides}


class StudioLoopsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name) / "state.md"
        self.state.write_text(STATE, encoding="utf-8")

    def test_saved_stage_has_precise_counts_but_never_produces_activity(self):
        loops = build_loops([], self.state, run="feature-example")
        self.assertEqual([loop["status"] for loop in loops], ["builder-fixing", "waiting", "verifying", "unknown"])
        first = loops[0]
        self.assertEqual((first["round"], first["sha"], first["reds"], first["ambers"]), (3, "012345abc", 2, 1))
        self.assertEqual(first["nextStep"], "Builder applies review fixes.")
        self.assertEqual(first["provenance"]["round"], "saved-state")
        self.assertEqual(first["provenance"]["active"], "unavailable")
        self.assertEqual([(seat["role"], seat["active"]) for seat in first["seats"]],
                         [("Builder", False), ("Verifier", False)])
        self.assertEqual((loops[1]["reds"], loops[1]["ambers"], loops[1]["nextStep"]), (1, None, "Waiting for CI."))
        self.assertIsNone(loops[2]["reds"])
        self.assertIsNone(loops[2]["round"])
        self.assertTrue(all(not loop["active"] for loop in loops))
        self.assertNotIn("Private", str(loops))
        self.assertNotIn("private", str(loops))

    def test_native_linked_review_evidence_does_not_replace_the_saved_stage(self):
        reviewer = worker("a", "Reviewer", "DEMO-1")
        builder = worker("b", "Builder", "DEMO-1")
        loops = build_loops([reviewer, builder], self.state, pc_connected=True, run="feature-example")
        first = loops[0]
        self.assertTrue(first["active"])
        self.assertEqual(first["status"], "builder-fixing")
        self.assertEqual(first["provenance"]["status"], "saved-state")
        self.assertEqual(first["provenance"]["active"], "native-pc")
        self.assertEqual(first["provenance"]["seats"], ["native-pc", "saved-state"])
        self.assertIn({"id": reviewer["id"], "role": "Reviewer", "active": True, "source": "native-pc"}, first["seats"])
        self.assertNotIn("Private worker name", str(first))

    def test_only_current_native_review_roles_enter_unlinked_or_new_ticket_lanes(self):
        unlinked = worker("a", "Formal-Verifier", None)
        linked = worker("b", "Verifier", "#44")
        workers = [
            unlinked, linked, worker("c", "QA", "DEMO-3"), worker("d", "Regression", "DEMO-4"),
            worker("e", "Verifier", "DEMO-5", recordedStatus="completed"),
            worker("f", "Verifier", "DEMO-6", status="stale"),
            worker("0", "Verifier", "DEMO-7", source="manual check-in"),
            worker("1", "Unassigned", "DEMO-8"), worker("2", "Reviewer", "not a reference"),
            worker("3", "Builder", "DEMO-9"),
        ]
        self.assertEqual(build_loops(workers), [])
        loops = build_loops(workers, pc_connected=True)
        self.assertEqual([(row["issue"], row["status"]) for row in loops],
                         [("#44", "verification-observed"), (None, "verification-observed")])
        self.assertEqual(loops[1]["id"], f"unlinked-{unlinked['id']}")
        for row in loops:
            self.assertTrue(row["active"])
            self.assertEqual(row["provenance"]["status"], "native-pc")
            self.assertTrue(all(row[key] is None for key in ("round", "sha", "reds", "ambers", "nextStep")))

    def test_pause_clears_active_even_when_saved_table_is_malformed(self):
        workers = [worker("a", "Verifier", "DEMO-1"), worker("b", "Reviewer", None)]
        loops = build_loops(workers, self.state, paused=True, pc_connected=True)
        self.assertTrue(all(row["status"] == "paused" and not row["active"] for row in loops))
        self.assertTrue(all(not seat["active"] for row in loops for seat in row["seats"]))
        self.assertTrue(all(row["issue"] is not None for row in loops))
        self.state.write_text(STATE.replace("| Ticket |", "| Invalid |", 1) +
                              "\n## Paused for handoff\n- DEMO-1: paused\n", encoding="utf-8")
        loops = build_loops(workers, self.state, pc_connected=True, run="feature-example")
        self.assertEqual([(row["issue"], row["status"], row["active"]) for row in loops], [("DEMO-1", "paused", False)])

    def test_wrong_run_and_missing_state_do_not_supply_any_saved_fields(self):
        native = worker("a", "Reviewer", "DEMO-1")
        for path, run in ((self.state, "another-run"), (self.state.with_name("missing.md"), "feature-example")):
            with self.subTest(run=run):
                loops = build_loops([native], path, pc_connected=True, run=run)
                self.assertEqual(len(loops), 1)
                self.assertEqual(loops[0]["provenance"]["sha"], "unavailable")
                self.assertEqual(loops[0]["status"], "verification-observed")

    def test_sparse_flight_rows_do_not_create_review_loops(self):
        sparse = STATE.split("| DEMO-1", 1)[0] + (
            "| DEMO-1 | Builder fixture | | 012345abc | | | ordinary build |\n"
            "| DEMO-2 | | `<verifier>` | | | | waiting: CI |\n"
            "| DEMO-3 | | pending | | 0 | 0 / 0 | planning |\n"
        )
        self.state.write_text(sparse, encoding="utf-8")
        builder = worker("a", "Builder", "DEMO-1")
        self.assertEqual(build_loops([builder], self.state, pc_connected=True, run="feature-example"), [])
        self.assertEqual(build_loops([], self.state, paused=True, run="feature-example"), [])

        reviewer = worker("b", "Verifier", "DEMO-1")
        loops = build_loops([builder, reviewer], self.state, pc_connected=True, run="feature-example")
        self.assertEqual([item["issue"] for item in loops], ["DEMO-1"])
        first = loops[0]
        self.assertTrue(first["active"])
        self.assertEqual((first["sha"], first["provenance"]["sha"]), ("012345abc", "saved-state"))
        self.assertIsNone(first["round"])
        self.assertIsNone(first["reds"])

    def test_positive_round_alone_is_admitted_without_current_activity(self):
        self.state.write_text(STATE.split("| DEMO-1", 1)[0] +
                              "| DEMO-1 | | | | 2 | | waiting: owner |\n", encoding="utf-8")
        loops = build_loops([], self.state, run="feature-example")
        self.assertEqual([(row["round"], row["status"], row["active"]) for row in loops], [(2, "waiting", False)])


if __name__ == "__main__":
    unittest.main()
