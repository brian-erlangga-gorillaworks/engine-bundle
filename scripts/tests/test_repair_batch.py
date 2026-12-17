"""Real disposable Git checkouts and gates. No network or model calls."""
import asyncio
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gwstack_factory as factory
import gwstack_repair_batch as batch

r = factory.r
OWNERS = ("DEMO-2", "DEMO-3")


class Repairs(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.cfg = factory.setup(Path(root.name), 2, False)
        self.cfg["codex"].update(focused_repairs=True, review_repairs=True, run_sessions=10, daily_sessions=10,
                                 ticket_checks={"DEMO-2": ["checks.1"], "DEMO-3": ["checks.2"]},
                                 repair_owners={"DEMO-2": ["api"], "DEMO-3": ["ui"]})
        self.repo = Path(self.cfg["repo"])
        self.plan = self.repo / ".engine/plan.md"
        self.plan.write_text(factory.PLAN.replace("| ready |", "| done |"))
        factory.git(self.repo, "commit", "-qam", "completed plan")
        self.start = factory.git(self.repo, "rev-parse", "HEAD")
        self.patterns = [dict(ticket="B1", kind="retry-save"), dict(ticket="B2", kind="center-text")]
        self.rows = [dict(id=p["ticket"], severity="blocking", invariant=p["kind"], trigger=p["kind"],
                          title=p["kind"], owner=owner) for owner, p in zip(OWNERS, self.patterns)]
        self.report = dict(head=self.start, open_bugs=2, e2e_passed=True, golden={"pass": 2, "total": 2},
                           patterns=self.patterns)
        self.saved = dict(findings={row["id"]: row for row in self.rows})
        self.review = dict(head=self.start, risk="low", verdict="changes", patterns=self.patterns,
                           findings=[dict(priority="yellow", title=row["title"],
                                          evidence=f"[owner={row['owner']} case={row['id']}] reproduced")
                                     for row in self.rows])
        self.events, self.notes = [], []
        self.barrier = threading.Barrier(2, timeout=45)

    def test_safe_selection_and_fallbacks(self):
        def plan(budget=5):
            return batch.plan(self.cfg, self.report, self.saved, budget)
        self.assertEqual([g["owner"] for g in plan()], list(OWNERS))
        self.assertFalse(plan(4))
        for edits in [dict(owner="DEMO-2"), dict(owner="other"), dict(trigger=""),
                      dict(invariant=self.rows[0]["invariant"])]:
            with patch.dict(self.rows[1], edits):
                self.assertFalse(plan())
        with patch.dict(self.cfg["codex"]["repair_owners"], {"DEMO-2": ["UI"]}):
            self.assertFalse(plan())
        with patch.dict(self.cfg["codex"]["ticket_checks"], {"DEMO-2": ["checks.2"]}):
            self.assertFalse(plan())
        with patch.dict(self.cfg["codex"], repair_checks={"DEMO-2": ["e2e"], "DEMO-3": ["checks.2"]}):
            self.assertFalse(plan())
        with patch.dict(self.cfg["codex"], {"repair_owners": None}):
            self.assertFalse(plan())
        original = self.plan.read_text()
        for change in [original.replace("index.html", "service.py"),
                       original.replace("| frontend | DEMO-1 |", "| frontend | DEMO-2 |")]:
            self.plan.write_text(change)
            self.assertFalse(plan())

    def test_recurring_work_and_incomplete_coverage_stay_serial(self):
        with patch.dict(self.cfg, _escalated=True):
            self.assertFalse(batch.plan(self.cfg, self.report, self.saved, 12))
        with patch.dict(self.report, e2e_passed=False):
            self.assertFalse(batch.plan(self.cfg, self.report, self.saved, 12))
        with patch.dict(self.cfg["codex"], portable_ticket_checks=["checks.1"]):
            self.assertFalse(batch.plan(self.cfg, self.report, self.saved, 12))
        with patch.dict(self.cfg["codex"], parallel_builders=1):
            self.assertFalse(batch.plan(self.cfg, self.report, self.saved, 12))
        with patch.dict(self.patterns[1], kind="retry-save"):
            self.assertFalse(batch.plan(self.cfg, self.report, self.saved, 12))

    def test_active_pins_rechecked_before_integration(self):
        paused = threading.Event()
        old = batch.parallel._integrate
        def pause(*args, **kwargs):
            paused.set()
            return old(*args, **kwargs)
        with patch.object(batch.parallel, "_integrate", side_effect=pause), \
                patch.object(r, "paused", side_effect=lambda _: paused.is_set()):
            self.assertFalse(r.completed(self.drive("sweep")))
        self.assertTrue(paused.is_set())
        self.assertEqual(factory.git(self.repo, "rev-parse", "HEAD"), self.start)
        self.assertEqual(r.spent_today(self.cfg), 3)

    def test_review_needs_exact_evidence(self):
        def plan():
            return batch.plan(self.cfg, self.review, None, 8)
        self.assertEqual(len(plan()), 2)
        for key in ("red", "yellow"):
            with patch.dict(self.review["findings"][0], priority=key, evidence="No clear owner"):
                self.assertFalse(plan())
        with patch.dict(self.review, risk="risky"):
            self.assertFalse(plan())
        with patch.dict(self.review["findings"][0], priority="blue"):
            self.assertFalse(plan())

    def drive(self, source, broken=False):
        def invoke(cfg, phase, prompt):
            key = cfg.get("_repair_owner")
            self.events.append(key or phase)
            if key:
                self.barrier.wait()
                self.assertIn("Allowed paths", prompt)
                if broken and key == "DEMO-3":
                    key = "DEMO-2"
                return factory.scripted(dict(cfg, _ticket=key), phase, prompt)
            result, usage = factory.scripted(cfg, phase, prompt)
            if phase == "sweep":
                folder = self.repo / cfg["_sweep_folder"]
                folder.mkdir(parents=True, exist_ok=True)
                cases = self.rows if result["head"] == self.start and source == phase else []
                (folder / "bugs.json").write_text(json.dumps(cases))
                (folder / "triage.json").write_text(json.dumps(dict(head=result["head"], items=[])))
                if cases:
                    result.update(self.report, sweep_clean=False)
            if phase == "review" and result["head"] == self.start and source == phase:
                result.update(self.review)
            return result, usage

        with patch.object(r.codex, "invoke", side_effect=invoke), \
                patch.object(r.codex, "verification_prefix", return_value=[]), \
                patch.object(r.proof, "_job", return_value=(0, None)):
            return asyncio.run(r.loop(self.cfg, notify=self.notes.append))

    def test_sweep_repairs_join_before_review_and_confirmation(self):
        self.assertTrue(r.completed(self.drive("sweep")), (self.events, self.notes))
        self.assertCountEqual(self.events[1:3], OWNERS)
        self.assertEqual(self.events[3:], ["review", "sweep", "review"])
        self.assertEqual(r.spent_today(self.cfg), 6)
        self.assertEqual(factory.git(self.repo, "rev-parse", "HEAD^"), self.start)
        self.assertEqual(self.plan.read_text(), factory.PLAN.replace("| ready |", "| done |"))

    def test_feature_review_splits_and_rechecks(self):
        self.assertTrue(r.completed(self.drive("review")), (self.events, self.notes))
        self.assertCountEqual(self.events[2:4], OWNERS)
        self.assertEqual(self.events[4:], ["review", "sweep", "review"])
        self.assertEqual(r.spent_today(self.cfg), 7)

    def test_cross_edit_never_lands_a_sibling(self):
        self.assertFalse(r.completed(self.drive("sweep", broken=True)))
        self.assertCountEqual(self.events[1:3], OWNERS)
        self.assertEqual(factory.git(self.repo, "rev-parse", "HEAD"), self.start)
        self.assertFalse((Path(self.cfg["state_dir"]) / "qa-delivery.json").exists())
