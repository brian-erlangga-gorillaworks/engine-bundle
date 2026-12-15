"""No credentials, accounts or model calls. Simulate both installed native CLIs."""
import datetime as dt
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
import gwstack_runner as r
import gwstack_subscription as policy


class Subscription(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name, "operator.json")
        self.cfg = r.load_config(os.devnull)
        self.cfg.update(provider="claude", repo=str(Path(tmp.name, "product")))
        for p in (patch.dict(os.environ, {}, clear=True), patch.object(policy, "location", return_value=self.path),
                  patch.object(r.claude.shutil, "which", return_value="claude"),
                  patch.object(policy, "profile", return_value=self.path.parent.resolve())):
            p.start()
            self.addCleanup(p.stop)
        self.verified = dict(verified_at=dt.datetime.now(dt.timezone.utc).isoformat(), provider="claude",
                             profile=str(self.path.parent), host=socket.gethostname(), dedicated_login=True,
                             included_only=True, stop_at_limit=True, paid_overage_disabled=True,
                             credit_spending_disabled=True, isolated_worker=True,
                             models={"claude-sonnet-5-5": ["medium"], "gpt-6.2-sol": ["high"]})
        self.data = dict(loggedIn=True, authMethod="claude.ai", apiProvider="firstParty", subscriptionType="pro")
        self.save()

    def save(self, **fields):
        self.path.write_text(json.dumps(dict(self.verified, **fields)))

    def response(self, **fields):
        return SimpleNamespace(returncode=0, stdout=json.dumps(fields).encode(), stderr=b"")

    def run_cli(self, phase="ship"):
        return r.claude.invoke(self.cfg, "private", phase=phase, model="claude-sonnet-5-5", effort="medium",
            system_prompt="test", tools=["Read"] if phase != "ship" else ["Read", "Bash"],
            max_turns=12, max_budget_usd=2)

    def test_ambiguous_logins_never_reach_print(self):
        for fields in (dict(loggedIn=False), dict(authMethod="none"), dict(authMethod="api_key"),
                       dict(authMethod="oauth_token"), dict(authMethod="api_key_helper"),
                       dict(authMethod="third_party"), dict(apiProvider="bedrock"), dict(apiKeySource="helper"),
                       dict(subscriptionType=None), dict(subscriptionType="console")):
            login = self.response(**dict(self.data, **fields))
            with patch.object(r.claude.subprocess, "run", return_value=login) as call:
                with self.assertRaises(r.ship.Stop):
                    self.run_cli("review")
                self.assertEqual(call.call_count, 1)
                self.assertEqual(call.call_args.args[0][1:], ["auth", "status"])

    def test_plan_receipt_required_on_each_worker(self):
        for provider, model, effort in (("claude", "claude-sonnet-5-5", "medium"), ("codex", "gpt-6.2-sol", "high")):
            self.cfg["provider"] = self.verified["provider"] = provider
            target = dict(model=model, effort=effort)
            self.path.unlink()
            with self.assertRaises(r.ship.Stop):
                policy.authorize(self.cfg, provider, target)
            self.save()
            policy.authorize(self.cfg, provider, target)
            for bad in (dict(host="different"), dict(included_only=False), dict(credit_spending_disabled=False),
                        dict(paid_overage_disabled=1), dict(stop_at_limit=False), dict(models={}),
                        dict(profile="somewhere"), dict(verified_at="2000-01-01T00:00:00Z"),
                        dict(dedicated_login=False), dict(provider="foreign")):
                self.save(**bad)
                with self.assertRaises(r.ship.Stop):
                    policy.authorize(self.cfg, provider, target)
            self.save()
            for bad in (dict(model="custom"), dict(effort="max"), dict(effort="low")):
                with self.assertRaises(r.ship.Stop):
                    policy.authorize(self.cfg, provider, dict(target, **bad))

    def test_no_credential_or_backend_switch(self):
        for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_OAUTH_TOKEN",
                    "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CONFIG_DIR"):
            with patch.dict(os.environ, {key: "synthetic"}), patch.object(r.claude.subprocess, "run") as call:
                with self.assertRaises(r.ship.Stop):
                    self.run_cli()
                call.assert_not_called()
        self.cfg["provider"] = "codex"
        self.save(provider="codex")
        with patch.object(r.codex, "require_chatgpt"), patch.object(r.codex.subprocess, "Popen") as start:
            for key in ("CODEX_API_KEY", "OPENAI_API_KEY", "OPENAI_BASE_URL"):
                with patch.dict(os.environ, {key: "synthetic"}), self.assertRaises(r.ship.Stop):
                    r.codex.invoke(self.cfg, "ship", "test")
            self.path.unlink()
            with self.assertRaisesRegex(r.ship.Stop, "controls"):
                r.codex.invoke(self.cfg, "ship", "test")
            start.assert_not_called()

    def test_native_model_and_limits_no_fallback(self):
        result = dict(type="result", subtype="success", is_error=False, modelUsage={"claude-sonnet-5-5": {}})
        for phase in ("ship", "spec", "review"):
            with patch.object(r.claude.subprocess, "run", side_effect=[self.response(**self.data),
                    self.response(**result)]) as call:
                self.run_cli(phase)
                args = call.call_args.args[0]
                self.assertEqual(args[args.index("--model")+1], "claude-sonnet-5-5")
                self.assertEqual(args[args.index("--effort")+1], "medium")
                self.assertEqual(args[args.index("--max-turns")+1], "12")
                self.assertEqual(args[args.index("--max-budget-usd")+1], "2")
                self.assertEqual(args[args.index("--permission-mode")+1], "dontAsk")
                self.assertIn("--strict-mcp-config", args)
                self.assertIn("--no-session-persistence", args)
                self.assertNotIn("--bare", args)
                self.assertNotIn("--fallback-model", args)
                settings = json.loads(args[args.index("--settings")+1])
                self.assertEqual("hooks" in settings, phase == "ship")
                self.assertEqual(settings["forceLoginMethod"], "claudeai")
                self.assertNotIn("private", str(args))
        for change in (dict(is_error=True), dict(stop_reason="rate_limit"), dict(modelUsage={"other": {}}),
                       dict(subtype="error_max_budget_usd")):
            with patch.object(r.claude.subprocess, "run", side_effect=[self.response(**self.data),
                    self.response(**dict(result, **change))]) as call, self.assertRaises(r.ship.Stop):
                self.run_cli()
            self.assertEqual(call.call_count, 2)
