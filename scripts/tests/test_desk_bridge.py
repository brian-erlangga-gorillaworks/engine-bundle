"""Exercise the approved planner and a disposable local checkout. No service or CLI calls."""
import asyncio
import hashlib
import tempfile
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_ship
import test_ready
import gwstack_desk as bridge

try:
    import desk_dispatch as desk
except ModuleNotFoundError as error:
    if error.name != "desk_dispatch":
        raise
    desk = None


class Claims:
    def __init__(self):
        self.busy = False

    def acquire(self, host, job, approved, completed, *, isolated):
        if self.busy or isolated:
            return None
        self.busy = True
        return "token"

    def release(self, issue, token):
        self.busy = False
        return True


class Fingerprint(unittest.TestCase):
    def test_portable_across_windows_and_linux(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            expected = hashlib.sha256()
            for name in ("skills/demo/SKILL.md", "skills/demo/craft.md", "templates/engine/config.yaml"):
                path = root / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_bytes(b"test\r\n")
                expected.update(name.encode() + b"\0" + hashlib.sha256(b"test\n").digest())
            self.assertEqual(bridge.engine_digest(root), expected.hexdigest())
            path.write_bytes(b"changed")
            self.assertNotEqual(bridge.engine_digest(root), expected.hexdigest())


class Bridge(unittest.TestCase):
    def setUp(self):
        checkout = self.checkout = test_ship.ShipTest()
        self.addCleanup(checkout.doCleanups)
        checkout.setUp()
        checkout.cfg.update(provider="codex", delivery=dict(enabled=False))
        checkout.plan("todo")
        checkout.git("commit", "-qam", "approved ticket")
        checkout.head = checkout.git("rev-parse", "HEAD")
        grant, live = self.grant, self.live = test_ready.fixture()
        grant["feature"] = live["feature"] = "feature/search"
        live["head"] = checkout.head
        for proof in live["proof"].values():
            proof["head"] = checkout.head
        self.item = live["issues"][0]
        self.item["id"] = "T1"
        self.item["labels"] = ["agent-ready"]
        grant["criteria"]["A"]["paths"] = self.item["touches"] = ["search.py"]
        grant["scope"] = live["scope"] = test_ready.ready.ticket.digest(grant["criteria"])
        for row in live["issues"]:
            row["scope"] = grant["scope"]
        grant["worker"] = dict(host="worker", repo="reader", engine=bridge.engine_digest(),
                               provider="codex", model="gpt-6.2-sol", effort="high")
        self.obs = dict(grant["worker"], active=True, budget_available=True, mode="builder",
                        repository=grant["repository"], head=checkout.head, read_at=100, auth_mode="chatgpt")
        self.desk = desk or SimpleNamespace(Work=lambda *args: args)
        self.claims = desk.Claims(checkout.root / "jobs.db") if desk else Claims()
        self.writes = 0

    def apply(self, grant, snapshot, action):
        self.assertEqual(action["action"], "claim")
        self.writes += 1
        self.item.update(owner="worker", state="in_progress", labels=[], version="2")
        return True

    def run_job(self, apply=None, probe=None):
        def reply(*args):
            report, usage = self.checkout.codex_response(*args)
            return report, dict(usage, auth_mode="chatgpt", launched=True)
        with patch.object(bridge.runner.codex.subscription, "authorize"), patch.object(bridge.runner.codex, "require_chatgpt"), patch.object(
                bridge.runner.codex, "invoke", side_effect=reply):
            return asyncio.run(bridge.run_one(self.checkout.cfg, self.desk, self.claims, "T1",
                lambda: (self.grant, self.live), apply or self.apply, probe or (lambda: self.obs),
                now=lambda: 101))

    def test_single_candidate_not_a_loop(self):
        outcome = self.run_job()
        self.assertEqual(outcome["action"], "verify")
        self.assertEqual(outcome["head"], self.checkout.git("rev-parse", "HEAD"))
        self.assertEqual([phase for phase, _ in self.checkout.calls], ["ship"])
        self.assertEqual(self.writes, 1)
        for value in ("deliver A", "spec#A", "flow A"):
            self.assertIn(value, self.checkout.calls[0][1])
        self.assertFalse((self.checkout.state / "qa-delivery.json").exists())
        self.assertTrue(self.claims.acquire("worker", self.job(), {self.job()}, set(), isolated=False))

    def job(self):
        return self.desk.Work("T1", "reader", self.checkout.head, ("search.py",))

    def test_draft_verify_only_lost_login_or_drift(self):
        for fields in (dict(active=False), dict(mode="verify"), dict(auth_mode="api"),
                       dict(model="other"), dict(effort="low"), dict(host="other"), dict(engine="old"), dict(head="old"), dict(read_at=0),
                       dict(budget_available=False)):
            with self.subTest(fields=fields), patch.dict(self.obs, fields), self.assertRaises(ValueError):
                self.run_job()
        self.assertEqual((self.writes, self.checkout.calls), (0, []))

    def test_changed_after_reservation(self):
        def probe():
            self.item["decision"] = "needs owner"
            return self.obs
        with self.assertRaises(ValueError):
            self.run_job(probe=probe)
        self.assertEqual(self.writes, 0)
        self.assertTrue(self.claims.acquire("worker", self.job(), {self.job()}, set(), isolated=False))

    def test_ambiguous_or_blocked_claim_retained(self):
        def hold(*args):
            self.apply(*args)
            self.item["labels"].append("agent-blocked")
            return True
        with self.assertRaises(ValueError):
            self.run_job(hold)
        self.assertIsNone(self.claims.acquire("worker", self.job(), {self.job()}, set(), isolated=False))
        self.assertFalse(self.checkout.calls)

    def test_scope_violation_never_commits(self):
        with patch.dict(self.grant["criteria"]["A"], paths=["different.py"]):
            self.item["touches"] = ["different.py"]
            scope = test_ready.ready.ticket.digest(self.grant["criteria"])
            self.item["scope"] = self.grant["scope"] = self.live["scope"] = scope
            with self.assertRaisesRegex(ValueError, "worker requires reconciliation"):
                self.run_job()
        self.assertEqual(self.checkout.git("rev-parse", "HEAD"), self.checkout.head)

    def test_different_local_issue_holds_before_claim(self):
        with patch.object(bridge.ready.queue, "decide", return_value=dict(
                action="dispatch", dispatch=[dict(id="T2", department="web")])):
            with self.assertRaisesRegex(ValueError, "local plan"):
                self.run_job()
        self.assertEqual(self.writes, 0)

    def test_occupied_machine(self):
        self.claims.acquire("worker", self.job(), {self.job()}, set(), isolated=False)
        with self.assertRaisesRegex(ValueError, "reserved"):
            self.run_job()
        self.assertEqual(self.writes, 0)
