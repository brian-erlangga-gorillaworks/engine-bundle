"""Local PR proof and controlled promotion. No credentials, network or model sessions."""
import argparse
import asyncio
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "runner"))
import gwstack_runner as r

d = r.delivery
REMOTE = "org/demo"


def git(repo, *args):
    return subprocess.check_output(["git", "-c", "user.name=test", "-c", "user.email=test", *args],
                                   cwd=repo, text=True).strip()


class Verification(unittest.TestCase):
    def setUp(self, ticketed=False):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = self.root / "feature"
        self.topic = self.root / "topic"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "feature")
        with contextlib.redirect_stdout(io.StringIO()):
            r.gwstack.main(["--repo", str(self.repo), "init"])
        eng = self.repo / ".engine"
        path = eng / "config.yaml"
        path.write_text(path.read_text(encoding="utf-8").replace('feature: ""', 'feature: feature')
                        .replace('e2e: ""', 'e2e: "python test.py"'), encoding="utf-8")
        (eng / "golden/golden.yaml").write_text(
            "checks:\n  - check: result\n    kind: flow\n    path: [search]\n    run: python test.py\n")
        if ticketed:
            path.write_text(path.read_text(encoding="utf-8").replace('team: ""', 'team: DEMO')
                            .replace('project: ""', 'project: Trial')
                            .replace('  required_workflows: []', '  landed_workflows:\n    - workflow: ci.yml\n'
                                     '      freshness: integrated\n      jobs: ["test"]\n  required_workflows: []'),
                            encoding="utf-8")
            (eng / "plan.md").write_text("## Milestone 1\n| Id | Linear | Touches |\n| T1 | DEMO-1 | app.py |\n")
            with (eng / "golden/golden.yaml").open("a") as handle:
                handle.write("    accepts_ticket: T1\n")
        (self.repo / "test.py").write_text("import app\nassert app.result == 42\n")
        (self.repo / "app.py").write_text("result = 0\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "base")
        self.base = git(self.repo, "rev-parse", "HEAD")
        git(self.root, "clone", "-q", "--no-hardlinks", str(self.repo), str(self.topic))
        git(self.topic, "checkout", "-qb", "topic")
        (self.topic / "app.py").write_text("result = 42\n")
        git(self.topic, "commit", "-qam", "search")
        self.head = git(self.topic, "rev-parse", "HEAD")
        git(self.repo, "remote", "add", "origin", f"https://github.com/{REMOTE}.git")
        git(self.topic, "remote", "set-url", "origin", f"https://github.com/{REMOTE}.git")
        self.cfg = r.load_config(os.devnull)
        self.cfg.update(provider="codex", repo=str(self.repo), state_dir=str(self.root / "state"),
                        delivery=dict(repository=REMOTE, feature="feature", enabled=True, allow=["merge"]))
        self.args = argparse.Namespace(cmd="verify-pr", config=str(self.root / "config.yaml"), head=self.head,
                                       base_head=self.base, pr=7, checkout=str(self.topic))
        self.path = self.root / "state/qa-pr-7.json"
        self.pr = dict(number=7, branch="topic", base="feature", head_sha=self.head, same_repo=True, updated_at="now",
                       draft=False, author="dev", mergeable=True, merge_state="clean", ci="green",
                       ci_evidence=dict(ready_event=0, workflow_runs={"ci.yml": {"id": 1}}),
                       files=["app.py"], lines=2, requested=[], teams=False, reviews=[], tickets=[])
        self.snap = dict(repository=REMOTE, feature="feature", head=self.base, captured_at=r.gwstack.now(),
                         ci="green", prs=[self.pr])
        self.remote = dict(number=7, state="open", draft=False, mergeable=True, mergeable_state="clean", updated_at="now",
                           requested_reviewers=[], requested_teams=[],
                           base=dict(ref="feature", sha=self.base, repo={"id": 1}),
                           head=dict(ref="topic", sha=self.head, repo={"id": 1}))
        self.calls = []
        self.verdict = "clean"
        self.red = False

    def respond(self, cfg, phase, prompt):
        self.calls.append(phase)
        rep = dict(branch=self.pr["branch"], head=self.head, summary="Verified result", patterns=[])
        if phase == "review":
            self.assertIn("+result = 42", prompt)
            self.assertIn("Runner observations", prompt)
            rep.update(verdict=self.verdict, risk="low", findings=[] if self.verdict == "clean" else
                       [dict(priority="yellow", title="Missing assertion", evidence="Expected check is absent")])
        else:
            rep.update(spell="sweep", outcome="done", golden={"pass": 1, "total": 1},
                       e2e_passed=True, sweep_clean=not self.red, open_bugs=int(self.red), pipeline_eval=None)
        return rep, {"turns": 1}

    def api(self, remote, path, method="GET", data=None):
        self.assertEqual(remote, REMOTE)
        if path.startswith("git/ref/"):
            return dict(ref="refs/heads/feature", object={"sha": self.base})
        if path.startswith("branches/"):
            return dict(strict=True, contexts=["tests"])
        if path.startswith("commits/"):
            return dict(sha="f" * 40, parents=[{"sha": self.base}])
        if path.endswith("/merge"):
            self.assertEqual((method, data), ("PUT", {"sha": self.head, "merge_method": "squash"}))
            return dict(merged=True, sha="f" * 40)
        self.assertEqual(path, "pulls/7")
        return self.remote

    def verify(self):
        with patch.object(r, "check_config", return_value=[]), patch.object(d, "api", side_effect=self.api), \
                patch.object(r.codex, "invoke", side_effect=self.respond), \
                patch.object(r.codex, "verification_prefix", return_value=[]):
            return asyncio.run(r.verify_pr(self.cfg, self.args))

    def action(self):
        return r.shadow.build(str(self.repo), self.snap, state=self.cfg["state_dir"], live=True)["prs"][0]["action"]

    def test_real_commands_then_fresh_review_then_pinned_merge(self):
        self.assertEqual(self.action(), "hold")
        self.assertEqual(self.verify()["checks"], 2)
        self.assertEqual(self.calls, ["review", "sweep"])
        self.assertEqual(self.action(), "would_merge")
        args = argparse.Namespace(**{**vars(self.args), "cmd": "deliver"}, ticket=None, to=None,
                                  action="merge", apply=False)
        with patch.object(r.shadow, "github", return_value=self.snap), patch.object(d, "api", side_effect=self.api) as api, \
                patch.object(r.shadow.pr_ci, "evidence", return_value=("green", self.pr["ci_evidence"])):
            preview = d.execute(self.cfg, args, None, r.paused, r.atomic_json)
            self.assertEqual(preview["status"], "preview")
            api.assert_not_called()
            args.apply = True
            with self.assertRaisesRegex(r.ship.Stop, "--ready-event"):
                d.execute(self.cfg, args, None, r.paused, r.atomic_json)
            args.ready_event = 1
            with self.assertRaisesRegex(r.ship.Stop, "Ready evidence"):
                d.execute(self.cfg, args, None, r.paused, r.atomic_json)
            api.assert_not_called()
            args.ready_event = preview["ci_evidence"]["ready_event"]
            self.assertEqual(d.execute(self.cfg, args, None, r.paused, r.atomic_json)["status"], "confirmed")
            self.assertEqual(api.call_args_list[-2].args[2], "PUT")
            self.assertEqual(api.call_args.args[1], "commits/" + "f" * 40)
            row = json.loads((self.repo / ".engine/review/outcomes.jsonl").read_text(encoding="utf-8"))
            self.assertEqual((row["kind"], row["ref"], row["tier"]), ("merged", "#7", "low"))
        with patch.dict(self.snap, head="a" * 40):
            self.assertEqual(self.action(), "hold")
        with patch.dict(self.pr, head_sha="b" * 40):
            self.assertEqual(self.action(), "hold")
        (self.topic / "app.py").write_text("result = 99\n")
        self.assertEqual(self.action(), "hold")

    def test_review_summary_rejected_round_exact_preview_and_readback(self):
        self.verdict = "changes"
        with self.assertRaises(r.ship.Stop):
            self.verify()
        args = argparse.Namespace(**vars(self.args))
        args.cmd, args.action, args.apply = "deliver", "review-summary", False
        posted = []
        def github(remote, path, method="GET", data=None):
            if method == "POST":
                self.assertEqual(path, "issues/7/comments")
                posted.append(data["body"])
                return dict(id=81)
            if path == "issues/comments/81":
                return dict(body=posted[-1], html_url=f"https://github.com/{REMOTE}/pull/7#issuecomment-81")
            return self.api(remote, path, method, data)
        with patch.object(d, "api", side_effect=github):
            run = lambda: d.execute(self.cfg, args, None, lambda _: False, r.atomic_json)
            preview = run()
            self.assertIn("🟡 1 required fixes", preview["body"])
            self.assertFalse(posted)
            args.apply = True
            with self.assertRaises(r.ship.Stop):
                run()
            self.cfg["delivery"]["allow"].append("review-summary")
            with self.assertRaises(r.ship.Stop):
                run()
            args.summary_digest = preview["summary_digest"]
            self.assertEqual(run()["status"], "confirmed")
            self.assertEqual(run()["id"], 81)
            self.assertEqual(posted, [preview["body"]])
            self.remote["head"]["sha"] = "f" * 40
            with self.assertRaises(r.ship.Stop):
                run()

    def test_review_rejection_invalidates_past_pass(self):
        self.verify()
        self.verdict = "changes"
        with self.assertRaisesRegex(r.ship.Stop, "reviewer"):
            self.verify()
        self.assertEqual(self.action(), "hold")
        self.assertEqual(self.calls, ["review", "sweep", "review"])

    def test_red_sweep_still_blocks_after_review(self):
        self.red = True
        with self.assertRaisesRegex(r.ship.Stop, "sweep failed"):
            self.verify()
        self.assertEqual(self.calls, ["review", "sweep"])
        self.assertFalse(json.loads(self.path.read_text())["approved"])

    def test_changed_base_or_paused_no_sessions(self):
        with patch.dict(self.remote["base"], sha=self.head), self.assertRaises(r.ship.Stop):
            self.verify()
        with patch.object(r, "paused", return_value=True), self.assertRaises(r.ship.Stop):
            self.verify()
        self.assertFalse(self.calls)

    def test_default_denies_writes(self):
        self.args.cmd, self.args.action, self.args.apply = "deliver", "merge", True
        with patch.dict(self.cfg["delivery"], enabled=False), self.assertRaises(r.ship.Stop):
            d.scope(self.cfg, self.args)
        with patch.dict(self.cfg["delivery"], allow=["push"]), self.assertRaises(r.ship.Stop):
            d.scope(self.cfg, self.args)

    def test_push_and_draft_on_disposable_local_remote(self):
        bare = self.root / "remote.git"
        git(self.root, "clone", "-q", "--bare", str(self.repo), str(bare))
        git(self.repo, "remote", "set-url", "origin", str(bare))
        (self.repo / "app.py").write_text("result = 42\n")
        git(self.repo, "commit", "-qam", "candidate")
        self.args.head = git(self.repo, "rev-parse", "HEAD")
        self.args.action = "draft"
        def check(remote, branch, expected):
            self.assertEqual(git(bare, "rev-parse", "refs/heads/" + branch), expected)
        draft = dict(draft=True, number=2, base={"ref": "feature"}, head={"sha": self.args.head})
        with patch.object(d.shadow, "origin", return_value=REMOTE), patch.object(d, "check_ref", side_effect=check), \
                patch.object(d, "api", return_value=draft) as api:
            result = d.publish(self.cfg, self.args, REMOTE, "feature", "DEMO-1")
            self.assertEqual(result["pr"], 2)
            self.assertTrue(api.call_args.args[3]["draft"])
            check(REMOTE, "feature", self.base)
            check(REMOTE, result["branch"], self.args.head)
            self.args.action = "push"
            d.publish(self.cfg, self.args, REMOTE, "feature", "")
            check(REMOTE, "feature", self.args.head)
            api.assert_called_once()



class TicketLifecycle(unittest.TestCase):
    """Real Git and checks with simulated operator, model, GitHub and Linear responses."""

    def setUp(self):
        self.v = v = Verification()
        self.addCleanup(v.doCleanups)
        v.setUp(ticketed=True)
        self.cfg = v.cfg
        key = "DEMO-1"
        self.cfg["codex"]["ticket_checks"] = {"T1": ["checks.1"]}
        self.cfg["delivery"].update(autonomous=True, allow=["merge", "move", "ticket-pr"],
            publish_tickets=True, tickets=[key], linear_project_id="proj", linear_team="DEMO",
            linear_project="Trial", linear_completion={"issues": [key]})
        branch = d.ticket_branch("feature", key)
        git(v.topic, "branch", "-m", branch)
        v.remote["head"]["ref"] = branch
        v.pr.update(branch=branch, tickets=[key], base_sha=v.base)
        self.receipt_path = d.ticket_receipt(self.cfg, REMOTE, "feature", key)
        self.publication = dict(status="confirmed", branch=branch, head=v.head, base=v.base, pr=7)
        self.journal = v.path.parent / "last-delivery.json"
        self.args = argparse.Namespace(cmd="autodeliver", config=v.args.config, apply=True)
        self.merges = []
        self.writes = []
        self.lost = False
        self.landed_ci = "failure"
        page = dict(nodes=[], pageInfo={"hasNextPage": False})
        self.done = dict(name="Done", id="done", type="completed")
        self.issue = dict(id="id", identifier=key, updatedAt="v1", assignee=None, archivedAt=None, project={"id": "proj"},
            state=dict(name="In Review", type="started"), labels=page, children=page, parent=None,
            inverseRelations=page, team=dict(key="DEMO", states=dict(page, nodes=[self.done])))

    def query(self, doc, data):
        from copy import deepcopy
        import gwstack_progress as progress
        if doc in (progress.READ, d.ISSUE_QUERY):
            self.assertEqual(data["id"], "DEMO-1")
            return dict(issue=deepcopy(self.issue))
        self.assertEqual(doc, progress.UPDATE)
        self.assertEqual(data, dict(id="id", input={"stateId": "done"}))
        self.writes.append(data)
        self.issue.update(state=self.done, updatedAt="v2")
        if self.lost:
            raise TimeoutError("lost after apply")
        return dict(issueUpdate=dict(success=True, issue=dict(id="id")))

    def api(self, remote, path, method="GET", data=None):
        self.assertEqual(remote, REMOTE)
        v = self.v
        if method == "PUT":
            self.assertEqual(path, "pulls/7/merge")
            self.assertEqual(data, {"sha": v.head, "merge_method": "squash"})
            self.assertFalse(self.merges)
            git(v.repo, "fetch", "-q", "--no-tags", str(v.topic), v.head)
            tree = git(v.repo, "rev-parse", v.head + "^{tree}")
            head = git(v.repo, "commit-tree", tree, "-p", v.base, "-m", "DEMO-1 result")
            self.merges.append(head)
            return dict(merged=True, sha=head)
        self.assertEqual(method, "GET")
        if not self.merges:
            return v.api(remote, path, method, data)
        head, = self.merges
        if path == "commits/" + head:
            return dict(sha=head, parents=[dict(sha=v.base)])
        if path.startswith("git/ref/"):
            return dict(ref="refs/heads/feature", object=dict(sha=head))
        if path == f"actions/runs?event=push&head_sha={head}&per_page=100":
            origin = dict(full_name=REMOTE)
            run = dict(id=13, run_attempt=1, path=".github/workflows/ci.yml", event="push", head_branch="feature",
                       head_sha=head, repository=origin, head_repository=origin, status="completed",
                       conclusion=self.landed_ci, created_at="2026-01-01T00:00:00Z")
            return dict(total_count=1, workflow_runs=[run])
        if path == "actions/runs/13/attempts/1/jobs?per_page=100":
            return dict(total_count=1, jobs=[dict(id=100, run_id=13, run_attempt=1, head_sha=head,
                        name="test", status="completed", conclusion="success")])
        if path == f"commits/{head}/check-runs?per_page=100":
            return dict(total_count=1, check_runs=[dict(head_sha=head, status="completed", conclusion="success")])
        if path == f"commits/{head}/status?per_page=100":
            return dict(sha=head, total_count=0, statuses=[])
        self.fail(path)

    def run_pass(self):
        self.v.snap["captured_at"] = r.gwstack.now()
        with patch.object(r.shadow, "github", return_value=self.v.snap), patch.object(d, "api", side_effect=self.api), \
                patch.object(r.shadow.pr_ci, "evidence", return_value=("green", self.v.pr["ci_evidence"])):
            return d.autodeliver(self.cfg, self.args, self.query, lambda _: False, r.atomic_json)

    def engine_policy(self):
        spec = [dict(workflow="ci.yml", freshness="integrated", jobs=["test"])]
        path = self.v.root.resolve() / "operator.json"
        path.write_text(json.dumps(dict(repository=REMOTE, feature="feature",
            ci=dict(required_workflows=spec, landed_workflows=spec))))
        self.cfg["delivery"]["engine_ci"] = dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        return path

    def test_engine_policy_is_external_scoped_and_additive(self):
        path = self.engine_policy()
        rule = self.cfg["delivery"]
        project = r.gwstack.load_config(self.v.repo)
        def resolve():
            return d.delivery_project(self.cfg, project, REMOTE, "feature")
        self.assertTrue(resolve()["ci"]["required_workflows"])
        with patch.object(d, "required_checks", side_effect=AssertionError("unexpected protection API")), \
                patch.object(d, "api", side_effect=self.api):
            report = d.delivery_preflight(self.cfg, lambda _: False)
        self.assertEqual(report["protection"]["origin"], "engine")
        self.assertEqual(report["holds"], [])
        for change in ({"publish_tickets": False}, {"allow": ["merge", "push"]},
                       {"feature": "other"}, {"repository": "another/repo"}):
            with patch.dict(rule, change), self.assertRaises(r.ship.Stop):
                resolve()
        with patch.dict(self.cfg, desk={"slot": "primary"}), self.assertRaises(r.ship.Stop):
            resolve()
        with patch.dict(project["ci"], required_workflows=[dict(workflow="extra.yml")]), self.assertRaises(r.ship.Stop):
            resolve()
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaisesRegex(r.ship.Stop, "inventory changed"):
            resolve()

    def test_unexpected_landed_tree_blocks_closure_and_retry(self):
        v = self.v
        self.engine_policy()
        v.verify()
        r.atomic_json(self.receipt_path, self.publication)
        v.remote["merge_commit_sha"] = "d"*40
        v.pr["ci_evidence"]["workflow_runs"]["ci.yml"].update(merge="d"*40, attempt=1, jobs={"test": 1})
        original = self.api

        def drift(remote, path, method="GET", data=None):
            if path == "git/commits/" + v.head:
                return dict(sha=v.head, tree=dict(sha="a"*40), parents=[dict(sha=v.base)])
            if path == "pulls/7/reviews?per_page=100":
                return []
            if method == "PUT":
                self.assertEqual(json.loads(self.journal.read_text())["status"], "unconfirmed")
            result = original(remote, path, method, data)
            if path.startswith("commits/"):
                result.update(commit=dict(tree=dict(sha="b"*40)))
            return result

        self.api = drift
        with self.assertRaisesRegex(r.ship.Stop, "Squash tree changed"):
            self.run_pass()
        with self.assertRaisesRegex(r.ship.Stop, "unconfirmed"):
            self.run_pass()
        self.assertEqual(len(self.merges), 1)
        self.assertFalse(self.writes)

    def test_engine_automerge_rechecks_reviews_ci_tree_and_feature(self):
        v = self.v
        self.engine_policy()
        self.assertEqual(v.verify()["checks"], 2)
        r.atomic_json(self.receipt_path, self.publication)
        merge = "d"*40
        tree = git(v.topic, "rev-parse", "HEAD^{tree}")
        v.remote.update(merge_commit_sha=merge, commits=1)
        run = dict(id=123, attempt=1, jobs={"test": 42}, merge=merge)
        v.pr["ci_evidence"]["workflow_runs"]["ci.yml"] = run
        original = self.api
        reviews = []

        def operator(remote, path, method="GET", data=None):
            self.assertFalse(path.startswith(("branches/", "rules/")))
            if path == "git/commits/" + v.head:
                return dict(sha=v.head, tree=dict(sha=tree), parents=[dict(sha=v.base)])
            if path == "pulls/7/reviews?per_page=100":
                return list(reviews)
            result = original(remote, path, method, data)
            if path.startswith("commits/"):
                result.update(commit=dict(tree=dict(sha=tree)))
            return result

        self.api = operator
        expected = dict(pr=7, head=v.head, base=v.base)
        self.args.publications = {"DEMO-1": expected}
        self.args.landings = {}
        for drift in (dict(pr=8), dict(head="a"*40), dict(base="b"*40)):
            with patch.dict(expected, drift):
                self.assertEqual(self.run_pass()["status"], "idle")
        self.assertFalse(self.merges)
        with patch.dict(run, merge="e"*40), self.assertRaisesRegex(r.ship.Stop, "integrated checks"):
            self.run_pass()
        self.assertFalse(self.merges)
        self.assertFalse(self.journal.exists())
        reviews.append(dict(user=dict(login="lead"), state="CHANGES_REQUESTED", commit_id=v.head))
        with self.assertRaisesRegex(r.ship.Stop, "Reviews changed"):
            self.run_pass()
        self.assertFalse(self.merges)
        self.assertFalse(self.journal.exists())
        reviews.clear()
        result = self.run_pass()
        self.assertEqual(result["status"], "confirmed")
        self.assertEqual(self.merges, [result["merged"]])
        self.assertFalse(self.writes)
        # A historical ticket mention and fresh QA alone do not prove this window landed.
        head = result["merged"]
        git(v.repo, "merge", "--ff-only", head)
        v.snap.update(head=head, prs=[])
        proof = r.proof.run(self.cfg, "feature", head, r.proof.plan(v.repo)[2])
        qa = d.host_receipt(self.cfg, dict(verification=proof, branch="feature", head=head,
                                         verdict="clean", risk="low", outcome="done"))
        r.atomic_json(v.path.parent / "qa-delivery.json", qa)
        r.atomic_json(v.path.parent / "ship.json", dict(state="ready", branch="feature", head=head))
        self.landed_ci = "success"
        self.assertEqual(self.run_pass()["status"], "idle")
        landing = self.args.landings["DEMO-1"] = dict(**expected, merged=head)
        for drift in (dict(pr=8), dict(head="a"*40), dict(merged=v.base)):
            with patch.dict(landing, drift), self.assertRaisesRegex(ValueError, "Landed ticket"):
                self.run_pass()
        self.assertFalse(self.writes)
        result = self.run_pass()
        self.assertEqual((result["action"],result["ticket"],result["status"]), ("move","DEMO-1","confirmed"))
        self.assertEqual(self.issue["state"]["name"], "Done")
        self.assertEqual(self.run_pass()["status"], "idle")
        self.assertEqual(len(self.writes), 1)

    def test_verified_ticket_to_merge_then_landed_checks_and_lost_update(self):
        v = self.v
        self.assertEqual(v.verify()["checks"], 2)
        for changes in [dict(status="unconfirmed"), dict(pr=8), dict(branch="other"),
                        dict(head="a"*40), dict(base="b"*40)]:
            r.atomic_json(self.receipt_path, dict(self.publication, **changes))
            self.assertEqual(self.run_pass()["status"], "idle")
        r.atomic_json(self.receipt_path, self.publication)
        for changes in [dict(ci="red"), dict(draft=True), dict(tickets=["DEMO-2"]), dict(merge_state="blocked")]:
            with patch.dict(v.pr, changes):
                self.assertEqual(self.run_pass()["status"], "idle")
        rel = dict(type="blocks", issue=dict(identifier="DEMO-77", state={"type": "canceled"}))
        for changes in (dict(assignee={"id": "owner"}), dict(parent=dict(identifier="DEMO-3")),
                        dict(inverseRelations=dict(self.issue["inverseRelations"], nodes=[rel]))):
            with patch.dict(self.issue, changes):
                self.assertEqual(self.run_pass()["status"], "idle")
        self.assertFalse(self.merges)
        self.assertFalse(self.writes)
        self.assertEqual(self.run_pass()["status"], "confirmed")
        head, = self.merges
        git(v.repo, "merge", "--ff-only", head)
        v.snap.update(head=head, prs=[])
        self.assertEqual(self.run_pass()["status"], "idle")
        fingerprint = r.proof.plan(v.repo)[2]
        proof = r.proof.run(self.cfg, "feature", head, fingerprint)
        qa = d.host_receipt(self.cfg, dict(verification=proof, branch="feature", head=head,
                                         verdict="clean", risk="low", outcome="done"))
        r.atomic_json(v.path.parent / "qa-delivery.json", qa)
        r.atomic_json(v.path.parent / "ship.json", dict(state="ready", branch="feature", head=head))
        with self.assertRaisesRegex(ValueError, "Landed workflow"):
            self.run_pass()
        self.assertFalse(self.writes)
        self.landed_ci = "success"
        with patch.object(r.shadow.pr_ci, "landed_ci", side_effect=[{"attempt": 1}, {"attempt": 2}]), \
                self.assertRaisesRegex(ValueError, "Landed CI changed"):
            self.run_pass()
        self.assertFalse(self.writes)
        self.lost = True
        with self.assertRaises(TimeoutError):
            self.run_pass()
        self.assertEqual(json.loads(self.journal.read_text())["status"], "unconfirmed")
        with self.assertRaisesRegex(r.ship.Stop, "unconfirmed"):
            self.run_pass()
        self.assertEqual(len(self.writes), 1)
        self.assertEqual(self.issue["state"]["name"], "Done")


class Adapters(unittest.TestCase):
    def test_confirmation_tracks_original_landing_beyond_recent_history(self):
        from gwstack_progress import confirmed_landings
        repo = self.enterContext(tempfile.TemporaryDirectory())
        git(repo, "init", "-q", "-b", "work")
        git(repo, "commit", "-qm", "baseline", "--allow-empty")
        base = git(repo, "rev-parse", "HEAD")
        git(repo, "commit", "-qm", "DEMO-3 landed", "--allow-empty")
        merged = git(repo, "rev-parse", "HEAD")
        # One unrelated ticket appears in every later subject. It cannot take
        # credit for the earlier squash even with a matching project prefix.
        commits = [f"commit refs/heads/test\ncommitter Unit <fixture> 1736000000 +0000\n"
                   "data 10\nWH-4 later\n" + ("" if i else f"from {merged}\n") + "\n" for i in range(105)]
        subprocess.run(["git", "fast-import", "--quiet"], cwd=repo,
                       input="".join(commits).encode(), check=True, capture_output=True)
        tip = git(repo, "rev-parse", "test")
        self.assertNotIn("DEMO-3", git(repo, "log", "-100", "--format=%s", tip))
        published = {"DEMO-3": dict(pr=7, head="a"*40, base=base),
                     "DEMO-4": dict(pr=8, head="b"*40, base=base)}
        landed = {"DEMO-3": dict(**published["DEMO-3"], merged=merged)}
        self.assertEqual(confirmed_landings(repo, tip, "DEMO", published, landed), {"DEMO-3"})
        wrong = {"DEMO-4": dict(**published["DEMO-4"], merged=merged)}
        self.assertFalse(confirmed_landings(repo, tip, "DEMO", published, wrong))

    def test_ci_drift_and_wrong_squash_parent_never_confirm(self):
        args = argparse.Namespace(action="merge", pr=1, head="a"*40, base_head="b"*40)
        decision = dict(ci_evidence={"ready_event": 7}, updated_at="now")
        pr = dict(draft=False, mergeable=True, mergeable_state="clean", requested_teams=[],
                  requested_reviewers=[], updated_at="now")
        strict = dict(strict=True, contexts=["tests"])
        with patch.object(d, "current_pr", return_value=pr), patch.object(d, "api", return_value=strict) as api, \
                patch.object(r.shadow.pr_ci, "evidence", return_value=("green", {"ready_event": 8})) as check:
            with self.assertRaisesRegex(r.ship.Stop, "CI or Ready"):
                d.route(REMOTE, "feature", args, decision, {})
            api.assert_called_once()
            check.return_value = ("green", decision["ci_evidence"])
            api.side_effect = [strict, dict(merged=True, sha="f"*40), dict(sha="f"*40, parents=[{"sha": "d"*40}])]
            with self.assertRaisesRegex(r.ship.Stop, "Squash parent"):
                d.route(REMOTE, "feature", args, decision, {})

    def test_owner_flow_cannot_be_completed_by_delivery(self):
        self.cfg = {"delivery": {}}
        self.cfg["delivery"].update(linear_project_id="p", linear_project="demo",
                                    linear_team="DEMO", flow_issues=["DEMO-1"])
        project = dict(linear=dict(project="demo", team="DEMO"))
        issue = dict(labels={"nodes": []}, children={"nodes": []}, state={"name": "Todo"})
        with patch.object(d, "read_issue", return_value=issue):
            def read(action, to=""):
                args = argparse.Namespace(action=action, to=to)
                result, _ = d.tracker(self.cfg, args, project, ["DEMO-1"], None)
                return result["issues"][0]["labels"]
            for state in ("In Review", "Done"):
                with self.assertRaisesRegex(r.ship.Stop, "owner action"):
                    read("move", state)
            self.assertEqual(read("move", "In Progress"), [])
            self.assertEqual(read("draft"), [])
            for action in ("merge", "push", None):
                self.assertIn("blocked", read(action))
            self.cfg["delivery"]["flow_issues"] = []
            self.assertEqual(read("move", "Done"), [])

    def test_move_only_exact_active_state(self):
        page = {"hasNextPage": False}
        issue = dict(identifier="DEMO-1", id="i", updatedAt="then", archivedAt=None, project={"id": "p"},
                     labels=dict(pageInfo=page, nodes=[]), children={"nodes": []}, state={"name": "Todo"},
                     team=dict(key="DEMO", states=dict(pageInfo=page, nodes=[dict(name="In Progress", id="s")])))
        query = Mock(side_effect=[{"issue": dict(issue, updatedAt="now")}])
        with self.assertRaises(r.ship.Stop):
            d.move(query, issue, "In Progress")
        self.assertEqual(query.call_count, 1)
        query = Mock(side_effect=[{"issue": issue}, {"issueUpdate": dict(success=True,
            issue=dict(identifier="DEMO-1", state={"name": "In Progress"}))}])
        d.move(query, issue, "In Progress")
        query.assert_called_with(d.MOVE, {"id": "i", "state": "s"})

    def test_routing_and_strict_merge_protection(self):
        args = argparse.Namespace(action="merge", pr=1, head="a"*40)
        with patch.object(d, "api", return_value={"strict": False}) as api, self.assertRaises(r.ship.Stop):
            d.route(REMOTE, "feature", args, {})
        self.assertEqual(api.call_count, 1)
        args.action = "request-review"
        p = dict(draft=False, mergeable=True, requested_teams=[], requested_reviewers=[], updated_at="now")
        with patch.object(d, "current_pr", return_value=p), \
                patch.object(d, "api", return_value=dict(requested_reviewers=[dict(login="lead")])) as api:
            d.route(REMOTE, "feature", args, dict(reviewer="lead", updated_at="now"))
            api.assert_called_once_with(REMOTE, "pulls/1/requested_reviewers", "POST", {"reviewers": ["lead"]})


class DeliveryReadiness(unittest.TestCase):
    def test_only_strict_active_rulesets_can_replace_missing_classic_protection(self):
        missing = subprocess.CalledProcessError(1, "gh", stderr="Not Found (HTTP 404)")
        params = dict(strict_required_status_checks_policy=True, required_status_checks=[dict(context="guard")])
        rule = dict(type="required_status_checks", parameters=params)
        with patch.object(d, "api", side_effect=[missing, [rule]]) as api:
            self.assertEqual(d.required_checks(REMOTE, "feature/test"), dict(origin="ruleset", checks=["guard"]))
            api.assert_called_with(REMOTE, "rules/branches/feature%2Ftest?per_page=100")
        for rows in ([], [rule]*100, [dict(rule, type="pull_request")],
                     [dict(rule, parameters=dict(params, strict_required_status_checks_policy=False))],
                     [dict(rule, parameters=dict(params, required_status_checks=[]))]):
            with patch.object(d, "api", side_effect=[missing, rows]), self.assertRaises(r.ship.Stop):
                d.required_checks(REMOTE, "feature")
        denied = subprocess.CalledProcessError(1, "gh", stderr="HTTP 403")
        with patch.object(d, "api", side_effect=denied) as api, self.assertRaises(subprocess.CalledProcessError):
            d.required_checks(REMOTE, "feature")
        self.assertEqual(api.call_count, 1)

    def test_preflight_and_completion_reject_unexecutable_scopes(self):
        project = dict(linear=dict(team="DEMO", project="Example"))
        rule = dict(linear_team="DEMO", linear_project="Example", linear_project_id="project-id",
                    publish_tickets=True, tickets=["DEMO-1"])
        for value in [True, {}, dict(issues=["DEMO-2"]), dict(issues=["DEMO-1", "DEMO-1"]),
                      dict(issues=["DEMO-1"], parents={"DEMO-2": ["DEMO-1"], "DEMO-3": ["DEMO-1"]}),
                      dict(issues=["DEMO-1"], parents={"DEMO-2": ["DEMO-3"]})]:
            with self.subTest(value=value), self.assertRaises(d.ship.Stop):
                d.completion_scope(dict(rule, linear_completion=value), project)
        rule.update(linear_completion=dict(issues=["DEMO-1"], parents={"DEMO-2": ["DEMO-1"]}))
        self.assertEqual(d.completion_scope(rule, project)[2], ["DEMO-1"])
        with self.assertRaises(d.ship.Stop):
            d.completion_scope(dict(rule, tickets=["DEMO-1", "DEMO-1"],
                                    linear_completion=dict(issues=["DEMO-1", "DEMO-2"])), project)

    def test_preflight_collects_independent_holds_without_writes(self):
        policy = dict(repository=REMOTE, feature="feature")
        cfg = dict(repo=".", delivery=policy, base_branch="main", protected_branches=[])
        ref = dict(ref="refs/heads/feature", object=dict(sha="a"*40))
        project = dict(branch=dict(feature="feature"))
        with patch.object(d.gwstack, "load_config", return_value=project), \
                patch.object(d.shadow, "origin", return_value=REMOTE), \
                patch.object(d.ship, "feature", return_value=("feature", "b"*40)) as feature, \
                patch.object(d.ship, "pin"), \
                patch.object(d, "api", side_effect=[dict(strict=False), ref, dict(strict=True, contexts=["guard"]), ref]) as api:
            result = d.delivery_preflight(cfg, lambda cfg: True)
            self.assertEqual(result["status"], "held")
            self.assertEqual(set(result["holds"]), {"owner_pause_or_stop", "strict_branch_checks", "delivery_policy",
                "delivery_actions", "ticket_scope", "required_workflows", "landed_workflows", "checkout_mismatch",
                "linear_completion_scope"})
            project["linear"] = dict(team="DEMO", project="Example")
            policy.update(enabled=True, autonomous=True, publish_tickets=True,
                          linear_team="DEMO", linear_project="Example", linear_project_id="example",
                          linear_completion=dict(issues=["DEMO-1"]),
                          allow=["ticket-pr", "merge", "move"], tickets=["DEMO-1"])
            spec = [dict(workflow="checks.yml", freshness="integrated", jobs=["guard"])]
            project["ci"] = dict(required_workflows=spec, landed_workflows=spec)
            feature.return_value = ("feature", "a"*40)
            cfg["codex"] = dict(ticket_checks={"T1": ["guard"]})
            with patch.object(d.shadow, "git", return_value=(
                    "## Milestone 1\n| Id | Linear | Touches |\n| T1 | DEMO-1 | service.py |\n")):
                clear = d.delivery_preflight(cfg, lambda cfg: False)
            self.assertEqual(clear["plan_ids"], {"DEMO-1": "T1"})
            self.assertTrue(clear["read_only"])
            self.assertEqual(clear["status"], "prerequisites_present")
            self.assertTrue(all(len(call.args) == 2 and not call.kwargs for call in api.call_args_list))
