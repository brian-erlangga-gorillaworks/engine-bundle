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
        self.cfg.update(provider="claude", repo=str(self.repo), state_dir=str(self.state), trusted_verification=True)
        self.cfg["budget"].update(run_usd=30, daily_usd=100)
        self.git("init", "-q", "-b", "main")
        # The runner also creates commits outside this fixture's git() helper.
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture")
        self.git("commit", "--allow-empty", "-qm", "base")
        self.git("checkout", "-qb", "feature/search")
        with contextlib.redirect_stdout(io.StringIO()):
            r.gwstack.main(["--repo", str(self.repo), "init"])
        config = self.eng / "config.yaml"
        # Existing installations keep their repeat-only policy.
        settings = config.read_text(encoding="utf-8").replace('  e2e: ""', '  e2e: "python verify.py smoke"')
        config.write_text(settings.replace("regression_policy: first", "regression_policy: repeat"), encoding="utf-8")
        (self.repo / "verify.py").write_text(
            "import sys\nassert sys.argv[1] in ('smoke', 'search')\nassert 'sea' in 'search'\n")
        (self.eng / "golden/golden.yaml").write_text(
            "checks:\n  - check: search works\n    kind: flow\n    path: [search]\n    run: python verify.py search\n")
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

    async def repair(self, cfg, spell, text, budget):
        if spell == "ship" and self.calls:
            (self.repo / "search.py").write_text(f"result_limit = {len(self.calls)}\n")
            self.git("add", "search.py")
            self.git("commit", "-qm", "repair search")
            self.head = self.git("rev-parse", "HEAD")
        return await self.build(cfg, spell, text, budget)

    def drive(self, runner=None, reviewer=None):
        return asyncio.run(r.loop(self.cfg, "DEMO-1 search", notify=self.pings.append,
                                  runner=runner or self.build, reviewer=reviewer or self.review))

    def codex_response(self, cfg, phase, prompt):
        self.calls.append((phase, prompt))
        report = dict(branch="feature/search", head=self.git("rev-parse", "HEAD"), summary="Verified search.")
        if phase == "review":
            report.update(verdict="clean", patterns=[], risk="low", findings=[])
        else:
            report.update(spell=phase, outcome="done", needs_owner="")
            if phase == "ship":
                (self.repo / "search.py").write_text("def search(query): return []\n")
                report["changed_files"] = ["search.py"]
            else:
                report.update(**CLEAN, pipeline_eval=None)
        return report, {"turns": 1, "tokens_in": 35, "tokens_cache_read": 10}

    def test_no_spend_when_focused_plan_cannot_fit(self):
        self.cfg["codex"].update(focused_repairs=True)
        self.cfg["loop"]["max_cycles"] = 1
        self.plan("todo")
        with (self.eng / "plan.md").open("a") as f:
            f.write("| T2 | Test | backend | T1 | todo | |\n")
        self.git("commit", "-qam", "sequenced plan")
        steps = self.codex_loop()
        self.assertFalse(self.calls)
        self.assertIn("2 build cycles and at least 4 sessions", steps[-1]["report"]["summary"])
        self.assertEqual(r.spent_today(self.cfg), 0)
        self.assertFalse(r.capacity_problem(dict(self.cfg, loop=dict(max_cycles=2)), 4))
        self.assertTrue(r.capacity_problem(dict(self.cfg, loop=dict(max_cycles=2)), 3))

    def codex_loop(self, respond=None):
        self.cfg["provider"] = "codex"
        with patch.object(r.codex, "invoke", side_effect=respond or self.codex_response), \
                patch.object(r.codex, "verification_prefix", return_value=[]):
            return asyncio.run(r.loop(self.cfg, "private request", notify=self.pings.append))

    def test_first_policy_keeps_timed_out_findings_until_a_real_check_exists(self):
        self.cfg["provider"] = "codex"
        config = self.eng / "config.yaml"
        config.write_text(config.read_text(encoding="utf-8").replace("regression_policy: repeat", "regression_policy: first"),
                          encoding="utf-8")
        self.git("commit", "-qam", "Use first case prevention")
        start = self.git("rev-parse", "HEAD")

        def fail(cfg, phase, prompt):
            if phase == "ship":
                return self.codex_response(cfg, phase, prompt)
            folder = self.repo / cfg["_sweep_folder"]
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "bugs.json").write_text(json.dumps([
                {"id": "B01", "title": "Empty result is clipped", "severity": "blocking"},
                {"id": "P02", "title": "Missing focus indicator", "severity": "polish"}]))
            error = r.ship.Stop("Codex timed out")
            error.timed_out = True
            raise error

        with patch.object(r.codex, "invoke", side_effect=fail):
            steps = asyncio.run(r.loop(self.cfg, notify=self.pings.append))
        self.assertFalse(r.completed(steps))
        self.assertIn("prevention checks", self.pings[-1])
        self.assertEqual(len(self.calls), 1)
        self.assertIn(f"sweep-{start[:12]} (B01, P02)", self.calls[0][1])
        self.assertIn("## Prove the protection", self.calls[0][1])
        self.assertFalse((self.state / "qa-delivery.json").exists())

    def test_timed_out_sweep_recovers_only_its_own_findings(self):
        self.cfg["provider"] = "codex"
        pending = self.state / "sweep-hold.json"

        def fail(cfg, phase, prompt):
            self.assertEqual(phase, "sweep")
            folder = self.repo / cfg["_sweep_folder"]
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "bugs.json").write_text(json.dumps(
                [{"id": "B01", "title": "Empty result is clipped", "severity": "blocking"}]))
            error = r.ship.Stop("Codex timed out")
            error.timed_out = True
            raise error

        with patch.object(r.codex, "invoke", side_effect=fail), patch.dict(self.cfg["codex"], run_sessions=1):
            first = asyncio.run(r.loop(self.cfg, notify=self.pings.append))
        self.assertFalse(r.completed(first))
        self.assertIn("timed out", self.pings[-1])
        self.assertFalse((self.state / "qa-delivery.json").exists())
        saved = json.loads(pending.read_text())
        self.assertEqual(saved["head"], self.head)
        self.assertEqual(list(saved["findings"]), ["B01"])
        self.assertEqual(r.findings.instruction(saved, str(self.repo), "feature/search", "b"*40), "")
        with patch.object(r.codex, "invoke", side_effect=self.codex_response), \
                patch.object(r.codex, "verification_prefix", return_value=[]):
            steps = asyncio.run(r.loop(self.cfg, notify=self.pings.append))
        self.assertTrue(r.completed(steps), self.pings)
        self.assertEqual([p for p, _ in self.calls], ["ship", "sweep", "review"])
        self.assertIn("Empty result is clipped", self.calls[0][1])
        self.assertFalse(pending.exists())

    def test_timeout_with_evidence_routes_to_repair_and_new_full_sweep(self):
        self.cfg["provider"] = "codex"
        phases = []

        def answer(cfg, phase, prompt):
            phases.append(phase)
            if len(phases) == 1:
                folder = self.repo / cfg["_sweep_folder"]
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "bugs.json").write_text(json.dumps(
                    [{"id": "B01", "title": "Empty result is clipped", "severity": "blocking"}]))
                error = r.ship.Stop("Timeout")
                error.timed_out = True
                raise error
            return self.codex_response(cfg, phase, prompt)

        with patch.object(r.codex, "invoke", side_effect=answer), \
                patch.object(r.codex, "verification_prefix", return_value=[]):
            steps = asyncio.run(r.loop(self.cfg, notify=self.pings.append))
        self.assertTrue(r.completed(steps), self.pings)
        self.assertEqual(phases, ["sweep", "ship", "sweep", "review"])
        self.assertEqual(steps[0]["subtype"], "timeout")
        self.assertNotEqual(steps[0]["report"]["head"], steps[-1]["report"]["head"])
        self.assertEqual(r.spent_today(self.cfg), 4)

    def test_sweep_finding_cannot_be_silently_overridden(self):
        def disagree(cfg, phase, prompt):
            if phase == "sweep":
                folder = self.repo / cfg["_sweep_folder"]
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "bugs.json").write_text(json.dumps(
                    [{"id": "P01", "title": "Label overflow", "severity": "polish"}]))
            return self.codex_response(cfg, phase, prompt)
        self.assertFalse(r.completed(self.codex_loop(disagree)))
        self.assertIn("counts disagree", self.pings[-1])
        self.assertEqual([p for p, _ in self.calls], ["ship", "sweep"])

    def test_prior_findings_require_pinned_commit_and_unchanged_file(self):
        folder = self.eng / "sweep" / "old"
        folder.mkdir(parents=True)
        rows = [{"id": "B01", "title": "Failure", "severity": "blocking"}]
        bugs = folder / "bugs.json"
        bugs.write_text(json.dumps(rows))
        report = folder / "report.md"
        report.write_text("yesterday")
        args = (str(self.repo), "feature/search", self.head)
        with self.assertRaises(r.ship.Stop):
            r.findings.collect(*args, "old", imported=True)
        report.write_text(self.head)
        saved = r.findings.collect(*args, "old", imported=True)
        self.assertIn("Failure", r.findings.instruction(saved, *args))
        bugs.write_text("[]")
        with self.assertRaises(r.ship.Stop):
            r.findings.instruction(saved, *args)
        for malformed in ("[", json.dumps(rows * 2), '[{}]'):
            bugs.write_text(malformed)
            with self.assertRaises(r.ship.Stop):
                r.findings.collect(*args, "old")
        with self.assertRaises(r.ship.Stop):
            r.findings.collect(*args, "../other")

    def test_blank_expectations_block_a_clean_sweep(self):
        (self.eng / "golden/golden.yaml").write_text(
            'files:\n  - scenario: sample\n    path: [search]\n    expect: {count: ""}\n')
        with self.assertRaisesRegex(r.ship.Stop, "blank golden"):
            r.ship.sweep_problem(str(self.repo), CLEAN)

    def test_sdk_never_executes_project_commands_without_host_opt_in(self):
        self.cfg.pop("trusted_verification")
        with patch.object(r.proof, "run") as commands:
            self.assertFalse(r.completed(self.drive()))
            commands.assert_not_called()
        self.assertIn("trusted_verification", self.pings[-1])

    def test_codex_does_not_spend_review_session_if_real_e2e_fails(self):
        (self.repo / "verify.py").write_text("raise SystemExit(9)\n")
        self.git("add", ".")
        self.git("commit", "-qm", "failing e2e")
        self.assertFalse(r.completed(self.codex_loop()))
        self.assertEqual([c[0] for c in self.calls], ["ship", "sweep"])
        self.assertIn("e2e returned exit 9", self.pings[-1])

    def test_ignored_golden_change_in_review_invalidates_pass(self):
        sample = self.eng / "golden/files/private.txt"
        sample.write_text("old")
        (self.eng / "golden/golden.yaml").write_text(
            "files:\n  - file: files/private.txt\n    path: [search]\n    expect: {count: 1}\n"
            "    run: python verify.py search\n")
        self.git("add", ".")
        self.git("commit", "-qm", "sample")
        self.head = self.git("rev-parse", "HEAD")

        async def replace(*args):
            sample.write_text("new")
            return await self.review(*args)

        self.assertFalse(r.completed(self.drive(reviewer=replace)))
        self.assertIn("inputs changed", self.pings[-1])

    def test_green_claim_cannot_replace_failing_golden_command(self):
        (self.eng / "golden/golden.yaml").write_text(
            "checks:\n  - check: search\n    kind: command\n    run: python proof.py\n")
        (self.repo / "proof.py").write_text(
            "from pathlib import Path\nPath('.engine/sweep').mkdir(exist_ok=True)\n"
            "Path('.engine/sweep/ran').touch()\nprint('private test output')\nraise SystemExit(7)\n")
        self.git("add", ".")
        self.git("commit", "-qm", "reproduce false pass")
        self.head = self.git("rev-parse", "HEAD")
        steps = self.drive()
        self.assertFalse(r.completed(steps), self.pings)
        self.assertTrue((self.eng / "sweep/ran").is_file())
        self.assertNotIn("review", [c[0] for c in self.calls])
        self.assertIn("exit 7", self.pings[-1])
        self.assertNotIn("private test output", str(self.pings))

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
        self.assertIn("Runner observations", self.calls[-1][1])
        proof = steps[-1]["report"]["verification"]
        self.assertEqual(proof["head"], self.git("rev-parse", "HEAD"))
        self.assertEqual([row["id"] for row in proof["checks"]], ["e2e", "checks.1"])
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
        receipt = json.loads((self.state / "qa-delivery.json").read_text())
        self.assertTrue(receipt["approved"])
        self.assertEqual(receipt["head"], self.head)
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
        self.assertTrue(r.completed(self.drive(runner=self.repair)), self.pings)
        self.assertEqual([p for p, _, _ in self.calls], ["ship", "sweep", "ship", "sweep", "review"])

    def test_repair_extended_progress_and_fourth_review(self):
        self.cfg["provider"] = "codex"
        self.cfg["codex"].update(run_sessions=16, daily_sessions=16)
        self.overrides = {
            2: {"open_bugs": 2, "sweep_clean": False, "summary": "Search layout"},
            4: {"open_bugs": 1, "sweep_clean": False, "summary": "Search layout"},
            7: {"verdict": "changes", "summary": "Empty results"},
            10: {"verdict": "changes", "summary": "Duplicate matches"},
            13: {"verdict": "changes", "summary": "Missing shortcut"},
        }
        with patch.object(r.codex, "verification_prefix", return_value=[]):
            steps = self.drive(runner=self.repair)
        self.assertTrue(r.completed(steps), self.pings)
        self.assertEqual(r.spent_today(self.cfg), 16)
        self.assertEqual([p for p, _, _ in self.calls], ["ship", "sweep"] * 2 + ["ship", "sweep", "review"] * 4)
        self.assertEqual(len({s["report"]["head"] for s in steps if s["spell"] == "sweep"}), 6)

    def test_repair_requires_new_commit_after_red_sweep(self):
        self.overrides = {2: {"open_bugs": 1, "sweep_clean": False}}
        self.assertFalse(r.completed(self.drive()))
        self.assertIn("new commit", self.pings[-1])
        self.assertEqual(len(self.calls), 3)

    def test_repair_stops_when_identical_findings_return(self):
        red = {"open_bugs": 1, "sweep_clean": False, "summary": "Empty search"}
        self.overrides = {2: red, 4: dict(red, summary=" EMPTY  SEARCH ")}
        self.assertFalse(r.completed(self.drive(runner=self.repair)))
        self.assertIn("same sweep findings", self.pings[-1])
        self.assertEqual(len(self.calls), 4)

    def test_codex_repeated_finding_gets_one_fresh_builder_then_full_verification(self):
        self.cfg["codex"].update(run_sessions=7, daily_sessions=7)
        observed = []

        def invoke(cfg, phase, prompt):
            target = r.codex.target(cfg, phase)
            observed.append((phase, target["model"], target["effort"]))
            report, usage = self.codex_response(cfg, phase, prompt)
            if phase == "ship":
                (self.repo / "search.py").write_text(f"revision = {len(observed)}\n")
                if len(observed) == 5:
                    self.assertIn("Fresh repair", prompt)
                    self.assertIn("private request", prompt)
                    self.assertIn("Empty results", prompt)
                    self.assertNotIn("previous builder theory", prompt)
                report["summary"] = "previous builder theory"
            if phase == "sweep" and len(observed) < 5:
                report.update(summary="Empty results", open_bugs=1, sweep_clean=False)
            return report, dict(usage, requested=target)

        steps = self.codex_loop(invoke)
        self.assertTrue(r.completed(steps), self.pings)
        sol, astra = "gpt-6.2-sol", "gpt-6.3-astra"
        self.assertEqual(observed, [(p, m, "high") for p, m in [
            ("ship", sol), ("sweep", sol), ("ship", sol), ("sweep", sol),
            ("ship", astra), ("sweep", sol), ("review", astra)]])
        ledger = [json.loads(line) for line in (self.state / "runs.jsonl").read_text().splitlines()]
        self.assertEqual([i for i, s in enumerate(ledger) if s.get("escalated")], [4])
        self.assertEqual(r.spent_today(self.cfg), 7)
        self.assertFalse((self.state / "repair-attempts.json").exists())

    def test_codex_escalation_survives_budget_pause_then_parks_on_third_failure(self):
        self.cfg["provider"] = "codex"
        self.cfg["codex"].update(run_sessions=5, daily_sessions=10)
        red = {"open_bugs": 1, "sweep_clean": False, "summary": "Empty search"}
        self.overrides = {2: red, 4: red, 6: red}
        self.assertFalse(r.completed(self.drive(runner=self.repair)))
        self.assertIn("3 available Codex sessions", self.pings[-1])
        self.assertEqual(len(self.calls), 4)
        steps = asyncio.run(r.loop(self.cfg, notify=self.pings.append, runner=self.repair))
        self.assertTrue(steps[0]["escalated"])
        self.assertIn("Empty search", self.calls[4][2])
        self.assertIn("Parked", self.pings[-1])
        self.assertFalse(r.completed(self.drive(runner=self.repair)))
        self.assertIn("parked", self.pings[-1])
        self.assertEqual(r.spent_today(self.cfg), 6)
        self.assertFalse((self.state / "qa-delivery.json").exists())

    def test_codex_reviewer_escalation_keeps_head_and_review_limits(self):
        self.cfg["provider"] = "codex"
        self.cfg["codex"].update(run_sessions=9, daily_sessions=9)
        defect = dict(verdict="changes", patterns=[dict(kind="missing-label", ticket="T1")])
        self.overrides = {3: dict(defect, summary="No name"), 6: dict(defect, summary="Missing name")}
        with patch.object(r.codex, "verification_prefix", return_value=[]):
            steps = self.drive(runner=self.repair)
        self.assertTrue(r.completed(steps), self.pings)
        self.assertEqual([i for i, s in enumerate(steps) if s.get("escalated")], [6])
        self.assertEqual(steps[-1]["report"]["verification"]["head"], self.git("rev-parse", "HEAD"))
        self.assertIn("Missing name", self.calls[6][2])

    def test_repair_repeated_review_patterns_override_reworded_summary(self):
        defect = {"verdict": "changes", "patterns": [{"kind": "missing-label", "ticket": "T1"}]}
        self.overrides = {3: dict(defect, summary="Missing label"), 6: dict(defect, summary="Unnamed field")}
        self.assertFalse(r.completed(self.drive(runner=self.repair)))
        self.assertIn("same review findings", self.pings[-1])
        self.assertEqual(len(self.calls), 6)
        self.assertEqual(json.loads((self.state / "review-hold.json").read_text())["head"], self.head)

    def test_continuous_recovery_across_old_session_boundary(self):
        self.cfg["provider"] = "codex"
        self.cfg["codex"].update(run_sessions="continuous", daily_sessions="continuous")
        r.atomic_json(r.spend_file(self.cfg), {"sessions": 2})
        self.overrides = {
            2: {"open_bugs": 7, "sweep_clean": False, "summary": "Retry a stalled save"},
            5: {"verdict": "changes", "summary": "Missing accessible label"},
        }
        with patch.object(r.codex, "verification_prefix", return_value=[]):
            steps = self.drive(runner=self.repair)
        self.assertTrue(r.completed(steps), self.pings)
        self.assertEqual([p for p, _, _ in self.calls],
                         ["ship", "sweep"] + ["ship", "sweep", "review"] * 2)
        self.assertEqual(r.spent_today(self.cfg), 10)
        self.assertEqual(json.loads((self.state / "ship.json").read_text())["sessions"], 8)

    def test_continuous_mode_validates_the_ledger_and_honors_finite_overrides(self):
        self.cfg["provider"] = "codex"
        path = r.spend_file(self.cfg)
        r.atomic_json(path, {"sessions": -1})
        with self.assertRaises(ValueError):
            r.budget_left(self.cfg)
        r.atomic_json(path, {"sessions": 40})
        self.assertEqual(r.budget_left(self.cfg), float("inf"))
        self.cfg["codex"]["daily_sessions"] = 40
        self.assertEqual(r.budget_left(self.cfg), 0)
        self.cfg["codex"]["daily_sessions"] = None
        with self.assertRaises(ValueError):
            r.budget_left(self.cfg)

    def test_repair_checks_remaining_run_and_daily_sessions(self):
        self.cfg["provider"] = "codex"
        self.overrides = {2: {"open_bugs": 1, "sweep_clean": False}}
        for run, daily in ((4, 6), (6, 6)):
            self.calls.clear()
            self.cfg["codex"].update(run_sessions=run, daily_sessions=daily)
            self.assertFalse(r.completed(self.drive()))
            self.assertIn("3 available Codex sessions", self.pings[-1])
            self.assertEqual([p for p, _, _ in self.calls], ["ship", "sweep"])
        self.assertEqual(r.spent_today(self.cfg), 4)

    def test_repair_respects_short_project_review_limit(self):
        config = self.eng / "config.yaml"
        config.write_text(config.read_text(encoding="utf-8").replace("review_rounds: 4", "review_rounds: 1"),
                          encoding="utf-8")
        self.git("commit", "-qam", "short review")
        self.head = self.git("rev-parse", "HEAD")
        self.overrides = {3: {"verdict": "changes", "summary": "Missing label"}}
        self.assertFalse(r.completed(self.drive()))
        self.assertIn("Review round limit", self.pings[-1])
        self.assertEqual(len(self.calls), 3)

    def test_second_distinct_defect_routes_to_builder_and_runs_prevention(self):
        kind = "missing-search-term"
        r.correct.record(self.repo, self.head, [{"kind": kind, "ticket": "T1"}])
        self.overrides = {2: {"open_bugs": 1, "sweep_clean": False,
                              "patterns": [{"kind": kind, "ticket": "T2"}]}}

        async def repair(cfg, phase, text, budget):
            if phase == "ship" and "skills/correct" in text:
                self.assertIn("T1, T2", text)
                folder = self.repo / "tests/gwstack" / kind
                folder.mkdir(parents=True)
                (folder / "rule.json").write_text(json.dumps({
                    "layer": "test", "reason": "Search must trim whitespace.", "cases": ["T1", "T2"]}))
                (folder / "check.py").write_text(
                    "import sys\nfrom pathlib import Path\n"
                    "key = '   ' if sys.argv[-1] == 'T1' else '\\t'\n"
                    "if sys.argv[1] == '--broken':\n"
                    "    if key and not key.strip(): sys.exit(42)\n"
                    "sys.path.insert(0,str(Path.cwd()))\nfrom search import valid\n"
                    "assert not valid('   ') and not valid('\\t') and valid('term')\n")
                (self.repo / "search.py").write_text("def valid(term): return bool(term.strip())\n")
                self.git("add", "tests", "search.py")
                self.git("commit", "-qm", "reject blank terms")
                self.head = self.git("rev-parse", "HEAD")
            return await self.build(cfg, phase, text, budget)

        steps = self.drive(runner=repair)
        self.assertTrue(r.completed(steps), self.pings)
        jobs = steps[-1]["report"]["verification"]["checks"][:3]
        self.assertEqual([j["exit"] for j in jobs], [42, 42, 0])
        self.assertEqual(jobs[-1]["id"], "prevent." + kind)
        self.assertFalse(r.correct.instruction(self.repo))
        self.assertEqual([x[0] for x in self.calls], ["ship", "sweep", "ship", "sweep", "review"])

    def test_repeat_cannot_be_resolved_by_green_claim_or_another_retry(self):
        pattern = {"kind": "missing-label", "ticket": "T1"}
        r.correct.record(self.repo, self.head, [pattern, pattern, dict(pattern, ticket="t1")])
        self.assertFalse(r.correct.instruction(self.repo))
        self.overrides = {3: {"verdict": "changes", "summary": "empty search fails",
                              "patterns": [dict(pattern, ticket="T2")]}}
        self.assertFalse(r.completed(self.drive()))
        self.assertIn("missing-label", self.calls[-1][2])
        self.assertIn("prevention check", self.pings[-1])
        self.assertEqual([x[0] for x in self.calls], ["ship", "sweep", "review", "ship"])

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
        (self.repo / "reader.py").write_text("print('{\"count\": 1}')\n")
        (self.eng / "golden/sample.txt").write_text("one")
        (self.eng / "evals/pipeline.yaml").write_text(
            'name: reader\nrun: "python3 reader.py {input}"\n'
            'cases:\n  - input: sample.txt\n    expect: {count: 1}\n')
        self.git("add", ".")
        self.git("commit", "-qm", "reader")
        self.head = self.git("rev-parse", "HEAD")
        self.assertFalse(r.completed(self.drive()))
        self.assertIn("pipeline", self.pings[-1])
        self.calls.clear()
        self.overrides = {2: {"pipeline_eval": {"passed": False}}, 4: {"pipeline_eval": {"passed": True}}}
        self.assertTrue(r.completed(self.drive(runner=self.repair)))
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

    def test_completed_queue_still_reserves_qa_for_explicit_and_prevention_work(self):
        self.cfg["provider"] = "codex"
        self.cfg["codex"].update(focused_repairs=True, run_sessions=2)
        for text, prevention in [("extra request", ""), ("", "regression needed")]:
            with self.subTest(text=text), patch.object(r.correct, "instruction", return_value=prevention), \
                    patch.object(r.codex, "invoke") as invoke:
                steps = asyncio.run(r.loop(self.cfg, text, notify=self.pings.append))
                invoke.assert_not_called()
                self.assertIn("at least 3 sessions", steps[-1]["report"]["summary"])
        self.assertEqual(r.spent_today(self.cfg), 0)

    def test_check_allows_bound_repair_but_never_accepts_missing_prevention(self):
        self.cfg["provider"] = "codex"
        folder = self.eng / "sweep" / "confirmed"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "bugs.json").write_text(json.dumps([
            {"id": "C1", "title": "Save stalls", "severity": "blocking"},
            {"id": "C2", "title": "Retry stalls", "severity": "blocking"}]))
        pending = self.state / "sweep-hold.json"
        saved = r.findings.collect(self.repo, "feature/search", self.head, "confirmed")
        r.atomic_json(pending, saved)
        r.correct.record(self.repo, self.head, [{"kind": "stalled-save", "ticket": case}
                                                for case in ("C1", "C2")])
        with contextlib.redirect_stdout(io.StringIO()) as out:
            r.check_acceptance(self.cfg)
        self.assertIn("Repair pending", out.getvalue())
        with self.assertRaisesRegex(r.ship.Stop, "prevention"):
            r.proof.plan(self.repo)
        r.atomic_json(pending, dict(saved, head="0" * 40))
        with self.assertRaisesRegex(r.ship.Stop, "stale"):
            r.check_acceptance(self.cfg)
        pending.unlink()
        with self.assertRaisesRegex(r.ship.Stop, "prevention"):
            r.check_acceptance(self.cfg)

    def test_check_refuses_invalid_acceptance_and_pause(self):
        with self.config.open("a") as f:
            f.write("provider: codex\n")
        with patch.object(r, "check_config", return_value=[]), contextlib.redirect_stdout(io.StringIO()) as out:
            cmd = ["check", "--config", str(self.config)]
            self.assertEqual(r.main(cmd), 0)
            with patch.object(r.proof, "plan", side_effect=r.ship.Stop("missing test")):
                self.assertEqual(r.main(cmd), 1)
                self.assertIn("missing test", out.getvalue())
            r.main(["pause", "--config", str(self.config)])
            self.assertEqual(r.main(cmd), 1)
        self.assertFalse((self.state / "runs.jsonl").exists())

    def test_bare_ship_cli_and_loop_share_gate(self):
        with patch.object(r, "check_config", return_value=[]), patch.object(r, "loop", new_callable=AsyncMock) as run:
            run.return_value = [r.stopped("no review")]
            with contextlib.redirect_stdout(io.StringIO()):
                for cmd in (["spell", "ship"], ["loop"], ["spell", "ship strict"]):
                    self.assertEqual(r.main(cmd + ["--config", str(self.config)]), 1)
            self.assertEqual(run.await_count, 3)
            self.assertTrue(run.await_args.args[0]["_strict"])
