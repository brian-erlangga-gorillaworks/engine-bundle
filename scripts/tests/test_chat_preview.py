"""The interactive entry point must be useful without model calls, setup or project writes."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
PREVIEW = ROOT / "codex/skills/gwstack-chat/scripts/preview.py"


class PreviewTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "feature checkout"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "feature/demo")
        self.git("commit", "--allow-empty", "-qm", "first")

    def git(self, *args):
        return subprocess.check_output(["git", "-c", "user.name=Test", "-c", "user.email=test", *args],
                                       cwd=self.repo, encoding="utf-8").strip()

    def preview(self, *extra):
        home = str(self.repo.parent)
        output = subprocess.check_output([sys.executable, "-B", str(PREVIEW), "--repo", str(self.repo), *extra],
                                         cwd=self.repo, encoding="utf-8",
                                         env={**os.environ, "HOME": home, "USERPROFILE": home})
        self.assertEqual(Path(json.loads(output)["bundle"]), ROOT)
        return json.loads(output)

    def test_handoff_is_explicit_scoped_and_only_reads_brief(self):
        folder = self.repo.parent / ".gwstack-runner/handoffs/notes"
        folder.mkdir(parents=True)
        (folder / "BRIEF.md").write_text("Compact summary")
        (folder / "evidence.md").write_text("Larger evidence")
        self.assertNotIn("handoff", self.preview())
        for repo, branch in [(self.repo, "feature/other"), (self.repo.parent, "feature/demo"),
                             (self.repo, "feature/demo")]:
            (folder / "checkout.json").write_text(json.dumps({"repo": str(repo), "branch": branch}))
            result = self.preview("--handoff", "notes")["handoff"]
            if repo == self.repo and branch == "feature/demo":
                self.assertEqual(result["brief"], "Compact summary")
                self.assertNotIn("Larger evidence", str(result))
            else:
                self.assertIn("error", result)
                self.assertNotIn("Compact summary", str(result))

    def test_no_config_is_read_only_and_does_not_emit_private_data(self):
        (self.repo / "personal notes").write_text("private data")
        before = self.git("status", "--short")
        result = self.preview()
        self.assertEqual(result["branch"], "feature/demo")
        self.assertEqual(result["head"], self.git("rev-parse", "--short", "HEAD"))
        self.assertIsNone(result["behind"])
        self.assertTrue(result["blockers"])
        self.assertNotIn("personal notes", str(result))
        self.assertNotIn("private data", str(result))
        self.assertFalse((self.repo / ".engine").exists())
        self.assertEqual(self.git("status", "--short"), before)

    def test_action_models_are_available_before_project_setup(self):
        self.assertNotIn("target", self.preview())
        for action in ("spec", "mock", "ticket", "ship", "sweep", "fix"):
            result = self.preview("--action", action)
            model = "gpt-6.3-astra" if action in ("spec", "mock", "ticket") else "gpt-6.2-sol"
            self.assertEqual(result["target"], {"model": model, "effort": "medium" if action == "fix" else "high"})
            if action == "ship":
                self.assertEqual(result["reviewer"], {"model": "gpt-6.3-astra", "effort": "high"})
                self.assertEqual(result["escalation"], {"model": "gpt-6.3-astra", "effort": "high"})

    def test_hours_exhausted_explains_hold_without_resetting_it(self):
        subprocess.check_output([sys.executable, str(ROOT / "scripts/gwstack.py"),
                                 "--repo", str(self.repo), "init"], cwd=ROOT)
        eng = self.repo / ".engine"
        config = eng / "config.yaml"
        import re
        config.write_text(re.sub(r"daily_agent_hours: [0-9]+", "daily_agent_hours: 0",
                                 config.read_text(encoding="utf-8")), encoding="utf-8")
        before = (eng / "status.json").read_bytes()
        result = self.preview("--action", "ship")
        self.assertEqual(result["hours"], dict(recorded=0, daily_limit=0, open_entries=0))
        self.assertIn("Daily agent hours exhausted", " ".join(result["blockers"]))
        self.assertEqual((eng / "status.json").read_bytes(), before)

    def test_preview_reports_known_drift_and_contract_without_dispatch(self):
        subprocess.check_output([sys.executable, str(ROOT / "scripts/gwstack.py"),
                                 "--repo", str(self.repo), "init"], cwd=ROOT)
        eng = self.repo / ".engine"
        (eng / "golden/golden.yaml").write_text("checks:\n  - check: List\n    kind: flow\n    path: [list]\n")
        (eng / "plan.md").write_text("## Milestone 0\n| T1 | List | frontend | | todo | |\n")
        self.git("add", ".")
        self.git("commit", "-qm", "set up")
        self.git("checkout", "-qb", "ahead")
        self.git("commit", "--allow-empty", "-qm", "second")
        self.git("checkout", "-q", "feature/demo")
        self.git("branch", "--set-upstream-to=ahead")
        previous = (eng / "status.json").read_bytes()
        result = self.preview()
        self.assertEqual(result["behind"], 1)
        self.assertEqual(result["local_queue"], "dispatch")
        self.assertEqual(result["acceptance_cases"], 1)
        self.assertEqual((eng / "status.json").read_bytes(), previous)
        self.assertFalse((eng / "report.json").exists())
        self.assertEqual(self.git("status", "--short"), "")
