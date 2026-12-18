"""Local PR proof and controlled promotion. No credentials, network or model sessions."""
import argparse
import asyncio
import contextlib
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
    def setUp(self):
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
        rep = dict(branch="topic", head=self.head, summary="Verified result", patterns=[])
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


class Adapters(unittest.TestCase):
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
