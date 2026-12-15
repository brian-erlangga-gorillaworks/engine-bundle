import asyncio
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "runner"))
import gwstack_runner as r  # noqa: E402

PROTECTED = ["main", "master", "release/*"]


class GuardTest(unittest.TestCase):
    def test_denies(self) -> None:
        for cmd in ["git push origin main", "git push origin HEAD:main", "git push -u origin release/1.2",
                    "git push --force origin feature/x", "git push origin :feature/x", "git push origin --delete feature/x",
                    "cd app && git push origin +HEAD:master", "gh pr merge 12 --squash",
                    "gh api -X PUT repos/o/r/pulls/3/merge", "git branch -D feature/x", "vercel deploy --prod",
                    "terraform apply -auto-approve", "kubectl apply -f k8s/", "fly deploy"]:
            self.assertIsNotNone(r.guard_bash(cmd, PROTECTED), cmd)

    def test_allows(self) -> None:
        for cmd in ["git push origin HEAD:feature/pdf-import", "git push origin feature/x", "git pull --rebase origin main",
                    "git fetch origin main", "git log main..HEAD", "npm test", "gh api repos/o/r/pulls/3",
                    "git diff main...HEAD", "git checkout -b fix-x",
                    "python3 ~/code/engine-bundle/scripts/gwstack_review.py merge --pr 12 --ai low"]:
            self.assertIsNone(r.guard_bash(cmd, PROTECTED), cmd)


class PromptTest(unittest.TestCase):
    def test_build_prompt(self) -> None:
        self.assertEqual(r.build_prompt("ship"), "/gwstack:ship")
        self.assertEqual(r.build_prompt("sweep --fix", "x"), "/gwstack:sweep --fix x")
        with self.assertRaises(ValueError):
            r.build_prompt("deploy")

    def test_labels(self) -> None:
        self.assertEqual(r.spell_for_labels(["bug", "gw:ship"]), "ship")
        self.assertEqual(r.spell_for_labels(["gw:loop"]), "loop")
        self.assertIsNone(r.spell_for_labels(["gw:done", "gw:deploy"]))


READY = {"outcome": "done", "golden": {"pass": 6, "total": 6}, "pipeline_eval": {"passed": True, "summary": "6/6"}, "open_bugs": 0}


class LoopTest(unittest.TestCase):
    def cfg(self) -> dict:
        cfg = r.load_config(os.devnull)
        cfg["state_dir"] = tempfile.mkdtemp()
        cfg["budget"]["daily_usd"] = 100
        cfg["budget"]["run_usd"] = 30
        return cfg

    def test_ready_needs_everything(self) -> None:
        self.assertTrue(r.ready_for_owner(READY))
        self.assertFalse(r.ready_for_owner({**READY, "open_bugs": 2}))
        self.assertFalse(r.ready_for_owner({**READY, "pipeline_eval": {"passed": False}}))
        self.assertFalse(r.ready_for_owner({**READY, "golden": {"pass": 5, "total": 6}}))
        self.assertFalse(r.ready_for_owner({**READY, "golden": {"pass": 0, "total": 0}}))
        self.assertFalse(r.ready_for_owner({**READY, "outcome": "progress"}))

    def test_next_step(self) -> None:
        self.assertEqual(r.next_step([]), "ship")
        self.assertEqual(r.next_step([{"spell": "ship", "subtype": "error_max_turns", "report": {"outcome": "progress"}}]), "ship")
        self.assertIsNone(r.next_step([{"spell": "ship", "report": READY}]))
        self.assertIsNone(r.next_step([{"spell": "ship", "report": {"outcome": "needs_owner"}}]))
        self.assertIsNone(r.next_step([{"spell": "ship", "subtype": "error_max_budget_usd", "report": {}}]))
        self.assertIsNone(r.next_step([{"spell": "ship", "report": {"outcome": "progress"}}] * 3, max_cycles=3))

    def test_loop_resumes_until_ready_then_pings(self) -> None:
        cfg, pings, calls = self.cfg(), [], []
        reports = [{"outcome": "progress", "open_bugs": 4}, READY]

        async def fake(cfg, spell, text, budget):
            calls.append((spell, text, budget))
            return {"spell": spell, "ok": True, "subtype": "success", "cost_usd": 12.0, "seconds": 1, "turns": 1,
                    "report": reports[len(calls) - 1]}

        steps = asyncio.run(r.loop(cfg, "DEMO-1 PDF import", notify=pings.append, runner=fake))
        self.assertEqual([c[0] for c in calls], ["ship", "ship"])
        self.assertEqual(calls[1][1], "resume")
        self.assertEqual(len(steps), 2)
        self.assertIn("Ready for your QA pass", pings[-1])
        self.assertAlmostEqual(r.spent_today(cfg), 24.0)

    def test_loop_stops_at_daily_cap(self) -> None:
        cfg, pings = self.cfg(), []
        r.add_spend(cfg, 99.5)

        async def never(*a):
            raise AssertionError("must not run past the cap")

        asyncio.run(r.loop(cfg, notify=pings.append, runner=never))
        self.assertIn("daily spend cap", pings[-1])


if __name__ == "__main__":
    unittest.main()


class ModelTest(unittest.TestCase):
    def test_lead_model_from_project_then_override(self) -> None:
        import subprocess
        repo = tempfile.mkdtemp()
        subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "gwstack.py"), "--repo", repo, "init"], capture_output=True, check=True)
        cfg = r.load_config(os.devnull)
        cfg["repo"] = repo
        self.assertEqual(r.lead_model(cfg), ("claude-sonnet-5-5", "medium"))
        cfg["model"], cfg["effort"] = "claude-opus-5-5", "high"
        self.assertEqual(r.lead_model(cfg), ("claude-opus-5-5", "high"))

    def test_sweeper_dispatch_falls_back_to_qa(self) -> None:
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import gwstack
        cfg = {"mode": "lite", "models": {"lite": {"qa": {"claude": "claude-opus-5-5"}}}}
        self.assertIn("model=claude-opus-5-5", gwstack.dispatch(cfg, [], "sweeper", None, None, False))
        cfg["models"]["lite"]["sweeper"] = {"claude": "claude-haiku-5-5", "effort": "low"}
        self.assertIn("model=claude-haiku-5-5", gwstack.dispatch(cfg, [], "sweeper", None, None, False))
