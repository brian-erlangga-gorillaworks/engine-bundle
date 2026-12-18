"""One-pass delivery against a disposable checkout and fake services only."""
import argparse
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
import gwstack_runner as runner

d = runner.delivery


class AutomaticDelivery(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(["git", "-c", "user.name=test", "-c", "user.email=test", *args],
                                       cwd=self.repo, text=True).strip()

    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.repo = root / "project"
        (self.repo / ".engine").mkdir(parents=True)
        (self.repo / ".engine/config.yaml").write_text(
            "branch:\n  base: main\n  feature: feature\nflow: sprint\nreview:\n  human_reviewer: lead\n")
        self.git("init", "-q", "-b", "feature")
        self.git("add", ".")
        self.git("commit", "-qm", "base")
        repository = "org/demo"
        self.git("remote", "add", "origin", f"https://github.com/{repository}.git")
        self.rule = dict(repository=repository, feature="feature", enabled=True, autonomous=True,
                         allow=["merge", "push", "request-review", "move", "draft"], reviewer="lead")
        self.cfg = dict(provider="codex", repo=str(self.repo), state_dir=str(root), base_branch="main",
                        protected_branches=["main"], delivery=self.rule)
        self.args = argparse.Namespace(cmd="autodeliver", config=str(root / "runner.yaml"), apply=True)
        self.pr = dict(number=7, branch="topic", base="feature", head_sha="a"*40, same_repo=True,
                       draft=False, author="dev", mergeable=True, merge_state="clean", ci="green",
                       ci_evidence=dict(ready_event=0, workflow_runs={"ci.yml": {"id": 1}}),
                       files=["app.py"], lines=2, requested=[], teams=False, reviews=[], tickets=[], updated_at="now")
        self.snap = dict(repository="org/demo", feature="feature", head=self.git("rev-parse", "HEAD"),
                         captured_at=d.gwstack.now(), ci="green", prs=[self.pr])
        self.qa = dict(approved=True, branch="topic", head=self.pr["head_sha"], base_head=self.snap["head"],
                       inputs="a"*64, cases=1, risk="low")
        self.github = stack.enter_context(patch.object(d.shadow, "github", return_value=self.snap))
        self.receipt = stack.enter_context(patch.object(d.shadow, "pr_receipt", return_value=self.qa))
        self.publish = stack.enter_context(patch.object(d, "publish", return_value={"branch": "feature"}))
        self.route = stack.enter_context(patch.object(d, "route", return_value={"merged": "d"*40}))
        stack.enter_context(patch.object(d, "api", side_effect=AssertionError))
        self.save, self.query = Mock(), Mock(side_effect=AssertionError)
        self.paused = Mock(return_value=False)

    def run_once(self):
        return d.autodeliver(self.cfg, self.args, self.query, self.paused, self.save)

    def test_cli_defaults_to_preview_without_permissions(self):
        self.rule.update(enabled=False, autonomous=False, allow=[])
        with patch.object(runner, "load_config", return_value=self.cfg), \
                patch.object(runner, "project_lock", return_value=contextlib.nullcontext()), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(runner.main(["autodeliver", "--config", self.args.config]), 0)
        self.assertEqual(json.loads(out.getvalue())["status"], "preview")
        self.assertEqual(self.github.call_count, 2)
        self.route.assert_not_called()
        self.publish.assert_not_called()

    def test_explicit_opt_in_and_no_blind_retry(self):
        for setting in [dict(autonomous=False), dict(autonomous="true"), dict(enabled=False),
                        dict(allow=["move"]), dict(feature="main")]:
            with patch.dict(self.rule, setting), self.assertRaises(d.ship.Stop):
                self.run_once()
        self.paused.return_value = True
        with self.assertRaises(d.ship.Stop):
            self.run_once()
        self.paused.return_value = False
        (Path(self.cfg["state_dir"]) / "last-delivery.json").write_text('{"status":"unconfirmed"}')
        with self.assertRaises(d.ship.Stop):
            self.run_once()
        self.github.assert_not_called()
        self.save.assert_not_called()

    def test_first_eligible_only_and_report_other_candidates(self):
        self.snap["prs"].extend([dict(self.pr, number=5), dict(self.pr, number=1, ci="failed"),
                                 dict(self.pr, number=2, files=["db/migrations/new.sql"])])
        result = self.run_once()
        self.assertEqual((result["status"], result["action"], result["pr"]), ("confirmed", "merge", 5))
        self.assertEqual([item["action"] for item in result["decisions"]],
                         ["hold", "human_review", "would_merge", "would_merge"])
        self.route.assert_called_once()
        self.assertEqual(self.route.call_args.args[2].pr, 5)
        self.publish.assert_not_called()
        self.query.assert_not_called()
        self.assertEqual([call.args[1]["status"] for call in self.save.call_args_list], ["unconfirmed", "confirmed"])

    def test_never_merge_after_risk_change_even_with_current_approval(self):
        self.pr["reviews"] = [dict(state="APPROVED", user="lead", commit_id=self.qa["head"])]
        self.receipt.side_effect = [self.qa, dict(self.qa, risk="risky")]
        with self.assertRaisesRegex(d.ship.Stop, "low-risk"):
            self.run_once()
        self.route.assert_not_called()
        self.save.assert_not_called()

    def test_owner_waiver_lets_a_verified_risky_pr_merge(self):
        self.snap["prs"][:] = [dict(self.pr, number=2, files=["db/migrations/new.sql"])]
        self.assertEqual(self.run_once()["decisions"][0]["action"], "human_review")
        self.route.assert_not_called()
        self.rule["waive_human_review"] = True
        result = self.run_once()
        self.assertEqual((result["status"], result["pr"], result["risk"]), ("confirmed", 2, "risky"))
        self.route.assert_called_once()

    def test_rechecks_linked_issue_without_sending_messages(self):
        project = d.gwstack.load_config(str(self.repo))
        project["linear"] = {"team": "DEMO", "project": "sample"}
        self.rule.update(linear_team="DEMO", linear_project="sample", linear_project_id="p")
        self.pr["tickets"] = ["DEMO-1"]
        page = {"hasNextPage": False}
        issue = dict(identifier="DEMO-1", project={"id": "p"}, archivedAt=None, children={"nodes": []},
                     team=dict(key="DEMO", states={"pageInfo": page}), state={"name": "In Review"})
        self.query.side_effect = [{"issue": dict(issue, labels=dict(nodes=labels, pageInfo=page))}
                                  for labels in ([], [{"name": "blocked"}])]
        with patch.object(d.gwstack, "load_config", return_value=project), self.assertRaises(d.ship.Stop):
            self.run_once()
        self.assertEqual([call.args for call in self.query.call_args_list], [(d.ISSUE_QUERY, {"id": "DEMO-1"})]*2)
        self.route.assert_not_called()
        self.save.assert_not_called()

    def test_missing_proof_or_changed_remote(self):
        self.receipt.return_value = {}
        self.assertEqual(self.run_once()["status"], "idle")
        self.receipt.return_value = self.qa
        self.github.side_effect = [self.snap, dict(self.snap, head="b"*40)]
        with self.assertRaisesRegex(d.ship.Stop, "moved"):
            self.run_once()
        self.route.assert_not_called()
        self.save.assert_not_called()

    def test_ready_transition_during_selection_holds_the_action(self):
        changed = dict(self.pr, ci_evidence=dict(self.pr["ci_evidence"], ready_event=123))
        self.github.side_effect = [self.snap, dict(self.snap, prs=[changed])]
        with self.assertRaisesRegex(d.ship.Stop, "Ready"):
            self.run_once()
        self.route.assert_not_called()
        self.save.assert_not_called()

    def test_local_candidate_needs_allowed_low_risk_push(self):
        (self.repo / "app.py").write_text("result = 42\n")
        self.git("add", ".")
        self.git("commit", "-qm", "update")
        self.snap["prs"] = []
        with patch.object(d.shadow, "_receipt", return_value=dict(risk="low")) as receipt:
            with patch.dict(self.rule, allow=["merge"]):
                self.assertEqual(self.run_once()["status"], "idle")
            receipt.return_value = dict(risk="risky")
            self.assertEqual(self.run_once()["decisions"][0]["action"], "human_review")
            receipt.return_value = dict(risk="low")
            self.assertEqual(self.run_once()["action"], "push")
        self.publish.assert_called_once()
        self.route.assert_not_called()
