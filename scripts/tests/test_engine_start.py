from contextlib import redirect_stdout
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import engine_start


class KickoffTest(unittest.TestCase):
    def test_launches_the_agent_in_the_product_with_one_literal_prompt(self):
        with tempfile.TemporaryDirectory(prefix="studio product ") as dirname:
            product = Path(dirname).resolve()
            idea = 'Build a "review panel" for $hours & notes'
            with patch.object(engine_start, "codex_command", return_value=["codex"]), patch.object(
                engine_start.subprocess, "run"
            ) as launch:
                launch.return_value.returncode = 7
                self.assertEqual(engine_start.main(["--repo", dirname, "--idea", idea]), 7)
                argv = launch.call_args.args[0]
                self.assertEqual(argv[:-1], ["codex", "--cd", str(product), "--add-dir", str(engine_start.ENGINE), "--"])
                self.assertIn(idea, argv[-1])
                self.assertIn("KICKOFF.md", argv[-1])
                self.assertEqual(launch.call_args.kwargs, {"cwd": product})
                self.assertFalse(list(product.iterdir()))

    def test_preview_needs_no_cli_and_makes_no_changes(self):
        with tempfile.TemporaryDirectory() as dirname, patch.object(engine_start, "codex_command") as cli:
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(engine_start.main(["--repo", dirname, "--idea", "Review the current product", "--preview"]), 0)
            self.assertIn("before creating one", output.getvalue())
            cli.assert_not_called()
            self.assertFalse(list(Path(dirname).iterdir()))
