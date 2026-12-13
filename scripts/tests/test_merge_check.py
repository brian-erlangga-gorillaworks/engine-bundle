"""Tests for scripts/engine_merge_check.py. Run: python3 -m unittest discover -s scripts/tests"""
from __future__ import annotations

import base64
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_merge_check as mc  # noqa: E402
from engine_pr_ci import WORKFLOW_WITNESS  # noqa: E402
import tempfile  # noqa: E402

_FIXTURE = tempfile.mkdtemp(prefix="merge-check-")
os.makedirs(os.path.join(_FIXTURE, ".engine", "runs", "demo"))
RUN = os.path.join(_FIXTURE, ".engine", "runs", "demo", "run.yaml")
INVENTORY = "ci:\n  required_workflows:\n    - workflow: ci.yml\n      freshness: ready\n      jobs: [test]\n"
NO_CI = os.path.join(_FIXTURE, "no-ci.yaml")
with open(RUN, "w") as _fh:
    _fh.write("overrides: {}\n")
with open(os.path.join(_FIXTURE, ".engine", "config.yaml"), "w") as _fh:
    _fh.write("trust:\n  level: new\n" + INVENTORY)
with open(NO_CI, "w") as _fh:
    _fh.write("ci:\n  required_workflows: []\n")


def M(args, fetch):
    """mc.main with the fixture run file, unless the test names its own --run."""
    return mc.main(list(args) + ([] if "--run" in args else ["--run", RUN])
                   + ([] if "--target" in args else ["--target", "feature"])
                   + ([] if "--ready-event" in args else ["--ready-event", "0"]), fetch)

SHA = "a" * 40
OTHER = "b" * 40
BASE = "c" * 40
OPENED = "2026-12-13T06:11:41Z"
READY_AT = "2026-12-13T06:31:27Z"
RUN_AT = "2026-12-13T06:31:29Z"
REPO = {"id": 1, "full_name": "o/r"}
SUMMARY = (f"## Review summary\n<!-- engine-summary\nticket: T-1\nrounds: 1\nfindings: {{ red: 0, amber: 1 }}\n"
           f"lines_non_test: 120\nshared_contract: false\nhigh_risk: false\n"
           f"codebase: {{ mode: brownfield, existing_files_touched: 2, contract_changed: false }}\n"
           f"fresh_start: false\ntrust: new\ncost: {{ tokens: 5000 }}\ntriage: auto\nverify: {{ level: V1, verified_at: {SHA}, evidence: \"x\" }}\n-->")


def workflow_run(sha=SHA, base=BASE, action="opened", draft="false", event_at=OPENED,
                 created_at=OPENED, run_id=71, **overrides):
    head = {"sha": sha, "ref": "ticket-7", "repo": REPO}
    target = {"sha": base, "ref": "feature", "repo": REPO}
    return {"id": run_id, "status": "completed", "conclusion": "success", "run_attempt": 1,
            "event": "pull_request", "path": ".github/workflows/ci.yml", "head_repository": REPO,
            "repository": REPO, "head_sha": sha, "head_branch": "ticket-7", "created_at": created_at,
            "display_title": f"engine-ci/v1 {action} {draft} 7 {sha} {base} feature {event_at}",
            "pull_requests": [{"number": 7, "head": head, "base": target}], **overrides}


def fake(pr=None, comments=None, reviews=None, runs=None, statuses=None, files=None,
         workflows=None, jobs=None, timeline=None, current_base=BASE, workflow_source=WORKFLOW_WITNESS,
         reviewed_blob=None, change=None):
    pr = {"head": {"sha": SHA}, "user": {"login": "engine-bot"}, "state": "open", "draft": False,
          "number": 7, "created_at": OPENED, "mergeable": True, "mergeable_state": "clean", "body": "",
          "base": {"ref": "feature", "repo": REPO, "sha": BASE},
          "changed_files": len(files or [0]), **(pr or {})}
    pr["head"] = {"ref": "ticket-7", "repo": REPO, **pr["head"]}
    head = pr["head"]["sha"]
    rows = [workflow_run(sha=head)] if workflows is None else workflows
    current = max(rows, key=lambda row: row["id"]) if rows else workflow_run(sha=head)
    source = {"type": "file", "encoding": "base64", "sha": "d" * 40,
              "content": base64.b64encode(workflow_source.encode()).decode()}
    default_jobs = [{"id": 90, "name": "test", "status": "completed", "conclusion": "success",
                     "head_sha": head, "run_id": current["id"], "run_attempt": 1}]
    reads = {}
    data = {
        "issues/7/comments": comments if comments is not None else [{"body": SUMMARY, "user": {"login": "engine-bot"}}],
        "issues/7/events": timeline or [],
        "pulls/7/reviews": reviews or [],
        "check-runs": {"check_runs": runs if runs is not None else [{"name": "test", "status": "completed", "conclusion": "success"}]},
        "/statuses": statuses or [],
        "pulls/7/files": [f if isinstance(f, dict) else {"filename": f} for f in (files or ["src/app.ts"])],
        "branches/feature": {"commit": {"sha": current_base}, "protected": False},
        "actions/workflows/ci.yml/runs": {"workflow_runs": rows},
        f"actions/runs/{current['id']}/attempts/{current['run_attempt']}/jobs": {
            "jobs": default_jobs if jobs is None else jobs},
        f"actions/runs/{current['id']}": current,
    }

    def fetch(path: str):
        reads[path] = reads.get(path, 0) + 1
        if change is not None:
            modified = change(path, reads[path])
            if modified is not None:
                return modified
        if path == "repos/o/r/pulls/7":
            return pr
        if "contents/.github/workflows/ci.yml" in path:
            if reviewed_blob and path.endswith(f"ref={head}"):
                return {**source, "sha": reviewed_blob}
            return source
        for key, value in data.items():
            if key in path and value is not None:
                return value
        raise AssertionError(path)
    return fetch


def run(fetch, sha=SHA, args=()):
    out = io.StringIO()
    with redirect_stdout(out):
        code = M(["o/r", "7", sha, *args], fetch)
    return code, json.loads(out.getvalue())


class MergeCheckTest(unittest.TestCase):
    def test_ready(self) -> None:
        code, res = run(fake())
        self.assertEqual((code, res["verdict"]), (0, "ready"))
        self.assertEqual(res["workflow_runs"], {"ci.yml": {"id": 71, "attempt": 1, "jobs": {"test": 90}}})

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
            code = M(["o/r", "7", SHA, "--trust", "someone-else"], fake(comments=outsider))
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

    def test_every_verdict_has_a_fix(self) -> None:
        for verdict in list(mc.EXIT) + ["error"]:
            self.assertTrue(mc.FIX.get(verdict, "").strip(), verdict)
        code, res = run(fake(pr={"draft": True}))
        self.assertEqual((code, res["fix"]), (17, mc.FIX["blocked"]))

    def test_blocked_fix_guards_intake_and_dependencies(self) -> None:
        fix = mc.FIX["blocked"]
        self.assertIn("never mark it ready or merge it", fix)
        self.assertLess(fix.index("Intake"), fix.index("mark it ready yourself"))
        for words in ("needs nothing not yet on the feature branch", "open PR or not", "in the same wake", "waiting: <that PR or ticket>, since <time>, none", "no new pair", "goes back to its review loop"):
            self.assertIn(words, fix)

    def test_fixes_match_the_gates(self) -> None:
        # head-moved: a re-verify only for a merge-in or CI-fix push; any other push goes to the owner
        moved = run(fake(pr={"head": {"sha": OTHER}}))[1]["fix"]
        for words in ("re-verify comment names this head", "merge-in or a CI fix", "Any other push: human lane (label needs-human-review), to the owner",
                      "--owner-yes does not clear this verdict: the owner merges it themselves or names the next step"):
            self.assertIn(words, moved)
        # changes-requested: the owner decides; the old request keeps blocking until approved or dismissed
        req = {"user": {"login": "dev"}, "state": "CHANGES_REQUESTED"}
        asked = run(fake(reviews=[req]))[1]["fix"]
        for words in ("human lane (label needs-human-review): to the owner with the review's link", "blocks until that reviewer approves or it is dismissed"):
            self.assertIn(words, asked)
        for fix in (moved, asked):
            self.assertNotIn("review round", fix)
        self.assertTrue(run(fake(runs=[]))[1]["fix"].startswith("Wait for the checks and run again"))
        self.assertIn("run again now with --no-ci", run(fake(runs=[]))[1]["fix"])

    def test_no_ci_repo_needs_the_flag(self) -> None:
        self.assertEqual(run(fake(runs=[]))[1]["verdict"], "pending-checks")
        self.assertEqual(run(fake(runs=[]), args=["--no-ci"])[0], 17)
        no_ci = ["--no-ci", "--config", NO_CI]
        self.assertEqual(run(fake(runs=[]), args=no_ci)[0], 0)
        self.assertEqual(run(fake(), args=no_ci)[0], 17)
        running = [{"name": "test", "status": "in_progress", "conclusion": None}]
        self.assertEqual(run(fake(runs=running), args=no_ci)[0], 15)

    def test_no_inventory_is_not_merge_ready_even_if_some_checks_are_green(self):
        code, result = run(fake(), args=["--config", NO_CI])
        self.assertEqual(code, 15)
        self.assertIn("ci.required_workflows", result["reason"])

    def test_summary_only_never_issues_a_merge_ready_verdict(self):
        code, result = run(fake(workflows=[], jobs=[], runs=[]), args=["--summary-only"])
        self.assertEqual((code, result["verdict"]), (0, "summary-checked"))

    def test_ordinary_gate_refuses_aggregate_manifest(self):
        body = "```engine-local-integration\n{}\n```"
        self.assertEqual(run(fake(pr={"body": body}))[0], 17)

    def test_run_branch_must_match_pr_target(self):
        wrong = {"ref": "main", "repo": REPO, "sha": BASE}
        self.assertIn("authorized", run(fake(pr={"base": wrong}))[1]["reason"])
        with tempfile.TemporaryDirectory() as tmp:
            run_file = os.path.join(tmp, "run.yaml")
            with open(run_file, "w") as fh:
                fh.write("repos:\n  - url: https://github.com/o/r\n    feature_branch: another-feature\n")
            code, result = run(fake(), args=["--run", run_file, "--config", NO_CI])
            self.assertEqual(code, 2)
            self.assertIn("authorized feature branch", result["reason"])

    def test_ready_requires_the_fresh_named_workflow(self):
        timeline = [{"event": "ready_for_review", "id": 281, "created_at": READY_AT}]
        ready = ["--ready-event", "281"]
        old = workflow_run(draft="true")
        new = workflow_run(action="ready_for_review", event_at=READY_AT, created_at=RUN_AT, run_id=72)
        for state, code in [("queued", 15), ("in_progress", 15), ("failure", 14), ("timed_out", 14),
                            ("cancelled", 14), ("skipped", 14), ("success", 0)]:
            row = {**new, "status": state if code == 15 else "completed",
                   "conclusion": None if code == 15 else state}
            got, result = run(fake(workflows=[old, row], timeline=timeline), args=ready)
            self.assertEqual(got, code, result)
            if not code:
                self.assertEqual(result["ready_event"], 281)
        for rows in ([], [old], [{**new, "display_title": old["display_title"]}],
                     [workflow_run(action="ready_for_review", event_at=OPENED, created_at=RUN_AT)],
                     [workflow_run(action="edited", event_at=READY_AT, created_at=RUN_AT)],
                     [{**new, "event": "push"}], [{**new, "pull_requests": []}],
                     [workflow_run(action="ready_for_review", base=OTHER, event_at=READY_AT, created_at=RUN_AT)]):
            self.assertEqual(run(fake(workflows=rows, timeline=timeline), args=ready)[0], 15, rows)
        synchronized = workflow_run(action="synchronize", event_at=RUN_AT, created_at=RUN_AT)
        self.assertEqual(run(fake(workflows=[synchronized], timeline=timeline), args=ready)[0], 0)
        self.assertEqual(run(fake(workflows=[new], timeline=timeline + [
            {"event": "convert_to_draft", "id": 280, "created_at": READY_AT}
        ]), args=ready)[0], 15)
        self.assertIn("expected Ready epoch", run(fake(workflows=[new], timeline=timeline),
                                                args=["--ready-event", "300"])[1]["reason"])

    def test_ready_inventory_requires_an_explicit_epoch(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = mc.main(["o/r", "7", SHA, "--run", RUN, "--target", "feature"], fake())
        self.assertEqual(code, 15)
        self.assertIn("--ready-event", json.loads(out.getvalue())["reason"])

    def test_default_title_and_candidate_changed_witness_do_not_attest(self):
        for fetch in (fake(workflow_source="name: CI"), fake(reviewed_blob="f" * 40)):
            self.assertIn("approved event witness", run(fetch)[1]["reason"])

    def test_all_declared_workflows_must_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = os.path.join(tmp, "config.yaml")
            with open(config, "w") as fh:
                fh.write(INVENTORY + "    - workflow: dependencies.yml\n      freshness: ready\n      jobs: [scan]\n")

            def missing(path, _):
                if "contents/.github/workflows/dependencies.yml" in path:
                    return {"type": "file", "encoding": "base64", "sha": "f" * 40,
                            "content": base64.b64encode(WORKFLOW_WITNESS.encode()).decode()}
                if "actions/workflows/dependencies.yml/runs" in path:
                    return {"workflow_runs": []}

            code, result = run(fake(change=missing), args=["--config", config])
            self.assertEqual(code, 15)
            self.assertIn("dependencies.yml (no matching ready workflow execution)", result["reason"])

    def test_required_named_job_cannot_be_missing_skipped_or_running(self):
        self.assertEqual(run(fake(jobs=[]))[0], 15)
        job = {"id": 90, "name": "test", "head_sha": SHA, "run_id": 71, "run_attempt": 1}
        green = {**job, "status": "completed", "conclusion": "success"}
        skipped = {**job, "id": 91, "status": "completed", "conclusion": "skipped"}
        self.assertEqual(run(fake(jobs=[skipped]))[0], 14)
        self.assertEqual(run(fake(jobs=[green, skipped]))[0], 14)
        self.assertEqual(run(fake(jobs=[{**job, "status": "in_progress"}]))[0], 15)
        self.assertEqual(run(fake(jobs=[{**green, "run_id": 55}]))[0], 15)

    def test_successful_previous_attempt_cannot_fill_the_current_attempt(self):
        last = workflow_run(run_attempt=2)
        previous_job = {"id": 90, "name": "test", "head_sha": SHA, "run_id": 71, "run_attempt": 1,
                        "status": "completed", "conclusion": "success"}
        self.assertEqual(run(fake(workflows=[last], jobs=[previous_job]))[0], 15)
        current_job = {**previous_job, "id": 100, "run_attempt": 2}
        code, result = run(fake(workflows=[last], jobs=[current_job]))
        self.assertEqual(code, 0, result)
        self.assertEqual(result["workflow_runs"]["ci.yml"], {"id": 71, "attempt": 2, "jobs": {"test": 100}})

    def test_latest_target_and_workflow_are_reobserved_before_ready(self):
        def move(path, read):
            if "/branches/feature" in path and read == 2:
                return {"commit": {"sha": OTHER}, "protected": False}
        self.assertIn("target moved", run(fake(change=move))[1]["reason"])

        def rerun(path, _):
            if path.endswith("/actions/runs/71"):
                return {**workflow_run(), "run_attempt": 2, "status": "queued"}
        self.assertIn("workflow changed", run(fake(change=rerun))[1]["reason"])

        def late_failure(path, _):
            if "/check-runs" in path:
                return {"check_runs": [{"name": "OSV", "status": "completed", "conclusion": "failure"}]}
        self.assertIn("OSV", run(fake(change=late_failure))[1]["reason"])

    def test_disjoint_base_checks_live_branch_and_every_intervening_commit(self):
        intermediate = "e" * 40
        for touched, want in (("docs/notes.md", 0), ("src/app.ts", 16), (".github/workflows/ci.yml", 16)):
            def advance(path, _):
                if "/compare/" in path:
                    return {"status": "ahead", "behind_by": 0, "total_commits": 2,
                            "commits": [{"sha": intermediate}, {"sha": OTHER}],
                            "files": [{"filename": "docs/final.md"}]}
                if f"/commits/{intermediate}?" in path:
                    return {"sha": intermediate, "files": [{"filename": "old.md", "previous_filename": touched}]}
                if f"/commits/{OTHER}?" in path:
                    return {"sha": OTHER, "files": [{"filename": "docs/final.md"}]}
            f = fake(current_base=OTHER, change=advance)
            self.assertEqual(run(f)[0], 15)
            code, result = run(f, args=["--ci-base", BASE])
            self.assertEqual(code, want, result)
            if not code:
                self.assertEqual((result["tested_base"], result["target_head"]), (BASE, OTHER))

        def missing_file_list(path, _):
            if "/compare/" in path:
                return {"status": "ahead", "behind_by": 0, "total_commits": 1, "commits": [{"sha": OTHER}]}
            if f"/commits/{OTHER}?" in path:
                return {"sha": OTHER}

        self.assertEqual(run(fake(current_base=OTHER, change=missing_file_list), args=["--ci-base", BASE])[0], 2)

    def test_stub_summary_is_incomplete(self) -> None:
        stub = f"<!-- engine-summary\nticket: T-1\nverify: {{ level: V1, verified_at: {SHA} }}\n-->"
        code, res = run(fake(comments=[{"body": stub, "user": {"login": "engine-bot"}}]))
        self.assertEqual((code, res["verdict"]), (18, "incomplete-summary"))
        for key in ("rounds", "findings.red", "fresh_start", "triage"):
            self.assertIn(key, res["reason"])
        self.assertEqual(sorted(res["missing"]), ["cost.tokens", "findings.red", "fresh_start", "rounds", "triage"])

    def test_tokens_must_be_a_number_or_unknown_with_a_reason(self) -> None:
        # the coordinator fills tokens: the template's slot, or a bare `unknown` a verifier or an older
        # engine version wrote, is a gap whose reason says what to write
        for value, verdict in (("<n filled by the coordinator>", "incomplete-summary"), ("many", "incomplete-summary"),
                               ("unknown", "incomplete-summary"), ("UNKNOWN", "incomplete-summary"),
                               ('"unknown: this platform shows no counts"', "ready"), ("120000", "ready")):
            body = SUMMARY.replace("tokens: 5000", f"tokens: {value}")
            res = run(fake(comments=[{"body": body, "user": {"login": "engine-bot"}}]))[1]
            self.assertEqual(res["verdict"], verdict, value)
            self.assertEqual(res.get("missing", []), ["cost.tokens"] if verdict != "ready" else [], value)
            if verdict != "ready":
                self.assertIn('`"unknown: <reason>"` when a cell is unknown or the platform shows no counts', res["reason"])
                self.assertIn("Workers rows", res["reason"])
        res = run(fake(comments=[{"body": SUMMARY.replace("rounds: 1", "rounds: <n>"), "user": {"login": "engine-bot"}}]))[1]
        self.assertNotIn("Workers rows", res["reason"])      # the hint only with a cost.tokens gap
        res = run(fake(comments=[{"body": SUMMARY.replace("cost: { tokens: 5000 }\n", ""), "user": {"login": "engine-bot"}}]))[1]
        self.assertEqual(res["missing"], ["cost.tokens"])     # no cost line

    def test_unreadable_cost_is_named_cost_not_tokens(self) -> None:
        # tokens may already hold a good number; naming cost.tokens would send the coordinator to the wrong field
        for cost in ("cost: { builder_rounds: 2, builders: 2 (fresh start: stalled), tokens: 41000 }",
                     "cost: { tokens: 1,234 }", "cost: { builders: 1, tokens: 41000"):
            body = SUMMARY.replace("cost: { tokens: 5000 }", cost)
            res = run(fake(comments=[{"body": body, "user": {"login": "engine-bot"}}]))[1]
            self.assertEqual((res["verdict"], res["missing"]), ("incomplete-summary", ["cost"]), cost)
        fixed = SUMMARY.replace("tokens: 5000", "builders: 2, tokens: 41000")
        self.assertEqual(run(fake(comments=[{"body": fixed, "user": {"login": "engine-bot"}}]))[1]["verdict"], "ready")

    def test_reverify_copy_unknown_must_be_replaced(self) -> None:
        bot = lambda body: {"body": body, "user": {"login": "engine-bot"}}  # noqa: E731
        copy = SUMMARY.replace("tokens: 5000", "tokens: unknown")
        res = run(fake(comments=[bot(SUMMARY), bot(copy)]))[1]
        self.assertEqual((res["verdict"], res["missing"]), ("incomplete-summary", ["cost.tokens"]))
        replaced = SUMMARY.replace("tokens: 5000", "tokens: 9000")
        self.assertEqual(run(fake(comments=[bot(SUMMARY), bot(copy), bot(replaced)]))[1]["verdict"], "ready")
        self.assertEqual(run(fake(comments=[bot(copy), bot(SUMMARY)]))[1]["verdict"], "ready")
        for blocks in ([copy], [copy, copy], [SUMMARY, copy, copy]):       # a bare `unknown` is a gap always
            self.assertEqual(run(fake(comments=[bot(b) for b in blocks]))[1]["missing"], ["cost.tokens"])
        slot = SUMMARY.replace("tokens: 5000", "tokens: <n filled by the coordinator>")   # the template's re-verify copy
        res = run(fake(comments=[bot(SUMMARY), bot(slot)]))[1]
        self.assertEqual((res["verdict"], res["missing"]), ("incomplete-summary", ["cost.tokens"]))
        self.assertEqual(run(fake(comments=[bot(SUMMARY), bot(slot), bot(replaced)]))[1]["verdict"], "ready")
        # a sum the coordinator knows is unknown is stated with its reason; an unquoted one is still a gap
        stated = SUMMARY.replace("tokens: 5000", 'tokens: "unknown: the re-verify thread could not read its count"')
        self.assertEqual(run(fake(comments=[bot(SUMMARY), bot(copy), bot(stated)]))[1]["verdict"], "ready")
        # a copy that drops tokens, or the whole cost line, would pass with the old sum
        for dropped in (SUMMARY.replace("tokens: 5000", "builders: 1"), SUMMARY.replace("cost: { tokens: 5000 }\n", "")):
            res = run(fake(comments=[bot(SUMMARY), bot(dropped)]))[1]
            self.assertEqual((res["verdict"], res["missing"]), ("incomplete-summary", ["cost.tokens"]), dropped)
            self.assertEqual(run(fake(comments=[bot(SUMMARY), bot(dropped), bot(replaced)]))[1]["verdict"], "ready")
        for value, gap in (('"unknown:"', "cost.tokens"), ('"unknown: <reason>"', "cost.tokens"),
                           ('"unknownish"', "cost.tokens"), ("unknown: no count", "cost")):   # unquoted: the map will not read
            res = run(fake(comments=[bot(SUMMARY), bot(SUMMARY.replace("tokens: 5000", f"tokens: {value}"))]))[1]
            self.assertEqual((res["verdict"], res["missing"]), ("incomplete-summary", [gap]), value)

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
            code = M(["o/r", "7", SHA, "--owner-yes", "https://x/yes"], fake(comments=comments))
        res = json.loads(out.getvalue())
        self.assertEqual((code, res["verdict"], res["owner_yes"]), (0, "ready", "https://x/yes"))

    def test_human_lane_waits_for_green_checks_first(self) -> None:
        human = SUMMARY.replace("triage: auto", "triage: \"human: auth\"")
        bad = [{"name": "e2e", "status": "completed", "conclusion": "failure"}]
        self.assertEqual(run(fake(comments=[{"body": human, "user": {"login": "engine-bot"}}], runs=bad))[0], 14)

    def test_empty_owner_yes_is_usage_error(self) -> None:
        with redirect_stdout(io.StringIO()):
            self.assertEqual(M(["o/r", "7", SHA, "--owner-yes"], fake()), 2)
            self.assertEqual(M(["o/r", "7", SHA, "--owner-yes", "--no-ci"], fake()), 2)

    def test_triage_auto_is_rechecked(self) -> None:
        cases = (("fresh_start: false", "fresh_start: true", "fresh_start"),
                 ("red: 0", "red: 2", "red_found_in_loop"),
                 ("lines_non_test: 120", "lines_non_test: 450", "lines_over"),
                 ("rounds: 1", "rounds: 6", "rounds_over"),
                 ("high_risk: false", "high_risk: money", "high_risk"),
                 ("shared_contract: false", "shared_contract: true", "shared_contract"),
                 ("contract_changed: false", "contract_changed: true", "contract_changed"))
        for old, new, trigger in cases:
            body = SUMMARY.replace(old, new)
            code, res = run(fake(comments=[{"body": body, "user": {"login": "engine-bot"}}]))
            self.assertEqual((code, res["verdict"]), (20, "triage-mismatch"), new)
            self.assertIn(trigger, res["reason"])
        for path in (".github/workflows/ci.yml", "Dockerfile", "deploy/prod.yaml", "infra/main.tf", ".gitlab-ci.yml"):
            code, res = run(fake(files=["src/a.ts", path]))
            self.assertEqual((code, res["verdict"]), (20, "triage-mismatch"), path)
            self.assertIn(path, res["reason"])

    def _main(self, args, fetch):
        out = io.StringIO()
        with redirect_stdout(out):
            code = M(args, fetch)
        return code, (json.loads(out.getvalue()) if out.getvalue().strip() else {})

    def test_self_reported_lines_are_checked_against_the_diff(self) -> None:
        def size(*rows):  # summary says lines_non_test: 120; trust new caps lines_over at 300
            return run(fake(files=[{"filename": p, "additions": n, "deletions": d} for p, n, d in rows]))
        code, res = size(("src/app.ts", 150, 50))   # measured 200: 80 more than reported
        self.assertEqual((code, res["verdict"]), (20, "triage-mismatch"))
        self.assertIn("lines_under_reported (lines_non_test 120, measured 200)", res["reason"])
        self.assertNotIn("lines_over", res["reason"])
        self.assertEqual(size(("src/app.ts", 130, 5))[1]["verdict"], "ready")   # 135: within 20 lines
        self.assertEqual(size(("src/app.ts", 100, 0), ("src/app.test.ts", 900, 0),
                              ("tests/fixtures/big.json", 900, 0), ("locales/fr.json", 500, 0))[1]["verdict"], "ready")
        body = SUMMARY.replace("lines_non_test: 120", "lines_non_test: 290")
        code, res = run(fake(comments=[{"body": body, "user": {"login": "engine-bot"}}],
                             files=[{"filename": "src/app.ts", "additions": 310, "deletions": 0}]))
        self.assertEqual(code, 20)   # within the tolerance, but the measured 310 is over 300
        self.assertIn("lines_over (310 > 300)", res["reason"])
        self.assertNotIn("lines_under_reported", res["reason"])

    def test_short_file_listing_is_an_error(self) -> None:   # GitHub's files list stops at 3000
        code, res = run(fake(pr={"changed_files": 3200}))
        self.assertEqual((code, res["verdict"]), (2, "error"))
        self.assertIn("listed 1 of the PR's 3200", res["reason"])

    def test_trust_comes_from_config_not_summary(self) -> None:
        import tempfile
        lied = SUMMARY.replace("trust: new", "trust: proven").replace("lines_non_test: 120", "lines_non_test: 450")
        code, res = run(fake(comments=[{"body": lied, "user": {"login": "engine-bot"}}]))
        self.assertEqual((code, res["verdict"]), (20, "triage-mismatch"))   # the config says new: 300 lines
        self.assertIn("lines_over", res["reason"])
        body = SUMMARY.replace("trust: new", "trust: proven").replace("lines_non_test: 120", "lines_non_test: 450").replace("red: 0", "red: 2")
        comments = [{"body": body, "user": {"login": "engine-bot"}}]
        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, "config.yaml")
            with open(cfg, "w") as fh:
                fh.write("trust:\n  level: proven\n" + INVENTORY)
            self.assertEqual(self._main(["o/r", "7", SHA, "--config", cfg], fake(comments=comments))[1]["verdict"], "ready")
            run_file = os.path.join(tmp, "run.yaml")
            with open(run_file, "w") as fh:
                fh.write("overrides:\n  review:\n    human_review:\n      lines_over: 400\n")
            code, res = self._main(["o/r", "7", SHA, "--config", cfg, "--run", run_file], fake(comments=comments))
            self.assertEqual((code, res["verdict"]), (20, "triage-mismatch"))
            self.assertIn("400", res["reason"])
            for word in ("true", "yes", "on"):
                with open(run_file, "w") as fh:
                    fh.write(f"overrides:\n  review:\n    human_review:\n      always: {word}\n")
                code, res = self._main(["o/r", "7", SHA, "--config", cfg, "--run", run_file], fake(comments=comments))
                self.assertEqual((code, res["verdict"]), (20, "triage-mismatch"), word)
                self.assertIn("always", res["reason"])
            with redirect_stdout(io.StringIO()):
                self.assertEqual(M(["o/r", "7", SHA, "--run", os.path.join(tmp, "missing.yaml")], fake()), 2)

    def test_auto_triage_needs_the_fields_it_is_checked_on(self) -> None:
        for old, new, key in (("lines_non_test: 120", "lines_non_test: <n>", "lines_non_test"),
                              ("lines_non_test: 120", "lines_non_test: unknown", "lines_non_test"),
                              ("shared_contract: false", "shared_contract: <true|false>", "shared_contract"),
                              ("shared_contract: false", "shared_contract: maybe", "shared_contract"),
                              ("high_risk: false", "high_risk: <false | area>", "high_risk"),
                              ("contract_changed: false", "contract_changed: <true|false>", "codebase.contract_changed"),
                              ("lines_non_test: 120\n", "", "lines_non_test")):
            body = SUMMARY.replace(old, new)
            code, res = run(fake(comments=[{"body": body, "user": {"login": "engine-bot"}}]))
            self.assertEqual((code, res["verdict"]), (18, "incomplete-summary"), new)
            self.assertIn(key, res["reason"])

    def test_flags_in_any_order(self) -> None:
        human = SUMMARY.replace("triage: auto", "triage: human: auth")
        outsider = [{"body": human, "user": {"login": "engine-bot"}}]
        fetch = fake(pr={"user": {"login": "a-person"}}, comments=outsider)
        code, res = self._main(["--trust", "engine-bot", "o/r", "7", SHA, "--owner-yes", "https://x/yes",
                                "--ci-base", BASE], fetch)
        self.assertEqual((code, res["verdict"]), (0, "ready"))
        code, res = self._main(["o/r", "--owner-yes", "https://x/yes", "7", "--trust", "engine-bot", SHA], fetch)
        self.assertEqual(code, 0)

    def test_owner_yes_must_be_a_link(self) -> None:
        human = SUMMARY.replace("triage: auto", "triage: human: auth")
        comments = [{"body": human, "user": {"login": "engine-bot"}}]
        with redirect_stdout(io.StringIO()):
            for word in ("yes", "standing", "www.example.test"):
                self.assertEqual(M(["o/r", "7", SHA, "--owner-yes", word], fake(comments=comments)), 2, word)

    def test_human_triage_is_never_loosened(self) -> None:
        body = SUMMARY.replace("triage: auto", "triage: human: asked by the owner")
        self.assertEqual(run(fake(comments=[{"body": body, "user": {"login": "engine-bot"}}]))[1]["verdict"], "human-lane")

    def test_paths_add_to_defaults_and_renames_count(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, "config.yaml")
            with open(cfg, "w") as fh:
                fh.write("review:\n  human_review:\n    paths: [\"ops/*\"]\n")
            for path in ("ops/run.sh", ".github/workflows/ci.yml", "Dockerfile"):
                code, _ = self._main(["o/r", "7", SHA, "--config", cfg], fake(files=[path]))
                self.assertEqual(code, 20, path)
        code, res = run(fake(files=[".github/actions/setup/action.yml"]))
        self.assertEqual(code, 20)

        def renamed(path):
            base = fake()
            if "pulls/7/files" in path:
                return [{"filename": "old-ci/ci.yml", "previous_filename": ".github/workflows/ci.yml"}]
            return base(path)
        code, res = run(renamed)
        self.assertEqual((code, res["verdict"]), (20, "triage-mismatch"))
        self.assertIn(".github/workflows/ci.yml", res["reason"])

    def test_run_is_required_and_its_config_is_found(self) -> None:
        with redirect_stdout(io.StringIO()):
            self.assertEqual(mc.main(["o/r", "7", SHA], fake()), 2)
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = os.path.join(tmp, ".engine", "runs", "x")
            os.makedirs(run_dir)
            run_file = os.path.join(run_dir, "run.yaml")
            with open(run_file, "w") as fh:
                fh.write("overrides:\n  review:\n    human_review:\n      always: true\n")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(mc.main(["o/r", "7", SHA, "--run", run_file], fake()), 2)   # no team config beside it
            with open(os.path.join(tmp, ".engine", "config.yaml"), "w") as fh:
                fh.write("trust:\n  level: new\n")
            code, res = self._main(["o/r", "7", SHA, "--run", run_file], fake())
            self.assertEqual((code, res["verdict"]), (20, "triage-mismatch"))
            self.assertIn("always", res["reason"])

    def test_template_summary_end_to_end(self) -> None:
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                               "templates", "briefs", "REVIEW-SUMMARY.md"), encoding="utf-8") as fh:
            template = fh.read()
        block = template[template.index("<!-- engine-summary"):template.index("-->", template.index("<!-- engine-summary")) + 3]
        body = "## Review summary\n" + block.replace("<sha the verifier cleared>", SHA).replace("verified_at: <sha>", f"verified_at: {SHA}")
        filled = (f"<!-- engine-summary\nticket: DEMO-1\nrounds: 2\nfindings: {{ red: 0, amber: 1, amber_fixed: 1, amber_followup: 0 }}\n"
                  f"lines_non_test: 140\nshared_contract: false\nhigh_risk: false\n"
                  f"codebase: {{ mode: brownfield, existing_files_touched: 1, contract_changed: false }}\n"
                  f"fresh_start: false\ntrust: new\ncost: {{ tokens: 5000 }}\ntriage: auto\nverify: {{ level: V1, verified_at: {SHA}, evidence: \"x\" }}\n-->")
        self.assertEqual(run(fake(pr={"body": body}, comments=[]))[1]["verdict"], "incomplete-summary")
        comments = [{"body": filled, "user": {"login": "engine-bot"}}]
        self.assertEqual(run(fake(pr={"body": body}, comments=comments))[1]["verdict"], "ready")

    def test_boolean_spellings(self) -> None:
        for old, new in (("fresh_start: false", "fresh_start: no"), ("high_risk: false", "high_risk: off"),
                         ("high_risk: false", "high_risk: n"), ("shared_contract: false", "shared_contract: no")):
            body = SUMMARY.replace(old, new)
            self.assertEqual(run(fake(comments=[{"body": body, "user": {"login": "engine-bot"}}]))[1]["verdict"], "ready", new)
        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, "config.yaml")
            for value, code in (("enabled", 2), ("1", 2), ("off", 0)):
                with open(cfg, "w") as fh:
                    fh.write(f"trust:\n  level: proven\nreview:\n  human_review:\n    always: {value}\n    red_found_in_loop: off\n"
                             + INVENTORY)
                body = SUMMARY.replace("red: 0", "red: 1")
                got, _ = self._main(["o/r", "7", SHA, "--config", cfg], fake(comments=[{"body": body, "user": {"login": "engine-bot"}}]))
                self.assertEqual(got, code, value)

    def test_bad_input(self) -> None:
        self.assertEqual(M(["repo", "7", SHA], fake()), 2)
        self.assertEqual(M(["o/r", "x", SHA], fake()), 2)

    def test_api_error_is_exit_2(self) -> None:
        def broken(path):
            raise RuntimeError("gh api: 404")
        code, res = run(broken)
        self.assertEqual((code, res["verdict"]), (2, "error"))


if __name__ == "__main__":
    unittest.main()
