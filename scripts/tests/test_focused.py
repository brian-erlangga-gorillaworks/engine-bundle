"""Focused repair still requires full verification, a clean sweep and a fresh review."""
import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gwstack_factory as factory

r = factory.r


class FocusedTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cfg = factory.setup(Path(temp.name), 1, False, resilience=True, adaptive=True, qualification=True)
        self.repo = Path(self.cfg["repo"])
        self.notes, self.phases, self.executed = [], [], []

    def exercise(self, handler, job=None):
        def invoke(scoped, phase, prompt):
            self.phases.append(phase)
            report, usage = factory.scripted(scoped, phase, prompt)
            if phase == "sweep":
                report["golden"] = {"pass": 7, "total": 7}
                self.assertIn("triage.json", prompt)
                self.folder = self.repo / scoped["_sweep_folder"]
                self.folder.mkdir(parents=True, exist_ok=True)
                self.bugs = self.folder / "bugs.json"
                self.bugs.write_text("[]")
                self.scope = self.folder / "triage.json"
                self.scope.write_text(json.dumps(dict(head=report["head"], items=[])))
            handler(scoped, phase, prompt, report)
            return report, usage

        with patch.object(r.codex, "invoke", side_effect=invoke), \
                patch.object(r.codex, "verification_prefix", return_value=[]), \
                patch.object(r.proof, "_job", side_effect=job, return_value=(0, None)):
            steps = asyncio.run(r.loop(self.cfg, notify=self.notes.append))
        ready = r.completed(steps)
        self.assertEqual(ready, (Path(self.cfg["state_dir"]) / "qa-delivery.json").exists())
        return ready

    def item(self, head, category):
        item = dict(category=category, title="Export", basis="Excluded by README")
        self.scope.write_text(json.dumps(dict(head=head, items=[item])))

    def test_conflict_stops_even_on_green(self):
        def handler(scoped, phase, prompt, report):
            if phase == "sweep":
                self.item(report["head"], "conflict")

        self.assertFalse(self.exercise(handler))
        self.assertEqual(self.phases, ["ship", "sweep"])
        self.assertIn("Conflicting requirements", self.notes[-1])

    def test_suggestion_receives_independent_review(self):
        def handler(scoped, phase, prompt, report):
            if phase == "sweep":
                self.item(report["head"], "suggestion")
            if phase == "review":
                self.assertIn(self.folder.name + "/triage.json", prompt)
                self.assertIn("in-scope defect", prompt)

        self.assertTrue(self.exercise(handler), self.notes)
        self.assertEqual(self.phases, ["ship", "sweep", "review"])

    def test_changed_scope_during_review_blocks_receipt(self):
        def handler(scoped, phase, prompt, report):
            if phase == "review":
                self.item(report["head"], "conflict")

        self.assertFalse(self.exercise(handler))
        self.assertIn("changed during review", self.notes[-1])

    def test_trial_requires_complete_paired_evidence(self):
        folder = self.repo / ".engine/sweep/paired"
        folder.mkdir(parents=True)
        (folder / "bugs.json").write_text("[]")
        (folder / "report.md").write_text("QA")
        for count in (0, 2, 23, 24):
            step = dict(ok=True, sweep_run="paired",
                        report=dict(sweep_clean=True, gallery=dict(screenshots=count)))
            with patch.object(r, "run_spell", return_value=step) as session:
                result = asyncio.run(factory.trial_session(
                    dict(self.cfg, _verified_cases=7), "sweep", "", 1))
            self.assertIs(session.call_args.args[0]["_prepare_sweep"], factory.prepare_walk)
            self.assertEqual(result["ok"], count == 24)
        with self.assertRaises(r.ship.Stop):
            factory.run_once(1, qualification=True)
        with self.assertRaises(r.ship.Stop):
            factory.run_once(2, live=True, qualification=True)

    def test_rule_recurrence_routes_stronger_and_only_proven_variants_extend(self):
        tiers = []
        def handler(scoped, phase, prompt, report):
            if phase == "sweep":
                n = self.phases.count(phase)
                if n > 1:
                    self.assertIn("Earlier rule IDs", prompt)
                    self.assertIn("stable-action-target", prompt)
                if n <= 3:
                    self.bugs.write_text(json.dumps([dict(
                        id=f"B{n}", title=f"Path {n}", severity="blocking", invariant="stable-action-target")]))
                    report.update(open_bugs=1, sweep_clean=False,
                                  patterns=[dict(kind=f"mechanism-{n}", ticket=f"B{n}")])
            if phase == "ship":
                tiers.append(r.codex.target(scoped, phase)["model"])
                n = self.phases.count("sweep")
                if n >= 2:
                    self.assertIn("Recurring product rules: stable-action-target", prompt)
                    self.assertIn("combining triggers", prompt)
                if n:
                    folder = self.repo / "tests/gwstack" / f"mechanism-{n}"
                    folder.mkdir(parents=True)
                    (folder / "rule.json").write_text(json.dumps(dict(
                        cases=[f"B{n}"], reason="fixture", layer="test")))
                    (folder / "check.py").write_text("# mocked driver\n")
                    report["changed_files"] = [p.relative_to(self.repo).as_posix() for p in folder.iterdir()]

        def job(argv, repo, env, timeout, label, prefix):
            return (42 if label.endswith(".broken") else 0), None

        self.assertTrue(self.exercise(handler, job), self.notes)
        self.assertEqual(tiers, ["gpt-6.2-sol"] * 2 + ["gpt-6.3-astra"] * 2)
        self.assertEqual(self.phases, ["ship", "sweep"]*4 + ["review"])
        state = json.loads((Path(self.cfg["state_dir"]) / "ship.json").read_text())
        self.assertEqual([g["limit"] for g in state["extensions"]], [9])

    def test_ledger_retries_windows_lock_and_preserves_previous_state(self):
        path = Path(self.cfg["state_dir"]) / "repair-attempts.json"
        r.atomic_json(path, {"turn": 1})
        replace = r.os.replace
        error = PermissionError("temporary lock")
        error.winerror = 5
        attempts = []

        def transient(src, dest):
            attempts.append(dest)
            if len(attempts) < 3:
                raise error
            replace(src, dest)

        with patch.object(r.os, "replace", side_effect=transient), patch.object(r.time, "sleep"):
            r.atomic_json(path, {"turn": 2})
        self.assertEqual(len(attempts), 3)
        with patch.object(r.os, "replace", side_effect=error) as locked, patch.object(r.time, "sleep"):
            with self.assertRaises(PermissionError):
                r.atomic_json(path, {"turn": 3})
        self.assertEqual(locked.call_count, 5)
        self.assertEqual(json.loads(path.read_text()), {"turn": 2})
        self.assertEqual(list(path.parent.iterdir()), [path])

    def test_explicit_rule_precedes_legacy_target_inference(self):
        case = dict(severity="blocking",
                    title="A confirmed save loses its outcome when another row is selected")
        checkpoint = dict(findings={"B": case})
        self.assertEqual(r.repair.invariants({}, checkpoint), set())
        case["invariant"] = "truthful-row-save-status"
        case["title"] = "Save for a different row clears a confirmation"
        self.assertEqual(r.repair.invariants({}, checkpoint), {"truthful-row-save-status"})

    def test_legacy_titles_and_new_ids_share_rule_across_resume(self):
        repair = r.repair.Repairs(self.cfg, "feature/import", "a", r.atomic_json)
        for i, phrase in enumerate(("Completed retry moves keyboard focus to Save for a different timesheet",
                                    "A delayed count failure moves a different retry under the pointer")):
            head = "ab"[i]
            repair.advanced(head)
            repair.failure("sweep", {"patterns": [dict(kind=f"new-{i}", ticket=f"C{i}")]},
                           dict(run=f"run{i}", findings={"case": dict(title=phrase, severity="blocking")}), head)
        resumed = r.repair.Repairs(self.cfg, "feature/import", "b", r.atomic_json)
        self.assertTrue(resumed.due)
        self.assertIn("stable-action-target", resumed.guidance())
        resumed.consume()
        resumed.advanced("c")
        with self.assertRaisesRegex(r.ship.Stop, "Parked"):
            resumed.failure("sweep", {}, dict(run="run3", findings={"B": dict(
                title="A delayed preview can save the wrong row", severity="blocking")}), "c")

    def test_display_id_reuse_preserves_distinct_controls(self):
        def sample(display, trigger):
            cp = dict(findings={display: dict(title=trigger, severity="blocking", trigger=trigger)})
            patterns = [dict(kind="pointer-guard", ticket=display)]
            cases = r.repair.correction_cases(patterns, cp)
            r.correct.record(self.repo, "a" * 40, cases)
            return r.repair.keys("sweep", dict(patterns=patterns), cp, "a" * 40)
        first = sample("B01", "check-new-row")
        second = sample("B01", "recheck-same-row")
        self.assertTrue(first.isdisjoint(second))
        self.assertEqual(second, sample("B09", "recheck-same-row"))
        self.assertEqual(set(r.correct.inventory(self.repo)[0]["pointer-guard"]),
                         {"CHECK-NEW-ROW", "RECHECK-SAME-ROW"})
        self.assertEqual(r.repair.correction_cases([dict(kind="a", ticket="B01")],
                         dict(findings={"B01": {}}))[0]["ticket"], "B01")

    def test_new_variant_requires_fresh_independent_proof(self):
        def fail(repair, rev, evidence=None):
            repair.failure("sweep", dict(patterns=[dict(kind="same-rule", ticket=rev)]), None,
                           rev, cases={("same-rule", rev)}, evidence=evidence)

        for scenario in ("old", "missing", "broken", "current", "same"):
            with self.subTest(scenario=scenario):
                repair = r.repair.Repairs(self.cfg, scenario, "A", r.atomic_json)
                fail(repair, "A")
                repair.advanced("B")
                fail(repair, "B")
                self.assertTrue(repair.due)
                repair.consume()
                repair.advanced("C")
                evidence = dict(head="B" if scenario == "old" else "C", checks=[
                    dict(id="prevent.same-rule.B.broken", exit=0 if scenario == "broken" else 42),
                    dict(id="prevent.same-rule", exit=1 if scenario == "current" else 0)])
                with self.assertRaisesRegex(r.ship.Stop, "Parked"):
                    if scenario == "same":
                        repair.failure("sweep", dict(patterns=[dict(kind="same-rule", ticket="B")]), None,
                                       "C", cases={("same-rule", "C")}, evidence=evidence)
                    else:
                        fail(repair, "C", None if scenario == "missing" else evidence)

    def test_scope_requires_exact_head_and_valid_items(self):
        folder = self.repo / ".engine/sweep/test"
        folder.mkdir(parents=True)
        item = dict(title="Test", category="suggestion", basis="README")
        for doc in (None, {}, dict(head="old", items=[]), dict(head="now", items=[dict(item, basis=" ")]),
                    dict(head="now", items=[dict(item, category="bug")]), dict(head="now", items=[item]*25)):
            if doc is not None:
                (folder / "triage.json").write_text(json.dumps(doc))
            with self.assertRaises(r.ship.Stop):
                r.findings.triage(self.repo, "test", "now", required=True)
        with self.assertRaises(r.ship.Stop):
            r.findings.collect(self.repo, "branch", "now", "test", required=True)

    def test_unexpected_red_check_is_repaired_before_exploration(self):
        def handler(scoped, phase, prompt, report):
            if len(self.phases) == 2:
                self.assertEqual(phase, "ship")
                self.assertIn("e2e", prompt)
                self.assertEqual(scoped["_repair_targets"], ["e2e"])
                saved = json.loads((Path(scoped["state_dir"]) / "verification-hold.json").read_text())
                self.assertEqual((saved["label"], saved["actual"], saved["expected"]), ("e2e", 1, 0))
                (self.repo / "service.py").write_text("# corrected product\n")
                report["changed_files"] = ["service.py"]

        def job(argv, repo, env, timeout, label, prefix):
            self.executed.append(label)
            return (1 if label == "e2e" and self.executed.count(label) == 1 else 0), None

        self.assertTrue(self.exercise(handler, job), self.notes)
        self.assertEqual(self.phases, ["ship", "ship", "sweep", "review"])
        state = Path(self.cfg["state_dir"])
        self.assertFalse((state / "verification-hold.json").exists())
        self.assertEqual(json.loads((state / "ship.json").read_text())["sweeps"], 1)

    def test_parallel_defects_reach_one_builder_and_expire_after_that_revision(self):
        with tempfile.TemporaryDirectory() as temp:
            self.cfg = factory.setup(Path(temp), 2, False, resilience=True, adaptive=True, qualification=True)
            self.cfg["codex"].update(parallel_builders=1, review_repairs=True)
            self.repo = Path(self.cfg["repo"])
            received = []
            repair_heads = []

            def handler(scoped, phase, prompt, report):
                if phase == "ship" and "_repair_targets" in scoped:
                    repair_heads.append(report["head"])
                    received.append(scoped["_repair_targets"])
                    self.assertIn("Prioritize these runner checks: " + ", ".join(received[-1]), prompt)
                    name = "mapping.py" if len(received) == 1 else "service.py"
                    (self.repo / name).write_text(f"# revision {len(received)}\n")
                    report["changed_files"] = [name]
                if phase == "review" and scoped.get("_repair_review"):
                    self.assertNotEqual(*repair_heads)
                    self.assertEqual(scoped["_pr_base"], repair_heads[0])
                    self.assertIn("diff --git a/mapping.py b/mapping.py", prompt)
                    self.assertIn("diff --git a/service.py b/service.py", prompt)
                    self.assertNotIn("diff --git a/index.html b/index.html", prompt)
                elif phase == "review":
                    self.assertNotIn("_pr_base", scoped)
                    self.assertIn("diff --git a/index.html b/index.html", prompt)

            def job(argv, repo, env, timeout, label, prefix):
                failed = ((len(self.phases) == 1 and label in ("checks.1", "checks.2"))
                          or (len(self.phases) == 2 and label == "e2e"))
                return (42 if failed else 0), None

            self.assertTrue(self.exercise(handler, job), self.notes)
            self.assertEqual(received, [["checks.1", "checks.2"], ["checks.1", "e2e"]])
            self.assertEqual(self.phases, ["ship", "ship", "ship", "review", "sweep", "review"])

    def test_review_repair_before_another_full_sweep(self):
        self.cfg["codex"]["review_repairs"] = True
        self.cfg["codex"]["initial_sessions"] = 9
        repair_heads = []
        def handler(scoped, phase, prompt, report):
            if phase == "ship" and len(self.phases) > 1:
                repair_heads.append(report["head"])
                (self.repo / "service.py").write_text("# repair " + str(len(self.phases)))
                report["changed_files"] = ["service.py"]
                if "review" in self.phases:
                    folder = self.repo / "tests/gwstack/retry-proof"
                    folder.mkdir(parents=True)
                    (folder / "rule.json").write_text(json.dumps(dict(cases=["T1"], reason="fixture", layer="test")))
                    (folder / "check.py").write_text("# synthetic regression driver")
                    report["changed_files"] += [f.relative_to(self.repo).as_posix() for f in folder.iterdir()]
            if phase == "review" and self.phases.count("review") <= 2:
                self.assertTrue(scoped["_repair_review"])
                self.assertEqual(scoped["_pr_base"], repair_heads[-1])
            if phase == "review" and self.phases.count("review") == 1:
                report.update(verdict="changes", patterns=[dict(kind="retry-proof",ticket="T1")], findings=[
                    dict(priority="yellow", title="Missing assertion", evidence="Retry must preserve ID")])
        def job(argv, repo, env, timeout, label, prefix):
            if label.endswith(".broken"):
                return 42, None
            return int(label == "e2e" and len(self.phases) == 1), None
        self.assertTrue(self.exercise(handler, job), self.notes)
        self.assertEqual(self.phases, ["ship", "ship", "review", "ship", "review", "sweep", "review"])

    def test_continuous_repairs_cross_all_round_limits_then_need_fresh_review(self):
        self.cfg["loop"]["max_cycles"] = "continuous"
        self.cfg["codex"].pop("initial_sessions")
        self.cfg["codex"].update(run_sessions="continuous", daily_sessions="continuous")
        config = self.repo / ".engine/config.yaml"
        import re
        config.write_text(re.sub(r"(review_rounds|hunt_passes): \d+", r"\1: 1", config.read_text()))
        factory.git(self.repo, "add", ".engine/config.yaml")
        factory.git(self.repo, "commit", "--allow-empty", "-qm", "short project rounds")
        self.assertFalse(r.capacity_problem(self.cfg, float("inf")))

        def handler(scoped, phase, prompt, report):
            n = self.phases.count("sweep")
            if phase == "sweep" and n <= 3:
                ticket = f"T{n}"
                self.bugs.write_text(json.dumps([dict(id=ticket, title="Defect " + ticket, severity="blocking")]))
                report.update(open_bugs=1, sweep_clean=False, patterns=[dict(kind=f"rule-{n}", ticket=ticket)])
            if phase == "ship" and n:
                folder = self.repo / "tests/gwstack" / f"rule-{n}"
                folder.mkdir(parents=True)
                (folder / "rule.json").write_text(json.dumps(dict(cases=[f"T{n}"], reason="fixture", layer="test")))
                (folder / "check.py").write_text("# test driver\n")
                report["changed_files"] = [f.relative_to(self.repo).as_posix() for f in folder.iterdir()]

        def job(argv, repo, env, timeout, label, prefix):
            return (42 if label.endswith(".broken") else 0), None

        self.assertTrue(self.exercise(handler, job), self.notes)
        status = json.loads((Path(self.cfg["state_dir"]) / "ship.json").read_text())
        self.assertEqual((status["builds"], status["cycle_limit"]), (4, "continuous"))
        self.assertEqual(self.phases, ["ship", "sweep"] * 4 + ["review"])

    def test_continuous_red_check_escalates_once_then_holds(self):
        self.cfg["loop"]["max_cycles"] = "continuous"
        self.cfg["codex"].pop("initial_sessions")
        self.cfg["codex"].update(run_sessions="continuous", daily_sessions="continuous")
        escalations = []
        def handler(scoped, phase, prompt, report):
            self.assertEqual(phase, "ship")
            escalations.append(bool(scoped.get("_escalated")))
            if len(escalations) > 1:
                (self.repo / "service.py").write_text(f"# repair {len(escalations)}\n")
                report["changed_files"] = ["service.py"]

        def job(argv, repo, env, timeout, label, prefix):
            return int(label == "e2e"), None

        self.assertFalse(self.exercise(handler, job))
        self.assertEqual(escalations, [False, False, True])
        self.assertIn("Parked for human review", self.notes[-1])

    def test_first_builder_does_not_change_repair_model(self):
        from unittest.mock import AsyncMock
        opts = self.cfg["codex"]
        opts.update(model="gpt-6.2-sol", effort="medium")
        calls = []
        session = factory.builder_trial("astra", calls)
        with patch.object(factory, "trial_session", new_callable=AsyncMock):
            for _ in range(2):
                asyncio.run(session(self.cfg, "ship", "", 4))
        self.assertEqual([c["model"] for c in calls], ["gpt-6.3-astra", "gpt-6.2-sol"])
        self.assertEqual([c["effort"] for c in calls], ["high", "medium"])
        self.assertEqual(opts["effort"], "medium")

    def test_progress_earns_one_more_cycle_only_with_no_new_blockers(self):
        self.cfg["loop"].update(max_cycles=2, progress_repairs=True)
        def handler(scoped, phase, prompt, report):
            n = self.phases.count("sweep")
            if phase == "sweep" and n in (1, 2):
                ids = ["A", "B"] if n == 1 else ["C"]
                self.bugs.write_text(json.dumps([dict(id=i, title="Defect " + i, severity="blocking") for i in ids]))
                report.update(open_bugs=len(ids), sweep_clean=False,
                              patterns=[dict(kind=f"defect-{n}", ticket=i) for i in ids])
            if phase == "ship" and n:
                folder = self.repo / "tests/gwstack" / f"defect-{n}"
                folder.mkdir(parents=True)
                (folder / "rule.json").write_text(json.dumps(dict(
                    cases=["A", "B"] if n == 1 else ["C"], reason="fixture", layer="test")))
                (folder / "check.py").write_text("# test driver\n")
                report["changed_files"] = [f.relative_to(self.repo).as_posix() for f in folder.iterdir()]

        def job(argv, repo, env, timeout, label, prefix):
            return (42 if label.endswith(".broken") else 0), None

        self.assertTrue(self.exercise(handler, job), self.notes)
        status = json.loads((Path(self.cfg["state_dir"]) / "ship.json").read_text())
        self.assertEqual((status["builds"], status["cycle_limit"]), (3, 3))
        self.assertEqual(status["progress_extensions"][0]["resolved_cases"], 2)
        self.assertEqual(self.phases[-2:], ["sweep", "review"])

    def test_no_extra_cycle_for_stale_missing_flat_or_worse_evidence(self):
        def findings(severities):
            return {"findings": {str(i): {"severity": v} for i, v in enumerate(severities)}}
        controls = [{"id": "prevent.retry.A.broken", "exit": 42}, {"id": "prevent.retry", "exit": 0}]
        for head, rows, open_items in (("before", controls, ["polish"]), ("after", controls[1:], ["polish"]),
                                      ("after", controls, ["polish", "polish"]), ("after", controls, ["blocking"])):
            tracker = r.repair.Progress()
            tracker.observe("before", findings(["polish", "polish"]), {("retry", "A")})
            self.assertFalse(tracker.observe("after", findings(open_items), set(), dict(head=head, checks=rows)))

    def test_red_repair_skips_exploration_then_verifies_everything(self):
        def handler(scoped, phase, prompt, report):
            if len(self.phases) == 2:
                self.bugs.write_text(json.dumps([dict(id="B", title="Cannot retry", severity="blocking")]))
                report.update(open_bugs=1, sweep_clean=False)
            elif len(self.phases) == 3:
                kind = "sweep-" + report["head"][:12]
                self.assertEqual(scoped["_repair_targets"], ["prevent." + kind])
                folder = self.repo / "tests/gwstack" / kind
                folder.mkdir(parents=True)
                (folder / "rule.json").write_text(json.dumps(dict(cases=["B"], reason="fixture", layer="test")))
                (folder / "check.py").write_text("# mocked below\n")
                report["changed_files"] = [p.relative_to(self.repo).as_posix() for p in folder.iterdir()]
            elif len(self.phases) == 4:
                self.assertIn("Repair failed", prompt)
                self.assertIn("affected end-to-end paths", prompt)
                (self.repo / "service.py").write_text("# new fix\n")
                report["changed_files"] = ["service.py"]

        def job(argv, repo, env, timeout, label, prefix):
            self.executed.append(label)
            if label.endswith(".broken"):
                return 42, None
            if label.startswith("prevent.") and self.executed.count(label) == 1:
                return 42, None
            return 0, None

        self.assertTrue(self.exercise(handler, job), self.notes)
        self.assertEqual(self.phases, ["ship", "sweep", "ship", "ship", "sweep", "review"])
        self.assertEqual(self.executed.count("e2e"), 2)
        self.assertEqual(self.executed[:8], self.executed[-8:])
        self.assertEqual(self.executed[8:10], self.executed[10:12])
        self.assertTrue(self.executed[8].endswith(".broken"))
        self.assertEqual(len(self.executed), 20)
