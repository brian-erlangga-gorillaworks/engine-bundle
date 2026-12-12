"""Tests for scripts/engine_ci_triage.py. Run: python3 -m unittest discover -s scripts/tests"""
from __future__ import annotations

import io
import json
import os
import re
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


# The step that failed in each fixture, as the job's `steps` list names it.
FAILED = {"checkout-infra.log": "Run actions/checkout@v4", "shutdown-infra.log": "Run npm run e2e",
          "test-step-code.log": "Run npm test", "lost-text-code.log": "Run npm test",
          "make-clean-code.log": "Run make clean test", "cleanup-test-code.log": "Run pytest tests/test_cleanup_job.py",
          "checkout-spec-code.log": "Run npx playwright test e2e/checkout.spec.ts",
          "complete-job-code.log": "Run npm test", "post-checkout-infra.log": "Post Run actions/checkout@v4",
          "lost-runner-line-code.log": "Run npm test", "shutdown-echo-code.log": "Run npm test",
          "services-composite-code.log": "Run npm test"}
CANCELLED = {"shutdown-infra.log"}


def job_steps(text, failed, conclusion="failure", names=None):
    """The job's `steps` for a log: one per `##[group]Run` marker, named as the marker unless
    `names` renames it, with the step (or Post step) named `failed` as the failing one."""
    names = names or {}
    main = [{"name": names.get(h, h), "conclusion": conclusion if names.get(h, h) == failed else "success"}
            for h in re.findall(r"##\[group\](Run .+)", text)]
    post = [{"name": failed, "conclusion": conclusion}] if failed.startswith("Post ") else []
    return {"steps": [{"name": "Set up job", "conclusion": "success"}] + main + post
            + [{"name": "Complete job", "conclusion": "success"}]}


def check(job_id, name, conclusion="failure", app="github-actions"):
    return {"id": job_id, "name": name, "status": "completed", "conclusion": conclusion, "app": {"slug": app}}


def run(runs, logs=None, jobs=None, notes=None, statuses=None, argv=None):
    """main() over fake GitHub data; returns (exit code, parsed output). `logs` maps job id to
    a fixture name (or a (name, text) pair); its failed step comes from FAILED unless `jobs` gives `steps`."""
    logs = {j: v if isinstance(v, tuple) else (v, log(v)) for j, v in (logs or {}).items()}
    base = {j: job_steps(t, FAILED[n], "cancelled" if n in CANCELLED else "failure") for j, (n, t) in logs.items()}
    jobs = {j: {**base.get(j, {}), **(jobs or {}).get(j, {})} for j in {*base, *(jobs or {})}}
    logs, notes = {j: t for j, (_, t) in logs.items()}, notes or {}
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
        code, out, calls = run([check(1, "build")], logs={1: "checkout-infra.log"})
        self.assertEqual(code, 30)
        row = out["failed"][0]
        self.assertEqual((row["class"], row["runner"], row["run_id"]), ("infra", "runner-2", 901))
        self.assertIn("not a git repository", row["pattern"])
        self.assertEqual(out["rerun"], [901])
        self.assertFalse(any("POST" in c or "rerun" in c for c in calls))   # never re-runs itself

    def test_test_step_output_with_pattern_is_code(self):
        code, out, _ = run([check(1, "test")], logs={1: "test-step-code.log"})
        self.assertEqual(code, 31)
        self.assertEqual(out["failed"][0]["class"], "code")
        self.assertEqual(out["rerun"], [])

    def test_mixed_infra_and_code_is_a_red(self):
        code, out, _ = run([check(1, "build"), check(2, "test")],
                           logs={1: "checkout-infra.log", 2: "test-step-code.log"})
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
                           logs={1: "checkout-infra.log", 2: "shutdown-infra.log",
                                 3: ("checkout-infra.log", log("checkout-infra.log").replace("runner-2", "runner-9"))})
        self.assertEqual(code, 30)
        self.assertEqual(out["failed"][1]["runner"], "runner-7")
        self.assertEqual(out["suspect_runners"], [])
        code, out, _ = run([check(1, "build"), check(3, "lint")],
                           logs={1: "checkout-infra.log", 3: "checkout-infra.log"})
        self.assertEqual(out["suspect_runners"], ["runner-2"])

    def test_second_attempt_is_not_rerun_again(self):
        code, out, _ = run([check(1, "build")], logs={1: "checkout-infra.log"}, jobs={1: {"run_attempt": 2}})
        self.assertEqual((code, out["rerun"]), (30, []))

    def test_lost_runner_from_annotation_without_log(self):
        code, out, _ = run([check(4, "build", conclusion="cancelled")],
                           notes={4: ["The self-hosted runner: runner-3 lost communication with the server."]})
        self.assertEqual((code, out["failed"][0]["class"], out["failed"][0]["runner"]), (30, "infra", "api-runner"))

    def test_run_step_named_like_setup_is_code(self):
        # A `run:` command holding "clean", "checkout" or "cleanup", or test output with runner words.
        for name in ("make-clean-code.log", "checkout-spec-code.log", "cleanup-test-code.log", "lost-text-code.log"):
            code, out, _ = run([check(1, "test")], logs={1: name})
            self.assertEqual((code, out["failed"][0]["class"], out["rerun"]), (31, "code", []), name)

    def test_annotation_never_overrides_a_failing_step(self):
        code, out, _ = run([check(1, "test")], logs={1: "test-step-code.log"},
                           notes={1: ["The self-hosted runner: runner-3 lost communication with the server."]})
        self.assertEqual((code, out["failed"][0]["class"]), (31, "code"))

    def test_setup_actions_and_job_phases_are_setup_steps(self):
        for step in ("Run actions/setup-node@v4", "Run actions/cache@v4", "Post Run actions/checkout@v4",
                     "Set up job", "Complete job"):
            self.assertTrue(ct.INFRA_STEP.search(step), step)
        for step in ("Run make clean test", "Run npm run checkout", "Run echo actions/checkout@v4", "Checkout"):
            self.assertFalse(ct.INFRA_STEP.search(step), step)

    def test_run_step_printing_a_phase_line_is_code(self):
        # A test prints "Complete job." then fails: its own red never moves into a setup phase.
        code, out, _ = run([check(1, "test")], logs={1: "complete-job-code.log"})
        self.assertEqual((code, out["failed"][0]["class"], out["rerun"]), (31, "code", []))

    def test_failed_step_comes_from_the_job_not_the_log(self):
        # The checkout log alone says infra; the job says checkout passed and a test step failed.
        text = log("checkout-infra.log")
        code, out, _ = run([check(1, "build")], logs={1: "checkout-infra.log"},
                           jobs={1: job_steps(text + "##[group]Run npm test\n", "Run npm test")})
        self.assertEqual((code, out["failed"][0]["class"]), (31, "code"))
        # The job lists more steps than the log has parts: no match by position, so code.
        steps = job_steps(text, "Run actions/checkout@v4")["steps"]
        steps.insert(1, {"name": "Run npm ci", "conclusion": "success"})
        code, out, _ = run([check(1, "build")], logs={1: "checkout-infra.log"}, jobs={1: {"steps": steps}})
        self.assertEqual((code, out["failed"][0]["class"]), (31, "code"))

    def test_named_checkout_step_is_infra(self):
        # `- name: Checkout` / `uses: actions/checkout@v4`: the log header, not the name, says setup.
        names = {"Run actions/checkout@v4": "Checkout"}
        code, out, _ = run([check(1, "build")], logs={1: "checkout-infra.log"},
                           jobs={1: job_steps(log("checkout-infra.log"), "Checkout", names=names)})
        self.assertEqual((code, out["failed"][0]["class"], out["rerun"]), (30, "infra", [901]))
        code, out, _ = run([check(1, "build")], logs={1: "post-checkout-infra.log"},
                           jobs={1: job_steps(log("post-checkout-infra.log"), "Post Checkout", names=names)})
        self.assertEqual((code, out["failed"][0]["class"]), (30, "infra"))

    def test_run_step_printing_runner_messages_is_code(self):
        # A failed `npm test` that prints the lost-runner line, or echoes the shutdown line.
        for name in ("lost-runner-line-code.log", "shutdown-echo-code.log"):
            code, out, _ = run([check(1, "test")], logs={1: name})
            self.assertEqual((code, out["failed"][0]["class"], out["rerun"]), (31, "code", []), name)
        # The shutdown line counts only when GitHub cancelled the step, not when it failed.
        code, out, _ = run([check(2, "e2e")], logs={2: "shutdown-infra.log"},
                           jobs={2: job_steps(log("shutdown-infra.log"), "Run npm run e2e")})
        self.assertEqual((code, out["failed"][0]["class"]), (31, "code"))

    def test_services_and_composite_action_do_not_shift_steps(self):
        # Container steps have no marker and a composite adds inner ones: the totals once cancelled
        # out and handed `npm test` the cache part with its EACCES warning.
        steps = [{"name": n, "conclusion": c} for n, c in (
            ("Set up job", "success"), ("Initialize containers", "success"), ("Setup", "success"),
            ("Run npm test", "failure"), ("Stop containers", "success"), ("Complete job", "success"))]
        code, out, _ = run([check(1, "test")], logs={1: "services-composite-code.log"},
                           jobs={1: {"steps": steps}})
        self.assertEqual((code, out["failed"][0]["class"], out["rerun"]), (31, "code", []))
        # Equal counts but a `Run ...` step off its own header: code.
        parts = ct.segments(log("services-composite-code.log"))
        steps = [{"name": n, "conclusion": "success"} for n in ("Setup", "Run x", "Run actions/cache@v4")]
        self.assertIsNone(ct.step_parts(steps + [{"name": "Run npm test", "conclusion": "failure"}], parts))

    def test_named_step_between_named_steps_is_code(self):
        # `Checkout` fails with a named step after it (an always() step): its part is not pinned.
        names = {"Run actions/checkout@v4": "Checkout"}
        steps = job_steps(log("checkout-infra.log"), "Checkout", names=names)["steps"]
        steps.insert(-1, {"name": "Upload report", "conclusion": "success"})
        text = log("checkout-infra.log").replace("Post job cleanup", "##[group]Run actions/upload-artifact@v4\nPost job cleanup")
        code, out, _ = run([check(1, "build")], logs={1: ("checkout-infra.log", text)}, jobs={1: {"steps": steps}})
        self.assertEqual((code, out["failed"][0]["class"]), (31, "code"))

    def test_check_with_no_job_is_unknown(self):
        def fetch(path):
            if "/check-runs?" in path:
                return {"check_runs": [check(1404, "Test report")]}
            if path.endswith("/status"):
                return {"statuses": []}
            if "/actions/jobs/" in path:
                raise RuntimeError(f"gh api {path}: gh: Not Found (HTTP 404)")
            return {"head": {"sha": SHA}}
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = ct.main(["o/r", "7"], fetch, lambda p: "")
        self.assertEqual((code, json.loads(out.getvalue())["failed"][0]["class"]), (31, "unknown"))

    def test_post_checkout_failure_is_infra(self):
        code, out, _ = run([check(1, "build")], logs={1: "post-checkout-infra.log"})
        self.assertEqual((code, out["failed"][0]["class"]), (30, "infra"))
        self.assertIn("Permission denied", out["failed"][0]["pattern"])

    def test_github_hosted_lost_runner_is_infra(self):
        code, out, _ = run([check(4, "build", conclusion="failure")],
                           notes={4: ["The hosted runner: GitHub Actions 12 lost communication with the server."]})
        self.assertEqual((code, out["failed"][0]["class"]), (30, "infra"))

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
