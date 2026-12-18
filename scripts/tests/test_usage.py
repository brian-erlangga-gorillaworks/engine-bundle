"""Synthetic runs only. Exercise both the JSON report and its CLI."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import gwstack_usage as usage  # noqa: E402


def section(text):
    return [hashlib.sha256(text.encode()).hexdigest(), len(text)]


def session(phase, task):
    return dict(spell=phase, tokens_in=100, tokens_cache_read=55, tokens_cache_creation=15,
                tokens_out=7, seconds=2.3, context={"chars": 10 + len(task), "sections": {
                    "playbook": section("guide"), "task": section(task)}})


class UsageTest(unittest.TestCase):
    def test_stronger_builder_stays_in_ship_totals(self):
        data = usage.summarize([session("ship", "a"), dict(session("ship", "b"), escalated=True),
                                session("review", "c")])
        self.assertEqual(data["total"]["escalated_sessions"], 1)
        self.assertEqual(data["phases"]["ship"]["escalated_sessions"], 1)
        self.assertEqual(data["phases"]["review"]["escalated_sessions"], 0)
        self.assertEqual(data["total"]["sessions"], 3)

    def test_phases_are_additive_and_cache_is_included_once(self):
        result = usage.summarize(iter([session("ship once", "a"), session("review", "b"), session("ship", "a")]))
        total = result["total"]
        self.assertTrue(total["complete"])
        self.assertEqual(total["sessions"], 3)
        self.assertEqual(total["session_seconds"], 6.9)
        self.assertEqual(total["tokens_in"], 300)
        self.assertEqual(total["tokens_cache_read"], 165)
        self.assertEqual(total["tokens_cache_creation"], 45)
        self.assertEqual(total["tokens_uncached"], 135)
        self.assertEqual(total["tokens_out"], 21)
        self.assertEqual(total["context_chars"], 33)
        self.assertEqual(total["repeated_chars"], 11)
        self.assertEqual(total["sections"]["playbook"], {"chars": 15, "repeated_chars": 10})
        self.assertEqual(result["phases"]["ship"]["repeated_chars"], 6)
        self.assertEqual(result["phases"]["review"]["repeated_chars"], 5)

    def test_partial_usage_and_missing_legacy_fields_do_not_imply_zero(self):
        partial = dict(session("sweep", "inspect"), partial_usage=True, subtype="timeout", ok=False)
        old = {"spell": "ship", "tokens_in": 80, "tokens_out": 0}
        result = usage.summarize([old, partial])
        total = result["total"]
        self.assertEqual(total["tokens_in"], 180)
        self.assertEqual(total["tokens_uncached"], 45)
        self.assertEqual(total["coverage"]["tokens_uncached"], 1)
        self.assertEqual(total["coverage"]["context_chars"], 1)
        self.assertEqual(total["partial_usage_sessions"], 1)
        self.assertFalse(result["phases"]["sweep"]["complete"])
        legacy = result["phases"]["ship"]
        self.assertEqual(legacy["tokens_out"], 0)
        for name in ("context_chars", "repeated_chars", "session_seconds", "tokens_cache_read", "tokens_uncached"):
            self.assertIsNone(legacy[name])

    def test_missing_sdk_result_and_empty_log(self):
        row = dict(spell="review", subtype="no_result", turns=0, seconds=3, tokens_in=0,
                   tokens_cache_read=0, tokens_cache_creation=0, tokens_out=0)
        for rows in ([], [row], [dict(row, subtype="timeout", turns=None, partial_usage=True)]):
            total = usage.summarize(rows)["total"]
            self.assertFalse(total["complete"])
            self.assertIsNone(total["tokens_in"])
            self.assertIsNone(total["tokens_out"])
        stopped = usage.summarize([dict(row, subtype="stopped", seconds=0)])
        self.assertIsNone(stopped["total"]["session_seconds"])

    def test_bad_counters_and_invalid_sections_cannot_create_repeats(self):
        row = dict(session("ship", "plan"), tokens_cache_read=120, tokens_out=True, seconds=-1)
        row["context"]["sections"]["task"] = ["invalid", 4]
        result = usage.summarize([row, session("sweep", "plan")])
        bad = result["phases"]["ship"]
        for name in ("tokens_uncached", "tokens_cache_read", "tokens_out", "session_seconds", "repeated_chars"):
            self.assertIsNone(bad[name])
        self.assertEqual(result["total"]["repeated_chars"], 0)
        self.assertFalse(result["total"]["complete"])

    def test_cli_redacts_private_fields_and_handles_partial_lines(self):
        row = dict(session("ship private", "private"), repo="/private", report={"summary": "private"})
        row["context"]["sections"]["private/path"] = section("x")
        digest = row["context"]["sections"]["task"][0]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "private log.jsonl")
            command = [sys.executable, "-B", str(SCRIPTS / "gwstack_usage.py"), str(path)]
            missing = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(missing.returncode, 2)
            self.assertNotIn("private", missing.stdout + missing.stderr)
            path.write_text(json.dumps(row) + '\n\n{"private":', encoding="utf-8-sig")
            proc = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("private", proc.stdout + proc.stderr)
        self.assertNotIn(digest, proc.stdout)
        result = json.loads(proc.stdout)
        self.assertEqual(result["invalid_rows"], 1)
        self.assertEqual(result["total"]["sessions"], 1)
        self.assertFalse(result["total"]["complete"])


if __name__ == "__main__":
    unittest.main()
