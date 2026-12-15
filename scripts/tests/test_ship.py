"""End-to-end headless runs on a real local feature branch with fake SDK responses."""
import asyncio
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "runner"))
import gwstack_runner as r  # noqa: E402

CLEAN = {"golden": {"pass": 1, "total": 1}, "e2e_passed": True, "sweep_clean": True, "open_bugs": 0}


class ShipTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = self.root / "product"
        self.eng = self.repo / ".engine"
        self.state = self.root / "state"
        self.repo.mkdir()
        self.cfg = r.load_config(os.devnull)
        self.cfg.update(repo=str(self.repo), state_dir=str(self.state))
        self.cfg["budget"].update(run_usd=30, daily_usd=100)
        self.git("init", "-q", "-b", "main")
        self.git("commit", "--allow-empty", "-qm", "base")
        self.git("checkout", "-qb", "feature/search")
        with contextlib.redirect_stdout(io.StringIO()):
            r.gwstack.main(["--repo", str(self.repo), "init"])
        (self.eng / "golden/golden.yaml").write_text("checks:\n  - check: search works\n    kind: flow\n    path: [search]\n")
        self.plan("done")
        self.git("add", ".")
        self.git("commit", "-qm", "feature")
        self.head = self.git("rev-parse", "HEAD")
        self.calls, self.pings = [], []
        self.config = self.root / "config.yaml"
        self.config.write_text(f"repo: {self.repo.as_posix()}\nstate_dir: {self.state.as_posix()}\n")
        self.overrides = {}

    def plan(self, state):
        (self.eng / "plan.md").write_text(f"## Milestone 0: app\n| T1 | App | backend | | {state} | |\n")

    def git(self, *args):
        return subprocess.check_output(["git", "-c", "user.email=test", "-c", "user.name=test", *args],
                                       cwd=self.repo, text=True).strip()

    def step(self, phase, budget, text="", **extra):
        self.calls.append((phase, budget, text))
        report = {"head": self.head, "branch": "feature/search", "spell": phase, "outcome": "done",
                  **extra, **self.overrides.get(len(self.calls), {})}
        return {"spell": phase, "ok": True, "subtype": "success", "cost_usd": 3.0, "seconds": 1,
                "turns": 1, "report": report, "summary": "private transcript", "input": text}

    async def build(self, cfg, spell, text, budget):
        assert cfg["_phase"] == spell
        if spell == "ship":
            if "empty search fails" in text:
                (self.repo / "search.py").write_text("def search(query): return []\n")
                self.git("add", "search.py")
                self.git("commit", "-qm", "handle empty query")
                self.head = self.git("rev-parse", "HEAD")
            return self.step(spell, budget, text)
        return self.step(spell, budget, text, **CLEAN)

    async def review(self, cfg, branch, head, budget):
        return self.step("review", budget, verdict="clean", summary="Search matches the contract.")

    def drive(self, runner=None, reviewer=None):
        return asyncio.run(r.loop(self.cfg, "DEMO-1 search", notify=self.pings.append,
                                  runner=runner or self.build, reviewer=reviewer or self.review))

    def codex_response(self, cfg, phase, prompt):
        self.calls.append((phase, prompt))
        report = dict(branch="feature/search", head=self.git("rev-parse", "HEAD"), summary="Verified search.")
        if phase == "review":
            report.update(verdict="clean")
        else:
            report.update(spell=phase, outcome="done", needs_owner="")
            if phase == "ship":
                (self.repo / "search.py").write_text("def search(query): return []\n")
                report["changed_files"] = ["search.py"]
            else:
                report.update(**CLEAN, pipeline_eval=None)
        return report, {"turns": 1, "tokens_in": 35, "tokens_cache_read": 10}

    def codex_loop(self, respond=None):
        self.cfg["provider"] = "codex"
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test")
        with patch.object(r.codex, "invoke", side_effect=respond or self.codex_response):
            return asyncio.run(r.loop(self.cfg, "private request", notify=self.pings.append))

    def test_blank_expectations_block_a_clean_sweep(self):
        (self.eng / "golden/golden.yaml").write_text(
            'files:\n  - scenario: sample\n    path: [search]\n    expect: {count: ""}\n')
        with self.assertRaisesRegex(r.ship.Stop, "blank golden"):
            r.ship.sweep_problem(str(self.repo), CLEAN)

    def test_codex_stopped_or_strict_build_never_reserves_a_session(self):
        self.cfg.update(provider="codex", _strict=True)
        with self.assertRaisesRegex(r.ship.Stop, "Strict"):
            asyncio.run(r.run_once(self.cfg, "ship once", ""))
        self.cfg["_strict"] = False
        with patch.object(r.gwstack, "load_status", return_value={"run": {"state": "stopped"}}):
            with self.assertRaisesRegex(r.ship.Stop, "stopped"):
                asyncio.run(r.run_once(self.cfg, "ship once", ""))
        self.assertEqual(r.spent_today(self.cfg), 0)

    def test_codex_pins_local_commit_and_charges_sessions(self):
        steps = self.codex_loop()
        self.assertTrue(r.completed(steps), self.pings)
        self.assertEqual([s[0] for s in self.calls], ["ship", "sweep", "review"])
        self.assertNotIn("private request", self.calls[-1][1])
        self.assertIn("search.py", self.calls[-1][1])
        self.assertNotEqual(self.head, self.git("rev-parse", "HEAD"))
        self.assertEqual(steps[-1]["report"]["head"], self.git("rev-parse", "HEAD"))
        self.assertEqual(self.git("log", "-1", "--format=", "--name-only"), "search.py")
        summary = r.ship_summary(steps)
        self.assertEqual(summary["sessions"], 3)
        self.assertEqual(summary["tokens_in"], 105)
        self.assertNotIn("cost_usd", summary)
        self.assertIn("3 Codex sessions", r.format_result(summary))
        self.assertEqual(r.spent_today(self.cfg), 3)
        self.cfg["provider"] = "claude"
        self.assertEqual(r.spent_today(self.cfg), 0)

    def test_codex_never_commits_unrelated_changes(self):
        def extra(*args):
            (self.repo / "other").write_text("unexpected")
            return self.codex_response(*args)
        steps = self.codex_loop(extra)
        self.assertFalse(r.completed(steps))
        self.assertEqual(self.git("rev-parse", "HEAD"), self.head)
        self.assertIn("differ", self.pings[-1])
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")

    def test_codex_blocks_dirty_initial_checkout(self):
        (self.repo / "other").write_text("my work")
        self.assertFalse(r.completed(self.codex_loop()))
        self.assertFalse(self.calls)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.head)

    def test_codex_stops_on_tracking_branch_divergence(self):
        self.cfg["provider"] = "codex"
        self.git("branch", "upstream")
        self.git("branch", "--set-upstream-to=upstream")
        self.git("checkout", "-q", "upstream")
        self.git("commit", "--allow-empty", "-qm", "upstream change")
        self.git("checkout", "-q", "feature/search")
        with self.assertRaisesRegex(r.ship.Stop, "behind"):
            asyncio.run(r.run_once(self.cfg, "sweep --report-only", ""))
        self.assertEqual(r.spent_today(self.cfg), 0)

    def test_codex_risky_path_requires_review_and_keeps_index_clean(self):
        def risky(*args):
            report, usage = self.codex_response(*args)
            (self.repo / "auth").mkdir()
            (self.repo / "auth/login.py").write_text("# example")
            report["changed_files"].append("auth/login.py")
            return report, usage
        self.assertFalse(r.completed(self.codex_loop(risky)))
        self.assertIn("strict review", self.pings[-1])
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")

    def test_codex_stops_at_session_cap_without_qa_claim(self):
        self.cfg["codex"]["run_sessions"] = 2
        steps = self.codex_loop()
        self.assertFalse(r.completed(steps))
        self.assertEqual(r.ship_summary(steps)["sessions"], 2)
        self.assertIn("budget exhausted", self.pings[-1])

    def test_codex_stale_verdict_is_blocked(self):
        def stale(*args):
            report, usage = self.codex_response(*args)
            if "verdict" in report:
                report["head"] = self.head
            return report, usage
        self.assertFalse(r.completed(self.codex_loop(stale)))
        self.assertIn("verdict", self.pings[-1])

    def test_build_sweep_review_one_run_budget_and_compact_log(self):
        steps = self.drive()
        self.assertTrue(r.completed(steps), self.pings)
        self.assertEqual([(p, b) for p, b, _ in self.calls], [("ship", 30), ("sweep", 27), ("review", 24)])
        self.assertIn("once DEMO-1", self.calls[0][2])
        self.assertEqual(len(self.pings), 1)
        self.assertIn("Ready for your QA pass", self.pings[0])
        self.assertEqual(r.spent_today(self.cfg), 9)
        self.assertEqual(json.loads((self.state / "ship.json").read_text())["state"], "ready")
        self.assertEqual(r.read_report(str(self.repo))["verdict"], "clean")
        log = (self.state / "runs.jsonl").read_text()
        self.assertEqual(len(log.splitlines()), 3)
        self.assertNotIn("private transcript", log)
        self.assertNotIn("DEMO-1", log)

    def test_finished_local_plan_skips_builder_but_still_checks(self):
        steps = asyncio.run(r.loop(self.cfg, notify=self.pings.append, runner=self.build, reviewer=self.review))
        self.assertTrue(r.completed(steps), self.pings)
        self.assertEqual([s["spell"] for s in steps], ["sweep", "review"])

    def test_resume_progress_then_repair_and_fresh_review(self):
        self.overrides = {1: {"outcome": "progress"}, 4: {"verdict": "changes", "summary": "empty search fails"}}
        self.assertTrue(r.completed(self.drive()), self.pings)
        self.assertEqual([p for p, _, _ in self.calls], ["ship", "ship", "sweep", "review", "ship", "sweep", "review"])
        self.assertIn("empty search fails", self.calls[4][2])
        self.assertNotIn("private transcript", self.calls[4][2])

    def test_sweep_routes_polish_to_build_then_sweeps_again(self):
        self.overrides = {2: {"open_bugs": 1, "sweep_clean": False}}
        self.assertTrue(r.completed(self.drive()), self.pings)
        self.assertEqual([p for p, _, _ in self.calls], ["ship", "sweep", "ship", "sweep", "review"])

    def test_bad_proof_cannot_be_green(self):
        for override in ({"golden": {"pass": 0, "total": 0}}, {"golden": {"pass": True, "total": 1}},
                         {"open_bugs": None}, {"e2e_passed": None}, {"sweep_clean": 1},
                         {"head": "old"}, {"branch": "other"}, {"outcome": "needs_owner"},
                         {"pipeline_eval": {}}, {"needs_owner": "check this"}):
            with self.subTest(override=override):
                self.calls.clear()
                self.overrides = {2: override}
                self.assertFalse(r.completed(self.drive()))
                self.assertEqual(len(self.calls), 2, self.pings[-1:])

    def test_pipeline_required_and_failure_needs_fix(self):
        (self.eng / "evals").mkdir(exist_ok=True)
        (self.eng / "evals/pipeline.yaml").write_text("name: reader\n")
        self.git("add", ".")
        self.git("commit", "-qm", "reader")
        self.head = self.git("rev-parse", "HEAD")
        self.assertFalse(r.completed(self.drive()))
        self.assertIn("pipeline", self.pings[-1])
        self.calls.clear()
        self.overrides = {2: {"pipeline_eval": {"passed": False}}, 4: {"pipeline_eval": {"passed": True}}}
        self.assertTrue(r.completed(self.drive()))
        self.assertIn("pipeline", self.calls[2][2])

    def test_blocked_or_stale_review_is_never_accepted(self):
        self.overrides = {3: {"verdict": "blocked"}}
        self.assertFalse(r.completed(self.drive()))
        self.calls.clear()
        self.overrides = {3: {"head": "old"}}
        self.assertFalse(r.completed(self.drive()))

    def test_head_moves_during_review(self):
        async def moving(*args):
            self.git("commit", "--allow-empty", "-qm", "another change")
            return await self.review(*args)
        self.assertFalse(r.completed(self.drive(reviewer=moving)))
        self.assertIn("HEAD moved", self.pings[-1])
        self.assertEqual(r.read_report(str(self.repo))["outcome"], "blocked")

    def test_rejected_head_cannot_get_another_opinion_without_a_fix(self):
        self.overrides = {3: {"verdict": "changes", "summary": "missing test"}}
        self.assertFalse(r.completed(self.drive()))
        self.assertIn("new commit", self.pings[-1])
        self.assertEqual([phase for phase, _, _ in self.calls], ["ship", "sweep", "review", "ship"])
        self.assertFalse(r.completed(self.drive()))
        self.assertEqual(self.calls[-1][0], "ship")
        self.assertIn("missing test", self.calls[-1][2])

    def test_stopped_or_out_of_hours_before_dispatch_and_progress_retry(self):
        with patch.object(r.gwstack, "agent_hours_today", side_effect=[0, 24]):
            self.overrides = {1: {"outcome": "progress"}}
            self.assertFalse(r.completed(self.drive()))
            self.assertEqual(len(self.calls), 1)
        r.gwstack.save_status(str(self.repo), {"run": {"state": "stopped", "stop_reason": "on hold"}})
        self.assertFalse(r.completed(self.drive()))
        self.assertEqual(len(self.calls), 1)
        self.assertIn("on hold", self.pings[-1])

    def test_blocked_standalone_result_rejected_even_on_sdk_success(self):
        self.overrides = {1: {"outcome": "blocked", "golden": 1, "pipeline_eval": "bad"}}
        with patch.object(r, "run_spell", return_value=self.step("spec", 3)):
            step = asyncio.run(r.run_once(self.cfg, "spec", "demo"))
            self.assertFalse(step["ok"])
            self.assertIn("blocked", r.format_result(step))

    def test_clean_only_on_feature(self):
        (self.repo / "new.py").write_text("pass")
        self.assertFalse(r.completed(self.drive()))
        self.assertEqual(len(self.calls), 1)
        self.git("checkout", "-q", "main")
        self.calls.clear()
        self.assertFalse(r.completed(self.drive()))
        self.assertFalse(self.calls)

    def test_owner_hold_or_open_work_prevents_sweep(self):
        self.plan("parked")
        self.assertFalse(r.completed(self.drive()))
        self.assertEqual(len(self.calls), 1)
        self.plan("todo")
        self.cfg["loop"]["max_cycles"] = 2
        self.calls.clear()
        self.assertFalse(r.completed(self.drive()))
        self.assertEqual([p for p, _, _ in self.calls], ["ship", "ship"])

    def test_caps_and_missing_cost(self):
        self.cfg["budget"]["run_usd"] = 6
        self.assertFalse(r.completed(self.drive()))
        self.assertEqual(len(self.calls), 2)
        self.assertIn("budget", self.pings[-1])
        async def unknown(*args):
            return {**await self.build(*args), "cost_unknown": True}
        self.assertFalse(r.completed(self.drive(runner=unknown)))
        self.assertEqual(r.spent_today(self.cfg), 12)
        r.add_spend(self.cfg, 87.5)
        self.assertEqual(self.drive(), [])
        self.assertIn("daily spend cap", self.pings[-1])

    def test_turn_limit_retries_bounded_but_budget_limit_stops(self):
        for subtype, count in [("error_max_turns", 2), ("error_max_budget_usd", 1)]:
            self.cfg["loop"]["max_cycles"] = 2
            self.calls.clear()
            async def fail(*args):
                return {**await self.build(*args), "ok": False, "subtype": subtype}
            self.assertFalse(r.completed(self.drive(runner=fail)))
            self.assertEqual(len(self.calls), count)

    def test_pause_status_resume_and_process_lock(self):
        with r.project_lock(self.cfg):
            with self.assertRaises(BlockingIOError), r.project_lock(self.cfg):
                self.fail("overlapping run")
            with contextlib.redirect_stdout(io.StringIO()):
                for cmd in ("pause", "status"):
                    self.assertEqual(r.main([cmd, "--config", str(self.config)]), 0)
                self.assertEqual(self.drive(), [])
                self.assertFalse(self.calls)
                self.assertEqual(r.main(["resume", "--config", str(self.config)]), 0)
        self.assertFalse(r.paused(self.cfg))

    def test_bare_ship_cli_and_loop_share_gate(self):
        with patch.object(r, "check_config", return_value=[]), patch.object(r, "loop", new_callable=AsyncMock) as run:
            run.return_value = [r.stopped("no review")]
            with contextlib.redirect_stdout(io.StringIO()):
                for cmd in (["spell", "ship"], ["loop"], ["spell", "ship strict"]):
                    self.assertEqual(r.main(cmd + ["--config", str(self.config)]), 1)
            self.assertEqual(run.await_count, 3)
            self.assertTrue(run.await_args.args[0]["_strict"])
