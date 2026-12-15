"""Timeout checkpoints only touch disposable local feature checkouts."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gwstack_factory as factory
import gwstack_recovery as recovery


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = factory.setup(Path(tmp.name), 1, False)
        self.cfg["codex"]["recover_timeout"] = True
        self.repo = Path(self.cfg["repo"])
        self.plan = self.repo / ".engine/plan.md"
        self.args = self.cfg, "feature/import", factory.git(self.repo, "rev-parse", "HEAD")
        self.snapshot = recovery.capture(*self.args)
        self.assertIsNotNone(self.snapshot)

    def refuse(self):
        with self.assertRaises(recovery.ship.Stop):
            recovery.resume(*self.args, self.snapshot)
        self.assertEqual(factory.git(self.repo, "rev-parse", "HEAD"), self.args[2])
        self.assertFalse(factory.git(self.repo, "diff", "--cached", "--name-only"))

    def test_checkpoint_only_local_planned_edits_tests_and_status(self):
        self.plan.write_text(factory.PLAN.replace("| ready |", "| done |", 1))
        (self.repo / "service.py").write_text("work_in_progress = True\n")
        (self.repo / "test_retry.py").write_text("assert True\n")
        result = recovery.resume(*self.args, self.snapshot)
        self.assertIn("unverified", result)
        self.assertIn("WIP", factory.git(self.repo, "log", "-1", "--format=%s"))
        self.assertEqual(factory.git(self.repo, "rev-parse", "HEAD^"), self.args[2])
        self.assertFalse(factory.git(self.repo, "status", "--porcelain"))
        self.assertEqual(factory.git(self.repo, "rev-parse", "main"), self.args[2])
        with self.assertRaises(recovery.ship.Stop):
            recovery.resume(*self.args, self.snapshot)

    def test_unsafe_edits_untouched(self):
        for name in ("unplanned.py", "tests/secret.txt", "tests/.env", "tests/auth/routes.py", "tests/gwstack/a.py"):
            with self.subTest(name=name):
                path = self.repo / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("untouched")
                self.refuse()
                self.assertEqual(path.read_text(), "untouched")
                path.unlink()
        (self.repo / "service.py").write_text("password = 'synthetic-placeholder'\n")
        self.refuse()
        (self.repo / "service.py").unlink()
        self.refuse()
        self.assertFalse((self.repo / "service.py").exists())

    def test_pending_rule_allows_checkpoint_but_never_approval(self):
        factory.r.correct.record(self.repo, self.args[2], [
            dict(kind="stale-result", ticket=t) for t in ("DEMO-2", "DEMO-3")])
        captured = recovery.capture(*self.args)
        self.assertIsNotNone(captured)
        (self.repo / "service.py").write_text("work_in_progress = True\n")
        self.assertIn("unverified", recovery.resume(*self.args, captured))
        with self.assertRaisesRegex(recovery.ship.Stop, "prevention check"):
            recovery.proof.plan(self.repo)

    def test_contract_and_plan_edits_refused(self):
        for edited in (factory.PLAN + "| DEMO-4 | Extra | backend | | todo | | other.py |\n",
                       factory.PLAN.replace("| ready |", "| parked |"), factory.PLAN.replace("service.py", "a.py")):
            self.plan.write_text(edited)
            self.refuse()
        self.plan.write_text(factory.PLAN)
        with (self.repo / ".engine/config.yaml").open("a") as stream:
            stream.write("\n# changed contract\n")
        self.refuse()

    def test_resilience_trial_contract(self):
        with tempfile.TemporaryDirectory() as root:
            cfg = factory.setup(Path(root), 1, False, resilience=True)
            jobs, count, _ = recovery.proof.plan(cfg["repo"])
            self.assertEqual(count, 6)
            self.assertEqual([key for key, _, _ in jobs], ["e2e"] + [f"checks.{n}" for n in range(1, 7)])
            self.assertTrue(factory.r.correct.first_failure(cfg["repo"]))
            self.assertTrue(cfg["codex"]["recover_timeout"])
            self.assertEqual(cfg["codex"]["run_sessions"], 7)
            self.assertLess(cfg["codex"]["idle_seconds"], cfg["codex"]["timeout_seconds"])

    def test_dirty_start_staged_work_and_opt_out(self):
        self.assertIn("Retry", recovery.resume(*self.args, self.snapshot))
        self.cfg["codex"]["recover_timeout"] = False
        self.assertIsNone(recovery.capture(*self.args))
        self.cfg["codex"]["recover_timeout"] = True
        (self.repo / "service.py").write_text("local = True\n")
        self.assertIsNone(recovery.capture(*self.args))
        factory.git(self.repo, "add", "service.py")
        with self.assertRaises(recovery.ship.Stop):
            recovery.resume(*self.args, self.snapshot)
        self.assertEqual(factory.git(self.repo, "diff", "--cached", "--name-only"), "service.py")
