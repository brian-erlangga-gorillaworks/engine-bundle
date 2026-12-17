"""Offline workflow and timing contract. Never calls GitHub."""
from pathlib import Path
import base64
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "scripts"))
import gwstack_pr_ci as ci
from ci_timing import report, span


class TimingTests(unittest.TestCase):
    def test_base_workflow_matches_engine_witness(self):
        path = HERE / "notes-ci.yml"
        data = path.read_bytes()
        def fetch(url):
            return dict(type="file", sha="a"*40, encoding="base64",
                        content=base64.b64encode(data).decode())
        self.assertTrue(ci.approved_workflow("repo", path.name, "c"*40, "b"*40, fetch))
        self.assertIn(b"ready_for_review", data)
        self.assertIn(b"name: notes-verification", data)
        self.assertIn(b"persist-credentials: false", data)

    def test_distinct_attempts_and_wait(self):
        def read(key):
            second = "attempts/1" not in key
            info = dict(status="completed", head_sha="b"*40,
                        conclusion="success" if second else "failure")
            if "jobs?" in key:
                return dict(total_count=1, jobs=[dict(info, name="test", steps=[], run_id=34,
                    created_at="2026-12-16T20:00:00Z", started_at="2026-12-16T20:00:10Z",
                    completed_at="2026-12-16T20:01:00Z")])
            return dict(info, id=34, run_attempt=2 if second else 1, event="pull_request")
        rows = report(read, 34)["attempts"]
        self.assertEqual([r["conclusion"] for r in rows], ["failure", "success"])
        self.assertEqual(rows[0]["jobs"][0]["waiting"], 10)
        self.assertEqual(rows[0]["jobs"][0]["running"], 50)
        self.assertIsNone(span(None, None))
        with self.assertRaises(ValueError):
            report(lambda key: dict(read(key), total_count=123), 34)
        with self.assertRaises(ValueError):
            report(lambda key: dict(read(key), head_sha="f"*40) if "jobs?" not in key else read(key), 34)


if __name__ == "__main__":
    unittest.main()
