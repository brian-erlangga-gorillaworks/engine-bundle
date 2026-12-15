"""Recurrence comes from distinct causes and case IDs, never reruns or screen sizes."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import gwstack_correct as correct  # noqa: E402
import gwstack_proof as proof  # noqa: E402


class CorrectTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.kind = "lost-selection"
        self.folder = self.repo / "tests/gwstack" / self.kind

    def observe(self, *tickets, head="a" * 40):
        correct.record(self.repo, head, [dict(kind=self.kind, ticket=t) for t in tickets])

    def add_rule(self, cases):
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "rule.json").write_text(json.dumps(
            dict(layer="runtime", reason="Verify after navigation", cases=cases)))
        (self.folder / "check.py").write_text("raise SystemExit(0)\n")

    def test_first_finding_requires_broken_and_current_checks(self):
        self.observe("DEMO-1")
        config = self.repo / ".engine/config.yaml"
        config.write_text("regression_policy: first\n")
        self.assertIn("lost-selection (DEMO-1)", correct.instruction(self.repo))
        with self.assertRaisesRegex(correct.Stop, "prevention check"):
            correct.verification(self.repo)
        self.add_rule(["DEMO-1"])
        tracked = "\0".join(x.relative_to(self.repo).as_posix() for x in self.folder.iterdir())
        with patch.object(correct.gwstack, "git", return_value=tracked):
            jobs, _ = correct.verification(self.repo)
        self.assertEqual([job[2] for job in jobs], [42, 0])
        config.write_text("regression_policy: off\n")
        with self.assertRaisesRegex(correct.Stop, "regression_policy"):
            correct.verification(self.repo)

    def test_duplicate_observations_and_a_third_occurrence(self):
        self.observe("demo-11")
        self.observe("DEMO-11", head="b" * 40)
        seen, rules = correct.inventory(self.repo)
        self.assertEqual(seen[self.kind], {"DEMO-11": "a" * 40})
        self.assertEqual(correct.pending(seen, rules), {})
        self.observe("DEMO-12")
        with self.assertRaisesRegex(correct.Stop, "lost-selection"):
            correct.verification(self.repo)
        self.add_rule(["DEMO-11", "DEMO-12"])
        self.assertEqual(correct.instruction(self.repo), "")
        self.observe("DEMO-13")
        self.assertEqual(correct.pending(*correct.inventory(self.repo)), {self.kind: ["DEMO-13"]})
        (self.folder / "check.py").unlink()
        with self.assertRaisesRegex(correct.Stop, "Restore"):
            correct.verification(self.repo)

    def test_rule_runs_on_new_checkout_and_vacuous_driver_fails(self):
        self.add_rule(["DEMO-11", "DEMO-12"])
        tracked = "\0".join(x.relative_to(self.repo).as_posix() for x in self.folder.iterdir())
        with patch.object(correct.gwstack, "git", return_value=tracked):
            jobs, _ = correct.verification(self.repo)
        self.assertEqual([j[2] for j in jobs], [42, 42, 0])
        with patch.object(proof.ship, "pin"), patch.object(proof, "plan", return_value=(jobs, 1, "input")):
            with self.assertRaisesRegex(correct.Stop, "expected 42"):
                proof.run({"repo": str(self.repo)}, "feature/demo", "a" * 40, "input")

    def test_no_commands_or_private_notes_from_findings(self):
        for item in ({"kind": self.kind, "ticket": "A", "run": "execute"},
                     {"kind": "../escape", "ticket": "A"}, {"kind": self.kind, "ticket": "name here"}):
            with self.assertRaises(correct.Stop):
                correct.record(self.repo, "a" * 40, [item])
        self.assertFalse((self.repo / ".engine").exists())

    def test_untracked_or_prose_only_rules_do_not_pass(self):
        self.add_rule(["DEMO-11", "DEMO-12"])
        with patch.object(correct.gwstack, "git", return_value=""):
            with self.assertRaisesRegex(correct.Stop, "Track"):
                correct.verification(self.repo)
        (self.folder / "rule.json").write_text('{"layer":"docs","reason":"remember","cases":["DEMO-11"]}')
        with self.assertRaisesRegex(correct.Stop, "layer"):
            correct.inventory(self.repo)
