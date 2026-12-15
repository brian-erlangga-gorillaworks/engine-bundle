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
                report["golden"] = {"pass": 6, "total": 6}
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
                    dict(self.cfg, _verified_cases=6), "sweep", "", 1))
            self.assertIs(session.call_args.args[0]["_prepare_sweep"], factory.prepare_walk)
            self.assertEqual(result["ok"], count == 24)
        with self.assertRaises(r.ship.Stop):
            factory.run_once(1, qualification=True)
        with self.assertRaises(r.ship.Stop):
            factory.run_once(2, live=True, qualification=True)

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
        self.assertEqual(self.executed[:7], self.executed[-7:])
        self.assertEqual(self.executed[7:9], self.executed[9:11])
        self.assertTrue(self.executed[7].endswith(".broken"))
        self.assertEqual(len(self.executed), 18)
