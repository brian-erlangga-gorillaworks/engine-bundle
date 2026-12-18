"""Small offline regressions for the host/agent boundary, without private fixtures."""
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
import gwstack_runner as runner


class HeadlessPrompts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cfg = runner.load_config(os.devnull)
        self.cfg.update(repo=temp.name, provider="codex")

    def render(self, phase, request="", **options):
        cfg = dict(self.cfg, **options)
        return runner.codex.prompt(cfg, phase, "feature/demo", "c" * 40, request)

    def test_isolated_builder_keeps_holds_and_approved_scope(self):
        self.cfg["codex"]["ticket_checks"] = {"T-1": ["test"]}
        prompt = self.render("ship", _ticket="T-1")
        for phrase in ("WAIT_FOR", "Leave plan", "Never silently rebaseline", "human holds",
                       "Keep experimental candidates separate", "Prove that writes survive a reload"):
            self.assertIn(phrase, prompt)
        for directive in ("worktree ensure", "gwstack_ready.py", "remove readiness on claim"):
            self.assertNotIn(directive, prompt)

    def test_batch_repair_preserves_pipeline_and_correction_playbooks(self):
        correct = "skills/correct/SKILL.md"
        prompt = self.render("ship", correct, _repair_targets=["checks.1"])
        self.assertIn((Path(self.cfg["engine"]) / correct).read_text(encoding="utf8"), prompt)
        self.assertIn("Preserve the approved baseline", prompt)
        self.assertIn("Prioritize these runner checks: checks.1", prompt)
        self.assertNotIn("worktree ensure", prompt)

    def test_check_advice_follows_host_evidence(self):
        for count in (None, 0, 6):
            with self.subTest(count=count):
                prompt = self.render("sweep", _sweep_folder=".engine/sweep/current", _verified_cases=count)
                self.assertIn("reproducing bugs", prompt)
                self.assertEqual("Prioritize running existing checks" in prompt, not count)
                self.assertEqual("host already ran" in prompt, bool(count))
                if count:
                    self.assertIn("Perform the full exploratory sweep", prompt)
                    self.assertIn("Do not rerun those commands", " ".join(prompt.split()))
