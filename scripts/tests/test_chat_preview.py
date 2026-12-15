"""The interactive entry point must be useful without model calls, setup or project writes."""
import json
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

    def preview(self):
        output = subprocess.check_output([sys.executable, "-B", str(PREVIEW), "--repo", str(self.repo)],
                                         cwd=self.repo, encoding="utf-8")
        self.assertEqual(Path(json.loads(output)["bundle"]), ROOT)
        return json.loads(output)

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
