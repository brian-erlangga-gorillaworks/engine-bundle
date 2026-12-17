"""Local sweep galleries, including report-only and untrusted table text."""
import asyncio
import base64
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
import gwstack_runner as runner  # noqa: E402

gallery = runner.gallery
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")


class GalleryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)

    def fixture(self, folder):
        (folder / "evidence").mkdir(parents=True)
        (folder / "evidence/test.png").write_bytes(PNG)
        (folder / "evidence/private.png").write_bytes(b"never collect")
        (folder / "report.md").write_text(
            "# Product UI\n| **B01** | </script><b>bug</b> | Retry | [Card](evidence/test.png) |\n"
            "| P02 | Layout | Fix | [Test](evidence/test.png) |\n")
        (folder / "screens.md").write_text(
            "| State | Spanish 600 | Japanese 800 |\n|---|---|---|\n"
            "| Upload | [Open](evidence/test.png) | [Open](evidence/test.png) |\n")

    def test_embeds_only_indexed_captures_once_and_escapes_html(self):
        folder = self.repo / ".engine/sweep/run"
        self.fixture(folder)
        result = gallery.generate(self.repo, "run")
        html = (self.repo / result["path"]).read_text(encoding="utf-8")
        self.assertEqual((result["screenshots"], result["scenarios"]), (1, 1))
        self.assertNotIn("never collect", html)
        self.assertNotIn("</script><b>", html)
        self.assertEqual(html.count("data:image/png;base64,"), 1)
        data = json.loads(html.split("const {rows,pics,title}=")[1].split(";\n")[0])
        self.assertEqual([r[0] for r in data["rows"]], ["B01", "P02", "S01"])
        self.assertEqual([pair[0] for pair in data["rows"][-1][3]], ["Spanish 600", "Japanese 800"])

    def test_rejects_missing_external_or_unindexed_paths(self):
        folder = self.repo / ".engine/sweep/run"
        self.fixture(folder)
        for path in ("evidence/missing.png", "evidence/../test.png", "https://invalid.test/x.png",
                     "evidence/private.png"):
            (folder / "report.md").write_text(f"| B03 | Missing | [Issue]({path}) |\n")
            with self.assertRaises(ValueError):
                gallery.generate(self.repo, "run")
        with self.assertRaises(ValueError):
            gallery.generate(self.repo, "../run")

    def test_runner_scopes_gallery_to_this_invocation(self):
        self.fixture(self.repo / ".engine/sweep/yesterday")

        async def fake(cfg, spell, text, budget):
            if "current" in text:
                folder = self.repo / re.search(r"\.engine/sweep/[\w-]+", text)[0]
                self.fixture(folder)
            return {"report": {"gallery": {"path": "stale.html"}}}
        with patch.object(runner, "_session", side_effect=fake):
            for provider in ("codex", "claude"):
                cfg = {"provider": provider, "repo": str(self.repo)}
                res = asyncio.run(runner.run_spell(cfg, "sweep --report-only", "current"))
                self.assertTrue((self.repo / res["report"]["gallery"]["path"]).is_file())
                res = asyncio.run(runner.run_spell(cfg, "sweep", "empty"))
                self.assertNotIn("gallery", res["report"])
        self.assertFalse((self.repo / ".engine/sweep/.corrections").exists())
