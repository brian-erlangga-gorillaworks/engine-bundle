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

    def test_login_is_checked_before_each_call(self):
        env = {"CODEX_API_KEY": "test", "OPENAI_API_KEY": "test", "OPENAI_BASE_URL": "test",
               "ANTHROPIC_API_KEY": "test", "AZURE_OPENAI_API_KEY": "test", "CODEX_HOME": "profile"}
        with patch.dict(os.environ, env):
            safe = codex.environment(self.cfg, "ship")
        self.assertEqual(set(safe).intersection(env), {"CODEX_HOME"})
        with patch.object(codex, "cli", return_value="codex"), patch.object(
                codex.subprocess, "run") as run, patch.object(codex.subprocess, "Popen") as popen:
            run.return_value.returncode = 0
            run.return_value.stdout = b""
            run.return_value.stderr = b"Logged in using ChatGPT\n"
            codex.require_chatgpt("codex", self.cfg["repo"], safe)
            for phase, message in zip(("ship", "sweep", "review", "spec"),
                                      (b"Logged in using an API key", b"", b"other", b"Not logged in")):
                run.return_value.stderr = message
                with self.assertRaisesRegex(runner.ship.Stop, "ChatGPT"):
                    codex.invoke(self.cfg, phase, "test")
            popen.assert_not_called()
            self.assertEqual(run.call_count, 5)
        cfg = runner.load_config(os.devnull)
        self.assertIsNone(cfg["provider"])
        self.assertIn("provider must be claude or codex", runner.check_config(cfg))

    def test_timeout_remains_blocked_with_partial_usage(self):
        with patch.object(codex.subscription, "authorize"), patch.object(codex, "require_chatgpt"), patch.object(codex, "cli", return_value="codex"), patch.object(
                codex.subprocess, "Popen") as popen, patch.object(codex.subprocess, "run"), patch.object(
                codex.os, "killpg", create=True):
            proc = popen.return_value.__enter__.return_value
            proc.poll.return_value = 1

            def timeout(*args, **kwargs):
                stream = popen.call_args.kwargs["stdout"]
                stream.write(b'{"type":"item.completed","item":{"type":"command_execution","exit_code":0}}\n')
                stream.write(b'{"type":"turn.completed","usage":{"input_tokens":30,"cached_input_tokens":10}}\n')
                raise codex.subprocess.TimeoutExpired("codex", 1)

            proc.communicate.side_effect = timeout
            observed = []
            self.cfg["_cli_activity"] = observed.append
            with self.assertRaisesRegex(runner.ship.Stop, "timed out") as caught:
                codex.invoke(self.cfg, "sweep", "synthetic")
            self.assertEqual(observed, [codex.target(self.cfg, "sweep"), None])
            self.assertEqual(caught.exception.usage["tokens_in"], 30)
            self.assertTrue(caught.exception.usage["partial_usage"])
            self.assertTrue(caught.exception.usage["launched"])
            self.assertEqual(caught.exception.usage["auth_mode"], "chatgpt")
            proc.kill.assert_not_called()

    def test_cli_contract_and_session_isolation(self):
        with tempfile.TemporaryDirectory(prefix="codex example ") as folder:
            script = Path(folder, "fake.py")
            script.write_text("""
import json, os, pathlib, sys
args = sys.argv
arg = lambda name: args[args.index(name) + 1]
phase = os.environ['GWSTACK_PHASE']
assert arg('--sandbox') == ('read-only' if phase in ('review', 'spec') else 'workspace-write')
assert arg('--model') == ('gpt-6.3-astra' if phase in ('review', 'spec') or os.environ.get('TEST_FRESH') else 'gpt-6.2-sol')
assert 'model_reasoning_effort=high' in args
assert '--ephemeral' in args and 'approval_policy=never' in args
assert "features.apps=false" in args and "features.plugins=false" in args
assert 'forced_login_method="chatgpt"' in args and 'model_provider="openai"' in args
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

            with patch.object(codex.subscription, "authorize"), patch.object(codex, "require_chatgpt"), patch.object(codex, "cli", return_value="codex"), patch.object(
                    codex.subprocess, "Popen", side_effect=launch), patch.object(
                    os, "environ", {**os.environ, "ANTHROPIC_API_KEY": "dummy", "CODEX_THREAD_ID": "parent"}):
                for phase in ("ship", "sweep", "review", "spec"):
                    result, usage = codex.invoke(self.cfg, phase, "Hello & %TEST%")
                    self.assertEqual(result, {"phase": phase})
                    self.assertEqual(usage["requested"], codex.target(self.cfg, phase))
                    self.assertEqual(usage["tokens_in"], 53)
                    self.assertEqual(usage["tokens_cache_read"], 18)
                with patch.dict(os.environ, TEST_FRESH="1"):
                    cfg = dict(self.cfg, _escalated=True)
                    result, usage = codex.invoke(cfg, "ship", "Hello & %TEST%")
                    self.assertEqual(result, {"phase": "ship"})
                    self.assertEqual(usage["requested"]["model"], "gpt-6.3-astra")
                    self.assertEqual(usage["tokens_out"], 3)

    def test_overrides_keep_review_independent(self):
        self.cfg["codex"].update(model="custom", effort="medium")
        for phase in ("ship", "sweep"):
            self.assertEqual(codex.target(self.cfg, phase), {"model": "custom", "effort": "medium"})
        self.assertEqual(codex.target(self.cfg, "review"), {"model": "gpt-6.3-astra", "effort": "high"})
        self.cfg["codex"].update(reviewer_model="checker", reviewer_effort="xhigh")
        self.assertEqual(codex.target(self.cfg, "review"), {"model": "checker", "effort": "xhigh"})

    def test_sweep_override_keeps_independent_review_and_escalation_pins(self):
        self.cfg["loop"]["verification"] = "feature"
        opts = self.cfg["codex"]
        opts.update(reviewer_model="gpt-6.2-sol", reviewer_effort="high")
        self.assertEqual(codex.target(self.cfg, "sweep"), codex.target(self.cfg, "review"))
        opts.update(sweep_model="gpt-6.3-astra", sweep_effort="medium")
        self.assertEqual(codex.target(self.cfg, "sweep"), {"model":"gpt-6.3-astra", "effort":"medium"})
        self.assertEqual(codex.target(self.cfg, "review"), {"model":"gpt-6.2-sol", "effort":"high"})
        self.assertEqual(codex.target(self.cfg, "ship")["model"], "gpt-6.2-sol")
        self.assertEqual(codex.target(dict(self.cfg, _escalated=True), "ship")["model"], "gpt-6.3-astra")
        opts["sweep_model"] = " "
        with self.assertRaises(runner.ship.Stop):
            codex.target(self.cfg, "sweep")

    def test_escalation_respects_pins_and_is_scoped_to_builder(self):
        self.cfg["_escalated"] = True
        opts = self.cfg["codex"]
        opts.update(model="custom", effort="medium", reviewer_model="checker")
        with self.assertRaisesRegex(runner.ship.Stop, "pinned"):
            codex.target(self.cfg, "ship")
        opts.update(escalation_model="upgrade", escalation_effort="xhigh")
        self.assertEqual(codex.target(self.cfg, "ship"), {"model": "upgrade", "effort": "xhigh"})
        self.assertEqual(codex.target(self.cfg, "sweep")["model"], "custom")
        self.assertEqual(codex.target(self.cfg, "review")["model"], "checker")
        opts.update(escalation_model="custom", escalation_effort="medium")
        with self.assertRaisesRegex(runner.ship.Stop, "No stronger"):
            codex.target(self.cfg, "ship")
        opts.update(escalate=False)
        with self.assertRaisesRegex(runner.ship.Stop, "disabled"):
            codex.target(self.cfg, "ship")

    def test_no_usable_shell_fails_even_if_turn_completed(self):
        with self.assertRaisesRegex(runner.ship.Stop, "working shell"):
            codex.metrics([b'{"type":"turn.completed"}'])

    def test_loopback_requires_a_private_runtime_and_preserves_review(self):
        self.assertFalse(codex.loopback_permissions(self.cfg))
        with tempfile.TemporaryDirectory() as folder, patch.object(sys, "platform", "linux"):
            root = Path(folder)
            self.cfg.update(engine=folder, state_dir=str(root.parent / "state"))
            with patch.object(codex.subscription, "profile", return_value=root.parent / "login"):
                for bad in (True, "all", ["."], [str(root.parent)], [42]):
                    self.cfg["codex"]["loopback_read_roots"] = bad
                    with self.assertRaises(runner.ship.Stop):
                        codex.loopback_permissions(self.cfg)
                self.cfg["codex"]["loopback_read_roots"] = []
                build = codex.loopback_permissions(self.cfg)
                review = codex.loopback_permissions(self.cfg, reviewing=True)
                self.assertIn("features.network_proxy=true", build)
                self.assertIn("domains={}", " ".join(build))
                self.assertIn('".git"="read"', " ".join(build))
                self.assertNotIn("write", " ".join(review))
                self.assertIn("permissions.local_checks.network.enabled=false", review)
                self.assertIn('="deny"', " ".join(review))
                with patch.object(codex, "cli", return_value="codex"):
                    self.assertEqual(codex.verification_prefix(self.cfg), ["codex", "sandbox", *build, "--"])
                with patch.object(sys, "platform", "darwin"), self.assertRaises(runner.ship.Stop):
                    codex.loopback_permissions(self.cfg)

    def test_missing_proxy_denial_holds_before_launch(self):
        self.cfg["codex"]["loopback_read_roots"] = []
        with patch.object(codex, "cli", return_value="codex"), patch.object(
                codex, "loopback_permissions", return_value=["-c", "profile"]), patch.object(
                codex.subprocess, "run") as run:
            result = codex.subprocess.CompletedProcess
            count = 2 + len(list((Path(self.cfg["engine"]) / "evals/checks").glob("*.mjs")))
            git = result([], 0, b"head\n", b"")
            run.side_effect = [git, git, result([], 0, b"hash\n" * count, b""), result([], 0, b"", b"")]
            with self.assertRaisesRegex(runner.ship.Stop, "isolated loopback"):
                codex.probe_sandbox(self.cfg, "head")

    def test_limits_and_claude_settings(self):
        with patch.object(codex, "cli", return_value=None):
            self.cfg.update(_usd_configured=True)
            self.cfg["codex"]["run_sessions"] = 0
            issues = runner.check_config(self.cfg)
        self.assertTrue(any("session limits" in issue for issue in issues))
        self.assertTrue(any("positive integer" in issue for issue in issues))
        self.assertFalse(any("ANTHROPIC" in issue for issue in issues))
