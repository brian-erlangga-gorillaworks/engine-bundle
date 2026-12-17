"""Offline delivery previews with disposable Git histories."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "runner"))
import gwstack_runner as runner

s = runner.shadow
BASE, HEAD = "a" * 40, "b" * 40


class Decisions(unittest.TestCase):
    def setUp(self):
        self.pr = dict(number=1, branch="topic", base="feature", head_sha=HEAD, same_repo=True,
                       draft=False, author="dev", mergeable=True, merge_state="clean", ci="green",
                       files=["search.py"], lines=3, requested=[], teams=False, reviews=[], tickets=["DEMO-1"])
        self.policy = dict(s.review.DEFAULTS, organization="org", published=BASE, never_into=["main"],
                           feature="feature", human_reviewer="lead")
        self.qa = dict(head=HEAD, branch="topic", base_head=BASE, risk="low",
                       approved=True, cases=1, inputs="a" * 64)

    def decide(self, **change):
        return s.assess_pr({**self.pr, **change}, self.policy, [], set(), self.qa)["action"]

    def test_only_proven_current_feature_pr(self):
        self.assertEqual(self.decide(), "would_merge")
        for key, value in (("draft", True), ("ci", "failed"), ("merge_state", "blocked"), ("base_sha", HEAD),
                           ("mergeable", None), ("same_repo", False), ("base", "main"),
                           ("branch", "main"), ("requested", ["lead"]), ("head_sha", BASE)):
            self.assertEqual(self.decide(**{key: value}), "hold", key)
        for key, value in (("base_head", HEAD), ("cases", 0), ("risk", "unknown"), ("approved", False)):
            with patch.dict(self.qa, {key: value}):
                self.assertEqual(self.decide(), "hold", key)
        self.policy["auto_merge"] = False
        self.assertEqual(self.decide(), "hold")

    def test_payments_require_actual_human_merge(self):
        vote = dict(user="Lead", state="APPROVED", commit_id=HEAD)
        for path in ("src/payments/handler.py", "Payments.cs", "billing/invoice.py"):
            self.assertEqual(self.decide(files=[path], reviews=[vote]), "hold")

    def test_risky_needs_one_current_independent_vote(self):
        self.pr["files"] = ["db/migrations/new.sql"]
        self.assertEqual(self.decide(), "would_request_review")
        self.assertEqual(self.decide(requested=["Lead"]), "await_review")
        vote = dict(user="Lead", state="APPROVED", commit_id=HEAD)
        self.assertEqual(self.decide(reviews=[vote]), "would_merge")
        self.assertEqual(self.decide(reviews=[dict(vote, commit_id=BASE)]), "would_request_review")
        self.assertEqual(self.decide(reviews=[vote, dict(vote, state="CHANGES_REQUESTED")]), "hold")
        self.assertEqual(self.decide(reviews=[vote, dict(vote, state="DISMISSED")]), "would_request_review")
        for user in ("", "org", "dev"):
            self.policy["human_reviewer"] = user
            self.assertEqual(self.decide(reviews=[vote]), "hold")

    def test_ci(self):
        def ci(results, count=None):
            return s._ci(dict(total_count=count or len(results), check_runs=[
                dict(status="completed", conclusion=value) for value in results]), dict(total_count=0, statuses=[]))
        self.assertEqual(ci(["success"]), "green")
        for states in ([], ["skipped"], ["success", "failure"], ["neutral"], ["success", "cancelled"]):
            self.assertNotEqual(ci(states), "green")
        self.assertEqual(ci(["success"], 2), "incomplete")

    def test_get_only_and_moving_head(self):
        def response(args):
            self.assertEqual(args[:4], ["gh", "api", "--method", "GET"])
            path = args[4]
            if "/git/ref/" in path:
                return json.dumps({"object": {"sha": next(refs)}})
            if "pulls?" in path:
                return "[]"
            return '{"total_count":0,"check_runs":[],"statuses":[]}'
        with patch.object(s, "origin", return_value="org/demo"), patch.object(s, "_read", side_effect=response):
            refs = iter([HEAD, HEAD])
            self.assertEqual(s.github(".", "feature", "DEMO")["head"], HEAD)
            refs = iter([HEAD, BASE])
            with self.assertRaises(ValueError):
                s.github(".", "feature", "DEMO")

    def test_mapping(self):
        self.assertEqual(s.tickets("M-1 DEMO-1 X-3", {"M-1": "DEMO-1"}, "DEMO"), ["DEMO-1"])
        state = {"DEMO-1": "Todo"}
        def decide(work, accepted=(), held=()):
            return s.reconcile(state, held, work, list(state), accepted)[0]["target"]
        self.assertFalse(decide([]))
        self.assertEqual(decide([], state), "Done")
        self.assertEqual(decide([self.pr]), "In Progress")
        self.assertFalse(decide([self.pr, self.pr]))
        self.assertFalse(decide([self.pr], held=state))


class Checkout(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name)
        self.repo = self.state / "project"
        self.repo.mkdir()
        def git(*args):
            return subprocess.check_output(["git", "-c", "user.name=test", "-c", "user.email=test", *args],
                                           cwd=self.repo, text=True).strip()
        git("init", "-q", "-b", "feature")
        repository = "org/demo"
        git("remote", "add", "origin", f"https://github.com/{repository}.git")
        (self.repo / ".engine").mkdir()
        (self.repo / ".engine/config.yaml").write_text(
            "branch:\n  base: main\n  feature: feature\nflow: sprint\nlinear:\n  project: sample\n  team: DEMO\n")
        git("add", ".")
        git("commit", "-qm", "start")
        self.snap = dict(repository=repository, feature="feature", head=git("rev-parse", "HEAD"),
                         captured_at=s.gwstack.now(), ci="green", prs=[])
        (self.repo / "app.py").write_text("value = 1\n")
        git("add", ".")
        git("commit", "-qm", "DEMO-1 fix")
        self.head = git("rev-parse", "HEAD")
        self.linear = dict(project="sample", projectId="project", captured_at=s.gwstack.now(), issues=[
            dict(projectId="project", id="DEMO-1", status="Todo", labels=[], parentId=None)])
        self.qa = dict(repo=str(self.repo.resolve()), branch="feature", head=self.head, approved=True, cases=1,
                       inputs="a" * 64, risk="low", tickets=["DEMO-1"])
        (self.state / "ship.json").write_text(json.dumps(dict(branch="feature", head=self.head, state="ready")))
        self.receipt = self.state / "qa-delivery.json"

    def plan(self):
        with patch.object(s.proof, "plan", return_value=([], 1, "a" * 64)):
            return s.build(self.repo, self.snap, self.linear, self.state)

    def test_local_actions_and_published_acceptance(self):
        self.assertEqual(self.plan()["local"]["action"], "hold")
        self.receipt.write_text(json.dumps(self.qa))
        self.assertEqual(self.plan()["local"]["action"], "would_push")
        with patch.dict(self.snap, ci="failed"):
            self.assertEqual(self.plan()["local"]["action"], "would_open_draft_pr")
        self.linear["issues"][0]["labels"] = ["high-risk"]
        self.assertEqual(self.plan()["local"]["action"], "would_open_draft_pr")
        self.linear["issues"][0]["labels"] = []
        self.snap["head"] = self.head
        self.assertEqual(self.plan()["linear"][0]["target"], "Done")
        self.snap["ci"] = "failed"
        self.assertFalse(self.plan()["linear"][0]["target"])
        self.snap["ci"] = "green"
        self.receipt.write_text(json.dumps(dict(self.qa, inputs="bad")))
        self.assertFalse(self.plan()["linear"][0]["target"])
        self.receipt.write_text(json.dumps(self.qa))
        (self.repo / "extra").touch()
        self.assertFalse(self.plan()["linear"][0]["target"])

    def test_bad_snapshot(self):
        for obj, key, val in ((self.snap, "repository", "org/other"), (self.snap, "feature", "main"),
                              (self.linear, "project", "other"), (self.linear, "issues", self.linear["issues"] * 2),
                              (self.snap, "captured_at", "2000-01-01T00:00:00Z")):
            with patch.dict(obj, {key: val}), self.assertRaises(ValueError):
                self.plan()

    def test_live_preview_ignores_simulations_and_duplicate_tickets_hold(self):
        fixture = Decisions()
        fixture.setUp()
        self.snap.update(prs=[fixture.pr], simulations={"1": dict(fixture.qa, base_head=self.snap["head"])})
        def preview():
            return s.build(self.repo, self.snap, self.linear, simulations=self.snap["simulations"])["prs"]
        self.assertEqual(self.plan()["prs"][0]["action"], "hold")
        self.assertEqual(preview()[0]["action"], "would_merge")
        self.snap["prs"].append(dict(fixture.pr, number=2))
        self.assertEqual([pr["action"] for pr in preview()], ["hold", "hold"])

    def test_runner_offline_repeat_no_side_effects(self):
        config = self.state / "runner.yaml"
        config.write_text(f"repo: {self.repo.as_posix()}\nstate_dir: {self.state.as_posix()}\n")
        path = self.state / "snapshot.json"
        path.write_text(json.dumps(self.snap))
        def capture():
            return {p: p.read_bytes() for p in self.state.rglob("*") if p.is_file()}
        before, results = capture(), []
        for _ in range(2):
            with patch.object(s, "github", side_effect=AssertionError), contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(runner.main(["shadow", "--config", str(config), "--snapshot", str(path)]), 0)
            results.append(json.loads(out.getvalue()))
        self.assertEqual(results[0], results[1])
        self.assertEqual(before, capture())

    def test_agent_ready_is_not_proof_for_either_provider(self):
        """Run the CLI with real Git history and synthetic, local tracker snapshots."""
        config = self.state / "runner.yaml"
        snapshot = self.state / "github.json"
        tracker = self.state / "linear.json"
        snapshot.write_text(json.dumps(self.snap))
        for provider in ("claude", "codex"):
            config.write_text(f"provider: {provider}\nrepo: {self.repo.as_posix()}\n"
                              f"state_dir: {self.state.as_posix()}\n")
            for labels in (["agent-ready"], ["agent-blocked"]):
                with self.subTest(provider=provider, labels=labels):
                    self.linear["issues"][0]["labels"] = labels
                    tracker.write_text(json.dumps(self.linear))
                    result = subprocess.run([
                        sys.executable, "-B", str(ROOT / "runner/gwstack_runner.py"), "shadow",
                        "--config", str(config), "--snapshot", str(snapshot), "--linear", str(tracker),
                    ], check=True, capture_output=True, text=True, timeout=20)
                    report = json.loads(result.stdout)
                    self.assertEqual(report["source"], "offline rehearsal")
                    self.assertEqual(report["tracker_count"], 1)
                    self.assertEqual(report["local"]["action"], "hold")
                    blocks = report["local"]["blocks"]
                    self.assertIn("missing or stale QA receipt for this checkout and commit", blocks)
                    self.assertIn("confirm active tracker scope", blocks)
                    self.assertFalse(report["linear"])
