"""Tests for scripts/engine_ci_triage.py. Run: python3 -m unittest discover -s scripts/tests"""
from __future__ import annotations

import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_ci_triage as ct  # noqa: E402

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "ci-triage")
SHA = "c" * 40


def log(name: str) -> str:
    with open(os.path.join(FIX, name)) as fh:
        return fh.read()


def check(job_id, name, conclusion="failure", app="github-actions"):
    return {"id": job_id, "name": name, "status": "completed", "conclusion": conclusion, "app": {"slug": app}}


def run(runs, logs=None, jobs=None, notes=None, statuses=None, argv=None):
    """main() over fake GitHub data; returns (exit code, parsed output)."""
    logs, jobs, notes = logs or {}, jobs or {}, notes or {}
    calls: list[str] = []

    def fetch(path: str):
        calls.append(path)
        if path == "repos/o/r/pulls/7":
            return {"head": {"sha": SHA}}
        if "/check-runs?" in path:
            return {"check_runs": runs}
        if path.endswith("/status"):
            return {"statuses": statuses or []}
        if "/annotations" in path:
            return [{"message": m} for m in notes.get(int(path.split("/")[-2]), [])]
        if "/actions/jobs/" in path:
            job_id = int(path.rsplit("/", 1)[1])
            return {"run_id": 900 + job_id, "run_attempt": 1, "runner_name": "api-runner", **jobs.get(job_id, {})}
        raise AssertionError(path)

    def text(path: str):
        calls.append(path)
        job_id = int(path.split("/")[-2])
        if job_id not in logs:
            raise RuntimeError("gone")
        return logs[job_id]

    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(io.StringIO()):
        code = ct.main(argv or ["o/r", "7"], fetch, text)
    return code, (json.loads(out.getvalue()) if out.getvalue() else None), calls


class Triage(unittest.TestCase):
    def test_checkout_step_failure_is_infra_and_rerun(self):
        code, out, calls = run([check(1, "build")], logs={1: log("checkout-infra.log")})
        self.assertEqual(code, 30)
        row = out["failed"][0]
        self.assertEqual((row["class"], row["runner"], row["run_id"]), ("infra", "runner-2", 901))
        self.assertIn("not a git repository", row["pattern"])
        self.assertEqual(out["rerun"], [901])
        self.assertFalse(any("POST" in c or "rerun" in c for c in calls))   # never re-runs itself

    def test_test_step_output_with_pattern_is_code(self):
        code, out, _ = run([check(1, "test")], logs={1: log("test-step-code.log")})
        self.assertEqual(code, 31)
        self.assertEqual(out["failed"][0]["class"], "code")
        self.assertEqual(out["rerun"], [])

    def test_mixed_infra_and_code_is_a_red(self):
        code, out, _ = run([check(1, "build"), check(2, "test")],
                           logs={1: log("checkout-infra.log"), 2: log("test-step-code.log")})
        self.assertEqual(code, 31)
        self.assertEqual([f["class"] for f in out["failed"]], ["infra", "code"])
        self.assertEqual(out["rerun"], [901])

    def test_non_actions_check_is_unknown_and_counts_as_code(self):
        code, out, calls = run([check(5, "external-ci", app="circleci")],
                               statuses=[{"context": "legacy", "state": "error"}])
        self.assertEqual(code, 31)
        self.assertEqual([f["class"] for f in out["failed"]], ["unknown", "unknown"])
        self.assertFalse(any("/actions/jobs/" in c for c in calls))

    def test_runner_with_two_infra_failures_is_suspect(self):
        code, out, _ = run([check(1, "build"), check(2, "e2e"), check(3, "lint")],
                           logs={1: log("checkout-infra.log"), 2: log("shutdown-infra.log"),
                                 3: log("checkout-infra.log").replace("runner-2", "runner-9")})
        self.assertEqual(code, 30)
        self.assertEqual(out["failed"][1]["runner"], "runner-7")
        self.assertEqual(out["suspect_runners"], [])
        code, out, _ = run([check(1, "build"), check(3, "lint")],
                           logs={1: log("checkout-infra.log"), 3: log("checkout-infra.log")})
        self.assertEqual(out["suspect_runners"], ["runner-2"])

    def test_second_attempt_is_not_rerun_again(self):
        code, out, _ = run([check(1, "build")], logs={1: log("checkout-infra.log")}, jobs={1: {"run_attempt": 2}})
        self.assertEqual((code, out["rerun"]), (30, []))

    def test_lost_runner_from_annotation_without_log(self):
        code, out, _ = run([check(4, "build", conclusion="cancelled")],
                           notes={4: ["The self-hosted runner: runner-3 lost communication with the server."]})
        self.assertEqual((code, out["failed"][0]["class"], out["failed"][0]["runner"]), (30, "infra", "api-runner"))

    def test_run_step_named_like_setup_is_code(self):
        # A `run:` command holding "clean", "checkout" or "cleanup", or test output with runner words.
        for name in ("make-clean-code.log", "checkout-spec-code.log", "cleanup-test-code.log", "lost-text-code.log"):
            code, out, _ = run([check(1, "test")], logs={1: log(name)})
            self.assertEqual((code, out["failed"][0]["class"], out["rerun"]), (31, "code", []), name)

    def test_annotation_never_overrides_a_failing_step(self):
        code, out, _ = run([check(1, "test")], logs={1: log("test-step-code.log")},
                           notes={1: ["The self-hosted runner: runner-3 lost communication with the server."]})
        self.assertEqual((code, out["failed"][0]["class"]), (31, "code"))

    def test_setup_actions_and_job_phases_are_setup_steps(self):
        for step in ("actions/setup-node@v4", "actions/cache@v4", "set up job", "post job cleanup", "complete job"):
            self.assertTrue(ct.INFRA_STEP.search(step), step)
        for step in ("make clean test", "npm run checkout", "echo actions/checkout@v4"):
            self.assertFalse(ct.INFRA_STEP.search(step), step)

    def test_missing_log_is_code(self):
        code, out, _ = run([check(1, "build")])
        self.assertEqual((code, out["failed"][0]["class"]), (31, "code"))

    def test_no_failures(self):
        code, out, _ = run([check(1, "build", conclusion="success"), check(2, "x", conclusion="skipped")],
                           argv=["o/r", "7", "--sha", "abc1234"])
        self.assertEqual((code, out["failed"], out["head"]), (0, [], "abc1234"))

    def test_bad_input(self):
        for argv in (["o/r"], ["o/r", "x"], ["o/r", "7", "--sha", "zz"], ["o/r", "7", "--sha"]):
            self.assertEqual(run([], argv=argv)[0], 2)


if __name__ == "__main__":
    unittest.main()
