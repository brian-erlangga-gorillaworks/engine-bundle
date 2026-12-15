"""Exercise the native CLI adapter without an account, network or model."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
import gwstack_runner as runner  # noqa: E402

codex = runner.codex


class CodexTest(unittest.TestCase):
    def setUp(self):
        self.cfg = runner.load_config(os.devnull)
        self.cfg.update(provider="codex", repo=str(Path.cwd()))

    def test_cli_contract_and_session_isolation(self):
        with tempfile.TemporaryDirectory(prefix="codex example ") as folder:
            script = Path(folder, "fake.py")
            script.write_text("""
import json, os, pathlib, sys
args = sys.argv
arg = lambda name: args[args.index(name) + 1]
phase = os.environ['GWSTACK_PHASE']
assert arg('--sandbox') == ('read-only' if phase == 'review' else 'workspace-write')
assert arg('--model') == ('gpt-6.3-astra' if phase == 'review' else 'gpt-6.2-sol')
assert 'model_reasoning_effort=high' in args
assert '--ephemeral' in args and 'approval_policy=never' in args
assert '--ignore-user-config' in args and '--dangerously-bypass-approvals-and-sandbox' not in args
assert 'ANTHROPIC_API_KEY' not in os.environ and 'CODEX_THREAD_ID' not in os.environ
assert os.environ['GWSTACK_LINEAR'] == 'off'
assert sys.stdin.buffer.read().decode('utf-8') == 'Hello & %TEST%'
spec = json.loads(pathlib.Path(arg('--output-schema')).read_text())
assert spec['additionalProperties'] is False and sorted(spec['required']) == sorted(spec['properties'])
pathlib.Path(arg('--output-last-message')).write_text(json.dumps({'phase': phase}))
print(json.dumps({'type':'item.completed','item':{'type':'command_execution','exit_code':0}}))
print(json.dumps({'type':'turn.completed','usage':{'input_tokens':53,'cached_input_tokens':18,'output_tokens':3}}))
""", encoding="utf-8")
            popen = codex.subprocess.Popen

            def launch(argv, **kwargs):
                self.assertEqual(argv[1], "exec")
                return popen([sys.executable, str(script), *argv[1:]], **kwargs)

            with patch.object(codex, "cli", return_value="codex"), patch.object(
                    codex.subprocess, "Popen", side_effect=launch), patch.object(
                    os, "environ", {**os.environ, "ANTHROPIC_API_KEY": "dummy", "CODEX_THREAD_ID": "parent"}):
                for phase in ("ship", "sweep", "review"):
                    result, usage = codex.invoke(self.cfg, phase, "Hello & %TEST%")
                    self.assertEqual(result, {"phase": phase})
                    self.assertEqual(usage["requested"], codex.target(self.cfg, phase))
                    self.assertEqual(usage["tokens_in"], 53)
                    self.assertEqual(usage["tokens_cache_read"], 18)
                    self.assertEqual(usage["tokens_out"], 3)

    def test_overrides_keep_review_independent(self):
        self.cfg["codex"].update(model="custom", effort="medium")
        for phase in ("ship", "sweep"):
            self.assertEqual(codex.target(self.cfg, phase), {"model": "custom", "effort": "medium"})
        self.assertEqual(codex.target(self.cfg, "review"), {"model": "gpt-6.3-astra", "effort": "high"})
        self.cfg["codex"].update(reviewer_model="checker", reviewer_effort="xhigh")
        self.assertEqual(codex.target(self.cfg, "review"), {"model": "checker", "effort": "xhigh"})

    def test_no_usable_shell_fails_even_if_turn_completed(self):
        with self.assertRaisesRegex(runner.ship.Stop, "working shell"):
            codex.metrics([b'{"type":"turn.completed"}'])

    def test_limits_and_claude_settings(self):
        with patch.object(codex, "cli", return_value=None):
            self.cfg.update(_usd_configured=True)
            self.cfg["codex"]["run_sessions"] = 0
            issues = runner.check_config(self.cfg)
        self.assertTrue(any("session limits" in issue for issue in issues))
        self.assertTrue(any("positive integer" in issue for issue in issues))
        self.assertFalse(any("ANTHROPIC" in issue for issue in issues))
