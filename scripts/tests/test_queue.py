"""Exercise the same queue decisions through the interactive CLI and the headless API."""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gwstack  # noqa: E402
import gwstack_queue  # noqa: E402

PLAN = """## Milestone 0: upload
| Id | Title | Department | Blocked by | State | PR |
|---|---|---|---|---|---|
| T1 | Save | backend | | todo | |
| T2 | Upload | frontend | T1 | todo | |
## Milestone 1: review
| Id | Title | Department | Blocked by | State | PR | Touches |
|---|---|---|---|---|---|---|
| T3 | List | frontend | T1, T2 | ready | | web/list |
| T4 | Endpoint | backend | | todo | | api/read.py |
## Follow-ups
| T5 | Not a ticket | frontend | | todo | |
"""


def ticket(key, dept="frontend", path="", **fields):
    return {"id": key, "department": dept, "state": "todo", "milestone": 0, "blocked_by": [],
            "touches": [path] if path else [], **fields}


def ids(result):
    return [item["id"] for item in result["dispatch"]]


class QueueTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = tmp.name
        self.eng = Path(tmp.name) / ".engine"
        self.cli("init")
        (self.eng / "plan.md").write_text(PLAN, encoding="utf-8")

    def cli(self, *args, code=0):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            actual = gwstack.main(["--repo", self.repo, *args])
        self.assertEqual(actual, code, out.getvalue())
        if args[0] == "queue":
            return json.loads(out.getvalue())

    def snapshot(self, *tickets):
        (self.eng / "queue.json").write_text(json.dumps(tickets), encoding="utf-8")
        return gwstack_queue.decide(self.repo, ".engine/queue.json")

    def config(self, cap, parallel=1):
        (self.eng / "config.yaml").write_text(f"swarm:\n  max_agents: {cap}\n", encoding="utf-8")
        path = self.eng / "departments.yaml"
        text = path.read_text(encoding="utf-8").replace("parallel: 1", f"parallel: {parallel}")
        path.write_text(text, encoding="utf-8")

    def test_plan_status_and_milestone_zero(self):
        before = (self.eng / "status.json").read_bytes()
        self.assertEqual(ids(self.cli("queue")), ["T1"])
        self.assertEqual((self.eng / "status.json").read_bytes(), before)
        self.cli("status", "ticket", "T1", "--state", "in_review")
        self.assertEqual(self.cli("queue")["action"], "wait")
        self.cli("status", "ticket", "T1", "--state", "done")
        self.assertEqual(ids(self.cli("queue")), ["T2"])
        self.cli("status", "ticket", "T2", "--state", "done")
        self.assertEqual(ids(self.cli("queue")), ["T3", "T4"])
        for key in ("T3", "T4"):
            self.cli("status", "ticket", key, "--state", "done")
        self.assertEqual(self.cli("queue")["action"], "done")

    def test_legacy_blockers_resolve_only_to_declared_milestone_tickets(self):
        known, unknown, other = ("-".join(parts) for parts in [("M0", "07"), ("M0", "99"), ("T1", "01")])
        plan = f"""## Milestone 0
| Id | Title | Department | Blocked by | State | PR |
|---|---|---|---|---|---|
| M008 | List | frontend | {known} | todo | |
| M007 | Save | backend | | done | |
| M009 | Edit | frontend | {known}, {unknown} | todo | |
| T101 | Review | qa | {other} | todo | |
"""
        (self.eng / "plan.md").write_text(plan, encoding="utf-8")
        rows = gwstack.plan_tickets(plan, strict=True)
        self.assertEqual(rows[2]["blocked_by"], ["M007", unknown])
        self.assertEqual(rows[3]["blocked_by"], [other])
        self.assertEqual(ids(self.cli("queue")), ["M008"])
        self.cli("status", "ticket", "M008", "--state", "done")
        self.assertIn(f"{unknown} (missing)", self.cli("queue")["reason"])

    def test_legacy_extra_ids_are_not_touches(self):
        plan = """## Milestone 0
| Id | Title | Department | Blocked by | State | PR | Touches |
|---|---|---|---|---|---|---|
| T1 | Save | backend | | done | | api/save |
## Milestone 1
| Id | Title | Department | Blocked by | State | PR |
|---|---|---|---|---|---|
| T2 | List | frontend | | todo | | DEMO-2 |
| T3 | Edit | backend | | todo | | DEMO-3 |
"""
        (self.eng / "plan.md").write_text(plan, encoding="utf-8")
        rows = gwstack.plan_tickets(plan, strict=True)
        self.assertEqual([t["touches"] for t in rows], [["api/save"], [], []])
        self.assertEqual(ids(self.cli("queue")), ["T2"])

    def test_active_ticket_agent_and_qa_are_each_counted_once(self):
        self.config(cap=3, parallel=3)
        self.cli("status", "ticket", "A-1", "--state", "in_progress")
        self.cli("status", "agent", "web", "--role", "owner", "--ticket", "A-1", "--department", "frontend")
        self.cli("status", "agent", "guard", "--role", "qa")
        result = self.snapshot(ticket("A-1", path="web/list/**"), ticket("A-2", "backend", r".\WEB\list\a.ts"),
                               ticket("A-3", path="web/listing.ts"), ticket("A-4", "backend", "api/get.py"))
        self.assertEqual(result["active"], ["A-1"])
        self.assertEqual(ids(result), ["A-3"])

    def test_tickets_left_by_a_dead_pass_are_dispatched_again_first(self):
        self.config(cap=3, parallel=3)
        self.cli("status", "ticket", "A-1", "--state", "in_progress")
        self.cli("status", "agent", "web", "--role", "owner", "--ticket", "A-1", "--department", "frontend")
        with patch.dict(os.environ, {"GWSTACK_PASS_STARTED": "2999-01-01T00:00:00Z"}):  # checked in before this pass
            result = self.snapshot(ticket("A-1", path="web/a.ts"), ticket("A-2", path="web/b.ts"))
        self.assertEqual(ids(result), ["A-1", "A-2"])
        self.assertTrue(result["dispatch"][0]["resume"])
        self.assertNotIn("resume", result["dispatch"][1])

    def test_all_blockers_must_be_done_and_bad_plan_rows_cannot_disappear(self):
        plan = PLAN.replace("## Milestone 1", "## Milestone 0").replace("Save", r"Save \| export")
        plan = plan.replace("T1, T2", "T1, MISSING").replace("todo", "done")
        (self.eng / "plan.md").write_text(plan, encoding="utf-8")
        result = self.cli("queue")
        self.assertEqual(result["action"], "blocked")
        self.assertIn("MISSING", result["reason"])
        (self.eng / "plan.md").write_text(plan.replace("| T3 |", "| ??? |"), encoding="utf-8")
        self.assertEqual(self.cli("queue", code=1)["action"], "blocked")

    def test_parallel_and_qa_limits_within_new_batch(self):
        self.config(cap=4, parallel=2)
        rows = [ticket(f"T{i}", path=f"web/{i}.ts") for i in range(3)]
        result = self.snapshot(*rows, ticket("T4", "backend", "api/run.py"), ticket("T5", "qa", "e2e/flow"))
        self.assertEqual(ids(result), ["T0", "T1", "T4", "T5"])
        self.assertEqual(result["dispatch"][-1]["role"], "qa")
        self.config(cap=2)
        self.assertEqual(ids(self.snapshot(*rows)), ["T0"])  # leave room for branch QA
        self.config(cap=1)
        self.assertEqual(ids(self.snapshot(*rows)), ["T0"])  # alternate QA and building

    def test_collisions_unknown_paths_and_unplanned_agent(self):
        one = ticket("T1", path="src/ui")
        two = ticket("T2", "backend", "src/ui/a.py")
        self.assertEqual(ids(self.snapshot(one, two)), ["T1"])
        self.assertEqual(ids(self.snapshot(ticket("T1"), two)), ["T1"])
        self.cli("status", "agent", "fix", "--role", "owner", "--ticket", "F1")
        self.assertEqual(self.snapshot(one, two)["action"], "wait")
        self.cli("status", "agent", "fix", "--state", "done")
        self.cli("status", "ticket", "F1", "--state", "in_progress")
        self.assertEqual(self.snapshot(one, two)["action"], "wait")

    def test_feedback_and_routing(self):
        one = ticket("T1", path="web/app.js")
        self.assertEqual(ids(self.snapshot(one, ticket("F8", "", "web/input.js"))), ["F8"])
        self.assertEqual(self.snapshot(ticket("T1", "", labels=["department:qa"]))["dispatch"][0]["role"], "qa")
        self.assertEqual(self.snapshot(ticket("T1", "", touches=["web/a", "api/b"]))["action"], "blocked")

    def test_blocked_is_neither_done_nor_wait(self):
        self.cli("status", "agent", "guard", "--role", "qa")
        one = ticket("T1", blocked_by=["T2"])
        for rest in ([], [ticket("T2", state="cancelled"), ticket("T3", state="done")],
                     [ticket("T2", blocked_by=["T1"])]):
            result = self.snapshot(one, *rest)
            self.assertEqual(result["action"], "blocked")
            self.assertIn("T2", result["reason"])
        parked = ticket("T2", labels=["needs owner"])
        self.assertEqual(self.snapshot(one, parked)["parked"], ["T2"])
        self.assertEqual(self.snapshot(parked, ticket("T3", milestone=1))["action"], "blocked")
        self.assertEqual(ids(self.snapshot(parked, ticket("T3"))), ["T3"])

    def test_hold_survives_status_overlay_and_long_queues_stay_small(self):
        self.cli("status", "ticket", "T1", "--state", "ready")
        result = self.snapshot(*(ticket(f"T{i}", state="parked") for i in range(1, 101)))
        self.assertEqual(result["action"], "blocked")
        self.assertEqual(result["parked_count"], 100)
        self.assertIn("T1", result["parked"])
        self.assertLess(len(json.dumps(result)), 500)

    def test_reopened_linear_issue_beats_terminal_local_status(self):
        self.cli("status", "ticket", "T1", "--state", "done")
        self.assertEqual(self.snapshot(ticket("T1", state="in_progress"))["action"], "wait")
        self.assertEqual(ids(self.snapshot(ticket("T1", state="ready"))), ["T1"])

    def test_the_lead_is_nudged_with_ready_work_at_most_every_few_minutes(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
        import gwstack_runner as runner
        self.snapshot(ticket("T1"))
        clock, last = [1000.0], {}
        nudge = lambda: runner.queue_nudge(self.repo, None, last, clock=lambda: clock[0])
        self.assertIn("T1 [frontend]", nudge())
        clock[0] += 60
        self.assertEqual(nudge(), "")            # asked too soon
        clock[0] += runner.QUEUE_NUDGE_SECONDS
        self.assertEqual(nudge(), "")            # same batch, told recently
        clock[0] += 600
        self.assertIn("T1", nudge())
        gate = Path(self.repo) / "gate"
        gate.mkdir()
        (gate / "last-pass.json").write_text(json.dumps(dict(decisions=[
            dict(number=3706, branch="gw/service-5", blocks=["GitHub merge state dirty"]),
            dict(number=3740, branch="claude/x", blocks=["claude/x is not a run branch", "checks failed"]),
            dict(number=3743, branch="gw/m064", blocks=["checks pending"])])))
        clock[0] += 700
        note = runner.queue_nudge(self.repo, None, last, clock=lambda: clock[0], gate_dir=str(gate))
        self.assertIn("#3706 (gw/service-5) conflicts with the feature branch", note)
        self.assertNotIn("3740", note)
        self.assertNotIn("3743", note)

    def test_a_dashed_local_id_is_the_same_ticket_and_does_not_block_everyone(self):
        self.cli("status", "ticket", "MAR-1124", "--state", "in_review", "--department", "frontend")
        self.cli("status", "agent", "rescue", "--role", "owner", "--ticket", "MAR-1124", "--department", "frontend")
        result = self.snapshot(ticket("MAR1124", path="lint/rules.json", state="in_review"),
                               ticket("MAR1104", dept="backend", path="src/reader.ts"))
        self.assertEqual(ids(result), ["MAR1104"])
        self.assertEqual(result["active"], ["MAR1124"])

    def test_gate_and_builder_rows_for_one_ticket_do_not_split_it(self):
        status = json.loads((self.eng / "status.json").read_text())
        status["tickets"] = [dict(id="MAR1104", state="parked"),
                             dict(id="MAR-1104", state="in_review", pr=3692, touches=["src/reader.ts"])]
        (self.eng / "status.json").write_text(json.dumps(status))
        result = self.snapshot(ticket("T1", dept="backend", path="api/x.py"),
                               ticket("MAR1104", dept="backend", path="src/reader.ts", state="in_review"))
        self.assertEqual(result["parked"], ["MAR1104"])   # the gate's hold is never erased by a check-in
        self.assertEqual(result["active"], [])
        self.assertEqual(ids(result), ["T1"])
        # The gate's rescue builder reopens it: active, not parked, and its files stay held.
        self.cli("status", "agent", "b-r1104", "--role", "owner", "--ticket", "MAR1104", "--department", "backend")
        result = self.snapshot(ticket("T1", dept="frontend", path="src/reader.ts"),
                               ticket("MAR1104", dept="backend", path="src/reader.ts", state="in_review"))
        self.assertEqual((result["active"], result["parked"], ids(result)), (["MAR1104"], [], []))
        self.assertEqual(result["held"], [{"id": "T1", "reason": "T1 has overlapping or unknown touches with MAR1104"}])

    def test_an_agent_keyed_by_its_pr_holds_only_that_tickets_files(self):
        status = json.loads((self.eng / "status.json").read_text())
        status["tickets"] = [dict(id="MAR-1124", state="in_review", pr=3682, department="frontend",
                                  touches=["lint/allow.txt"])]
        (self.eng / "status.json").write_text(json.dumps(status))
        self.cli("status", "agent", "b-pr3682", "--role", "owner", "--ticket", "PR3682", "--department", "frontend")
        self.config(4, parallel=3)
        result = self.snapshot(ticket("T1", path="src/page.ts"))
        self.assertEqual(ids(result), ["T1"])
        self.assertEqual(result["active"], ["MAR-1124"])

    def test_a_status_only_ticket_in_review_does_not_crash_the_queue(self):
        self.cli("status", "ticket", "MAR-1124", "--state", "in_review", "--department", "frontend")
        self.snapshot(ticket("T1", dept="backend"))
        # Its builder died with an earlier pass, so the queue puts it back to the front as a resume.
        result = gwstack_queue.decide(self.repo, ".engine/queue.json", since="2099-01-01T00:00:00Z")
        self.assertNotIn("error", result)
        self.assertEqual([d["id"] for d in result["dispatch"]], ["T1"])

    def test_a_ticket_the_gate_merged_is_done_while_linear_catches_up(self):
        status = json.loads((self.eng / "status.json").read_text())
        status["tickets"] = [dict(id="T1", state="done", merged_pr=7)]
        (self.eng / "status.json").write_text(json.dumps(status))
        # Linear still showing it open is behind the merge: never send a builder to a merged ticket.
        for state in ("todo", "ready", "in_progress"):
            self.assertEqual(self.snapshot(ticket("T1", state=state))["action"], "done")
        # The builder sent to the merged PR still reports working: it holds no slot.
        self.cli("status", "agent", "web", "--role", "owner", "--ticket", "T1", "--department", "frontend")
        self.assertEqual(self.snapshot(ticket("T1", state="in_review"))["action"], "done")

    def test_stopped_paused_and_daily_limit(self):
        with patch.object(gwstack, "agent_hours_today", return_value=24):
            self.assertEqual(self.cli("queue")["action"], "blocked")
        for state in ("paused", "stopped", "done"):
            self.cli("status", "run", "--state", state, "--stop-reason", "hold")
            self.assertEqual(self.cli("queue")["action"], "blocked")

    # Restoring os.environ via clear/update drops empty Git config values on Windows.
    @patch.object(os, "environ", {**os.environ, "GWSTACK_LINEAR": "on"})
    def test_linear_requires_explicit_complete_snapshot(self):
        (self.eng / "config.yaml").write_text("linear:\n  project: demo\n", encoding="utf-8")
        self.assertIn("--snapshot", self.cli("queue", code=1)["reason"])
        self.snapshot(ticket("DEMO-1"))
        self.assertEqual(ids(self.cli("queue", "--snapshot", ".engine/queue.json")), ["DEMO-1"])
        with patch.object(os, "environ", {**os.environ, "GWSTACK_LINEAR": "off"}):
            self.assertEqual(ids(self.cli("queue")), ["T1"])

    def test_bad_inputs_never_look_finished(self):
        done = ticket("T1", state="done")
        missing = dict(done)
        del missing["blocked_by"]
        for rows in ([], [done, done], [missing], [ticket("T1", milestone=1)], [ticket("T1", state="???")]):
            result = self.snapshot(*rows)
            self.assertTrue(result["error"])
            self.assertEqual(result["action"], "blocked")
        (self.eng / "status.json").write_text("{", encoding="utf-8")
        self.assertEqual(self.cli("queue", code=1)["action"], "blocked")
