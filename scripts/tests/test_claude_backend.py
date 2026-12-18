"""Local orchestration with Claude Code sessions. No account, network or model."""
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
import gwstack_runner as runner  # noqa: E402

codex = runner.codex
claude = runner.claude
qa = codex.qa


def result(report=None, **extra):
    data = dict(type="result", is_error=False, subtype="success", num_turns=3, session_id="s",
                total_cost_usd=0.42, usage={"input_tokens": 10, "output_tokens": 5,
                                            "cache_read_input_tokens": 100, "cache_creation_input_tokens": 7})
    if report is not None:
        data["structured_output"] = report
    data.update(extra)
    return SimpleNamespace(**data)


class ClaudeBackendTest(unittest.TestCase):
    def setUp(self):
        self.cfg = runner.load_config(os.devnull)
        self.state = tempfile.TemporaryDirectory()
        self.addCleanup(self.state.cleanup)
        self.cfg.update(provider="codex", repo=str(Path.cwd()), trusted_verification=True, state_dir=self.state.name)
        self.cfg["codex"].update(backend="claude", model="claude-sonnet-5-5", effort="high",
                                 reviewer_model="claude-opus-5-5", reviewer_effort="high",
                                 escalation_model="claude-opus-5-5", escalation_effort="xhigh",
                                 timeout_seconds=600)

    def test_default_backend_is_codex_and_unknown_values_stop(self):
        cfg = runner.load_config(os.devnull)
        cfg.update(provider="codex")
        self.assertEqual(codex.backend(cfg), "codex")
        cfg["codex"]["backend"] = "other"
        with self.assertRaisesRegex(runner.ship.Stop, "backend"):
            codex.backend(cfg)
        self.assertIn("Set codex.backend to codex or claude.", codex.check(cfg))

    def test_each_role_needs_an_explicit_claude_pin(self):
        self.assertEqual(codex.target(self.cfg, "ship"), {"model": "claude-sonnet-5-5", "effort": "high"})
        self.assertEqual(codex.target(self.cfg, "review"), {"model": "claude-opus-5-5", "effort": "high"})
        self.assertEqual(codex.target(dict(self.cfg, _escalated=True), "ship"),
                         {"model": "claude-opus-5-5", "effort": "xhigh"})
        del self.cfg["codex"]["reviewer_model"]
        with self.assertRaisesRegex(runner.ship.Stop, "reviewer_model"):
            codex.target(self.cfg, "review")

    def test_host_checks_need_owner_trust_without_the_codex_sandbox(self):
        self.assertEqual(codex.verification_prefix(self.cfg), [])
        self.cfg["trusted_verification"] = False
        with self.assertRaisesRegex(runner.ship.Stop, "trusted_verification"):
            codex.verification_prefix(self.cfg)

    def test_builder_session_restrictions_and_usage(self):
        report = {"spell": "ship", "head": "h", "branch": "b", "summary": "s", "outcome": "done",
                  "needs_owner": "", "changed_files": []}
        seen = []
        self.cfg["_cli_activity"] = seen.append
        with patch.object(claude, "invoke", return_value=result(report)) as call:
            data, usage = codex.invoke(self.cfg, "ship", "prompt")
        self.assertEqual(data, report)
        kwargs = call.call_args.kwargs
        worker = call.call_args.args[0]
        self.assertEqual(worker["provider"], "claude")
        self.assertEqual(worker["claude"]["timeout_seconds"], 600)
        self.assertEqual((kwargs["model"], kwargs["effort"]), ("claude-sonnet-5-5", "high"))
        self.assertIn("Bash(git commit:*)", kwargs["disallowed_tools"])
        self.assertIn("Bash(git push:*)", kwargs["disallowed_tools"])
        self.assertEqual(kwargs["schema"], codex.schema("ship"))
        self.assertIn("Write", kwargs["tools"])
        self.assertEqual(kwargs["add_dirs"], (self.cfg["engine"],))
        kept = sorted((Path(self.cfg["state_dir"]) / "claude-reports").glob("*-ship.json"))
        self.assertEqual(__import__("json").loads(kept[-1].read_text())["structured_output"], report)
        self.assertEqual(seen, [{"model": "claude-sonnet-5-5", "effort": "high"}, None])
        self.assertEqual(usage["claude_estimate_usd"], 0.42)
        self.assertNotIn("cost_usd", usage)
        self.assertNotIn("seconds", usage)
        self.assertEqual((usage["tokens_in"], usage["tokens_out"], usage["turns"]), (117, 5, 3))
        self.assertTrue(usage["launched"])

    def test_reviewer_cannot_edit_and_spec_has_no_shell(self):
        with patch.object(claude, "invoke", return_value=result({"x": 1})) as call:
            codex.invoke(self.cfg, "review", "p")
            self.assertNotIn("Write", call.call_args.kwargs["tools"])
            self.assertNotIn("Edit", call.call_args.kwargs["tools"])
            self.assertEqual(call.call_args.kwargs["model"], "claude-opus-5-5")
            codex.invoke(self.cfg, "spec", "p")
            self.assertEqual(call.call_args.kwargs["tools"], ["Read", "Glob", "Grep"])

    def test_missing_structured_report_is_a_launched_failure(self):
        for bad in (result(None, result='{"spell": "ship"}'), result([1])):
            with patch.object(claude, "invoke", return_value=bad):
                with self.assertRaisesRegex(runner.ship.Stop, "unreadable") as caught:
                    codex.invoke(self.cfg, "ship", "p")
            self.assertTrue(caught.exception.usage["launched"])
            self.assertFalse(caught.exception.timed_out)

    def test_cli_failure_keeps_launch_accounting(self):
        with patch.object(claude, "invoke", side_effect=runner.ship.Stop("Claude stopped")):
            with self.assertRaisesRegex(runner.ship.Stop, "Claude stopped") as caught:
                codex.invoke(self.cfg, "sweep", "p")
        self.assertTrue(caught.exception.usage["launched"])

    def test_session_limits_are_validated(self):
        self.cfg["claude"] = {"max_turns": 0}
        with patch.object(claude, "invoke") as call, self.assertRaisesRegex(runner.ship.Stop, "max_turns"):
            codex.invoke(self.cfg, "ship", "p")
        call.assert_not_called()

    def test_check_uses_claude_login_for_every_role_and_skips_codex(self):
        with patch.object(codex, "preflight"), patch.object(runner.ship, "feature", return_value=("b", "h")), \
                patch.object(claude, "status") as status, patch.object(codex, "require_chatgpt") as chatgpt, \
                patch.object(codex, "probe_sandbox") as sandbox:
            errors = codex.check(self.cfg)
        self.assertEqual(errors, [])
        chatgpt.assert_not_called()
        sandbox.assert_not_called()
        self.assertEqual([c.args[1:] for c in status.call_args_list],
                         [("claude-sonnet-5-5", "high"), ("claude-opus-5-5", "high"), ("claude-opus-5-5", "xhigh")])
        self.assertTrue(all(c.args[0]["provider"] == "claude" for c in status.call_args_list))
        self.cfg["trusted_verification"] = False
        self.cfg["codex"]["parallel_builders"] = 2
        with patch.object(codex, "preflight"), patch.object(runner.ship, "feature", return_value=("b", "h")), \
                patch.object(claude, "status"):
            errors = codex.check(self.cfg)
        self.assertTrue(any("one builder" in e for e in errors))
        self.assertTrue(any("trusted_verification" in e for e in errors))

    def test_spaced_deny_rules_are_separate_arguments(self):
        cfg = dict(self.cfg, provider="claude")
        out = '{"type":"result","is_error":false,"subtype":"success","modelUsage":{"m":{}}}'
        for rules, expected in ((("Bash(git commit:*)", "Bash(git push:*)"), ["Bash(git commit:*)", "Bash(git push:*)"]),
                                (("Read(./.engine/a)", "Read(./.engine/b)"), ["Read(./.engine/a),Read(./.engine/b)"])):
            with patch.object(claude, "status", return_value=("claude", {})), \
                    patch.object(claude.subprocess, "run") as run:
                run.return_value = SimpleNamespace(returncode=0, stdout=out.encode())
                claude.invoke(cfg, "p", model="m", effort="high", system_prompt="s", tools=["Bash"], max_turns=1,
                              max_budget_usd=1.0, phase="ship", disallowed_tools=rules)
            argv = run.call_args.args[0]
            self.assertEqual(argv[argv.index("--disallowedTools") + 1:], expected)

    def test_review_schema_states_validator_limits(self):
        bounded = codex._claude_schema("review")
        self.assertEqual(bounded["properties"]["summary"]["maxLength"], qa.MAX_SUMMARY)
        self.assertEqual(bounded["properties"]["findings"]["maxItems"], 50)
        self.assertNotIn("maxLength", qa.SCHEMA["properties"]["summary"])  # Codex output schemas stay unbounded
        self.assertEqual(codex._claude_schema("ship"), codex.schema("ship"))
        report = {"head": "h", "branch": "b", "verdict": "clean", "summary": "x" * 1001, "patterns": [],
                  "risk": "low", "findings": []}
        self.assertFalse(qa._valid(report, "b", "h"))

    def test_claude_crlf_rewrites_return_to_lf(self):
        import subprocess
        with tempfile.TemporaryDirectory() as folder:
            run = lambda *a: subprocess.run(["git", "-C", folder, "-c", "core.autocrlf=false", *a], check=True,
                                            capture_output=True)
            run("init", "-q")
            Path(folder, "a.py").write_bytes(b"x = 1\ny = 2\n")
            Path(folder, "dos.txt").write_bytes(b"keep\r\n")
            run("add", "-A")
            run("-c", "user.name=t", "-c", "user.email=t@localhost", "commit", "-qm", "base")
            Path(folder, "a.py").write_bytes(b"x = 1\r\ny = 3\r\n")
            Path(folder, "dos.txt").write_bytes(b"keep\r\nmore\r\n")
            Path(folder, "new.py").write_bytes(b"z = 0\r\n")
            codex._keep_line_endings(folder, ["a.py", "dos.txt", "new.py"])
            self.assertEqual(Path(folder, "a.py").read_bytes(), b"x = 1\ny = 3\n")
            self.assertEqual(Path(folder, "dos.txt").read_bytes(), b"keep\r\nmore\r\n")
            self.assertEqual(Path(folder, "new.py").read_bytes(), b"z = 0\r\n")  # repo already has CRLF text
            Path(folder, "a.py").write_bytes(b"x = 1\r\ny = 2\r\n")  # endings only: keep the declared edit
            codex._keep_line_endings(folder, ["a.py"])
            self.assertEqual(Path(folder, "a.py").read_bytes(), b"x = 1\r\ny = 2\r\n")


if __name__ == "__main__":
    unittest.main()
