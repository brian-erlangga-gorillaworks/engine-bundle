"""Offline tracker, real claim journal, simulated host-only verification."""
import copy
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_progress as sim
import gwstack_private_progress as relay

p = relay.progress


class PrivateReturn(unittest.TestCase):
    def setUp(self):
        self.live = live = sim.Linear()
        live.setUp()
        self.addCleanup(live.doCleanups)
        live.rows["DEMO-1"]["labels"] = sim.page()
        self.operator = copy.deepcopy(live.grant)
        self.operator["execution"]["session_limit"] = "continuous"
        self.worker = {k: v for k, v in self.operator.items() if k != "linear_progress"}
        scope = {"DEMO-1": {"key": "T1", "paths": ["app.ts"]},
                 "DEMO-2": {"key": "T2", "paths": ["test.ts"]}}
        tasks = {row["key"]: [issue] for issue, row in scope.items()}
        self.operator["linear_progress"].update(mode="private-return-v1", scope=p.digest(scope),
            plan=p.preview("demo", "DEMO", tasks, query=live.query))
        self.head = self.worker["execution"]["head"]
        self.guard = Mock()
        self.session = SimpleNamespace(grant=p.digest(self.worker), scope=scope, head=self.head,
            chain=[self.head], pending=None, admitted=set(), attempts=[], accepted={}, final=None,
            admission=self.admission, handle=self.handle, validate=Mock())

    def admission(self, event):
        s = self.session
        self.assertEqual(event["head"], s.head)
        if event["phase"] == "pickup":
            s.admitted.add(event["ticket"])
        else:
            self.assertEqual(s.pending["ticket"], event["ticket"])
            s.pending["admitted"] = True

    def handle(self, event):
        s = self.session
        if event["phase"] == "verify":
            if event.get("broken"):
                return "regression"
            s.pending = {"ticket": event["ticket"]}
        elif event["phase"] == "accepted":
            self.assertTrue(s.pending["admitted"])
            s.accepted[event["ticket"]] = s.pending
            s.head = event["head"]
            s.pending = None
        elif event["phase"] == "finish":
            s.final = "1" * 64
        return "pass"

    def open(self, query=None):
        self.channel = relay.ReturnTracker(self.session, self.worker, self.operator, self.guard,
                                           self.live.root, query or self.live.query)

    def event(self, phase, i=1, **kw):
        event = dict(grant=self.session.grant, phase=phase, ticket=f"DEMO-{i}", head=self.session.head)
        return self.channel.receive(dict(event, **kw))

    def receipt(self, state="returned"):
        return dict(state=state, grant=self.session.grant, closed=True, run=self.worker["run"],
                    qa_ready=False, sessions=6)

    def test_regression_does_not_advance_and_terminal_is_not_qa(self):
        self.open()
        for i in (1, 2):
            self.assertIsNone(self.event("pickup", i))
            self.assertEqual(self.event("verify", i, broken=True), "regression")
            self.assertEqual(self.live.rows[f"DEMO-{i}"]["state"]["name"], p.ACTIVE)
            self.assertEqual(self.event("verify", i), "pass")
            self.assertIsNone(self.event("integrate", i))
            self.assertEqual(self.event("accepted", i, head=str(i) * 40), "pass")
        self.assertEqual(self.event("finish"), "pass")
        self.channel.close(self.receipt())
        self.session.validate.assert_called_once()
        journal = json.loads(self.channel.tracker.path.read_text())
        self.assertTrue(journal["terminal"])
        self.assertFalse(journal["qa_ready"])
        self.assertEqual(journal["state"], "returned")
        self.assertEqual([e["stage"] for e in journal["events"]], ["unit-build", "unit-review"] * 2)
        for i in (1, 2, 3):
            self.assertEqual(self.live.rows[f"DEMO-{i}"]["state"]["name"], p.REVIEW)
        with self.assertRaises(ValueError):
            self.channel.close(self.receipt())

    def test_source_grant_requires_identical_session_and_operator_before_claim(self):
        path = "service/Invoice.cs"
        s = self.session
        s.scope["DEMO-1"].update(paths=[path], new_sources=[path])
        policy = self.operator["linear_progress"]
        policy.update(mode="private-return-v3", scope=p.digest(s.scope))
        with self.assertRaises(ValueError):
            self.open()
        self.worker["new_sources"] = self.operator["new_sources"] = {"DEMO-1":[path]}
        s.grant = p.digest(self.worker)
        s.new_sources = {"DEMO-1":["service/Other.cs"]}
        with self.assertRaises(ValueError):
            self.open()
        s.new_sources = self.worker["new_sources"]
        policy.update(mode="private-return-v2")
        with self.assertRaises(ValueError):
            self.open()
        self.assertEqual(self.live.changes, [])
        policy.update(mode="private-return-v3")
        self.open()
        self.event("pickup")
        self.assertEqual(self.live.rows["DEMO-1"]["state"]["name"], p.ACTIVE)

    def test_wrong_plan_grant_or_scope_never_claims(self):
        for change in (dict(mode="other"), dict(approved=False), dict(scope="0" * 64)):
            with self.subTest(change=change):
                operator = copy.deepcopy(self.operator)
                operator["linear_progress"].update(change)
                with self.assertRaises(ValueError):
                    relay.ReturnTracker(self.session, self.worker, operator, self.guard,
                                        self.live.root, self.live.query)
        self.operator["linear_progress"]["plan"]["tasks"] = {"T2": ["DEMO-1"], "T1": ["DEMO-2"]}
        with self.assertRaises(ValueError):
            self.open()
        self.assertFalse(self.live.changes)

    def test_live_dependency_and_scope_drift_stop(self):
        self.open()
        with self.assertRaisesRegex(ValueError, "Prerequisites"):
            self.event("pickup", 2)
        self.assertFalse(self.live.changes)
        self.assertTrue(self.channel.failed)

    def test_lost_ack_cannot_reissue_update(self):
        def lose_reply(doc, data):
            result = self.live.query(doc, data)
            if doc == p.UPDATE:
                raise TimeoutError()
            return result
        self.open(lose_reply)
        with self.assertRaises(TimeoutError):
            self.event("pickup")
        with self.assertRaises(ValueError):
            self.event("pickup")
        with self.assertRaises(ValueError):
            self.channel.close(self.receipt("held"))
        self.assertEqual(len(self.live.changes), 1)
        self.assertEqual(json.loads(self.channel.tracker.path.read_text())["pending_stage"], "issue-update")

    def test_held_stays_held(self):
        self.open()
        self.event("pickup")
        self.channel.close(self.receipt("held"))
        self.assertEqual(len(self.live.comments), 1)
        self.assertIn("agent-blocked", p.labels(self.live.rows["DEMO-1"]))
        self.assertEqual(json.loads(self.channel.tracker.path.read_text())["state"], "held")

    def test_reassigned_during_verification(self):
        self.open()
        self.event("pickup")
        self.live.rows["DEMO-1"]["assignee"] = {"id": "someone"}
        with self.assertRaises(ValueError):
            self.event("verify")
        self.assertIsNone(self.session.pending)

    def test_late_grant_change_and_early_receipt(self):
        self.open()
        self.event("pickup")
        self.operator["approval"] = "different"
        with self.assertRaises(ValueError):
            self.event("verify")
        with self.assertRaises(ValueError):
            self.channel.close(self.receipt())

    def test_wrong_terminal_is_never_ready(self):
        self.open()
        with self.assertRaises(ValueError):
            self.channel.close(self.receipt("qa-ready"))
        self.assertFalse(self.live.changes)

    def complete(self):
        self.open()
        for i in (1, 2):
            self.event("pickup", i)
            self.event("verify", i)
            self.event("integrate", i)
            self.event("accepted", i, head=str(i) * 40)
        self.event("finish")
        self.channel.close(self.receipt())

    def batch(self, live=lambda *args: True):
        return self.channel.operator_batch(self.receipt(), self.live.root, "feature", self.head, live)

    def test_handoff_bound_to_closed_journal_and_new_authority(self):
        self.complete()
        with self.assertRaisesRegex(ValueError, "not authorized"):
            self.batch(lambda *args: False)
        batch = self.batch()
        with self.assertRaises(ValueError):
            self.batch()
        self.channel.tracker.path.write_text("{}")
        with self.assertRaisesRegex(ValueError, "evidence changed"):
            batch._check("DEMO-1", "feature", self.head, self.session.grant)

    def test_confirmed_receipt_does_not_waive_linear_recheck(self):
        self.complete()
        self.live.rows["DEMO-1"]["assignee"] = {"id": "new owner"}
        with self.assertRaisesRegex(ValueError, "Ticket changed"):
            self.batch()

    def test_drift_after_close(self):
        self.complete()
        self.session.accepted["DEMO-1"]["tip"] = "0" * 40
        with self.assertRaisesRegex(ValueError, "evidence changed"):
            self.batch()

    def test_operator_grant_is_not_a_standalone_worker_or_qa_grant(self):
        with self.assertRaisesRegex(ValueError, "channel"):
            p.Tracker(self.operator, self.guard, self.live.root, self.live.query)
        with self.assertRaisesRegex(ValueError, "Operator-only"):
            p.worker.Progress(dict(repo=self.live.root), self.operator, Mock())
        self.open()
        with self.assertRaisesRegex(ValueError, "certify"):
            self.channel._unit("qa-ready", ["T1", "T2"])
        self.assertFalse(self.live.changes)

    def test_revoked_before_claim(self):
        self.open()
        self.guard.return_value = False
        with self.assertRaisesRegex(ValueError, "no longer authorized"):
            self.event("pickup")
        self.assertFalse(self.live.changes)
