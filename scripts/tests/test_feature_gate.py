"""Release qualification without model, tracker or network calls."""
import json
import os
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

    def checkpoint(self, head, run, count=1):
        rows = [dict(id=f"B{i}", severity="blocking", title=f"Lost state {i}",
                     invariant="preserve-selection", trigger=f"retry-{i}") for i in range(count)]
        r.atomic_json(self.repo / ".engine/sweep" / run / "bugs.json", rows)
        return gate.findings.collect(self.repo, self.branch, head, run)

    def test_targeted_coverage_binds_repeated_ids_and_source_bytes(self):
        c = self.campaign()
        for i in (1, 2):
            head, run = str(i)*40, f"prior-{i}"
            c.reserve(head)
            checkpoint = self.checkpoint(head, run, 2)
            note = gate.findings.instruction(checkpoint, self.repo, self.branch, head)
            self.assertIn('Shared rule candidates', note)
            self.assertIn('retry-1', note)
            c.complete(head, run, checkpoint, "required")
        c = self.campaign()
        head = "3"*40
        meta = c.reserve(head)
        self.assertEqual(set(meta["cases"]), {"1/B0", "1/B1", "2/B0", "2/B1"})
        self.assertIn("retry-0", gate.instructions(meta, head))
        path = self.repo / ".engine/sweep/current/retest.json"
        obs = {key: "Selection preserved on retry, capture " + key for key in meta["cases"]}
        for bad in ({}, {"B0": "ok"}, dict(obs, extra="unexpected"), {**obs, "1/B0": " "}):
            r.atomic_json(path, dict(head=head, basis=meta["basis"], runs=meta["prior"],
                                     complete=True, evidence="Summary only", observations=bad))
            with self.assertRaisesRegex(r.ship.Stop, "observation"):
                c.complete(head, "current", None, None)
        r.atomic_json(path, dict(head=head, basis=meta["basis"], runs=meta["prior"],
                                complete=True, evidence="Selection retained", observations=obs))
        c.complete(head, "current", None, None)
        c.confirm()
        self.checkpoint("1"*40, "prior-1", 1)
        with self.assertRaisesRegex(r.ship.Stop, "changed"):
            self.campaign().confirm()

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
                                         complete=True, evidence="Keyboard focus recovered",
                                         observations={k: "Control focused" for k in meta["cases"]}))
            if i < 3:
                c.complete(h, run, self.checkpoint(h, run), "required")
            else:
                with self.assertRaisesRegex(r.ship.Stop, "still has defects"):
                    c.complete(h, run, self.checkpoint(h, run), "required")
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
                                         complete=True, evidence="Regression verified",
                                         observations={k: "Recovery verified" for k in meta["cases"]}))
            c.complete(h, run, self.checkpoint(h, run, 7-i), "required")
        self.campaign().confirm()
        self.assertEqual(r.parallel.width_for(dict(parallel_builders="auto", ticket_checks=dict.fromkeys(range(17)))), 17)

    def test_no_repeat_or_unverified_failure(self):
        c = self.campaign()
        c.reserve("abc")
        with self.assertRaisesRegex(r.ship.Stop, "concrete"):
            c.complete("abc", "run", None, "bad")
        c.complete("abc", "run", self.checkpoint("abc", "run"), "bad")
        with self.assertRaisesRegex(r.ship.Stop, "new repair"):
            c.reserve("abc")

    def test_long_repair_input_never_slices_json_or_invents_a_common_cause(self):
        checkpoint = self.checkpoint("abc", "many", 90)
        note = gate.findings.instruction(checkpoint, self.repo, self.branch, "abc")
        self.assertIn("Read all entries", note)
        self.assertIn(".engine/sweep/many/bugs.json", note)
        self.assertIn("B89", note)
        self.assertEqual(len(gate.findings.groups({"A": {}, "B": {}})), 2)

    def test_targeted_prompt_batches_retests_and_keeps_independent_checks(self):
        cfg = r.load_config(os.devnull)
        cfg.update(repo=str(self.repo), provider="codex", _verified_cases=6,
                   _sweep_folder=".engine/sweep/current",
                   _sweep_scope=dict(kind="targeted", prior=["first"], basis="b"*40,
                                     cases={"1/X": {"title": "Delayed refresh"}}))
        cfg["codex"]["focused_repairs"] = True
        prompt = r.codex.prompt(cfg, "sweep", self.branch, "c"*40, "Retest")
        for phrase in ["Delayed refresh", "1/X", "observations", "browserBatch", "triage.json",
                       "separate state", "retest.json", "Exercise only the required retest"]:
            self.assertIn(phrase, prompt)
        self.assertNotIn("Perform the full exploratory sweep", prompt)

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

    def test_full_host_receipt_binds_actual_results_to_authorized_issues(self):
        revision = "b"*40
        plan = "## Milestone 1\n| ID | Linear | Touches |\n| T4 | DEMO-42 | app |\n"
        self.cfg.update(codex=dict(ticket_checks={"T4": ["checks.1"]}),
                        delivery=dict(feature=self.branch, tickets=["DEMO-42"], publish_tickets=True,
                                      linear_completion=dict(issues=["DEMO-42"]), linear_team="DEMO",
                                      linear_project="Example", linear_project_id="example"))
        project = dict(linear=dict(team="DEMO", project="Example"))
        jobs = [("e2e", [], 0), ("checks.1", [], 0), ("checks.1.broken", [], 42)]
        contract = dict(checks=[dict(accepts_ticket="T4")])
        runs = [dict(id=label, exit=code) for label, _, code in jobs]
        proof = dict(head=revision, branch=self.branch, cases=1, inputs="verified", checks=runs)
        report = dict(head=revision, branch=self.branch, verdict="clean", outcome="done", verification=proof)
        with patch.object(delivery.shadow, "git", return_value=plan), \
                patch.object(r.gwstack, "read_yaml", return_value=contract), \
                patch.object(r.gwstack, "load_config", return_value=project), \
                patch.object(r.proof, "plan", return_value=(jobs, 1, "verified")):
            result = delivery.host_receipt(self.cfg, report)
            self.assertEqual(result["tickets"], ["DEMO-42"])
            delivery.confirm_ticket_evidence(self.cfg, result)
            with self.assertRaises(r.ship.Stop):
                delivery.confirm_ticket_evidence(self.cfg, dict(result, ticket_evidence={}))
            with patch.dict(self.cfg["codex"], ticket_checks={"T4": ["checks.2"]}), self.assertRaises(r.ship.Stop):
                delivery.confirm_ticket_evidence(self.cfg, result)
            self.assertEqual(result["ticket_evidence"]["DEMO-42"], dict(plan_id="T4", checks=["checks.1"]))
            for change in [dict(checks=runs[:-1]), dict(checks=runs[:2]+[runs[0]]),
                           dict(checks=runs[:2]+[dict(runs[2], exit=0)]), dict(head="c"*40),
                           dict(scope="ticket"), dict(inputs="stale")]:
                with self.subTest(change=change), self.assertRaises(r.ship.Stop):
                    delivery.host_receipt(self.cfg, dict(report, verification=dict(proof, **change)))
            contract["checks"][0]["accepts_ticket"] = "T8"
            with self.assertRaises(r.ship.Stop):
                delivery.host_receipt(self.cfg, report)

    def test_ticket_aliases_require_one_unambiguous_binding(self):
        table = "## Milestone 1\n| ID | Linear | Touches |\n| T7 | DEMO-44 | app |\n"
        for extra in ["| T7 | DEMO-48 | other |", "| T8 | DEMO-44 | other |",
                      "| DEMO-44 | DEMO-48 | other |", "| t7 | DEMO-48 | other |"]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                r.gwstack.plan_bindings(table + extra, ["DEMO-44"])
        for keys in [[], ["DEMO-44", "DEMO-44"], ["T7"], ["DEMO-48"]]:
            with self.assertRaises(ValueError):
                r.gwstack.plan_bindings(table, keys)
        self.assertEqual(r.gwstack.plan_bindings(
            "## Milestone 1\n| Id | Touches |\n| DEMO-44 | app |", ["DEMO-44"])["DEMO-44"]["id"], "DEMO-44")

    def test_whole_scope_reviewed_before_any_draft(self):
        table = ("## Milestone 1\n| ID | Linear | Touches |\n"
                 "| T7 | DEMO-44 | app |\n| T8 | DEMO-48 | tests |\n")
        base, end = "1"*40, "2"*40
        self.cfg.update(provider="codex", codex=dict(ticket_checks={"T7": ["a"], "T8": ["b"]}),
                        delivery=dict(publish_tickets=True, tickets=["DEMO-44", "DEMO-48"]))
        def receipt(key, tip, check):
            row = dict(base=base, head=tip, verdict="clean", risk="low", checks=[check], findings=[])
            rec = dict(ticket=key, head=tip, base=base, branch=self.branch, rounds=[row, dict(row)],
                       integrated=end, status="integrated", repo=str(self.repo))
            r.atomic_json(self.state / "units" / (tip + ".json"), rec)
            return rec
        def git(repo, cmd, *args):
            if cmd == "merge-base":
                return args[0]
            return original if args[-1].startswith(base) else table
        def publish():
            delivery.publish_verified(self.cfg, self.branch, end, lambda: None, r.atomic_json)
        original = table
        with patch.object(delivery.shadow, "git", side_effect=git), patch.object(delivery, "publish_ticket") as send:
            receipt("T7", "3"*40, "a")
            with self.assertRaises(r.ship.Stop):
                publish()
            receipt("T8", "4"*40, "a")
            with self.assertRaises(r.ship.Stop):
                publish()
            second = receipt("T8", "4"*40, "b")
            for original in [table.replace("tests", "app"), table.replace("T8", "T9")]:
                with self.assertRaises(r.ship.Stop):
                    publish()
            original = table
            second["rounds"][-1]["private_check"] = "regression"
            r.atomic_json(self.state / "units" / ("4"*40 + ".json"), second)
            with self.assertRaises(r.ship.Stop):
                publish()
            second["rounds"][-1]["private_check"] = "pass"
            r.atomic_json(self.state / "units" / ("4"*40 + ".json"), dict(second, tracker_id="DEMO-44"))
            with self.assertRaises(r.ship.Stop):
                publish()
            send.assert_not_called()
            receipt("T8", "4"*40, "b")
            publish()
            self.assertEqual([c.args[1]["ticket"] for c in send.call_args_list], ["T7", "T8"])
            self.assertTrue(all(c.kwargs["expected_head"] == end for c in send.call_args_list))

    def test_publish_once_and_confirm_retries(self):
        self.run_publication(ready=False)

    def test_publish_ready_preserves_owner_draft(self):
        self.run_publication(ready=True)

    def run_publication(self, ready):
        remote, key, base = "team/repo", "DEMO-42", "a"*40
        self.cfg.update(delivery=dict(enabled=True, autonomous=True, publish_tickets=True,
            allow=["ticket-pr"], tickets=[key], repository=remote, feature=self.branch))
        self.cfg["codex"] = dict(ticket_checks={"T4": ["test"]})
        if ready:
            import hashlib
            path = self.state / "operator.json"
            spec = [dict(workflow="ci.yml", freshness="integrated", jobs=["test"])]
            path.write_text(json.dumps(dict(repository=remote, feature=self.branch,
                ci=dict(required_workflows=spec, landed_workflows=spec))))
            self.cfg.update(base_branch="main")
            self.cfg["delivery"].update(open_ready_prs=True, engine_ci=dict(
                path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
            config = patch.object(r.gwstack, "load_config", return_value={"branch": {"feature": self.branch}})
            config.start()
            self.addCleanup(config.stop)
        history, pushes, refs = [], [], {}
        def api(owner, path, method="GET", data=None):
            if path.startswith("pulls?"):
                return history
            if method == "POST":
                self.assertFalse(history)
                self.assertIs(data["draft"], not ready)
                history.append(dict(number=1, state="open", draft=data["draft"], body=data["body"],
                    head=dict(ref=data["head"], sha=refs[data["head"]], repo=dict(id=1)),
                    base=dict(ref=self.branch, sha=base, repo=dict(id=1))))
            return history[0]

        def push(args, **kwargs):
            self.assertIn("--force-with-lease=refs/heads/", " ".join(args))
            sha, branch = args[-1].split(":refs/heads/")
            refs[branch] = sha
            pushes.append(sha)
            if history:
                self.assertEqual(history[0]["head"]["ref"], branch)
                history[0]["head"]["sha"] = sha

        def git(repo, cmd, *args):
            if cmd == "rev-list":
                return args[-1] + " " + base
            if cmd == "--no-replace-objects":
                return "## Milestone 1\n| ID | Linear | Touches |\n| T4 | DEMO-42 | app |\n"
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
            for head in (["b"*40] if ready else ["b"*40, "c"*40]):
                row = dict(base=base, head=head, verdict="clean", risk="low", checks=["test"], findings=[])
                rec = dict(ticket="T4", head=head, base=base, branch=self.branch, rounds=[row],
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
            if ready:
                with patch.dict(history[0], draft=True), self.assertRaisesRegex(r.ship.Stop, "Ticket PR changed"):
                    publish()
            history[0]["head"]["sha"] = "d"*40
            with self.assertRaisesRegex(r.ship.Stop, "changed PR"):
                publish()
            self.assertEqual(pushes, ["b"*40] if ready else ["b"*40, "c"*40])
            self.assertTrue(history[0]["head"]["ref"].startswith("gwstack/demo-42-"))
            self.assertIn("DEMO-42", history[0]["body"])
            self.assertEqual(len(history), 1)
