"""Tests for scripts/engine_ci_gate.py, the engine-summary CI job's pass or fail.
Run: python3 -m unittest discover -s scripts/tests"""
from __future__ import annotations

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine_ci_gate import gate  # noqa: E402


def out(**kw) -> str:
    return json.dumps(kw)


class GateTest(unittest.TestCase):
    def test_known_good_exits_pass(self) -> None:
        for code in (0, 10, 11, 12, 13, 14, 15, 16, 17, 19):
            self.assertEqual(gate(code, out(verdict="x", reason="r"))[0], 0, code)

    def test_triage_only_gap_passes_with_a_notice(self) -> None:
        code, line = gate(18, out(verdict="incomplete-summary", missing=["triage"], reason="r"))
        self.assertEqual(code, 0)
        self.assertTrue(line.startswith("::notice::"))

    def test_tokens_gap_passes_like_triage(self) -> None:
        # the coordinator fills cost.tokens with triage, after the PR opens
        for missing in (["cost.tokens"], ["triage", "cost.tokens"]):
            code, line = gate(18, out(verdict="incomplete-summary", missing=missing, reason="r"))
            self.assertEqual(code, 0, missing)
            self.assertIn("cost.tokens", line)
        self.assertEqual(gate(18, out(missing=["cost.tokens", "rounds"]))[0], 18)
        self.assertEqual(gate(18, out(missing=[]))[0], 18)
        for missing in (["cost"], ["triage", "cost"]):      # an unreadable cost map is the builder's to fix
            self.assertEqual(gate(18, out(missing=missing))[0], 18, missing)

    def test_no_missing_list_never_passes(self) -> None:
        # An engine without the `missing` list is older than this workflow: its reason text is not parsed.
        reason = "fill these in the last machine block, then run the check again: triage"
        self.assertEqual(gate(18, out(verdict="incomplete-summary", reason=reason))[0], 18)

    def test_other_gaps_and_mismatch_fail(self) -> None:
        self.assertEqual(gate(18, out(missing=["rounds", "triage"]))[0], 18)
        self.assertEqual(gate(18, out(missing=["the whole summary"]))[0], 18)
        self.assertEqual(gate(18, "")[0], 18)
        self.assertEqual(gate(20, out(verdict="triage-mismatch", reason="paths"))[0], 20)

    def test_unknown_exits_fail(self) -> None:
        for code in (1, 2, 3, 22, 127, 255):
            code_out, line = gate(code, "Traceback (most recent call last):")
            self.assertEqual(code_out, 1, code)
            self.assertTrue(line.startswith("::error::"))


if __name__ == "__main__":
    unittest.main()
