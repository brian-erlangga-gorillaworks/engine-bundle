"""Tests for templates/ci/engine-checks.yml, the engine checks as required CI jobs.
Run: python3 -m unittest discover -s scripts/tests"""
from __future__ import annotations

import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
WORKFLOW = os.path.join(ROOT, "templates", "ci", "engine-checks.yml")
JOBS = {"engine-pr-size", "engine-file-size", "engine-summary"}   # the names the owner makes required

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover
    yaml = None

with open(WORKFLOW, encoding="utf-8") as _fh:
    TEXT = _fh.read()


class CiTemplateTextTest(unittest.TestCase):
    """Plain text checks: they run with or without PyYAML."""

    def test_every_script_it_calls_exists(self) -> None:
        called = set(re.findall(r"\.engine-src/scripts/([\w.-]+)", TEXT))
        self.assertTrue(called)
        for name in called:
            self.assertTrue(os.path.isfile(os.path.join(ROOT, "scripts", name)), name)

    def test_header_documents_each_job_name(self) -> None:
        header = TEXT.split("\nname:", 1)[0]
        for job in JOBS:
            self.assertRegex(header, rf"#\s+{job}\s")

    def test_no_write_permission_and_only_self_hosted(self) -> None:
        self.assertNotRegex(TEXT, r":\s*write\b|write-all")
        runs_on = re.findall(r"^\s*runs-on:\s*(.+)$", TEXT, re.M)
        self.assertEqual(len(runs_on), len(JOBS))
        for value in runs_on:
            self.assertEqual(value.strip(), "[self-hosted]")

    def test_setup_proposes_it(self) -> None:
        with open(os.path.join(ROOT, "skills", "engine-setup", "SKILL.md"), encoding="utf-8") as fh:
            self.assertIn("templates/ci/engine-checks.yml", fh.read())


@unittest.skipIf(yaml is None, "PyYAML not installed; the text checks above still ran")
class CiTemplateYamlTest(unittest.TestCase):
    def setUp(self) -> None:
        self.wf = yaml.safe_load(TEXT)

    def test_triggers_on_pull_request_into_the_feature_branch(self) -> None:
        on = self.wf.get("on", self.wf.get(True))       # PyYAML reads the key `on` as True
        self.assertEqual(set(on), {"pull_request"})
        types = set(on["pull_request"]["types"])
        self.assertLessEqual({"opened", "synchronize", "labeled"}, types)
        self.assertEqual(on["pull_request"]["branches"], ["<feature branch>"])

    def test_permissions_are_read_only(self) -> None:
        self.assertTrue(self.wf["permissions"])
        self.assertEqual(set(self.wf["permissions"].values()), {"read"})
        for job in self.wf["jobs"].values():
            self.assertNotIn("permissions", job)

    def test_jobs_are_stable_self_hosted_and_clean(self) -> None:
        jobs = self.wf["jobs"]
        self.assertEqual(set(jobs), JOBS)
        for jid, job in jobs.items():
            self.assertEqual(job["name"], jid)
            self.assertEqual(job["runs-on"], ["self-hosted"])
            steps = job["steps"]
            self.assertIn("chown", steps[0]["run"], f"{jid}: hygiene step must come before checkout")
            self.assertEqual(steps[-1].get("if"), "always()", f"{jid}: clean-up must run last, always")
            engine = [s for s in steps if s.get("with", {}).get("path") == ".engine-src"]
            self.assertEqual(len(engine), 1, jid)
            self.assertEqual(engine[0]["with"]["ref"], "${{ steps.pin.outputs.version }}")

    def test_summary_job_fails_only_on_its_verdicts(self) -> None:
        step = self.wf["jobs"]["engine-summary"]["steps"][-2]["run"]
        self.assertIn("18|20|2) exit", step)
        self.assertIn("exit 0", step)


if __name__ == "__main__":
    unittest.main()
