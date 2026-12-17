"""Offline evidence for the existing engine-ci/v1 GitHub workflow contract."""
import base64
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gwstack_pr_ci as ci

HEAD, BASE = "a"*40, "b"*40
OPEN, READY, RUN = ("2026-01-01T01:00:00Z", "2026-01-01T02:00:00Z", "2026-01-01T02:01:00Z")


class Workflow(unittest.TestCase):
    def setUp(self):
        self.spec = dict(workflow="ci.yml", freshness="ready", jobs=["test"])
        self.config = dict(branch={"feature": "feature"}, ci=dict(required_workflows=[self.spec]))
        repo = dict(id=1, full_name="org/demo")
        self.pr = dict(number=7, state="open", draft=False, created_at=OPEN,
                       head=dict(sha=HEAD, ref="topic", repo=repo), base=dict(sha=BASE, ref="feature", repo=repo))
        self.events = [dict(event="ready_for_review", id=22, created_at=READY)]
        self.definition = dict(type="file", sha="d"*40, encoding="base64",
                               content=base64.b64encode(ci.WORKFLOW_WITNESS.encode()).decode())
        self.candidate = self.definition.copy()
        self.run = dict(id=12, run_attempt=2, event="pull_request", head_branch="topic", head_sha=HEAD,
                        path=".github/workflows/ci.yml", head_repository=repo, repository=repo, pull_requests=[self.pr],
                        status="completed", conclusion="success", created_at=RUN,
                        display_title=f"engine-ci/v1 ready_for_review false 7 {HEAD} {BASE} feature {READY}")
        self.current = self.run.copy()
        self.job = dict(id=100, name="test", run_id=12, run_attempt=2, head_sha=HEAD, status="completed",
                        conclusion="success")
        self.jobs = [self.job]
        self.check = dict(head_sha=HEAD, status="completed", conclusion="success")

    def get(self, path):
        if path == "issues/7/events?per_page=100":
            return self.events
        if path.startswith("contents/.github/workflows/ci.yml?ref="):
            return self.definition if path.endswith(BASE) else self.candidate
        if path == f"actions/workflows/ci.yml/runs?event=pull_request&head_sha={HEAD}&per_page=100":
            return dict(total_count=1, workflow_runs=[self.run])
        if path == "actions/runs/12/attempts/2/jobs?per_page=100":
            return dict(total_count=len(self.jobs), jobs=self.jobs)
        if path == "actions/runs/12":
            return self.current
        if path == f"commits/{HEAD}/check-runs?per_page=100":
            return dict(total_count=1, check_runs=[self.check])
        if path == f"commits/{HEAD}/status?per_page=100":
            return dict(sha=HEAD, total_count=0, statuses=[])
        self.fail(path)

    def observe(self, get=None):
        return ci.evidence("org/demo", self.pr, self.config, get or self.get)

    def test_green_required_jobs_do_not_hide_red_or_pending_extra_checks(self):
        self.assertEqual(self.observe()[0], "green")
        for extra, status, expected in [
            (dict(self.check, name="other", conclusion="failure"), None, "failed"),
            (dict(self.check, name="other", status="queued", conclusion=None), None, "pending"),
            (None, "error", "failed"),
            (None, "failure", "failed"),
            (None, "pending", "pending"),
        ]:
            def get(path):
                result = self.get(path)
                if path.endswith("/check-runs?per_page=100") and extra:
                    result.update(total_count=2, check_runs=[self.check, extra])
                if path.endswith("/status?per_page=100") and status:
                    result.update(total_count=1, statuses=[dict(context="external", state=status)])
                return result

            with self.subTest(extra=extra, status=status):
                self.assertEqual(self.observe(get), (expected, {}))

    def test_landed_requires_push_on_feature_and_same_live_attempt(self):
        run = dict(self.run, event="push", head_branch="feature")
        def fetch(path):
            if path == f"actions/runs?event=push&head_sha={HEAD}&per_page=100":
                return dict(total_count=1, workflow_runs=[run])
            return self.get(path)

        def check(get=fetch):
            return ci.landed_ci("org/demo", "feature", HEAD, self.config, get)

        self.assertEqual(check(), {"ci.yml": dict(id=12, attempt=2, jobs={"test": 100})})
        with patch.dict(run, status="in_progress", conclusion=None), self.assertRaises(ci.LandedPending):
            check()
        for change in (dict(status="queued", conclusion=None, run_attempt=0),
                       dict(status="queued", conclusion=None, head_sha=BASE),
                       dict(conclusion="failure"), dict(conclusion="skipped")):
            with self.subTest(change=change), patch.dict(run, change), self.assertRaises(ValueError) as held:
                check()
            self.assertNotIsInstance(held.exception, ci.LandedPending)
        with patch.dict(run, status="queued", conclusion=None), \
                patch.dict(self.config["ci"], required_workflows=[self.spec, dict(self.spec, workflow="missing.yml")]), \
                self.assertRaises(ValueError) as held:
            check()
        self.assertNotIsInstance(held.exception, ci.LandedPending)
        for item, change in [(run, dict(event="pull_request")), (run, dict(head_branch="other")),
                             (run, dict(head_sha=BASE)), (run, dict(path="fake.yml")),
                             (run, dict(status="queued")), (run, dict(repository={})),
                             (self.job, dict(head_sha=BASE)), (self.job, dict(conclusion="skipped")),
                             (self.job, dict(run_attempt=1)), (self.check, dict(conclusion="failure"))]:
            with self.subTest(change=change), patch.dict(item, change), self.assertRaises(ValueError):
                check()
        inventories = iter([run, dict(run, run_attempt=3)])
        with self.assertRaises(ValueError):
            check(lambda path: dict(total_count=1, workflow_runs=[next(inventories)])
                  if path.startswith("actions/runs?") else self.get(path))

    def test_ready_current_attempt_and_explicit_inventory(self):
        self.assertEqual(self.observe(), ("green", dict(ready_event=22, workflow_runs={
            "ci.yml": dict(id=12, attempt=2, jobs={"test": 100})})))
        self.config["ci"]["required_workflows"] = []
        self.assertFalse(self.observe()[1])
        self.config["ci"]["required_workflows"] = [self.spec, self.spec]
        with self.assertRaises(ValueError):
            self.observe()

    def test_draft_or_pre_ready_run_holds_until_current_epoch(self):
        self.run["display_title"] = f"engine-ci/v1 opened true 7 {HEAD} {BASE} feature {OPEN}"
        self.assertFalse(self.observe()[1])
        self.spec["freshness"] = "head"
        self.assertEqual(self.observe()[0], "green")
        self.spec["freshness"] = "ready"
        self.run["display_title"] = self.run["display_title"].replace("true", "false")
        self.assertFalse(self.observe()[1])
        self.events.clear()
        self.assertEqual(self.observe()[1]["ready_event"], 0)

    def test_ambiguous_and_moving_ready(self):
        current = self.events[0]
        self.events.append(dict(current, event="reopened", id=23))
        self.assertFalse(self.observe()[1])
        self.events.pop()
        events = iter([self.events, [dict(current, id=33)]])
        self.assertFalse(self.observe(lambda path: next(events) if path.startswith("issues/") else self.get(path))[1])

    def test_stale_attempt_moved_code_and_incomplete_or_ambiguous_jobs(self):
        for source, fields in [(self.job, dict(conclusion="skipped")), (self.job, dict(run_attempt=1)),
                               (self.current, dict(run_attempt=3)), (self.current, dict(status="queued")),
                               (self.check, dict(head_sha=BASE)), (self.candidate, dict(sha="e"*40)),
                               (self.run, dict(pull_requests=[])), (self.run, dict(display_title="test")),
                               (self.run, dict(display_title=self.run["display_title"].replace(BASE, "c"*40))),
                               (self.definition, dict(content="")), (self.spec, dict(jobs=["test", "missing"]))]:
            with self.subTest(fields=fields), patch.dict(source, fields):
                self.assertFalse(self.observe()[1])
        self.jobs.append(dict(self.job, id=101))
        self.assertFalse(self.observe()[1])
        self.events = [{}]*100
        with self.assertRaises(ValueError):
            self.observe()

    def integrated(self):
        self.spec["freshness"] = "integrated"
        self.definition["content"] = base64.b64encode(b"name: trusted").decode()
        self.merge, self.tree = "e"*40, "f"*40
        self.pr.update(id=49, mergeable=True, merge_commit_sha=self.merge, commits=1, updated_at=RUN)
        self.target = dict(sha=HEAD, parents=[dict(sha=BASE)], tree=dict(sha=self.tree))
        self.combined = dict(sha=self.merge, parents=[dict(sha=BASE), dict(sha=HEAD)], tree=dict(sha=self.tree))
        self.ref = dict(path="org/demo/.github/workflows/detect.yml@"+self.merge,
                        ref="refs/pull/7/merge", sha=self.merge)
        self.run.update(display_title="native run", referenced_workflows=[self.ref])
        self.current = self.run.copy()
        self.final = self.pr.copy()
        self.control = dict(path=".github", type="tree", sha="c"*40)
        self.control_head = self.control.copy()

    def native(self, logs=None):
        def get(path):
            if path.startswith("git/trees/"):
                return dict(truncated=False, tree=[self.control if path.endswith(BASE) else self.control_head])
            if path == "git/commits/" + HEAD:
                return self.target
            if path == "git/commits/" + self.merge:
                return self.combined
            if path == "pulls/7":
                return self.final
            return self.get(path)
        return ci.evidence("org/demo", self.pr, self.config, get, logs=logs)

    def test_integrated_is_opt_in_and_needs_exact_graph(self):
        self.integrated()
        self.assertEqual(self.native()[1]["workflow_runs"]["ci.yml"]["merge"], self.merge)
        for source, fields in [(self.spec, dict(freshness="head")), (self.spec, dict(freshness="ready")),
                               (self.control_head, dict(sha=HEAD)), (self.pr, dict(draft=True)), (self.pr, dict(commits=2)),
                               (self.pr, dict(mergeable=False)), (self.final, dict(merge_commit_sha=BASE)),
                               (self.target, dict(parents=[])), (self.combined, dict(tree=dict(sha=HEAD))),
                               (self.combined, dict(parents=list(reversed(self.combined["parents"])))),
                               (self.candidate, dict(sha="7"*40)), (self.job, dict(conclusion="skipped")),
                               (self.current, dict(run_attempt=3)), (self.run, dict(pull_requests=[])),
                               (self.ref, dict(sha=BASE)), (self.ref, dict(ref="refs/pull/8/merge")),
                               (self.ref, dict(path="fork/demo/.github/workflows/job.yml@"+self.merge))]:
            with self.subTest(fields=fields), patch.dict(source, fields):
                self.assertFalse(self.native()[1])

    def test_integrated_without_reusable_workflow_requires_checkout_evidence(self):
        self.integrated()
        self.run["referenced_workflows"] = []
        checkout = "Run actions/checkout@" + "c"*40
        self.job["steps"] = [dict(name=name, conclusion="success") for name in ("Set up job", checkout)]
        first = f"T ##[group]{checkout}\nT [command]/usr/bin/git log -1 --format=%H\nT "
        log = first + self.merge
        self.assertEqual(self.native(lambda job: log)[0], "green")
        selector = first + HEAD + "\nT ##[group]Run selector\nT   PR_BASE: " + BASE + "\nT ##[endgroup]"
        self.assertEqual(self.native(lambda job: selector)[0], "green")
        for bad in [first + HEAD, first + BASE, selector.replace(BASE, HEAD), "T ##[group]Run other\n"+log,
                    first + BASE + "\nT ##[group]Run untrusted\n" + log, log.replace("checkout@", "other@")]:
            self.assertFalse(self.native(lambda job: bad)[1])
        self.assertFalse(self.native()[1])
        self.job["steps"][1]["conclusion"] = "skipped"
        self.assertFalse(self.native(lambda job: log)[1])

    def test_changed_paths_can_only_add_jobs(self):
        self.pr["changed_files"] = 1
        self.spec["additional_jobs"] = [dict(paths=["src/client", "main.py"], jobs=["browser"])]
        files = [dict(status="modified", filename="src/client-old/main.js")]
        def get(path):
            if path == "pulls/7/files?per_page=100":
                return files
            return self.get(path)
        self.assertEqual(self.observe(get)[0], "green")
        files[0] = dict(status="renamed", previous_filename="SRC/Client/main.js", filename="docs/file.txt")
        self.assertFalse(self.observe(get)[1])
        self.jobs.append(dict(self.job, name="browser", id=101))
        self.assertEqual(self.observe(get)[1]["workflow_runs"]["ci.yml"]["jobs"], {"test": 100, "browser": 101})
        self.jobs[1]["conclusion"] = "skipped"
        self.assertFalse(self.observe(get)[1])
        self.jobs.pop()
        self.pr["changed_files"] = 2
        self.assertFalse(self.observe(get)[1])
        for invalid in ([], ["src/*"], ["/main.py"], ["../bad"], ["src/"], ["a\\b"]):
            self.spec["additional_jobs"][0]["paths"] = invalid
            with self.assertRaises(ValueError):
                self.observe(get)

    def test_landed_additional_job_uses_squash_changes(self):
        self.spec["additional_jobs"] = [dict(paths=["service"], jobs=["service tests"])]
        run = dict(self.run, event="push", head_branch="feature")
        def get(path):
            if path == f"commits/{HEAD}?per_page=100":
                return dict(sha=HEAD, parents=[dict(sha=BASE)], files=[dict(status="added", filename="service/test")])
            if path == f"actions/runs?event=push&head_sha={HEAD}&per_page=100":
                return dict(total_count=1, workflow_runs=[run])
            return self.get(path)
        with self.assertRaises(ValueError):
            ci.landed_ci("org/demo", "feature", HEAD, self.config, get)
        self.jobs.append(dict(self.job, name="service tests", id=200))
        result = ci.landed_ci("org/demo", "feature", HEAD, self.config, get)
        self.assertEqual(result["ci.yml"]["jobs"], {"test": 100, "service tests": 200})
