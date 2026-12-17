"""Exercise two workflows in disposable repositories, without a model or tracker."""
import asyncio
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gwstack_factory as factory
import gwstack_ownership as owners
import gwstack_reconcile
import gwstack_recut
import gwstack_ready
import test_hillclimb
import test_ready

r = factory.r


class Ownership(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.cfg = factory.setup(self.folder, 2, False)
        self.cfg["codex"].update(ticket_checks={"DEMO-2": ["checks.1"], "DEMO-3": ["checks.2"]},
                                 run_sessions=14, daily_sessions=14)
        self.cfg["loop"]["ownership_wait_seconds"] = 0
        self.repo = Path(self.cfg["repo"])
        self.exp = self.folder / "experiment"
        factory.git(self.repo, "clone", "-q", "--local", str(self.repo), str(self.exp))
        factory.git(self.exp, "checkout", "-qb", "trial")
        # Simulate linked worktrees without touching any user worktree registrations.
        common = owners.common
        self.assertRaises(ValueError, owners.confirm_checkout, self.repo, self.exp)
        shared = patch.object(owners, "common", lambda p: common(self.repo if Path(p) == self.exp else p))
        shared.start()
        self.addCleanup(shared.stop)
        self.row = owners.claim(self.repo, self.exp, "classifier", ["service.py"])

    def offer(self, bad=False):
        shutil.copyfile(factory.FIXTURE / "fixed/service.py", self.exp / "service.py")
        if bad:
            (self.exp / "index.html").write_text("extra")
        factory.git(self.exp, "-c", "user.name=Trial", "-c", "user.email=trial@example.org",
                    "commit", "-qam", "scored trial")
        head = factory.git(self.exp, "rev-parse", "HEAD")
        factory.git(self.repo, "fetch", "-q", str(self.exp), head)
        reports = []
        for revision in (self.row["base"], head):
            path = self.folder / (revision + ".json")
            path.write_text(json.dumps(test_hillclimb.example(revision, revision == head)))
            reports.append(path)
        return owners.handoff(self.repo, self.exp, self.row["id"], "DEMO-2", reports)

    def drive(self, seen):
        def invoke(cfg, phase, prompt):
            key = cfg.get("_ticket")
            if key == "DEMO-2" and phase == "ship":
                self.assertIn("gwstack-candidate.patch", prompt)
                factory.git(cfg["repo"], "apply", ".git/gwstack-candidate.patch")
            seen.append((phase, key))
            return factory.scripted(cfg, phase, prompt)
        with patch.object(r.codex, "invoke", side_effect=invoke), \
                patch.object(r.codex, "verification_prefix", return_value=[]), \
                patch.object(r.proof, "_job", return_value=(0, None)):
            return asyncio.run(r.loop(self.cfg, notify=lambda _: None))

    def test_independent_ticket_then_handoff_and_fresh_review(self):
        seen = []
        self.assertFalse(r.completed(self.drive(seen)))
        self.assertEqual(seen, [("ship", "DEMO-3"), ("review", "DEMO-3")])
        self.assertRaises(r.ship.Stop, r.ship.work_left, self.cfg)
        offered = self.offer()
        self.assertEqual(offered["files"], ["service.py"])
        self.assertRaises(ValueError, owners.release, self.repo, self.row["id"])
        self.assertRaises(ValueError, owners.accepted, self.repo, "DEMO-2", self.repo, "HEAD")
        steps = self.drive(seen)
        self.assertTrue(r.completed(steps), str(steps[-1])[:420])
        self.assertEqual(seen[2:], [("ship", "DEMO-2"), ("review", "DEMO-2"), ("sweep", None), ("review", None)])
        self.assertEqual(owners.load(self.repo), [])

    def test_read_only_visibility_conflicts_locks_and_release(self):
        report = gwstack_reconcile.report(self.repo)
        self.assertEqual(report["ownership"][0]["deferred"], ["DEMO-2"])
        preview = gwstack_recut.inventory(self.repo)
        self.assertEqual(preview["ownership"], report["ownership"])
        self.assertEqual(owners.load(self.exp), [self.row])
        self.assertRaises(ValueError, owners.claim, self.repo, self.exp, "other", ["SERVICE.py"])
        self.assertRaises(ValueError, owners.claim, self.repo, self.exp, "other", ["../lib"])
        self.assertRaises(ValueError, owners.release, self.repo, "stale")
        with owners.lock(self.repo, "ship"):
            self.assertRaises(ValueError, owners.claim, self.repo, self.exp, "other", ["lib"])
        self.assertRaises(r.ship.Stop, owners.clear, self.repo)
        self.assertEqual([k for k, _ in r.parallel.select(self.cfg, 10)], ["DEMO-3"])
        owners.release(self.repo, self.row["id"])
        self.assertNotEqual(preview["source_digest"], gwstack_recut.inventory(self.repo)["source_digest"])
        self.assertEqual(len(r.parallel.select(self.cfg, 10)), 2)

    def test_approved_wait_does_not_spend_on_a_coordinator(self):
        self.cfg["loop"]["ownership_wait_seconds"] = 90
        seen = []
        async def during(delay):
            self.assertEqual(seen, [("ship", "DEMO-3"), ("review", "DEMO-3")])
            self.offer()
        with patch.object(r.asyncio, "sleep", side_effect=during):
            steps = self.drive(seen)
        self.assertTrue(r.completed(steps), str(steps[-1])[:420])
        self.assertEqual(r.spent_today(self.cfg), 6)
        self.assertEqual(owners.load(self.repo), [])

    def test_bad_candidate_and_corrupt_ledger_hold(self):
        self.assertRaises(ValueError, self.offer, True)
        self.assertEqual(owners.load(self.repo), [self.row])
        owners.location(self.repo).write_text("broken")
        self.assertEqual(r.ship.gwstack_queue.decide(self.repo, local_plan=True)["action"], "blocked")
        self.assertEqual(gwstack_reconcile.report(self.repo)["baseline"], "unavailable")

    def test_stale_candidate_cannot_land_or_release_on_wrong_head(self):
        proposed = self.offer()
        (self.repo / "service.py").write_text("other change")
        factory.git(self.repo, "commit", "-qam", "unrelated owner changed same path")
        self.assertRaises(ValueError, owners.supply, self.repo, "DEMO-2", self.exp)
        self.assertRaises(ValueError, owners.withdraw, self.repo, self.row["id"], self.row["base"])
        owners.withdraw(self.repo, self.row["id"], proposed["head"])
        self.assertEqual(owners.load(self.repo), [self.row])
        self.assertRaises(r.ship.Stop, r.delivery.publish_ticket,
                          dict(self.cfg, delivery={"publish_tickets": True}),
                          {"branch": "feature/import", "ticket": "DEMO-2"}, None, None)

    def test_readiness_preserves_dependent_and_independent_work(self):
        grant, live = test_ready.fixture()
        with patch.object(owners, "load", return_value=[dict(self.row, paths=["web/A"])]):
            result = gwstack_ready.reconcile(grant, live, "timer", now=lambda: 100, repo=self.repo)
        self.assertEqual([c["issue"] for c in result["changes"] if c["action"] == "ready"], ["C"])

    def test_block_by_check_or_declared_dependency(self):
        owners.release(self.repo, self.row["id"])
        owners.claim(self.repo, self.exp, "params", ["src/model"], checks=["checks.1"], tickets=["DEMO-3"])
        self.assertEqual(r.parallel.select(self.cfg, 10), [])
