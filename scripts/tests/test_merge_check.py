"""Tests for scripts/engine_merge_check.py. Run: python3 -m unittest discover -s scripts/tests"""
from __future__ import annotations

import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_merge_check as mc  # noqa: E402

SHA = "a" * 40
OTHER = "b" * 40
SUMMARY = (f"## Review summary\n<!-- engine-summary\nticket: T-1\nrounds: 1\nfindings: {{ red: 0, amber: 1 }}\n"
           f"fresh_start: false\ntriage: auto\nverify: {{ level: V1, verified_at: {SHA}, evidence: \"x\" }}\n-->")


def fake(pr=None, comments=None, reviews=None, runs=None, statuses=None):
    pr = {"head": {"sha": SHA}, "user": {"login": "engine-bot"}, "mergeable": True, "mergeable_state": "clean", "body": "", **(pr or {})}
    data = {
        "pulls/7?": None,
        "issues/7/comments": comments if comments is not None else [{"body": SUMMARY, "user": {"login": "engine-bot"}}],
        "pulls/7/reviews": reviews or [],
        "check-runs": {"check_runs": runs if runs is not None else [{"name": "test", "status": "completed", "conclusion": "success"}]},
        "/status": {"statuses": statuses or []},
    }

    def fetch(path: str):
        if path == "repos/o/r/pulls/7":
            return pr
        for key, value in data.items():
            if key in path and value is not None:
                return value
        raise AssertionError(path)
    return fetch


def run(fetch, sha=SHA):
    out = io.StringIO()
    with redirect_stdout(out):
        code = mc.main(["o/r", "7", sha], fetch)
    return code, json.loads(out.getvalue())


class MergeCheckTest(unittest.TestCase):
    def test_ready(self) -> None:
        code, res = run(fake())
        self.assertEqual((code, res["verdict"]), (0, "ready"))

    def test_head_moved(self) -> None:
        code, res = run(fake(pr={"head": {"sha": OTHER}}))
        self.assertEqual((code, res["verdict"]), (10, "head-moved"))

    def test_short_reviewed_sha_matches(self) -> None:
        self.assertEqual(run(fake(), sha=SHA[:12])[1]["verdict"], "ready")

    def test_no_summary_is_not_verified(self) -> None:
        code, res = run(fake(comments=[{"body": "lgtm", "user": {"login": "engine-bot"}}]))
        self.assertEqual((code, res["verdict"]), (11, "not-verified"))

    def test_summary_verified_at_old_sha_is_not_verified(self) -> None:
        old = SUMMARY.replace(SHA, OTHER)
        self.assertEqual(run(fake(comments=[{"body": old, "user": {"login": "engine-bot"}}]))[1]["verdict"], "not-verified")

    def test_summary_from_an_outsider_is_ignored(self) -> None:
        outsider = [{"body": SUMMARY, "user": {"login": "someone-else"}}]
        self.assertEqual(run(fake(comments=outsider))[1]["verdict"], "not-verified")
        out = io.StringIO()
        with redirect_stdout(out):
            code = mc.main(["o/r", "7", SHA, "--trust", "someone-else"], fake(comments=outsider))
        self.assertEqual(code, 0)

    def test_latest_summary_wins_after_reverify(self) -> None:
        moved = fake(pr={"head": {"sha": OTHER}}, comments=[
            {"body": SUMMARY, "user": {"login": "engine-bot"}},
            {"body": SUMMARY.replace(SHA, OTHER), "user": {"login": "engine-bot"}},
        ])
        self.assertEqual(run(moved, sha=OTHER)[1]["verdict"], "ready")

    def test_summary_in_body_counts(self) -> None:
        self.assertEqual(run(fake(pr={"body": SUMMARY}, comments=[]))[1]["verdict"], "ready")

    def test_conflicts(self) -> None:
        code, res = run(fake(pr={"mergeable": False, "mergeable_state": "dirty"}))
        self.assertEqual((code, res["verdict"]), (12, "conflicts"))

    def test_changes_requested_unless_later_approved(self) -> None:
        req = {"user": {"login": "dev"}, "state": "CHANGES_REQUESTED"}
        self.assertEqual(run(fake(reviews=[req]))[1]["verdict"], "changes-requested")
        ok = {"user": {"login": "dev"}, "state": "APPROVED"}
        self.assertEqual(run(fake(reviews=[req, ok]))[1]["verdict"], "ready")

    def test_failing_check_run_and_status(self) -> None:
        bad = [{"name": "e2e", "status": "completed", "conclusion": "failure"}]
        code, res = run(fake(runs=bad))
        self.assertEqual((code, res["verdict"]), (14, "failing-checks"))
        self.assertIn("e2e", res["reason"])
        self.assertEqual(run(fake(statuses=[{"context": "ci/x", "state": "error"}]))[1]["verdict"], "failing-checks")

    def test_pending(self) -> None:
        running = [{"name": "test", "status": "in_progress", "conclusion": None}]
        self.assertEqual(run(fake(runs=running))[0], 15)
        self.assertEqual(run(fake(pr={"mergeable": None}))[1]["verdict"], "pending-checks")
        self.assertEqual(run(fake(runs=[]))[1]["verdict"], "pending-checks")

    def test_behind_and_blocked(self) -> None:
        self.assertEqual(run(fake(pr={"mergeable_state": "behind"}))[0], 16)
        self.assertEqual(run(fake(pr={"mergeable_state": "blocked"}))[1]["verdict"], "blocked")

    def test_draft_is_never_ready(self) -> None:
        code, res = run(fake(pr={"draft": True}))
        self.assertEqual((code, res["verdict"]), (17, "blocked"))
        self.assertIn("draft", res["reason"])

    def test_no_ci_repo_needs_the_flag(self) -> None:
        self.assertEqual(run(fake(runs=[]))[1]["verdict"], "pending-checks")
        out = io.StringIO()
        with redirect_stdout(out):
            code = mc.main(["o/r", "7", SHA, "--no-ci"], fake(runs=[]))
        self.assertEqual((code, json.loads(out.getvalue())["verdict"]), (0, "ready"))
        running = [{"name": "test", "status": "in_progress", "conclusion": None}]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(mc.main(["o/r", "7", SHA, "--no-ci"], fake(runs=running)), 15)

    def test_stub_summary_is_incomplete(self) -> None:
        stub = f"<!-- engine-summary\nticket: T-1\nverify: {{ level: V1, verified_at: {SHA} }}\n-->"
        code, res = run(fake(comments=[{"body": stub, "user": {"login": "engine-bot"}}]))
        self.assertEqual((code, res["verdict"]), (18, "incomplete-summary"))
        for key in ("rounds", "findings.red", "fresh_start", "triage"):
            self.assertIn(key, res["reason"])

    def test_placeholder_and_bad_triage_are_incomplete(self) -> None:
        for old, new in (("rounds: 1", "rounds: <n>"), ("triage: auto", "triage: maybe"),
                         ("triage: auto", "triage: human:"), ("fresh_start: false", "fresh_start: no idea")):
            body = SUMMARY.replace(old, new)
            res = run(fake(comments=[{"body": body, "user": {"login": "engine-bot"}}]))[1]
            self.assertEqual(res["verdict"], "incomplete-summary", new)

    def test_later_block_fills_a_stub(self) -> None:
        stub = f"<!-- engine-summary\nticket: T-1\nverify: {{ level: V1, verified_at: {SHA} }}\n-->"
        comments = [{"body": stub, "user": {"login": "engine-bot"}}, {"body": SUMMARY, "user": {"login": "engine-bot"}}]
        self.assertEqual(run(fake(comments=comments))[1]["verdict"], "ready")

    def test_human_lane_needs_owner_yes(self) -> None:
        human = SUMMARY.replace("triage: auto", "triage: \"human: money path\"")
        comments = [{"body": human, "user": {"login": "engine-bot"}}]
        code, res = run(fake(comments=comments))
        self.assertEqual((code, res["verdict"]), (19, "human-lane"))
        self.assertIn("money path", res["reason"])
        out = io.StringIO()
        with redirect_stdout(out):
            code = mc.main(["o/r", "7", SHA, "--owner-yes", "https://x/yes"], fake(comments=comments))
        res = json.loads(out.getvalue())
        self.assertEqual((code, res["verdict"], res["owner_yes"]), (0, "ready", "https://x/yes"))

    def test_human_lane_waits_for_green_checks_first(self) -> None:
        human = SUMMARY.replace("triage: auto", "triage: \"human: auth\"")
        bad = [{"name": "e2e", "status": "completed", "conclusion": "failure"}]
        self.assertEqual(run(fake(comments=[{"body": human, "user": {"login": "engine-bot"}}], runs=bad))[0], 14)

    def test_empty_owner_yes_is_usage_error(self) -> None:
        with redirect_stdout(io.StringIO()):
            self.assertEqual(mc.main(["o/r", "7", SHA, "--owner-yes"], fake()), 2)
            self.assertEqual(mc.main(["o/r", "7", SHA, "--owner-yes", "--no-ci"], fake()), 2)

    def test_bad_input(self) -> None:
        self.assertEqual(mc.main(["repo", "7", SHA], fake()), 2)
        self.assertEqual(mc.main(["o/r", "x", SHA], fake()), 2)

    def test_api_error_is_exit_2(self) -> None:
        def broken(path):
            raise RuntimeError("gh api: 404")
        code, res = run(broken)
        self.assertEqual((code, res["verdict"]), (2, "error"))


if __name__ == "__main__":
    unittest.main()
