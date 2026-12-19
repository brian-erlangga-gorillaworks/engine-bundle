"""The sprint PR gate: decisions offline, one pass against fake GitHub and a fake reviewer."""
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
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
import gwstack_runner as runner  # noqa: E402

g = runner.prgate
HEAD = "a" * 40
BASE = "b" * 40


def pr(**over):
    data = dict(number=7, state="open", draft=False, mergeable=True, mergeable_state="clean", changed_files=1,
                head=dict(sha=HEAD, ref="gw/service-2", repo=dict(id=1)), base=dict(ref="feature", sha=BASE, repo=dict(id=1)))
    data.update(over)
    return data


FILES = [dict(filename="app.py", changes=4)]
POLICY = dict(risky_paths=[], strict_paths=[], max_auto_lines=600, human_reviewer="", never_into=["main"])


def assess(p=None, files=FILES, ci="green", votes=(), receipt=None, waived=False, policy=None):
    return g.assess(p or pr(), list(files), ci, list(votes), receipt or {}, policy=policy or POLICY, watch=[],
                    feature="feature", protected=["main", "sprint"], branches=["gw/*"], waived=waived)


class Decisions(unittest.TestCase):
    def test_new_head_is_reviewed_then_merged(self):
        self.assertEqual(assess()["action"], "review")
        clean = dict(head=HEAD, verdict="clean", red=[], yellow=[], blue=[], risk="low")
        self.assertEqual(assess(receipt=clean)["action"], "merge")

    def test_a_reviewed_draft_is_marked_ready_before_any_merge(self):
        draft = pr(draft=True, mergeable_state="draft")
        self.assertEqual(assess(p=draft)["action"], "review")
        clean = dict(head=HEAD, verdict="clean", red=[], yellow=[], blue=[], risk="low")
        self.assertEqual(assess(p=draft, receipt=clean)["action"], "ready")
        self.assertEqual(assess(p=pr(draft=True), receipt=clean)["action"], "ready")
        marked = []
        g.ready("org/demo", "feature", dict(number=7, head=HEAD), lambda r, path: dict(draft, node_id="N"),
                lambda node: marked.append(node) or {"data": {"markPullRequestReadyForReview": {"pullRequest": {"isDraft": False}}}})
        self.assertEqual(marked, ["N"])

    def test_a_receipt_for_an_older_head_means_a_new_review(self):
        self.assertEqual(assess(receipt=dict(head="c" * 40, verdict="clean", risk="low"))["action"], "review")

    def test_failed_reviews_stop_paying_for_the_same_head(self):
        once = dict(head="", failed_head=HEAD, attempts=1, verdict="blocked", summary="no verdict")
        self.assertEqual(assess(receipt=once)["action"], "review")
        twice = dict(once, attempts=g.MAX_FAILED_REVIEWS)
        d = assess(receipt=twice)
        self.assertEqual(d["action"], "hold")
        self.assertIn("review failed 2 times", d["blocks"][0])
        self.assertEqual(assess(receipt=dict(twice, failed_head="c" * 40))["action"], "review")

    def test_findings_at_this_head_hold_until_a_new_commit(self):
        d = assess(receipt=dict(head=HEAD, verdict="changes", risk="low", summary="loses a row"))
        self.assertEqual(d["action"], "hold")
        self.assertIn("loses a row", d["blocks"][0])

    def test_holds_without_spending_a_review(self):
        cases = [dict(ci="failed ci.yml"), dict(ci="pending"),
                 dict(p=pr(mergeable_state="draft")), dict(p=pr(mergeable_state="dirty")),
                 dict(p=pr(draft=True, mergeable_state="dirty")), dict(p=pr(mergeable=None)),
                 dict(p=pr(base=dict(ref="sprint", sha=BASE, repo=dict(id=1)))),
                 dict(p=pr(head=dict(sha=HEAD, ref="brianerlangga/mar-1", repo=dict(id=1)))),
                 dict(p=pr(head=dict(sha=HEAD, ref="gw/x", repo=dict(id=2)))),
                 dict(files=[dict(filename=".engine/config.yaml", changes=1)]),
                 dict(files=[]), dict(p=pr(changed_files=3)),
                 dict(votes=[dict(user=dict(login="Dev"), state="CHANGES_REQUESTED", commit_id=HEAD)])]
        for case in cases:
            with self.subTest(case=case):
                self.assertEqual(assess(**case)["action"], "hold")

    def test_risky_needs_one_human_unless_the_owner_waived_it(self):
        clean = dict(head=HEAD, verdict="clean", red=[], yellow=[], blue=[], risk="risky")
        held = assess(receipt=clean)
        self.assertEqual((held["action"], held["risk"]), ("hold", "risky"))
        policy = dict(POLICY, human_reviewer="owner")
        vote = dict(user=dict(login="Owner"), state="APPROVED", commit_id=HEAD)
        self.assertEqual(assess(receipt=clean, policy=policy, votes=[vote])["action"], "merge")
        stale = dict(vote, commit_id="c" * 40)
        self.assertEqual(assess(receipt=clean, policy=policy, votes=[stale])["action"], "hold")
        waived = assess(receipt=clean, waived=True)
        self.assertEqual((waived["action"], waived["waived"]), ("merge", True))


class Pass(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.repo = root / "project"
        (self.repo / ".engine").mkdir(parents=True)
        (self.repo / ".engine/config.yaml").write_text("branch:\n  base: main\n  feature: feature\nflow: sprint\n")
        subprocess.run(["git", "init", "-q", "-b", "feature", str(self.repo)], check=True)
        subprocess.run(["git", "-C", str(self.repo), "remote", "add", "origin", "https://github.com/org/demo.git"], check=True)
        self.rule = dict(repository="org/demo", feature="feature", enabled=True, autonomous=True,
                         allow=["merge"], gate="sprint")
        self.cfg = dict(provider="claude", repo=str(self.repo), state_dir=str(root / "state"), base_branch="main",
                        protected_branches=["main"], delivery=self.rule, poll_minutes=5)
        self.writes, self.reviews = [], []
        self.pr = pr()
        self.local = dict(branch="gw/service-2", head=HEAD, stage="Local", verdict="clean", risk="low",
                          red=[], yellow=[], blue=[], resolved=[], summary="All acceptance cases passed.")
        g.publication.save(self.cfg, "gw/service-2", 7, [self.local])
        stack.enter_context(patch.object(g, "review_pr", self.fake_review))

    def api(self, remote, path, method="GET", data=None):
        self.assertEqual(remote, "org/demo")
        if method != "GET":
            self.writes.append((method, path, data))
            if path.endswith("/merge"):
                return dict(merged=True, sha="d" * 40)
            return {}
        if path.startswith("issues/7/comments"):
            return []
        if path.startswith("pulls?"):
            return [self.pr]
        if path == "pulls/7":
            return self.pr
        if path.startswith("pulls/7/files"):
            return FILES
        if path.startswith("pulls/7/reviews"):
            return []
        if path.endswith("check-runs?per_page=100"):
            return dict(total_count=1, check_runs=[dict(name="ci", status="completed", conclusion="success")])
        if path.endswith("status?per_page=100"):
            return dict(total_count=0, statuses=[])
        if path == "commits/" + "d" * 40:
            return dict(sha="d" * 40, parents=[dict(sha=BASE)])
        raise AssertionError(path)

    async def fake_review(self, cfg, rule, remote, feature, p, runs, reviewer, paid, budget_left, api=None, slot=0):
        self.reviews.append(p["number"])
        receipt = dict(number=p["number"], head=p["head"]["sha"], verdict=self.verdict, risk="low", summary="ok")
        g.delivery_save(g.state(cfg) / f"pr-{p['number']}.json", receipt)
        row = dict(self.local, stage="PR", verdict=self.verdict, red=["loses a row"] if self.verdict == "changes" else [])
        g.publication.save(cfg, "gw/service-2", 7, [self.local, row])
        return receipt

    def run_pass(self):
        return asyncio.run(g.run_pass(self.cfg, reviewer=None, paid=None, budget_left=lambda c: 100,
                                      paused=lambda c: False, api=self.api))

    def test_reviews_once_then_squashes_the_exact_head(self):
        self.verdict = "clean"
        result = self.run_pass()
        self.assertEqual(self.reviews, [7])
        self.assertEqual(result["merged"][0]["merged"], "d" * 40)
        self.assertIn(("PUT", "pulls/7/merge", dict(sha=HEAD, merge_method="squash")), self.writes)
        outcome = (self.repo / ".engine/review/outcomes.jsonl").read_text()
        self.assertIn("PR gate", outcome)

    def test_new_commits_mode_merges_the_locally_reviewed_head_without_a_second_review(self):
        self.cfg["delivery"] = dict(self.cfg["delivery"], pr_review="new_commits")
        result = self.run_pass()
        self.assertEqual(self.reviews, [])
        self.assertEqual(result["merged"][0]["merged"], "d" * 40)
        g.publication.save(self.cfg, "gw/service-2", 7, [dict(self.local, head="0" * 40)])
        self.assertEqual(self.run_pass()["decisions"][0]["action"], "hold")

    def test_yellow_accepted_after_rescue_merges_without_a_second_review(self):
        row = dict(self.local, verdict="changes", yellow=["add retry"], rescue=True, followups_ok=True)
        g.publication.save(self.cfg, "gw/service-2", 7, [row])
        result = self.run_pass()
        self.assertEqual(self.reviews, [])
        self.assertEqual(result["merged"][0]["merged"], "d" * 40)
        g.publication.save(self.cfg, "gw/service-2", 7, [dict(row, red=["loses a row"])])
        self.assertEqual(self.run_pass()["decisions"][0]["action"], "hold")

    def test_watch_mode_reviews_prs_in_the_background_and_merges_on_a_later_pass(self):
        self.verdict = "clean"

        async def go():
            kw = dict(reviewer=None, paid=None, budget_left=lambda c: 100, paused=lambda c: False, api=self.api,
                      background=True)
            first = await g.run_pass(self.cfg, **kw)
            self.assertEqual(first["decisions"][0]["blocks"][-1], "PR review started")
            self.assertEqual(first["merged"], [])
            again = await g.run_pass(self.cfg, **kw)   # the review is still running: not started twice
            await asyncio.sleep(0)
            await asyncio.gather(*(j["task"] for j in g.PR_JOBS.values()))
            return again, await g.run_pass(self.cfg, **kw)

        with patch.dict(g.PR_JOBS, clear=True):
            again, last = asyncio.run(go())
        self.assertEqual(self.reviews, [7])
        self.assertEqual(last["merged"][0]["merged"], "d" * 40)

    def test_watch_mode_never_waits_for_local_reviews(self):
        self.verdict, started = "clean", []

        async def requests(cfg, listed, budget, *args, wait=True):
            started.append(wait)
            return budget

        with patch.object(g.publication, "requests", requests), patch.dict(g.PR_JOBS, clear=True):
            asyncio.run(g.run_pass(self.cfg, reviewer=None, paid=None, budget_left=lambda c: 100,
                                   paused=lambda c: False, api=self.api, background=True))
            self.run_pass()
        self.assertEqual(started, [False, True])

    def test_findings_hold_and_are_not_reviewed_again(self):
        self.verdict = "changes"
        self.assertEqual(self.run_pass()["merged"], [])
        self.assertEqual(self.run_pass()["decisions"][0]["action"], "hold")
        self.assertEqual(self.reviews, [7])
        self.assertFalse([w for w in self.writes if w[1].endswith("/merge")])

    def test_old_clean_and_followups_cannot_grant_ready(self):
        for rows in ([], [dict(self.local, yellow=["typo"])], [dict(self.local, head="0"*40)]):
            g.publication.save(self.cfg, "gw/service-2", 7, rows)
            g.delivery_save(g.state(self.cfg) / "pr-7.json", dict(number=7, head=HEAD, verdict="clean", risk="low"))
            result = self.run_pass()
            self.assertEqual(result["decisions"][0]["action"], "hold")
            self.assertEqual(self.reviews, [])
            self.assertFalse(result["merged"])

    def test_off_unless_the_owner_config_turns_it_on(self):
        for change in (dict(gate=None), dict(autonomous=False), dict(allow=["push"]), dict(enabled=False)):
            with self.subTest(change=change):
                self.cfg["delivery"] = dict(self.rule, **change)
                with self.assertRaises(runner.ship.Stop):
                    self.run_pass()
        self.cfg["delivery"] = dict(self.rule, feature="other")
        with self.assertRaises(runner.ship.Stop):
            self.run_pass()

    def test_merge_refuses_a_moved_head(self):
        self.verdict = "clean"
        decision = dict(number=7, head="c" * 40, risk="low", reasons=[], waived=False)
        with self.assertRaises(runner.ship.Stop):
            g.merge(self.cfg, "org/demo", "feature", decision, self.api)
        self.assertEqual(self.writes, [])


class Books(unittest.TestCase):
    def test_the_gate_spends_from_its_own_daily_ledger(self):
        with tempfile.TemporaryDirectory() as root:
            cfg = dict(provider="claude", state_dir=root, budget=dict(run_usd=5000, daily_usd=10000, max_turns=40))
            books = g.ledger(cfg, dict(daily_usd=60))
            self.assertEqual(Path(books["state_dir"]), Path(root) / "pr-gate")
            self.assertEqual(books["budget"]["daily_usd"], 60)
            runner.atomic_json(runner.spend_file(cfg), {"usd": 10000})   # the build holds its whole reservation
            self.assertEqual(runner.budget_left(cfg), 0)
            self.assertEqual(runner.budget_left(books), 60)
            self.assertEqual(cfg["budget"]["daily_usd"], 10000)


class Errors(unittest.TestCase):
    def test_a_failed_command_names_itself_and_its_stderr(self):
        exc = subprocess.CalledProcessError(128, ["git", "clone", "--quiet", "x"], stderr="fatal: could not read Username")
        self.assertEqual(g.why(exc), "CalledProcessError in git clone --quiet: fatal: could not read Username")
        self.assertEqual(g.why(KeyError("x")), "KeyError")


class Delivery(unittest.TestCase):
    def test_claude_runner_may_use_the_delivery_gate(self):
        cfg = dict(provider="claude", repo="/nonexistent", state_dir="/tmp/x")
        args = argparse.Namespace(config="/tmp/x.yaml", cmd="autodeliver", apply=False)
        with self.assertRaises(Exception) as caught:
            runner.delivery.context(cfg, args)
        self.assertNotIn("Codex runner", str(caught.exception))

    def test_waiver_is_only_the_explicit_owner_setting(self):
        self.assertFalse(runner.delivery.waived({}))
        self.assertFalse(runner.delivery.waived(dict(delivery=dict(waive_human_review="yes"))))
        self.assertTrue(runner.delivery.waived(dict(delivery=dict(waive_human_review=True))))


if __name__ == "__main__":
    unittest.main()


class CloseTicket(unittest.TestCase):
    def test_a_merge_marks_its_tickets_done_in_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, ".engine").mkdir()
            rows = [dict(id="M014", state="in_review", pr="https://github.com/o/r/pull/3688"),
                    dict(id="M015", state="in_review", pr="https://github.com/o/r/pull/36880"),
                    dict(id="N0", state="in_progress")]
            Path(tmp, ".engine/status.json").write_text(json.dumps(dict(run={}, agents=[], tickets=rows)))
            self.assertEqual(g.mark_done(dict(repo=tmp), 3688), ["M014"])
            saved = json.loads(Path(tmp, ".engine/status.json").read_text())
            self.assertEqual([t["state"] for t in saved["tickets"]], ["done", "in_review", "in_progress"])
            self.assertEqual(g.mark_done(dict(repo=tmp), 3688), [])
            # N0 recorded no PR: its branch names it. A split ticket's part branch never closes the whole.
            self.assertEqual(g.mark_done(dict(repo=tmp), 3690, "gw/n0-p2"), [])
            self.assertEqual(g.mark_done(dict(repo=tmp), 3690, "gw/n0"), ["N0"])
            self.assertEqual(g.mark_done(dict(repo=tmp), 3691, "gw/m015"), [])   # M015 names another PR

    def test_a_merge_moves_its_linear_issue_to_done(self):
        sent = []

        class Reply:
            def __init__(self, data):
                self.data = data

            def __enter__(self):
                return io.BytesIO(json.dumps(dict(data=self.data)).encode())

            def __exit__(self, *a):
                return False

        def urlopen(req, timeout):
            body = json.loads(req.data)
            sent.append(body)
            if "issueUpdate" in body["query"]:
                return Reply(dict(issueUpdate=dict(success=True)))
            return Reply(dict(issue=dict(id="uuid-1", state=dict(type="started"), team=dict(states=dict(
                nodes=[dict(id="done-2", position=2), dict(id="done-1", position=1)])))))

        pr = dict(number=3714, title="feat(MAR-1111): add PDF mail deliveries", head=dict(ref="gw/mar-1111"))
        cfg = dict(linear=dict(api_key_env="TEST_LINEAR_KEY"))
        notes = []
        self.assertIsNone(g.close_ticket(cfg, pr, notes.append))  # no key: the merge stands, nothing is sent
        with patch.dict(os.environ, {"TEST_LINEAR_KEY": "k"}), patch.object(g.urllib.request, "urlopen", urlopen):
            self.assertEqual(g.close_ticket(cfg, pr, notes.append), "MAR-1111")
            self.assertEqual(g.close_ticket(cfg, dict(pr, title="Port things"), notes.append), "MAR-1111")
        self.assertEqual(sent[0]["variables"], dict(id="MAR-1111"))
        self.assertEqual(sent[1]["variables"], dict(id="uuid-1", s="done-1"))
        self.assertIn("Moved MAR-1111 to Done", notes[0])
