"""Tests for templates/ci/engine-checks.yml, the engine checks as required CI jobs.
Run: python3 -m unittest discover -s scripts/tests"""
from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import tempfile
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

# Every workflow a team copies, and the repo's own: each action is pinned to a full commit sha.
PINNED_FILES = sorted(glob.glob(os.path.join(ROOT, "templates", "**", "*.yml"), recursive=True)
                      + glob.glob(os.path.join(ROOT, ".github", "workflows", "*.yml")))
# Matched against the whole `uses:` value, so a sha only in the comment does not pass. Local
# actions (`./path`) are rejected too: no workflow here uses one, and a PR could edit what it runs.
PINNED = re.compile(r"\w[\w.-]*/[\w./-]+@[0-9a-f]{40}\s+#\s*v\d+\.\d+\.\d+(?:,\s.*)?")   # `, note` may follow


def uses_lines(text: str) -> list[str]:
    """The value of every `uses:` key, with its comment, as written."""
    return [m.group(1).strip() for m in re.finditer(r"^\s*(?:-\s+)?uses:\s*(.+)$", text, re.M)]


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

    def test_header_leaves_triage_to_the_merge_check(self) -> None:
        header = TEXT.split("\nname:", 1)[0]
        self.assertNotIn("triage holds", header)
        self.assertIn("authority on triage", header)

    def test_header_asks_for_code_owner_review(self) -> None:
        header = TEXT.split("\nname:", 1)[0]
        self.assertIn("requires this workflow and code-owner review", header)

    def test_excepted_size_red_goes_to_the_owner(self) -> None:
        with open(os.path.join(ROOT, "skills", "review-loop-runner", "SKILL.md"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertRegex(text, r"31 goes to the builder, except a red `engine-pr-size` under the owner's size exception: owner, human-lane")

    def test_every_action_is_pinned_to_a_sha(self) -> None:
        self.assertIn(WORKFLOW, PINNED_FILES)
        for path in PINNED_FILES:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            for value in uses_lines(text):
                with self.subTest(file=os.path.relpath(path, ROOT), uses=value):
                    self.assertTrue(PINNED.fullmatch(value), "pin to a full commit sha with a `# vX.Y.Z` comment")
        self.assertEqual(len(uses_lines(TEXT)), 6)   # two checkouts per job

    def test_pin_check_rejects_tags_and_short_shas(self) -> None:
        sha = "11bd71901bbe5b1630ceea73d27597364c9af683"
        bad = ["actions/checkout@v4", "actions/checkout@v4.2.2", f"actions/checkout@{sha}",
               f"actions/checkout@{sha[:7]}  # v4.2.2", f"actions/checkout@main  # {sha}",
               f"actions/checkout@v4  # was actions/checkout@{sha} # v4.2.2",   # sha only in the comment
               f"./local # x/y@{sha} # v1.0.0", f"./.github/actions/x@{sha}  # v1.0.0",
               f"evil@x/actions/checkout@{sha} # v4.2.2", f"actions/checkout@{sha}  # v4.2.2 extra"]
        for line in bad:
            self.assertEqual(len(uses_lines(f"      - uses: {line}\n")), 1)
            self.assertIsNone(PINNED.fullmatch(uses_lines(f"      - uses: {line}\n")[0]), line)
        for good in (f"actions/checkout@{sha}  # v4.2.2", f"actions/checkout@{sha} # v4.2.2, pinned: why"):
            self.assertTrue(PINNED.fullmatch(uses_lines(f"    uses: {good}\n")[0]), good)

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
        # ready_for_review: a draft gets merge check's 17 before the summary is read, so it passes
        # unchecked; leaving draft must run the summary check again.
        self.assertLessEqual({"opened", "synchronize", "edited", "labeled", "ready_for_review"}, types)
        self.assertEqual(on["pull_request"]["branches"], ["<feature branch>"])

    def test_workflow_name_witnesses_the_raw_pr_event(self) -> None:
        name = self.wf["run-name"]
        self.assertTrue(name.startswith("engine-ci/v1 "))
        fields = ["action", "pull_request.draft", "pull_request.number", "pull_request.head.sha",
                  "pull_request.base.sha", "pull_request.base.ref", "pull_request.updated_at"]
        self.assertEqual(name, "engine-ci/v1 " + " ".join("${{ github.event." + field + " }}" for field in fields))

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
            for s in steps:   # the YAML parser drops comments, so the `# vX.Y.Z` is the text test's
                if "uses" in s:
                    self.assertRegex(s["uses"], r"^actions/checkout@[0-9a-f]{40}$", jid)

    def step(self, job: str, name: str, local_mode: str = "x") -> str:
        found = [s["run"] for s in self.wf["jobs"][job]["steps"] if s.get("name") == name]
        self.assertEqual(len(found), 1, name)
        body = found[0].replace("${{ steps.pin.outputs.local_mode }}", local_mode)
        return re.sub(r"\$\{\{[^}]*\}\}", "x", body)   # expressions GitHub fills in

    def run_step(self, script: str, cwd: str, **env: str) -> subprocess.CompletedProcess:
        full = {**os.environ, "RUNNER_TEMP": cwd, "GITHUB_OUTPUT": os.path.join(cwd, "out"),
                "GITHUB_REPOSITORY": "o/r", "PR": "1", "HEAD_SHA": "abc", **env}
        return subprocess.run(["bash", "-e", "-c", script], cwd=cwd, env=full, capture_output=True, text=True)

    def engine_stub(self, tmp: str, name: str, body: str) -> None:
        sdir = os.path.join(tmp, ".engine-src", "scripts")
        os.makedirs(sdir, exist_ok=True)
        for real in ("engine-ci-gate.sh", "engine_ci_gate.py"):
            shutil.copy(os.path.join(ROOT, "scripts", real), sdir)
        path = os.path.join(sdir, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("#!/usr/bin/env sh\n" + body + "\n")
        os.chmod(path, 0o755)

    def test_size_exception_line_does_not_pass_the_size_job(self) -> None:
        script = self.step("engine-pr-size", "PR size")
        with tempfile.TemporaryDirectory() as tmp:
            self.engine_stub(tmp, "engine-pr-size.sh", "exit 22")
            res = self.run_step(script, tmp, BODY="Size exception: https://example.com/yes")
            self.assertEqual(res.returncode, 22, res.stdout)
            self.assertIn("::notice::", res.stdout)

    def test_summary_job_exit_per_verdict(self) -> None:
        script = self.step("engine-summary", "Summary and triage")
        triage_only = '{"verdict": "incomplete-summary", "missing": ["triage"], "reason": "r"}'
        cases = [(0, "{}", 0), (11, "{}", 0), (19, "{}", 0), (18, triage_only, 0),
                 (18, '{"missing": ["ticket", "triage"]}', 18), (20, "{}", 20), (2, "{}", 1), (127, "", 1)]
        for code, out, want in cases:
            with self.subTest(code=code, out=out), tempfile.TemporaryDirectory() as tmp:
                self.engine_stub(tmp, "engine-merge-check.sh", f"echo '{out}'; exit {code}")
                self.assertEqual(self.run_step(script, tmp).returncode, want)

    def test_manifest_jobs_use_the_integration_checker_without_legacy_fallback(self) -> None:
        jobs = {"engine-pr-size": "PR size", "engine-file-size": "File size",
                "engine-summary": "Summary and triage"}
        for job, step in jobs.items():
            with self.subTest(job=job), tempfile.TemporaryDirectory() as tmp:
                script = self.step(job, step, local_mode="true")
                env = {"BASE_SHA": "event-base", "BASE_REF": "feature", "GITHUB_EVENT_PATH": "event.json"}
                self.engine_stub(tmp, "engine-pr-size.sh", "exit 0")
                self.engine_stub(tmp, "engine-merge-check.sh", "echo '{}'; exit 0")
                self.engine_stub(tmp, "engine-file-size.sh", 'test "$1" = event-base')
                self.assertNotEqual(self.run_step(script, tmp, **env).returncode, 0)
                check = os.path.join(tmp, ".engine-src", "scripts", "engine_local_integration.py")
                with open(check, "w", encoding="utf-8") as file:
                    file.write("import sys\nassert sys.argv[1:5] == ['ci', '--event', 'event.json', '--annotate']\n")
                res = self.run_step(script, tmp, **env)
                self.assertEqual(res.returncode, 0, res.stderr)

    def git_repo(self, tmp: str, runs: dict[str, str]) -> None:
        git = lambda *a: subprocess.run(["git", "-C", tmp, *a], check=True, capture_output=True)  # noqa: E731
        git("init", "-q")
        for path, text in {**runs, ".engine/config.yaml": "cut: {}\n"}.items():
            os.makedirs(os.path.dirname(os.path.join(tmp, path)), exist_ok=True)
            with open(os.path.join(tmp, path), "w", encoding="utf-8") as fh:
                fh.write(text)
        git("add", "-A")
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
        git("update-ref", "refs/remotes/origin/feat.x", "HEAD")

    def test_pin_fails_when_repo_or_version_is_empty(self) -> None:
        script = self.step("engine-pr-size", "Read the run from the feature branch")
        for engine in ("  repo: o/engine\n  version:\n", "  repo: ''\n  version: v1.2.0\n"):
            with self.subTest(engine=engine), tempfile.TemporaryDirectory() as tmp:
                self.git_repo(tmp, {".engine/runs/a/run.yaml": "engine:\n" + engine})
                self.assertEqual(self.run_step(script, tmp, BASE_REF="feat.x").returncode, 2)

    def test_pin_matches_the_branch_name_literally(self) -> None:
        script = self.step("engine-pr-size", "Read the run from the feature branch")
        run = "feature_branch: {}\nengine:\n  repo: o/engine\n  version: {}\n"
        with tempfile.TemporaryDirectory() as tmp:
            self.git_repo(tmp, {".engine/runs/a b/run.yaml": run.format("'feat.x'", "v1"),
                                ".engine/runs/c/run.yaml": run.format("featYx", "v2")})
            res = self.run_step(script, tmp, BASE_REF="feat.x")
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            with open(os.path.join(tmp, "out"), encoding="utf-8") as fh:
                self.assertIn("version=v1\n", fh.read())

    def test_manifest_reads_engine_pin_from_event_base(self) -> None:
        script = self.step("engine-pr-size", "Read the run from the feature branch")
        path = ".engine/runs/demo/run.yaml"
        with tempfile.TemporaryDirectory() as tmp:
            run = "engine:\n  repo: o/engine\n  version: v1\n"
            self.git_repo(tmp, {path: run})
            pin = subprocess.check_output(["git", "-C", tmp, "rev-parse", "HEAD"], text=True).strip()
            with open(os.path.join(tmp, path), "w", encoding="utf-8") as file:
                file.write(run.replace("v1", "v2"))
            subprocess.run(["git", "-C", tmp, "-c", "user.name=t", "-c", "user.email=t@t",
                            "commit", "-qam", "advance"], check=True, capture_output=True)
            subprocess.run(["git", "-C", tmp, "update-ref", "refs/remotes/origin/feat.x", "HEAD"], check=True)
            event = os.path.join(tmp, "event.json")
            with open(event, "w", encoding="utf-8") as file:
                json.dump({"pull_request": {"body": "```engine-local-integration\n{}\n```"}}, file)
            res = self.run_step(script, tmp, BASE_REF="feat.x", BASE_SHA=pin, GITHUB_EVENT_PATH=event)
            self.assertEqual(res.returncode, 0, res.stderr)
            with open(os.path.join(tmp, "out"), encoding="utf-8") as file:
                self.assertIn("version=v1\n", file.read())


if __name__ == "__main__":
    unittest.main()
