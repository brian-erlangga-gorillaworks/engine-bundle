"""Offline review adapter checks with real local Git objects and a fake Agent SDK."""
import asyncio
import os
import subprocess
import sys
import tempfile
import shutil
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "runner"), str(ROOT / "scripts")]
import gwstack_reviewer as reviewer  # noqa: E402


class ResultMessage(SimpleNamespace):
    pass


class FreshReviewerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.repo = Path(tmp.name)

        def git(*args):
            return subprocess.run(["git", *args], cwd=cls.repo, capture_output=True, text=True,
                                  check=True).stdout.strip()

        git("init", "-b", "main")
        git("config", "user.name", "Runner Test")
        git("config", "user.email", "test")
        git("config", "commit.gpgsign", "false")
        (cls.repo / ".engine/golden").mkdir(parents=True)
        (cls.repo / ".engine/golden/golden.yaml").write_text("checks: [{check: upload, kind: flow}]\n")
        (cls.repo / "code.py").write_text("count = 1\n")
        git("add", ".")
        git("commit", "-m", "base")
        cls.base = git("rev-parse", "HEAD")
        git("update-ref", "refs/remotes/origin/release", cls.base)
        cls.branch = "feature/count"
        git("switch", "-c", cls.branch)
        (cls.repo / "code.py").write_text("count = 2\n")
        for filename in ("status.json", "report.json", "queue.json", "sweep/summary.json", "evals/runs/last.json"):
            path = cls.repo / ".engine" / filename
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text('{"summary":"builder claim"}')
        git("add", ".")
        git("commit", "-m", "feature")
        cls.head = git("rev-parse", "HEAD")
        git("switch", "-c", "feature/large")
        (cls.repo / "large.txt").write_text("start of change\n" + "a changed row\n" * 15000 + "end of change\n")
        git("add", ".")
        git("commit", "-m", "large feature")
        cls.large = git("rev-parse", "HEAD")
        git("switch", cls.branch)

    def setUp(self):
        self.cfg = {"repo": str(self.repo), "base_branch": "main", "budget": {"max_turns": 11}}
        self.config = self.repo / ".engine/config.yaml"
        self.addCleanup(self.config.unlink, missing_ok=True)
        self.verdict = {"branch": self.branch, "head": self.head, "verdict": "clean", "patterns": [], "risk": "low",
                        "summary": "Upload contract covered by the updated counter in code.py."}
        self.result = ResultMessage(
            subtype="success", is_error=False, structured_output=self.verdict,
            usage={"input_tokens": 4, "cache_read_input_tokens": 3,
                   "cache_creation_input_tokens": 2, "output_tokens": 1},
            num_turns=2, session_id="new-session", total_cost_usd=0.25,
            result="Raw SDK text must not enter the report",
        )
        self.calls = []
        self.files = {}

        async def query(*, prompt, options):
            self.calls.append((prompt, options))
            for directory in options["add_dirs"]:
                for path in Path(directory).iterdir():
                    self.files[path] = path.read_bytes()
            yield SimpleNamespace(structured_output=self.verdict)
            if isinstance(self.result, Exception):
                raise self.result
            if self.result is not None:
                yield self.result

        sdk = SimpleNamespace(ClaudeAgentOptions=dict, ResultMessage=ResultMessage, query=query)
        modules = patch.dict(sys.modules, claude_agent_sdk=sdk)
        modules.start()
        self.addCleanup(modules.stop)

    def review(self, head=None, budget=2.5):
        return asyncio.run(reviewer.review(self.cfg, self.branch, head or self.head, budget))

    def test_fresh_restricted_query_sees_the_diff_and_no_builder_report(self):
        self.config.write_text("mode: full\nmodels:\n  full:\n    qa: {claude: custom-qa, effort: high}\n")
        for _ in range(2):
            step = self.review()
            self.assertTrue(step["ok"], step)
            self.assertEqual(step["spell"], "review")
            self.assertEqual(step["report"], self.verdict)
            self.assertNotIn(self.result.result, str(step))
            self.assertNotIn("count = 2", str(step))
            self.assertEqual((step["cost_usd"], step["cost_unknown"]), (0.25, False))
            self.assertEqual((step["tokens_in"], step["tokens_out"]), (9, 1))
            self.assertEqual((step["tokens_cache_read"], step["tokens_cache_creation"]), (3, 2))
        self.assertEqual(len(self.calls), 2)
        for prompt, opts in self.calls:
            self.assertIn(self.head, prompt)
            self.assertIn(self.branch, prompt)
            self.assertIn("-count = 1", prompt)
            self.assertIn("+count = 2", prompt)
            self.assertNotIn("builder claim", prompt)
            self.assertFalse(opts["add_dirs"])
            self.assertIn(".engine/golden/golden.yaml", opts["system_prompt"])
            self.assertEqual((opts["model"], opts["effort"]), ("custom-qa", "high"))
            self.assertEqual((opts["max_budget_usd"], opts["max_turns"]), (2.5, 11))
            self.assertEqual(opts["setting_sources"], [])
            self.assertTrue(opts["strict_mcp_config"])
            self.assertEqual(opts["permission_mode"], "dontAsk")
            self.assertEqual(set(opts["tools"]), {"Read", "Grep", "Glob"})
            self.assertIn("Read(./.engine/report.json)", opts["disallowed_tools"])
            self.assertIn("Read(./.engine/golden/files/**)", opts["disallowed_tools"])
            bare = {"bare"} if os.environ.get("ANTHROPIC_API_KEY") else set()
            self.assertEqual(set(opts["extra_args"]), bare | {"no-session-persistence"})
            for key in ("resume", "continue_conversation", "plugins", "agents", "hooks", "mcp_servers"):
                self.assertFalse(opts.get(key))
            self.assertEqual(opts["output_format"]["type"], "json_schema")

    def test_origin_only_base_and_default_qa(self):
        self.cfg["base_branch"] = "release"
        self.cfg["budget"]["max_turns"] = 400
        self.assertTrue(self.review()["ok"])
        opts = self.calls[0][1]
        self.assertEqual((opts["model"], opts["effort"]), ("claude-opus-5-5", "medium"))
        self.assertEqual(opts["max_turns"], 40)

    def test_same_builder_or_lead_model_refuses_before_query(self):
        self.cfg["model"] = "claude-opus-5-5"
        self.assertFalse(self.review()["ok"])
        self.cfg["model"] = "lead"
        self.config.write_text("models:\n  lite:\n    owner: {claude: same}\n    qa: {claude: same}\n")
        self.assertFalse(self.review()["ok"])
        self.assertFalse(self.calls)

    def test_gate_override_checks_the_run_config_not_the_reviewed_checkout(self):
        live = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, live, True)
        (live / ".engine").mkdir()
        (live / ".engine/config.yaml").write_text("models:\n  lite:\n    owner: {claude: sonnet-builder}\n")
        # The reviewed checkout still names the old builder model; the run moved its builders since.
        self.config.write_text("models:\n  lite:\n    owner: {claude: old-builder}\n")
        self.cfg.update(_review_model=("old-builder", "high"), _config_repo=str(live))
        self.assertEqual(reviewer._qa_model(self.cfg), ("old-builder", "high"))
        self.cfg["_review_model"] = ("sonnet-builder", "high")
        with self.assertRaises(reviewer._Unavailable):
            reviewer._qa_model(self.cfg)
        # With fallbacks the gate stays independent instead of stopping.
        self.cfg["_review_fallbacks"] = ["sonnet-builder", "claude-opus-5"]
        self.assertEqual(reviewer._qa_model(self.cfg), ("claude-opus-5", "high"))

    def test_large_diff_is_complete_private_and_removed_on_success_or_failure(self):
        self.branch = "feature/large"
        self.verdict.update(branch=self.branch, head=self.large)
        for success in (True, False):
            if not success:
                self.result = RuntimeError("SDK stopped mid-review")
            step = self.review(head=self.large)
            self.assertEqual(step["ok"], success, step)
            prompt, opts = self.calls[-1]
            self.assertEqual(len(opts["add_dirs"]), 1)
            directory = Path(opts["add_dirs"][0])
            self.assertFalse(directory.is_relative_to(self.repo))
            self.assertFalse(directory.exists())
            self.assertEqual(len(self.files), 1)
            path, data = self.files.popitem()
            self.assertEqual(directory, path.parent)
            self.assertIn(str(path), prompt)
            self.assertIn("blocked", prompt)
            self.assertNotIn("a changed row", prompt)
            self.assertNotIn(str(path), str(step))
            self.assertGreater(len(data), reviewer.INLINE_DIFF_BYTES)
            self.assertIn(b"+count = 2", data)
            self.assertIn(b"+start of change", data)
            self.assertEqual(data.count(b"+a changed row"), 15000)
            self.assertIn(b"+end of change", data)
            self.assertNotIn(b"builder claim", data)

    def test_missing_empty_invalid_diff_and_empty_budget_do_not_launch(self):
        self.cfg["base_branch"] = "nonexistent"
        self.assertFalse(self.review()["ok"])
        self.cfg["base_branch"] = "main"
        for head in (self.base, self.head[:8], "0" * 40):
            self.assertFalse(self.review(head=head)["ok"])
        step = self.review(budget=0)
        self.assertFalse(step["ok"])
        self.assertFalse(step["cost_unknown"])
        self.assertFalse(self.calls)

    @patch.object(reviewer, "_diff", lambda *_: "a complete diff")
    def test_valid_findings_are_successful_calls_but_keep_their_verdict(self):
        for verdict in ("changes", "blocked"):
            self.result.structured_output = dict(self.verdict, verdict=verdict, summary="code.py loses one upload")
            step = self.review()
            self.assertTrue(step["ok"])
            self.assertEqual(step["report"]["verdict"], verdict)

    @patch.object(reviewer, "_diff", lambda *_: "a complete diff")
    def test_only_bound_structured_evidence_can_pass(self):
        for report in [None, "clean", {}, dict(self.verdict, head=self.base), dict(self.verdict, branch="other"),
                       dict(self.verdict, verdict="done"), dict(self.verdict, summary=" "),
                       dict(self.verdict, summary="x" * 4001), dict(self.verdict, transcript="do not keep")]:
            self.result.structured_output = report
            step = self.review()
            self.assertFalse(step["ok"])
            self.assertEqual(step["report"]["verdict"], "blocked")
            self.assertEqual(step["subtype"], "invalid_review")
            self.assertEqual(step["cost_usd"], 0.25)

    def test_rejected_reports_say_which_check_failed(self):
        self.assertIn("branch 'HEAD'", reviewer._invalid(dict(self.verdict, branch="HEAD"), self.verdict["branch"], self.verdict["head"]))
        self.assertIn("summary length 4001", reviewer._invalid(dict(self.verdict, summary="x" * 4001), self.verdict["branch"], self.verdict["head"]))
        self.assertEqual(reviewer._invalid(None, "b", "h"), "no structured report (NoneType)")

    @patch.object(reviewer, "_diff", lambda *_: "a complete diff")
    def test_long_summary_keeps_its_verdict_and_is_stored_clipped(self):
        self.result.structured_output = dict(self.verdict, summary="x" * 1500)
        step = self.review()
        self.assertTrue(step["ok"], step)
        self.assertEqual(step["report"]["verdict"], "clean")
        self.assertEqual(len(step["summary"]), reviewer.MAX_SUMMARY)

    @patch.object(reviewer, "_diff", lambda *_: "a complete diff")
    def test_sdk_errors_missing_results_and_missing_cost(self):
        self.result.is_error = True
        self.assertFalse(self.review()["ok"])
        self.result.is_error, self.result.subtype = False, "error_max_budget_usd"
        step = self.review()
        self.assertFalse(step["ok"])
        self.assertEqual((step["subtype"], step["cost_usd"]), ("error_max_budget_usd", 0.25))
        self.result.total_cost_usd = None
        self.assertTrue(self.review()["cost_unknown"])
        for missing in (None, RuntimeError("private error text")):
            self.result = missing
            step = self.review()
            self.assertFalse(step["ok"])
            self.assertTrue(step["cost_unknown"])
            self.assertNotIn("private error text", str(step))


if __name__ == "__main__":
    unittest.main()
