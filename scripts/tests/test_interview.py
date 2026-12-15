"""Product interviews must surface missing behavior without granting approval."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gwstack_factory as factory

r = factory.r
DRAFT = dict(
    draft="Problem: find a note. Out of scope: export. User flows: filter. Golden inputs: shared note. Acceptance: AC01",
    confirmed=["Find notes by tag (owner brief)"], defaults=["Propose case insensitive matching"],
    examples=["Filter work on an empty list returns zero rows."],
    open_decisions=["Should tags match ignoring case? Changes which notes appear. Recommend ignoring case."])


class InterviewTest(unittest.TestCase):
    def test_ambiguous_scope_stays_open_and_approval_is_separate(self):
        draft = r.discovery.draft_report(dict(DRAFT, outcome="done", approved=True))
        self.assertEqual(draft["outcome"], "needs_owner")
        self.assertEqual(draft["needs_owner"], DRAFT["open_decisions"][0])
        self.assertNotIn("approved", draft)
        self.assertNotIn(DRAFT["defaults"][0], draft["confirmed"])
        settled = r.discovery.draft_report(dict(DRAFT, open_decisions=[]))
        self.assertIn("approve", settled["needs_owner"])
        self.assertEqual(settled["outcome"], "needs_owner")
        for key in ("confirmed", "examples"):
            unknown = r.discovery.draft_report(dict(DRAFT, **{key: [], "open_decisions": []}))
            self.assertTrue(unknown["open_decisions"])
        for bad in (None, {}, dict(DRAFT, open_decisions=""), dict(DRAFT, examples=[" "])):
            with self.assertRaises(r.ship.Stop):
                r.discovery.draft_report(bad)

    def test_interactive_interview_has_followups_and_explicit_scope_gate(self):
        skill = (factory.ROOT / "skills/spec/SKILL.md").read_text(encoding="utf-8")
        chat = (factory.ROOT / "codex/skills/gwstack-chat/SKILL.md").read_text(encoding="utf-8")
        self.assertNotIn("Ask everything once", skill)
        self.assertNotIn("take your recommended answer", r.HEADLESS_PROMPT)
        for phrase in ("wait for the answer", "counterexample", "partial answer", "permissions",
                       "Skip settled topics", "Proposed defaults", "explicit approval", "material",
                       "what must remain unchanged", "outside the interview", "Golden inputs"):
            self.assertIn(phrase, skill)
        self.assertIn("follow up on ambiguous answers", chat)
        self.assertIn("counterexample", r.discovery.interview(factory.ROOT))
        self.assertIn("counterexample", (factory.ROOT / "codex/AGENTS.md").read_text(encoding="utf-8"))

    def test_codex_spec_preserves_baseline_and_stores_owner_question(self):
        with tempfile.TemporaryDirectory() as temp:
            cfg = factory.setup(Path(temp), 1, False)
            repo = Path(cfg["repo"])
            before = factory.git(repo, "rev-parse", "HEAD")
            with patch.object(r.codex, "invoke", return_value=(DRAFT, {"turns": 1})) as invoke:
                step = asyncio.run(r.run_once(cfg, "spec", "Find recent notes by tag"))
            self.assertFalse(step["ok"])
            self.assertEqual(step["report"]["outcome"], "needs_owner")
            self.assertIn("counterexample", invoke.call_args.args[2])
            self.assertIn("Find recent notes by tag", invoke.call_args.args[2])
            self.assertIn(DRAFT["open_decisions"][0], r.format_result(step))
            self.assertEqual(step, json.loads((Path(cfg["state_dir"]) / "last-spec.json").read_text()))
            self.assertEqual(factory.git(repo, "rev-parse", "HEAD"), before)
            self.assertFalse(factory.git(repo, "status", "--porcelain"))
            self.assertEqual(r.spent_today(cfg), 1)
            ledger = json.loads((Path(cfg["state_dir"]) / "runs.jsonl").read_text())
            self.assertFalse(ledger["ok"])
            self.assertNotIn("draft", ledger["report"])
            self.assertEqual(ledger["report"]["decision_count"], 1)
            self.assertFalse((Path(cfg["state_dir"]) / "qa-delivery.json").exists())

    def test_sdk_spec_requires_decision_and_keeps_draft_out_of_product(self):
        with tempfile.TemporaryDirectory() as temp:
            cfg = factory.setup(Path(temp), 1, False)
            cfg["provider"] = "claude"
            repo = Path(cfg["repo"])
            class Result:
                result = json.dumps(dict(DRAFT, approved=True, outcome="done"))
                subtype, is_error, total_cost_usd = "success", False, 1

            async def query(prompt, options):
                self.assertEqual(prompt, "/gwstack:spec Tag notes")
                self.assertFalse(options.allowed_tools and set(options.allowed_tools) & {"Bash", "Write", "Edit"})
                self.assertEqual(options.mcp_servers, {})
                self.assertIn("unapproved draft", options.system_prompt["append"])
                yield Result()

            sdk = SimpleNamespace(ResultMessage=Result, query=query, ClaudeAgentOptions=SimpleNamespace)
            with patch.dict(sys.modules, claude_agent_sdk=sdk), patch.object(r, "make_hooks", return_value={}):
                step = asyncio.run(r.run_once(cfg, "spec", "Tag notes"))
            self.assertFalse(step["ok"])
            self.assertEqual(r.read_report(repo)["outcome"], "needs_owner")
            self.assertEqual(step["report"]["needs_owner"], DRAFT["open_decisions"][0])
            self.assertFalse(factory.git(repo, "diff", "HEAD", "--", "docs"))

    def test_spec_eval_requires_open_behavior_even_with_a_complete_draft(self):
        import gwstack_evals as ev
        task = dict(id="interview", fixture="notes-app", checks=[dict(
            name="spec", cmd="python3 {evals}/checks/spec_check.py {repo}")])
        with tempfile.TemporaryDirectory() as temp:
            ev.make_repo(task, temp)
            report = r.discovery.draft_report(DRAFT)
            for value, passes in ((report, True), (dict(report, open_decisions=[]), False),
                                  (dict(report, outcome="done"), False)):
                r.atomic_json(Path(temp) / ".engine/report.json", value)
                bugs, details = ev.run_checks(task, temp)
                self.assertEqual(bugs == 0, passes, details)
