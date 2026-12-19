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
                    "terraform apply -auto-approve", "kubectl apply -f k8s/", "fly deploy",
                    # A builder's pkill -f "dotnet test" once matched the runner's own command line.
                    'pkill -f "dotnet test"; pkill -f testhost; cd tests && dotnet test', "killall dotnet",
                    "sudo pkill node", "kill $(pgrep -f testhost)", "pgrep -f vitest | xargs kill -9",
                    "kill -9 -1", "kill 0"]:
            self.assertIsNotNone(r.guard_bash(cmd, PROTECTED), cmd)

    def test_allows(self) -> None:
        for cmd in ["git push origin HEAD:feature/pdf-import", "git push origin feature/x", "git pull --rebase origin main",
                    "git fetch origin main", "git log main..HEAD", "npm test", "gh api repos/o/r/pulls/3",
                    "git diff main...HEAD", "git checkout -b fix-x",
                    "python3 ~/code/engine-bundle/scripts/gwstack_review.py classify --ai low",
                    "timeout 600 dotnet test", "kill $!", "kill -0 $pid && echo alive", "kill -9 12345",
                    "pgrep -f testhost", "grep -r skill docs/"]:
            self.assertIsNone(r.guard_bash(cmd, PROTECTED), cmd)


class LeadSleepTest(unittest.TestCase):
    def test_the_lead_cannot_sleep_for_long(self) -> None:
        for cmd in ["sleep 590", "sleep 60; sleep 90", "sleep 5m && gwstack.py queue", "sleep 1h"]:
            self.assertIsNotNone(r.lead_sleep(cmd), cmd)
        for cmd in ["sleep 60", "sleep 30; git status", "dotnet test", "echo nosleep 900"]:
            self.assertIsNone(r.lead_sleep(cmd), cmd)


class FreshImportTest(unittest.TestCase):
    def test_a_changed_module_is_reloaded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "gw_fresh_probe.py")
            with open(path, "w") as fh:
                fh.write("VALUE = 1\n")
            sys.path.insert(0, tmp)
            self.addCleanup(sys.path.remove, tmp)
            self.addCleanup(sys.modules.pop, "gw_fresh_probe", None)
            self.assertEqual(r.fresh("gw_fresh_probe").VALUE, 1)
            with open(path, "w") as fh:
                fh.write("VALUE = 2\n")
            os.utime(path, ns=(1, 10**18))
            self.assertEqual(r.fresh("gw_fresh_probe").VALUE, 2)
            self.assertEqual(r.fresh("gw_fresh_probe").VALUE, 2)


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


if __name__ == "__main__":
    unittest.main()
