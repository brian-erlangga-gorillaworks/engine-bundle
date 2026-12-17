"""Synthetic approved-run connector. No network, accounts or model dispatch."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
import unittest.mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gwstack_ready as ready

HEAD = "a" * 40
PR = "b" * 40


def fixture():
    goals = {k: dict(spec="spec#" + k, goal="deliver " + k, proof="flow " + k, paths=["web/" + k],
                     depends=["A"] if k == "B" else [], critical=False) for k in "ABC"}
    binding = dict(run="demo", team="sample", project="reader", feature="feature/demo",
                   repository="sample/reader", scope=ready.ticket.digest(goals))
    grant = dict(binding, active=True, approved=True, approval_ref="owner approval", criteria=goals)
    rows = [dict(id=k, criterion=k, url="issue/" + k, version="1", state="todo",
                 labels=[], touches=goal["paths"], scope=binding["scope"], blocked_by={}, decision="",
                 history_complete=True, last_human_hold=None, hold_requires_merge=False, pr=None,
                 access=True, context_current=True, conflict_free=True, eligible=True,
                 review_capacity=True, slot_available=True, owner_flow=False) for k, goal in goals.items()]
    proof = {k: dict(head=HEAD, link="proof/" + k, result="fail", independent=True) for k in goals}
    return grant, dict(binding, head=HEAD, complete=True, run_active=True, read_at=100, last_check=-200, idle_checks=0,
                       proof=proof, issues=rows, dedup_checked={k: True for k in goals})


class ReadyTest(unittest.TestCase):
    def setUp(self):
        self.grant, self.live = fixture()
        self.a, self.b, self.c = self.live["issues"]

    def changes(self, event="ticket", claim=None):
        return ready.reconcile(self.grant, self.live, event, claim=claim, now=lambda: 101)["changes"]

    def actions(self, *args):
        return [(c["action"], c["criterion"]) for c in self.changes(*args)]

    def test_recheck_on_every_event(self):
        for event in ready.EVENTS - {"pickup"}:
            self.assertEqual(self.actions(event), [("ready", "A"), ("ready", "C"), ("link", "B")])
        self.b["blocked_by"] = {"A": "completed"}
        self.a.update(state="done", labels=["agent-ready"])
        self.c.update(state="in_review")
        self.live["proof"]["A"]["result"] = "pass"
        self.assertEqual(self.actions("completion"), [("remove_ready", "A"), ("ready", "B")])
        self.b["labels"] = ["agent-ready"]
        for field, value in (("independent", False), ("head", PR), ("result", "fail")):
            with unittest.mock.patch.dict(self.live["proof"]["A"], {field: value}):
                self.assertIn(("remove_ready", "B"), self.actions("verification"))
        self.b["blocked_by"]["other"] = "started"
        self.assertNotIn(("claim", "B"), self.actions("pickup", "B"))

    def test_catch_up_is_bounded(self):
        for patch in (dict(last_check=50), dict(idle_checks=3)):
            with unittest.mock.patch.dict(self.live, patch), self.assertRaises(ValueError):
                self.changes("timer")

    def test_unapproved_and_incomplete_fail_closed(self):
        for data, field, value in [(self.grant, "active", False), (self.grant, "approved", False),
                                   (self.live, "read_at", 40), (self.live, "run_active", False),
                                   (self.live, "complete", False), (self.live, "feature", "feature/other"),
                                   (self.live, "scope", "new"), (self.a, "history_complete", False)]:
            with unittest.mock.patch.dict(data, {field: value}), self.assertRaises(ValueError):
                self.actions()
        self.grant["criteria"]["A"]["depends"] = ["B"]
        self.grant["scope"] = self.live["scope"] = ready.ticket.digest(self.grant["criteria"])
        with self.assertRaises(ValueError):
            self.actions()

    def test_new_gaps_are_scoped_and_deduplicated(self):
        self.live["issues"].remove(self.a)
        self.live["proof"]["extra"] = dict(result="missing", head=HEAD, link="proof")
        self.assertEqual(self.actions("finding"), [("create", "A"), ("ready", "C")])
        self.assertEqual(self.changes("finding")[0]["dedup"], self.changes("timer")[0]["dedup"])
        self.live["dedup_checked"]["A"] = False
        self.assertEqual(self.actions("finding"), [("ready", "C")])
        self.live["issues"].extend([self.a, dict(self.a, id="other")])
        self.assertEqual(self.actions(), [("ready", "C")])

    def test_one_claim_rechecks_conflict_and_grant(self):
        self.a["labels"] = ["agent-ready"]
        self.assertEqual(self.actions("pickup", "A"), [("claim", "A")])
        self.c.update(state="in_progress", touches=["web"])
        self.assertEqual(self.actions("pickup", "A"), [("remove_ready", "A")])
        self.c.update(touches=["web/C"])
        for field in ("access", "context_current", "conflict_free", "eligible", "review_capacity", "slot_available"):
            with unittest.mock.patch.dict(self.a, {field: False}):
                self.assertNotIn(("claim", "A"), self.actions("pickup", "A"))
        read = unittest.mock.Mock(side_effect=[fixture(), fixture()])
        write = unittest.mock.Mock(return_value=True)
        def stale():
            grant, live = read()
            live["issues"][0]["labels"] = ["agent-ready"]
            if read.call_count > 1:
                live["issues"][0]["blocked_by"] = {"other": "started"}
            return grant, live
        self.assertEqual(ready.run_event(stale, write, "pickup", claim="A", now=lambda: 105), [])
        write.assert_not_called()

    def test_holds_are_sticky_across_refreshes(self):
        self.a.update(last_human_hold="h1", labels=["agent-blocked", "agent-ready"])
        self.assertEqual(self.actions("pickup", "A"), [("remove_ready", "A")])
        self.a.update(labels=[])
        self.assertIn(("hold", "A"), self.actions("unblock"))
        self.a["resolution"] = dict(verified_human=True, ref="event/2", hold="h1", revision=HEAD,
                                    scope=self.grant["scope"], issue="A", removed_hold=True, readded_ready=True)
        self.assertNotIn(("ready", "A"), self.actions("unblock"))
        self.a.update(labels=["agent-ready"])
        self.assertEqual(self.actions("pickup", "A"), [("claim", "A")])
        self.a["resolution"]["revision"] = PR
        self.assertNotIn(("claim", "A"), self.actions("pickup", "A"))

    def test_critical_merge_and_changed_pr(self):
        pr = dict(head=PR, url="pr/1", files=["payments/charge.py"], critical=False, approved_head=PR)
        self.a.update(state="done", pr=pr)
        self.live["proof"]["A"]["result"] = "pass"
        self.b["blocked_by"] = {"A": "completed"}
        effect = self.changes("pr_change")[0]
        self.assertEqual(effect["label"], "needs-human-review")
        self.assertEqual(set(effect["links"]), {"issue", "pr", "spec", "evidence"})
        self.a.update(last_human_hold="h", hold_requires_merge=True, labels=["agent-ready"],
                      resolution=dict(verified_human=True, ref="event/2", hold="h", revision=PR,
                                      scope=self.grant["scope"], issue="A", removed_hold=True, readded_ready=True))
        self.assertNotIn(("ready", "B"), self.actions("unblock"))
        pr.update(human_merged=True, merged_head=PR, landed_at_head=HEAD, merge_ref="merge/1")
        self.assertIn(("ready", "B"), self.actions("unblock"))
        pr["head"] = "d" * 40
        self.assertNotIn(("ready", "B"), self.actions("pr_change"))

    def test_adapter_progress_without_batch_barrier(self):
        def apply(grant, snapshot, change):
            row = next(i for i in self.live["issues"] if i["id"] == change["issue"])
            if change["action"] == "ready":
                row["labels"].append("agent-ready")
            elif change["action"] == "link":
                row["blocked_by"].update({k: "started" for k in change["blockers"]})
            elif change["action"] == "claim":
                row.update(state="in_progress", labels=[])
            else:
                self.fail(change)
            return True
        def read():
            return deepcopy((self.grant, self.live))
        run = lambda event, **options: ready.run_event(read, apply, event, now=lambda: 101, **options)
        self.assertEqual(len(run("ticket")), 3)
        self.assertEqual(run("timer"), [])
        self.assertEqual(len(run("pickup", claim="A")), 1)
        self.assertEqual(self.a["labels"], [])
        self.assertEqual(len(run("pickup", claim="C")), 1)
        self.assertEqual(self.b["labels"], [])
        self.assertEqual(run("timer"), [])
