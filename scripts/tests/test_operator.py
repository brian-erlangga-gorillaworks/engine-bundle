"""North Star operator boundary. No GitHub/Linear writes, real journal and simulated transport."""
import asyncio
import copy
import json
import tempfile
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_private_progress as fixture
import gwstack_operator as op


class Operator(unittest.TestCase):
    def setUp(self):
        f = self.f = fixture.PrivateReturn()
        f.setUp()
        self.addCleanup(f.doCleanups)
        for row in f.live.rows.values():
            row["parent"] = None
            row["inverseRelations"] = fixture.sim.page()
        tasks = {"T1": ["DEMO-1"], "T2": ["DEMO-2"]}
        plan = fixture.p.preview("demo", "DEMO", tasks, query=f.live.query)
        self.cfg = dict(repo=str(f.live.root), state_dir=str(f.live.root / "state"), provider="codex",
                        codex=dict(ticket_checks={"T1": ["checks.1"], "T2": ["checks.2"]}),
                        delivery=dict(tickets=list(f.session.scope), linear_team="DEMO",
                        linear_project_id="demo", feature="feature", repository="demo/repo",
                        rolling_delivery=True, enabled=True, autonomous=True, publish_tickets=True,
                        allow=["ticket-pr", "merge", "move"], linear_completion=dict(issues=list(f.session.scope))))
        self.report = dict(status="window_checked", head=f.head, holds=[],
                           delivery=dict(status="prerequisites_present", remote_head=f.head),
                           queue=dict(head=f.head, count=2, holds={}, deferred={}, next=dict(plan=plan)))
        f.worker["execution"].update(repository="demo/repo", branch="feature")
        f.session.grant = op.digest(f.worker)
        bindings = {i:dict(id=v["key"], touches=v["paths"]) for i,v in f.session.scope.items()}
        self.bindings = bindings
        self.enterContext(patch.object(op.r.delivery, "publication_scope", return_value=bindings))
        self.ref = self.enterContext(patch.object(op.r.delivery, "check_ref"))
        self.existing = self.enterContext(patch.object(op.r.delivery, "api", return_value=[]))
        self.enterContext(patch.object(op.r, "paused", return_value=False))
        self.claims = self.enterContext(patch.object(op.r.owners, "load", return_value=[]))
        pins = op.approval_inputs(self.cfg, self.report, f.worker["execution"], f.session.scope)
        self.approval = dict(run=f.worker["run"], grant=f.session.grant, approved=True, approval="test", inputs=pins)
        self.seal = op.digest(self.approval)
        self.authorized = True

    def open(self):
        f = self.f
        return op.Window(self.cfg, self.report, f.worker, f.session, f.live.query, self.approval,
                         lambda seal: self.authorized and self.seal == seal)

    def test_draft_created_during_dispatch_prevents_duplicate_claim(self):
        window = self.open()
        self.existing.return_value = [dict(number=201, state="open", draft=True, merged_at=None,
            title="New draft", body="", base=dict(ref="feature",repo=dict(full_name="demo/repo")),
            head=dict(ref=op.r.delivery.ticket_branch("feature","DEMO-1"),sha="a"*40))]
        with self.assertRaisesRegex(ValueError,"existing PR #201"):
            window.exchange(self.run_worker)
        self.assertEqual(self.f.live.rows["DEMO-1"]["state"]["name"],"Todo")
        self.assertEqual(window.state,"unconfirmed")

    def run_worker(self, worker, send):
        f = self.f
        self.assertNotIn("linear_progress", worker)
        self.assertNotIn("delivery", worker)
        for i in (1, 2):
            def event(phase, **extras):
                return send(dict(dict(grant=f.session.grant, phase=phase, ticket=f"DEMO-{i}",
                                      head=f.session.head), **extras))
            event("pickup")
            self.assertEqual(event("verify", broken=True), "regression")
            event("verify")
            event("integrate")
            event("accepted", head=str(i)*40)
        event("finish")
        return f.receipt()

    def test_closed_return_rechecks_host_and_never_proves_qa(self):
        window = self.open()
        self.assertEqual(window.exchange(self.run_worker), "returned")
        self.assertEqual(len(self.f.live.changes), 4)
        with self.assertRaises(ValueError):
            window.exchange(self.run_worker)
        with patch.object(op.r, "loop", return_value=[]) as verify:
            self.assertEqual(asyncio.run(window.review(lambda *_: None)), "host-held")
            self.assertIn("returned", verify.call_args.kwargs)
        with self.assertRaises(ValueError):
            window.advance("profile")
        self.assertEqual(len(self.f.live.changes), 4)

    def test_unconfirmed_transport_not_replayed(self):
        window = self.open()
        def disconnect(worker, send):
            send(dict(grant=self.f.session.grant, phase="pickup", ticket="DEMO-1", head=self.f.head))
            raise TimeoutError()
        with self.assertRaises(TimeoutError):
            window.exchange(disconnect)
        with self.assertRaises(ValueError):
            window.exchange(disconnect)
        with self.assertRaises(FileExistsError):
            self.open()
        self.assertEqual(len(self.f.live.changes), 1)

    def test_intermediate_group_persists_all_rounds_without_feature_approval(self):
        self.report["queue"].update(count=3, deferred={"DEMO-3": ["worker_capacity"]})
        self.cfg["delivery"]["tickets"].append("DEMO-3")
        self.cfg["delivery"]["linear_completion"]["issues"].append("DEMO-3")
        self.cfg["codex"]["ticket_checks"]["T3"] = ["checks.3"]
        self.approval["inputs"] = op.approval_inputs(
            self.cfg, self.report, self.f.worker["execution"], self.f.session.scope)
        self.seal = op.digest(self.approval)
        window = self.open()
        window.exchange(self.run_worker)
        rows = [dict(ticket=k, base=window.base) for k in ("T1", "T2")]
        async def simulate(cfg, **kwargs):
            callback = kwargs["checkpoint_return"]
            with patch.object(op.r.delivery, "integrated_units", return_value=rows[:1]):
                with self.assertRaisesRegex(ValueError, "stale group"):
                    callback("feature", "3"*40)
            with patch.object(op.r.delivery, "integrated_units", return_value=rows):
                callback("feature", "3"*40)
            return []
        with patch.object(op.r, "loop", side_effect=simulate), patch.object(op.r.ship, "pin"):
            self.assertEqual(asyncio.run(window.review(lambda *_: None)), "integrated")
        data = json.loads(window.path.read_bytes())
        self.assertEqual(data["deferred"], ["DEMO-3"])
        self.assertEqual(data["units"], {v["ticket"]: op.digest(v) for v in rows})
        self.assertFalse(data["qa_ready"])
        self.assertFalse((window.path.parent/"qa-delivery.json").exists())
        with self.assertRaises(ValueError):
            window.advance("profile")

    def test_landing_pins_squash_not_topic_and_never_replays_uncertain_write(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.cfg["delivery"]["landing_repo"] = str(root)
        self.approval["inputs"] = op.approval_inputs(
            self.cfg, self.report, self.f.worker["execution"], self.f.session.scope)
        self.seal = op.digest(self.approval)
        window = self.open()
        window.prs = {"DEMO-1": 11, "DEMO-2": 12}
        window.publications = {k:dict(pr=pr, head="6"*40, base=window.base) for k,pr in window.prs.items()}
        window.mark("ci")
        landed = "7"*40
        result = dict(action="merge", pr=11, status="confirmed", head="6"*40,
                      base_head=window.base, merged=landed)
        self.enterContext(patch.object(op.r.shadow, "origin", return_value="demo/repo"))
        self.enterContext(patch.object(op.r.owners, "lock"))
        pin = self.enterContext(patch.object(op.r.ship, "pin"))
        act = self.enterContext(patch.object(op.r.delivery, "autodeliver", return_value=result))
        window.advance("profile")
        self.assertEqual(act.call_args.args[0]["repo"], str(root))
        self.assertNotEqual(window.cfg["repo"], str(root))
        ledger = json.loads(window.path.read_bytes())
        self.assertEqual(ledger["landings"], {"DEMO-1": dict(pr=11, head="6"*40, base=window.base, merged=landed)})
        with patch.dict(window.landings, clear=True), self.assertRaisesRegex(ValueError, "publication journal"):
            window.advance("profile")
        self.assertEqual(act.call_count, 1)
        self.assertEqual((ledger["head"], ledger["published"], ledger["prs"]), (landed, landed, window.prs))
        pin.side_effect = op.r.ship.Stop("sync first")
        with self.assertRaises(op.r.ship.Stop):
            window.advance("profile")
        self.assertEqual(pin.call_args.args[-1], landed)
        self.assertEqual(window.state, "landed")
        pin.side_effect = None
        act.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            window.advance("profile")
        with self.assertRaises(ValueError):
            window.advance("profile")
        self.assertEqual(act.call_count, 2)
        self.assertEqual(json.loads(window.path.read_bytes())["published"], landed)

    def test_unrelated_or_nested_landing_checkout_is_rejected(self):
        separate = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.cfg["delivery"]["landing_repo"] = str(separate)
        with patch.object(op.r.shadow, "origin", return_value="other/project"), self.assertRaises(ValueError):
            op.landing_config(self.cfg, self.f.head)
        self.cfg["delivery"]["landing_repo"] = self.cfg["repo"]
        with self.assertRaises(ValueError):
            op.landing_config(self.cfg, self.f.head)

    def test_reservation_or_revocation_after_approval(self):
        window = self.open()
        self.claims.return_value = [dict(state="running", tickets=["T1"], paths=["app.ts"], checks=[])]
        with self.assertRaisesRegex(ValueError, "Ownership"):
            window.exchange(self.run_worker)
        self.claims.return_value = []
        self.authorized = False
        with self.assertRaisesRegex(ValueError, "approval"):
            window.exchange(self.run_worker)
        self.assertFalse(self.f.live.changes)

    def test_stale_plan_or_wrong_branch(self):
        original = copy.deepcopy(self.report)
        self.report["queue"]["next"]["plan"]["versions"]["DEMO-1"][1] = "changed"
        with self.assertRaises(ValueError):
            self.open()
        self.report = original
        self.f.worker["execution"]["branch"] = "sprint"
        with self.assertRaises(ValueError):
            self.open()
        self.assertFalse(self.f.live.changes)

    def test_successor_uses_fresh_tracker_and_does_not_repeat_a_reviewed_group(self):
        f = self.f
        self.report["queue"].update(count=3, deferred={"DEMO-4": ["worker_capacity"]})
        self.cfg["delivery"]["tickets"].append("DEMO-4")
        self.cfg["delivery"]["linear_completion"]["issues"].append("DEMO-4")
        self.cfg["codex"]["ticket_checks"]["T4"] = ["checks.4"]
        identity = dict(host="runner-a", slot="primary", engine="d"*64, profile="a"*64)
        f.worker["execution"].update(identity)
        f.session.grant = op.digest(f.worker)
        self.approval.update(grant=f.session.grant, inputs=op.approval_inputs(
            self.cfg, self.report, f.worker["execution"], f.session.scope))
        self.seal = op.digest(self.approval)
        prior = self.open()
        prior.exchange(self.run_worker)
        units = [dict(ticket=k, base=prior.base) for k in ("T1", "T2")]
        self.enterContext(patch.object(op.r.delivery, "integrated_units", return_value=units))
        self.enterContext(patch.object(op.r.ship, "pin"))
        async def review(cfg, **kwargs):
            kwargs["checkpoint_return"]("feature", "3"*40)
            return []
        with patch.object(op.r, "loop", side_effect=review):
            self.assertEqual(asyncio.run(prior.review(lambda *_: None)), "integrated")
        cfg = dict(self.cfg, repo=self.enterContext(tempfile.TemporaryDirectory()))
        f2 = fixture.PrivateReturn()
        f2.setUp()
        self.addCleanup(f2.doCleanups)
        f2.worker.update(run="9"*32)
        f2.worker["execution"].update(f.worker["execution"], head="4"*40, scope="a"*64,
                                      base="c"*40, config="d"*64, targets={"ship": {"model":"test"}})
        record = f2.worker["execution"]
        f2.session.head, f2.session.chain = record["head"], [record["head"]]
        f2.session.scope = {"DEMO-4": dict(key="T4", paths=["export.ts"])}
        f2.session.grant = op.digest(f2.worker)
        bindings = {"DEMO-4":dict(id="T4", touches=["export.ts"])}
        self.enterContext(patch.object(op.r.delivery, "publication_scope", return_value=bindings))
        def project(cfg, query, *, reviewed):
            self.assertEqual([c["tickets"] for c in reviewed], [["T1"], ["T2"]])
            result = copy.deepcopy(self.report)
            plan = fixture.p.preview("demo","DEMO",{"T4":["DEMO-4"]},query=query)
            result["queue"].update(deferred={"DEMO-1":["reserved"],"DEMO-2":["reserved"]},
                                   next=dict(plan=plan), coverage=dict(total=3,mapped=3,missing=[]))
            return result
        self.enterContext(patch.object(op.batches, "preflight", side_effect=project))
        def preflight():
            return prior.next_report(cfg, record, f.live.query)
        with self.assertRaisesRegex(ValueError, "separate checkout"):
            prior.next_report(self.cfg, record, f.live.query)
        with patch.dict(record, host="runner-b"), self.assertRaises(ValueError):
            preflight()
        with patch.dict(f.live.rows["DEMO-1"], updatedAt="owner-edit"), self.assertRaises(ValueError):
            preflight()
        with patch.dict(units[0], ticket="changed"), self.assertRaises(ValueError):
            preflight()
        with patch.dict(self.cfg["codex"], parallel_builders=1), self.assertRaises(ValueError):
            preflight()
        report = preflight()
        with patch.dict(record, profile="b"*64), self.assertRaisesRegex(ValueError, "profile changed"):
            prior.validate_successor(cfg, record, report)
        with patch.dict(bindings["DEMO-4"], touches=["APP.ts"]), self.assertRaisesRegex(ValueError, "Conflicting"):
            prior.validate_successor(cfg, record, report)
        auth = dict(run=f2.worker["run"], grant=f2.session.grant, approved=True, approval="fixture",
                    inputs=op.approval_inputs(cfg,report,record,f2.session.scope))
        second = op.Window(cfg,report,f2.worker,f2.session,f.live.query,auth,lambda s:s==op.digest(auth),
                           previous=prior)
        def launch(grant, send):
            for phase in ("pickup", "verify", "integrate", "accepted", "finish"):
                send(dict(grant=f2.session.grant, phase=phase, ticket="DEMO-4",
                          head="8"*40 if phase=="accepted" else f2.session.head))
            return f2.receipt()
        with patch.dict(f.live.rows["DEMO-1"], updatedAt="owner-edit"), self.assertRaises(ValueError):
            second.exchange(launch)
        self.assertEqual(len(f.live.changes), 4)
        self.assertEqual(second.exchange(launch), "returned")
        self.assertEqual(len(f.live.changes), 6)
        self.assertEqual([key for key,_ in f.live.changes].count("DEMO-4"), 2)
        self.assertEqual(json.loads(second.path.read_bytes())["predecessor"], prior.checkpoint_id)
        with self.assertRaisesRegex(ValueError, "existing continuation"):
            preflight()

    def test_new_product_source_requires_version_three_and_full_tree_absence(self):
        name = "web/Invoice.ts"
        self.bindings["DEMO-1"]["touches"] = [name]
        probe = dict(state="ready", ids={"T1":"DEMO-1", "T2":"DEMO-2"}, tickets=["DEMO-1", "DEMO-2"],
                     initial=["DEMO-2", "DEMO-1"], host_return=3, source_candidates={"DEMO-1":[name]})
        tree = b"100644 blob a\tweb/other.ts\0" + b"100644 blob b\ttest.ts\0"
        with patch.object(op.r.ship, "pin"), patch.object(op.subprocess, "check_output", return_value=tree) as git:
            self.assertEqual(op.worker_scope(self.cfg, self.report, probe)["DEMO-1"]["new_sources"], [name])
            for change in (dict(host_return=2), dict(source_candidates={}), dict(test_candidates={"DEMO-1":[name]})):
                with patch.dict(probe, change), self.assertRaises(ValueError):
                    op.worker_scope(self.cfg, self.report, probe)
            git.return_value = tree + b"100644 blob c\tweb/Invoice.ts\0"
            with self.assertRaises(ValueError):
                op.worker_scope(self.cfg, self.report, probe)

    def test_mixed_plan_preserves_internal_spaces_and_rejects_empty_paths(self):
        plan = ("## Milestone 0\n| ID | Linear | Touches |\n"
                "| T1 | DEMO-1 | web/Old File.ts, service/New.cs, tests/new.spec.ts |\n")
        rows = op.r.gwstack.plan_bindings(plan, ["DEMO-1"])
        self.assertEqual(rows["DEMO-1"]["touches"], ["web/Old File.ts","service/New.cs","tests/new.spec.ts"])
        invalid = op.r.gwstack.plan_bindings(plan.replace(", service", ", , service"), ["DEMO-1"])
        with self.assertRaises(ValueError):
            op.r.owners.path_scope(invalid["DEMO-1"]["touches"])

    def test_omitted_test_is_not_a_new_test(self):
        self.bindings["DEMO-1"]["touches"] = ["e2e/actions.spec.ts"]
        probe = dict(state="ready", ids={"T1":"DEMO-1", "T2":"DEMO-2"},
                     tickets=["DEMO-1", "DEMO-2"], initial=["DEMO-2", "DEMO-1"],
                     host_return=2, test_candidates={"DEMO-1":["e2e/actions.spec.ts"]})
        tree = b"100644 blob a\te2e/other.ts\0" + b"100644 blob b\ttest.ts\0"
        with patch.object(op.r.ship, "pin"), patch.object(op.subprocess, "check_output", return_value=tree) as git:
            scope = op.worker_scope(self.cfg, self.report, probe)
            self.assertEqual(scope["DEMO-1"]["new_tests"], probe["test_candidates"]["DEMO-1"])
            for name in ("e2e/actions.spec.ts", "e2e/ACTIONS.spec.ts"):
                git.return_value = tree + b"100644 blob c\t" + name.encode() + b"\0"
                with self.assertRaises(ValueError):
                    op.worker_scope(self.cfg, self.report, probe)
            git.return_value = tree
            probe["initial"].pop()
            with self.assertRaises(ValueError):
                op.worker_scope(self.cfg, self.report, probe)

    def test_desk_refuses_partial_staging_and_rechecks_on_start(self):
        f = self.f
        record = dict(repository="demo/repo", project="demo", host="test-machine", slot="primary",
                      branch="feature", head=f.head, base="e"*40, config="c"*64, engine="d"*64, scope="a"*64)
        targets = {"ship": {"model": "fixture", "effort": "high"}}
        f.worker["execution"].update(record, targets=targets)
        f.session.grant = op.digest(f.worker)
        self.cfg["codex"]["run_sessions"] = "continuous"
        self.cfg["delivery"]["worker_targets"] = targets
        self.report["queue"]["coverage"] = dict(total=2, mapped=1, missing=["DEMO-2"])
        self.enterContext(patch.object(op.batches, "preflight", return_value=self.report))
        self.enterContext(patch.object(op, "worker_scope", return_value=f.session.scope))
        calls = []
        def remote(binding, action, *args):
            self.assertEqual(binding, record)
            calls.append(action)
            if action == "check":
                return dict(execution=f.worker["execution"])
            return self.run_worker(*args)
        with self.assertRaisesRegex(ValueError, "full queue"):
            op.north_star_preview(self.cfg, record, remote, f.live.query)
        self.assertFalse(calls)
        self.report["queue"]["coverage"].update(mapped=2, missing=[])
        preview = op.north_star_preview(self.cfg, record, remote, f.live.query)
        self.approval.update(inputs=preview["binding"], grant=f.session.grant)
        seal = op.digest(self.approval)
        def start():
            return asyncio.run(op.north_star_run(self.cfg, record, remote, f.live.query,
                self.approval, f.worker, lambda s: s == seal, lambda *_: f.session, lambda *_: None))
        with patch.dict(f.worker, linear_progress={}):
            with self.assertRaises(ValueError):
                start()
        self.assertEqual(calls, ["check"])
        with patch.object(op.r, "loop", return_value=[]):
            self.assertEqual(start().state, "host-held")
        self.assertEqual(calls, ["check", "check", "run"])
        self.assertEqual(len(f.live.changes), 4)
