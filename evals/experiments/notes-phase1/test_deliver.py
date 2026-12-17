"""Offline controls for the private Notes export operator."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
import deliver as d

BASE, OLD, HEAD = "b"*40, "a"*40, "d"*40


class Delivery(TestCase):
    def test_release_copy_preserves_utf8_assertions(self):
        source = d.Path(d.__file__).with_name("probe.cjs").read_bytes()
        old = "ba94b13cf9bda8d7d49e99a6e3b216e377988e2a16fa89c48053e533192d9c0a"
        new = "a" * 64
        batch = d.ROOT / "evals/checks/browser-batch.mjs"
        out = d.release_probe(source, old, new, batch)
        self.assertIn("Saving…".encode(), out)
        self.assertEqual(out.replace(new.encode(), old.encode()).replace(
            batch.as_uri().encode(), b"../../checks/browser-batch.mjs"), source)

    def setUp(self):
        self.a = SimpleNamespace(head=HEAD, base_head=BASE, unit="client", topic="codex/notes-client",
                                 previous=dict(head=OLD, base="c"*40, pr=1), pr=1, tree="e"*40, cases=12)
        self.pr = dict(number=1, state="open", head=dict(ref=self.a.topic, sha=OLD,
                       repo=dict(full_name=d.REMOTE, id=1)),
                       base=dict(ref=d.FEATURE, sha=BASE, repo=dict(full_name=d.REMOTE, id=1)),
                       title=d.TITLES["client"], requested_reviewers=[], requested_teams=[])

    def test_review_pair(self):
        one = dict(head=HEAD, base=BASE, reviewer="a", risk="low", counts=[0, 0, 0],
                   verdict="clean", evidence="client")
        two = dict(one, reviewer="b")
        d.validate_reviews([one, two], HEAD, BASE)
        for change in [dict(reviewer="a"), dict(base=OLD), dict(head=OLD), dict(evidence=""),
                       dict(counts=[0, 1, 0]), dict(risk="risky"), dict(verdict="changes")]:
            with self.subTest(change=change), self.assertRaises(d.delivery.ship.Stop):
                d.validate_reviews([one, {**two, **change}], HEAD, BASE)

    def test_single_existing_pr_and_known_behind_base(self):
        self.assertTrue(d.update_allowed(self.pr, self.a))
        self.pr["base"]["sha"] = self.a.previous["base"]
        self.assertTrue(d.update_allowed(self.pr, self.a))
        for section, change in [("base", dict(sha="f"*40)), ("head", dict(sha=BASE)),
                                ("head", dict(ref="unrelated")), ("base", dict(ref="main"))]:
            with self.subTest(change=change), patch.dict(self.pr[section], change):
                self.assertFalse(d.update_allowed(self.pr, self.a))
        self.assertFalse(d.update_allowed(dict(self.pr, state="closed"), self.a))

    def test_matching_squash_required_before_acceptance(self):
        pr = dict(self.pr, merged=True, merge_commit_sha="f"*40)
        pr["head"]["sha"] = HEAD
        commit = dict(sha="f"*40, parents=[dict(sha=BASE)], commit=dict(tree=dict(sha=self.a.tree)))
        save = Mock()
        with patch.object(d, "api", side_effect=[pr, commit, pr, commit]), patch.object(d, "confirm_steps"), \
                patch.object(d.delivery, "check_ref"), patch.object(d.shadow.pr_ci, "landed_ci") as ci:
            d.landed(self.a, save)
            self.assertEqual(save.call_args.args, ("verified",))
            commit["commit"]["tree"]["sha"] = OLD
            with self.assertRaises(d.delivery.ship.Stop):
                d.landed(self.a, save)
            ci.assert_called_once()
            save.assert_called_once()

    def test_skipped_integration_does_not_count_as_acceptance(self):
        record = {d.WORKFLOW: dict(id=5, attempt=1, jobs={d.JOB: 6})}
        job = dict(run_id=5, run_attempt=1, name=d.JOB, conclusion="success",
                   steps=[dict(name=name, conclusion="success") for name in
                          ["Install Chromium", "Client contracts and recovery", "Server and integrated regressions",
                           "Integrated browser acceptance"]])
        with patch.object(d, "api", return_value=job):
            d.confirm_steps("integration", record)
            job["steps"][-1]["conclusion"] = "skipped"
            with self.assertRaises(d.delivery.ship.Stop):
                d.confirm_steps("integration", record)
            d.confirm_steps("client", record)

    def test_watch_never_replays_or_uses_a_draft(self):
        watch = Mock()
        row = dict(path=d.YML, event="pull_request", head_sha=HEAD, repository={"full_name": d.REMOTE},
                   display_title="ready_for_review false 1", created_at="2026-01-01", id=1,
                   status="completed", conclusion="success")
        for delta, error in [({"display_title": "opened true 1"}, TimeoutError),
                             ({"head_sha": OLD}, TimeoutError), ({"status": "queued"}, TimeoutError),
                             ({"conclusion": "failure"}, d.delivery.ship.Stop)]:
            with patch.object(d, "api", return_value=dict(total_count=1, workflow_runs=[{**row, **delta}])) as api:
                with self.assertRaises(error):
                    d.wait_for_ci("pull_request", HEAD, watch, attempts=1)
                api.assert_called_once_with(f"actions/runs?event=pull_request&head_sha={HEAD}&per_page=100")
        with patch.object(d, "api", return_value=dict(total_count=1, workflow_runs=[row])):
            d.wait_for_ci("pull_request", HEAD, watch, attempts=1)
