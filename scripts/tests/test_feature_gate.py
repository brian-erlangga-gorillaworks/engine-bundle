"""Release qualification without model, tracker or network calls."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
import gwstack_runner as r

gate, delivery = r.feature_gate, r.delivery


class Controls(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.repo = root / "repo"
        self.state = root / "state"
        self.cfg = dict(repo=str(self.repo), state_dir=str(self.state), loop={}, protected_branches=["main"])
        self.state.mkdir()
        (self.repo / ".engine").mkdir(parents=True)
        self.branch = "feature/test"
        git = patch.object(r.gwstack, "git", side_effect=lambda repo, cmd, a, b: a)
        git.start()
        self.addCleanup(git.stop)

    def campaign(self):
        return gate.Campaign(self.cfg, self.branch, r.atomic_json)

    def test_campaign_restart_scope_and_evidence(self):
        for i, mode in enumerate(["explore", "confirm", "targeted", "targeted"]):
            c = self.campaign()
            h, run = str(i)*40, "run"+str(i)
            meta = c.reserve(h)
            self.assertEqual(meta["kind"], mode)
            with self.assertRaisesRegex(r.ship.Stop, "Incomplete"):
                self.campaign().reserve(h)
            if mode == "targeted":
                with self.assertRaisesRegex(r.ship.Stop, "Missing targeted"):
                    c.complete(h, run, None, None)
                path = self.repo / ".engine/sweep" / run / "retest.json"
                r.atomic_json(path, dict(head=h, basis=meta["basis"], runs=meta["prior"],
                                         complete=True, evidence="Keyboard focus recovered"))
            if i < 3:
                c.complete(h, run, {"findings": [1]}, "required")
            else:
                with self.assertRaisesRegex(r.ship.Stop, "still has defects"):
                    c.complete(h, run, {"findings": [1]}, "required")
        self.campaign().confirm()
        with self.assertRaisesRegex(r.ship.Stop, "not converged"):
            self.campaign().reserve("b"*40)
        path.write_text("{}")
        with self.assertRaisesRegex(r.ship.Stop, "changed"):
            self.campaign().confirm()

    def test_continuous_only_limits_broad_exploration(self):
        self.cfg["loop"]["max_cycles"] = "continuous"
        for i in range(7):
            c = self.campaign()
            h, run = str(i)*40, "run"+str(i)
            meta = c.reserve(h)
            if i >= 2:
                self.assertEqual(meta["kind"], "targeted")
                path = self.repo / ".engine/sweep" / run / "retest.json"
                r.atomic_json(path, dict(head=h, basis=meta["basis"], runs=meta["prior"],
                                         complete=True, evidence="Regression verified"))
            c.complete(h, run, {"findings": list(range(7-i))}, "required")
        self.campaign().confirm()
        self.assertEqual(r.parallel.width_for(dict(parallel_builders="auto", ticket_checks=dict.fromkeys(range(17)))), 17)

    def test_no_repeat_or_unverified_failure(self):
        c = self.campaign()
        c.reserve("abc")
        with self.assertRaisesRegex(r.ship.Stop, "concrete"):
            c.complete("abc", "run", None, "bad")
        c.complete("abc", "run", {"findings": [1]}, "bad")
        with self.assertRaisesRegex(r.ship.Stop, "new repair"):
            c.reserve("abc")

    def test_persisted_pause_and_marker_require_current_token(self):
        status = {"run": dict(branch=self.branch, state="paused", stop_reason="owner")}
        marker = self.state / "paused"
        with patch.object(r.ship, "feature", return_value=(self.branch, "a"*40)), \
                patch.object(r.ship, "pin"), patch.object(r.gwstack, "load_config",
                    return_value={"branch": {"feature": self.branch}}):
            for external in [False, True]:
                if external:
                    marker.touch()
                r.gwstack.save_status(self.cfg["repo"], status)
                token = r.pause_info(self.cfg)["resume_token"]
                with self.assertRaises(r.ship.Stop):
                    r.resume_scope(self.cfg, None)
                status["run"]["stop_reason"] += " again"
                r.gwstack.save_status(self.cfg["repo"], status)
                with self.assertRaises(r.ship.Stop):
                    r.resume_scope(self.cfg, token)
                self.assertEqual(marker.exists(), external)
                r.resume_scope(self.cfg, r.pause_info(self.cfg)["resume_token"])
                self.assertFalse(r.paused(self.cfg))
            for state, branch in [("paused", "wrong"), ("stopped", self.branch)]:
                status["run"].update(state=state, branch=branch)
                r.gwstack.save_status(self.cfg["repo"], status)
                self.assertNotIn("resume_token", r.pause_info(self.cfg))
                with self.assertRaises(r.ship.Stop):
                    r.resume_scope(self.cfg, token)
                self.assertTrue(r.paused(self.cfg))

    def test_publish_once_and_confirm_retries(self):
        remote, key, base = "team/repo", "DEMO-42", "a"*40
        self.cfg.update(delivery=dict(enabled=True, autonomous=True, publish_tickets=True,
            allow=["ticket-pr"], tickets=[key], repository=remote, feature=self.branch))
        history, pushes, refs = [], [], {}
        def api(owner, path, method="GET", data=None):
            if path.startswith("pulls?"):
                return history
            if method == "POST":
                self.assertFalse(history)
                history.append(dict(number=1, state="open", draft=True, body=data["body"],
                    head=dict(ref=data["head"], sha=refs[data["head"]], repo=dict(id=1)),
                    base=dict(ref=self.branch, sha=base, repo=dict(id=1))))
            return history[0]

        def push(args, **kwargs):
            self.assertIn("--force-with-lease:refs/heads/", " ".join(args))
            sha, branch = args[-1].split(":refs/heads/")
            refs[branch] = sha
            pushes.append(sha)
            if history:
                self.assertEqual(history[0]["head"]["ref"], branch)
                history[0]["head"]["sha"] = sha

        def git(repo, cmd, *args):
            if cmd == "rev-parse":
                return args[0].split("/")[-1]
            if cmd == "merge-base":
                return args[0]
            return "remote"

        with patch.object(delivery.shadow, "origin", return_value=remote), \
                patch.object(delivery.shadow.review, "review_config", side_effect=lambda _: {"never_into":[]}), \
                patch.object(delivery.shadow, "git", side_effect=git), patch.object(delivery, "check_ref"), \
                patch.object(delivery, "api", side_effect=api), patch.object(r.proof, "confirm"), \
                patch.object(r.parallel, "_changes", return_value={"app": "same"}), \
                patch.object(delivery.subprocess, "run", side_effect=push):
            for head in ["b"*40, "c"*40]:
                row = dict(base=base, head=head, verdict="clean", risk="low", checks=["test"], findings=[])
                rec = dict(ticket=key, head=head, base=base, branch=self.branch, rounds=[row],
                           status="integrated", integrated=head, repo=str(self.repo), ref="refs/gwstack/reviewed/"+head)
                def publish():
                    return delivery.publish_ticket(self.cfg, rec, lambda: None, r.atomic_json)
                with self.assertRaisesRegex(r.ship.Stop, "two clean"):
                    publish()
                rec["rounds"].append(dict(row))
                proof = dict(repo=str(self.repo), head=head, approved=False, risk="low",
                             branch=self.branch, cases=1, inputs="verified")
                r.atomic_json(self.state / "qa-delivery.json", proof)
                with self.assertRaisesRegex(r.ship.Stop, "Feature verification"):
                    publish()
                self.assertNotIn(head, pushes)
                r.atomic_json(self.state / "qa-delivery.json", dict(proof, approved=True))
                self.assertEqual(publish()["pr"], 1)
                self.assertEqual(publish()["pr"], 1)
            history[0]["head"]["sha"] = "d"*40
            with self.assertRaisesRegex(r.ship.Stop, "changed PR"):
                publish()
            self.assertEqual(pushes, ["b"*40, "c"*40])
            self.assertEqual(len(history), 1)
