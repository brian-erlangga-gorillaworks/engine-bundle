import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
sys.path.insert(0, SCRIPTS)
import gwstack_evals as ev  # noqa: E402


class EvalsTest(unittest.TestCase):
    def test_tasks_load_and_fixtures_exist(self) -> None:
        tasks = ev.load_tasks()
        self.assertEqual({t["spell"].split()[0] for t in tasks}, {"spec", "mock", "ticket", "ship", "sweep"})
        for t in tasks:
            self.assertTrue(os.path.isdir(os.path.join(ev.EVALS, "fixtures", t["fixture"])), t["id"])
            self.assertTrue(t.get("checks"), t["id"])

    def test_untouched_fixtures_fail_their_checks(self) -> None:
        """A check that passes before the spell runs measures nothing."""
        tmp = tempfile.TemporaryDirectory(prefix="gw eval & ")
        self.addCleanup(tmp.cleanup)
        out = os.path.join(tmp.name, "results.json")
        proc = subprocess.run([sys.executable, os.path.join(SCRIPTS, "gwstack_evals.py"), "run", "--dry-run", "--out", out],
                              env={**os.environ, "TMPDIR": tmp.name}, capture_output=True, text=True, timeout=300)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertTrue(os.path.isfile(out), proc.stderr)
        with open(out, encoding="utf-8") as fh:
            result = json.load(fh)
        self.assertEqual(result["total"]["passed"], 0)
        self.assertTrue(all(t["bugs"] > 0 for t in result["tasks"].values()))
        for run in result["runs"]:
            # A missing interpreter also exits nonzero. Require the check's actual score.
            self.assertIn("bugs=", run["checks"][0]["output"], run)
            if run["id"] == "ship-notes-search":
                self.assertTrue(run["checks"][1]["ok"], run)
        self.assertEqual(os.listdir(tmp.name), ["results.json"])

    def test_compare_flags_regressions(self) -> None:
        base = {"tasks": {"a": {"pass": True, "bugs": 0, "minutes": 10, "tokens": 1000, "cost_usd": 1.0}}}
        same = {"tasks": {"a": {"pass": True, "bugs": 0, "minutes": 11, "tokens": 1100, "cost_usd": 1.1}}}
        worse = {"tasks": {"a": {"pass": False, "bugs": 2, "minutes": 20, "tokens": 1000, "cost_usd": 1.0}}}
        self.assertEqual(ev.compare(same, base), [])
        found = ev.compare(worse, base)
        self.assertTrue(any("fails now" in f for f in found))
        self.assertTrue(any("bugs 0 -> 2" in f for f in found))
        self.assertTrue(any("minutes" in f for f in found))

    def test_aggregate_takes_median_and_all_must_pass(self) -> None:
        runs = [{"id": "a", "pass": True, "bugs": 0, "minutes": m, "tokens": 10, "cost_usd": 1} for m in (1, 2, 9)]
        runs[2]["pass"] = False
        agg = ev.aggregate(runs)
        self.assertEqual(agg["tasks"]["a"]["minutes"], 2)
        self.assertFalse(agg["tasks"]["a"]["pass"])


if __name__ == "__main__":
    unittest.main()
