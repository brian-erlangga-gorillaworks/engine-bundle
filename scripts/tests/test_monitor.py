"""Synthetic CLI processes only, including native process-tree termination."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
import gwstack_runner as runner  # noqa: E402
from gwstack_monitor import Monitor  # noqa: E402

codex = runner.codex


class MonitorTest(unittest.TestCase):
    def setUp(self):
        self.cfg = runner.load_config(os.devnull)
        self.cfg.update(provider="codex", repo=str(Path.cwd()))

    def invoke(self, code, hard=5, idle=1):
        self.cfg["codex"].update(timeout_seconds=hard, idle_seconds=idle)
        native = subprocess.Popen

        def launch(args, **kwargs):
            if args[0] == "fake":
                args = [sys.executable, "-B", "-u", "-c", code, *args[1:]]
            return native(args, **kwargs)

        with patch.object(codex.subscription, "authorize"), patch.object(codex, "cli", return_value="fake"), patch.object(codex, "require_chatgpt"), patch.object(subprocess, "Popen", side_effect=launch):
            return codex.invoke(self.cfg, "ship", "test")

    def test_heartbeats_do_not_prevent_idle_timeout(self):
        with self.assertRaisesRegex(runner.ship.Stop, "inactivity") as caught:
            self.invoke("""
import time
print('{"type":"item.completed","item":{"type":"command_execution","exit_code":0,"output":"private"}}')
print('{"type":"token_count","info":{"total_token_usage":{"input_tokens":45}}}')
while True:
    print('{"type":"heartbeat"}')
    time.sleep(.1)
""")
        usage = caught.exception.usage
        self.assertTrue(caught.exception.timed_out)
        self.assertEqual(usage["stop_reason"], "idle")
        self.assertEqual(usage["tokens_in"], 45)
        self.assertNotIn("tokens_out", usage)
        self.assertEqual(usage["activity"]["commands_succeeded"], 1)
        self.assertNotIn("private", json.dumps(usage))

    def test_productive_session_gets_time_but_never_exceeds_hard_cap(self):
        with self.assertRaises(runner.ship.Stop) as caught:
            self.invoke("""
import time
while True:
    print('{"type":"item.completed","item":{"type":"agent_message"}}')
    time.sleep(.15)
""", hard=2)
        self.assertEqual(caught.exception.usage["stop_reason"], "timeout")
        self.assertGreater(caught.exception.usage["activity"]["items_completed"], 3)

    def test_turn_and_cumulative_snapshots_do_not_stack(self):
        m = Monitor()
        m.consume(['{"type":"turn.updated","usage":{"input_tokens":5}}',
                   '{"type":"turn.completed","usage":{"input_tokens":15}}',
                   '{"type":"turn.updated","usage":{"input_tokens":7}}',
                   '{"type":"turn.failed","usage":{"input_tokens":10}}',
                   '{"type":"token_count","info":{"total_token_usage":{"input_tokens":25}}}'])
        self.assertEqual(m.metrics()["tokens_in"], 25)
        self.assertEqual(m.turns, 1)

    def test_failed_shell_blocks_even_with_report_and_usage(self):
        with self.assertRaisesRegex(runner.ship.Stop, "working shell") as caught:
            self.invoke("""
import pathlib, sys
pathlib.Path(sys.argv[sys.argv.index('--output-last-message')+1]).write_text('{}')
print('{"type":"item.completed","item":{"type":"command_execution","exit_code":1}}')
print('{"type":"turn.completed","usage":{"input_tokens":8}}')
""", idle=0)
        self.assertEqual(caught.exception.usage["tokens_in"], 8)
        self.assertFalse(caught.exception.timed_out)

    def test_invalid_idle_budget(self):
        with patch.object(codex, "cli", return_value=None):
            for value in (-1, True, 1.1):
                self.cfg["codex"]["idle_seconds"] = value
                self.assertTrue(any("idle_seconds" in message for message in codex.check(self.cfg)))
