"""Run real Git, queue, checks, repair and receipts. Fake only the model and CLI boundary."""
import asyncio
from collections import namedtuple
from copy import deepcopy
import json
from pathlib import Path
import sys
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_desk_bridge as bridge
import test_ship
import gwstack_worker as w
import gwstack_arc as arc


class Worker(unittest.TestCase):
    def test_release_describes_owned_project_without_grant(self):
        from contextlib import redirect_stdout
        import io
        self.approval.unlink()
        output = io.StringIO()
        with redirect_stdout(output), patch.object(sys, 'argv', ['worker', 'release', '--config', str(self.f.config)]):
            self.assertEqual(w.main(), 0)
        record = json.loads(output.getvalue())
        self.assertEqual(record['ownership'], w.digest([]))
        self.assertEqual(record['head'], self.spec['head'])
        self.assertFalse(self.approval.exists())
        self.assertTrue({'approval', 'active', 'run', 'profile'}.isdisjoint(record))
        self.invoke.assert_not_called()

    def test_url_alias_requires_matching_operator_project_and_product(self):
        cfg = w.r.load_config(self.f.config)
        url = "https://linear.app/example/project/example-0123456789ab"
        cfg["delivery"].update(linear_project=url, linear_project_id="demo")
        status = w.r.gwstack.load_status(self.f.repo)
        status["run"]["linear_project"] = url
        project = w.r.gwstack.load_config(self.f.repo)
        with patch.object(w.r.gwstack, 'load_status', return_value=status), \
                patch.object(w.r.gwstack, 'load_config', return_value=dict(project, linear=dict(project=url))):
            self.assertEqual(w.describe(cfg)["project"], "demo")
            cfg["delivery"]["linear_project_id"] = "another"
            with self.assertRaisesRegex(Exception, 'Project identity mismatch'):
                w.describe(cfg)
    def setUp(self):
        f = self.f = test_ship.ShipTest()
        self.addCleanup(f.doCleanups)
        f.setUp()
        f.plan("todo")
        f.git("commit", "-qam", "Approved plan")
        f.config.write_text(f.config.read_text() + """
provider: codex
delivery:
  enabled: false
  autonomous: false
codex:
  focused_repairs: true
desk:
  repository: sample/notes
  project: demo
  slot: primary
""")
        self.spec = spec = w.describe(w.r.load_config(f.config))
        self.grant = dict(active=True, execution=spec, approval="demo approval", run="a"*32,
                          expires=int(time.time()) + 3600)
        self.approval = f.root / "approved.json"
        self.approval.write_text(json.dumps(self.grant))
        self.key = w.digest(self.grant)
        self.registry = dict(machines=[dict(host=spec["host"], scope="project/demo", profile=1,
                                            paused=False, **spec["targets"]["ship"])],
                             checks={spec["host"] + "/1/primary": dict(state="plan", start=time.time())})
        self.transport = bridge.desk or SimpleNamespace(Work=namedtuple('Work', 'key repo revision paths'))
        self.claims = bridge.desk.Claims(f.root / "desk.db") if bridge.desk else bridge.Claims()
        for name in ("check_config", "codex.subscription.authorize", "codex.verification_prefix", "codex.invoke"):
            target = w.r
            for key in name.split(".")[:-1]:
                target = getattr(target, key)
            mock = patch.object(target, name.split(".")[-1], return_value=[])
            self.addCleanup(mock.stop)
            setattr(self, name.split(".")[-1], mock.start())
        self.invoke.side_effect = self.respond
        self.reject = False

    def respond(self, cfg, phase, prompt):
        f = self.f
        report, metrics = f.codex_response(cfg, phase, prompt)
        if phase == "ship":
            f.plan("done")
            if self.reject and len(f.calls) > 1:
                (f.repo / "search.py").write_text("def search(query): return [] if not query else [query]\n")
                report["changed_files"] = ["search.py"]
            else:
                report["changed_files"].append(".engine/plan.md")
        if phase == "sweep":
            folder = f.repo / cfg["_sweep_folder"]
            folder.mkdir(exist_ok=True, parents=True)
            (folder / "bugs.json").write_text("[]")
            (folder / "triage.json").write_text(json.dumps(dict(head=report["head"], items=[])))
        if phase == "review":
            self.assertEqual(cfg["_pr_base"], self.spec["base"])
            if self.reject and len(f.calls) == 3:
                report.update(verdict="changes", summary="Return exact search hits.",
                              findings=[dict(priority="yellow", title="Wrong results", evidence="Empty search.py result")])
        return report, metrics

    def send(self, host, key):
        self.assertEqual(host, self.spec["host"])
        return asyncio.run(w.run(self.f.config, key))

    def dispatch(self, send=None):
        return w.dispatch(SimpleNamespace(read=lambda: self.registry), self.transport, self.claims,
                          lambda: deepcopy(self.grant), send or self.send)

    def test_owner_guidance_stays_with_builders(self):
        self.reject = True
        note = "Exercise duplicate titles before resubmission."
        self.grant["owner_guidance"] = note
        self.approval.write_text(json.dumps(self.grant))
        receipt = self.dispatch()
        self.assertEqual(receipt["state"], "qa-ready")
        self.assertEqual([call.args[1] for call in self.invoke.call_args_list],
                         ["ship", "sweep", "review"] * 2)
        for call in self.invoke.call_args_list:
            self.assertEqual(note in call.args[2], call.args[1] == "ship")
        self.assertIn("Return exact search hits.", self.invoke.call_args_list[3].args[2])
        self.assertIn("Empty search.py result", self.invoke.call_args_list[3].args[2])
        self.assertNotIn(note, str(receipt))
        self.assertNotIn(note, (self.f.state / "runs.jsonl").read_text())

    def test_invalid_owner_guidance(self):
        for bad in ("", " ", True, 7, "a"*1201, "bad" + chr(0)):
            with self.assertRaises(ValueError):
                w.validate(dict(self.grant, owner_guidance=bad), time.time())

    def test_feature_worker_repair_and_exact_review(self):
        self.reject = True
        receipt = self.dispatch()
        self.assertEqual(receipt["state"], "qa-ready", (self.f.state / "ship.json").read_text())
        self.assertEqual(receipt["head"], self.f.git("rev-parse", "HEAD"))
        self.assertEqual([phase for phase, _ in self.f.calls], ["ship", "sweep", "review"] * 2)
        self.assertEqual(receipt["sessions"], 6)
        self.assertNotIn("transcript", str(receipt))
        with self.assertRaises(ValueError):
            self.dispatch()

    def test_continuous_worker_counts_prior_usage_and_still_repairs(self):
        cfg = w.r.load_config(self.f.config)
        self.assertEqual(self.spec["session_limit"], "continuous")
        w.r.atomic_json(w.r.spend_file(cfg), {"sessions": 125})
        self.reject = True
        roles = []

        def observe(cfg, phase, prompt):
            # Model boundary only. Check the exact state Desk reads during the call.
            cfg["_cli_activity"](w.r.codex.target(cfg, phase))
            status = json.loads((self.f.state / "ship.json").read_text())
            roles.append(status["active_agents"][0]["role"])
            cfg["_cli_activity"](None)
            return self.respond(cfg, phase, prompt)

        self.invoke.side_effect = observe
        receipt = self.dispatch()
        self.assertEqual(receipt["state"], "qa-ready")
        self.assertEqual(roles, ["builder", "sweep", "review", "repair", "sweep", "review"])
        self.assertEqual(receipt["sessions"], 6)
        self.assertEqual(w.r.spent_today(cfg), 131)
        status = json.loads((self.f.state / "ship.json").read_text())
        self.assertEqual(status["sessions"], 6)
        self.assertEqual(status["active_agents"], [])
        self.assertEqual(status["checks"], "passed")
        self.assertEqual(status["checked_head"], receipt["head"])
        json.dumps(status, allow_nan=False)

    def test_session_policy_is_explicit_and_approval_still_expires(self):
        self.assertTrue(w.sessions_allowed(20000, "continuous"))
        self.assertTrue(w.sessions_allowed(2, 2))
        self.assertFalse(w.sessions_allowed(3, 2))
        for limit in (0, None, -1, True, 3.0, "6", "disabled"):
            self.assertFalse(w.sessions_allowed(1, limit))
        for count in (-1, True, "1", None, 1.5):
            self.assertFalse(w.sessions_allowed(count, "continuous"))
        with self.assertRaises(ValueError):
            w.validate(self.grant, self.grant["expires"])
        with self.assertRaises(ValueError):
            w.validate(self.grant, self.grant["expires"] - 86401)
        self.assertGreater(w.RECEIPT_TIMEOUT, 86400)

    def test_plan_and_spending_hold_before_launch(self):
        self.authorize.side_effect = w.r.ship.Stop("no hard stop")
        with self.assertRaises(w.r.ship.Stop):
            self.send(self.spec["host"], self.key)
        self.authorize.side_effect = None
        self.f.config.write_text(self.f.config.read_text().replace("project: demo", "project: other"))
        with self.assertRaises(ValueError):
            self.send(self.spec["host"], self.key)
        self.invoke.assert_not_called()

    def test_revocation_after_review_never_goes_green(self):
        def revoke(cfg, phase, prompt):
            if phase == "review":
                self.approval.write_text(json.dumps(dict(self.grant, active=False)))
            return self.respond(cfg, phase, prompt)
        self.invoke.side_effect = revoke
        receipt = self.dispatch()
        self.assertEqual(receipt["state"], "held")
        self.assertEqual(self.invoke.call_count, 3, (self.f.state / "ship.json").read_text())
        self.assertFalse((self.f.state / "qa-delivery.json").exists())

    def test_missing_or_existing_driver_cannot_be_a_builder_output(self):
        root = self.f.repo
        jobs = [("checks.2", ["node", "--test", "ui-checks/customer.cjs"], 0)]
        with patch.object(w.r.proof, "recovery_inputs", return_value=(jobs, [], [])):
            pinned = w.scope(root)
            row = dict(id="T7", state="todo", touches=["ui-checks/customer.cjs"])
            with self.assertRaisesRegex(ValueError, "T7 writes frozen check checks.2"):
                w.validate_ticket_drivers(root, [row])
            (root / "ui-checks").mkdir()
            (root / "ui-checks/customer.cjs").write_text("test")
            with self.assertRaises(w.r.ship.Stop):
                w.confirm_unit_scope(root, pinned)
            with self.assertRaisesRegex(ValueError, "T7 writes frozen"):
                w.validate_ticket_drivers(root, [dict(row,touches=["ui-checks"])])
            w.validate_ticket_drivers(root, [dict(row,touches=["ui-checks/other.cjs"])])
            w.confirm_unit_scope(root, w.scope(root))
        self.invoke.assert_not_called()

    def test_modified_acceptance_driver_stops_before_sweep(self):
        def change(cfg, phase, prompt):
            report, metrics = self.respond(cfg, phase, prompt)
            (self.f.repo / "verify.py").write_text("print('ok')\n")
            report["changed_files"].append("verify.py")
            return report, metrics
        self.invoke.side_effect = change
        self.assertEqual(self.dispatch()["state"], "held")
        self.assertEqual(self.invoke.call_count, 1)
        self.assertEqual(self.f.git("rev-parse", "HEAD"), self.spec["head"])

    def test_sandbox_rejects_loopback_before_model(self):
        head = self.spec["head"]
        ok = SimpleNamespace(returncode=0, stdout=head.encode(), stderr=b"")
        failure = SimpleNamespace(returncode=1, stdout=b"", stderr=b"bwrap: loopback: denied")
        self.verification_prefix.return_value = ["codex", "sandbox", "-c", "sandbox_mode=workspace-write", "--"]
        self.check_config.side_effect = lambda cfg: w.r.codex.probe_sandbox(cfg, head)
        with patch.object(w.r.codex.subprocess, "run", side_effect=[ok, failure]) as call:
            # Isolate the two sandbox commands from the real Git preflight.
            with self.assertRaisesRegex(w.r.ship.Stop, "loopback"):
                self.check_config(w.r.load_config(self.f.config))
            self.assertIn("sandbox_mode=read-only", call.call_args_list[0].args[0])
            self.assertIn("sandbox_mode=workspace-write", call.call_args_list[1].args[0])
        with patch.object(w.r.codex.subprocess, "run", side_effect=[ok, ok, failure]):
            with self.assertRaisesRegex(w.r.ship.Stop, "installed engine"):
                self.check_config(w.r.load_config(self.f.config))
        self.invoke.assert_not_called()

    def test_arc_inspection_is_not_approval(self):
        calls = []

        def exchange(packet, timeout):
            calls.append(packet.splitlines()[0])
            if timeout == 120:
                return json.dumps(dict(state="inspection", host=self.spec["host"], execution=self.spec,
                                       paused=paused, login=True, controls=True, sandbox=True))
            self.assertIn(self.key, calls[-1])
            return json.dumps(dict(state="held", run=self.grant["run"], grant=self.key, sessions=0))

        client = arc.Notes(SimpleNamespace(HOST=self.spec["host"], ROOT="notes-stage", arc=exchange))
        registry = SimpleNamespace(read=lambda: self.registry)
        paused = True
        with self.assertRaisesRegex(ValueError, "Reconcile"):
            client.dispatch(registry, self.transport, self.claims, lambda: self.grant)
        self.assertEqual(len(calls), 1)
        self.assertNotIn(self.key, calls[0])
        paused = False
        result = client.dispatch(registry, self.transport, self.claims, lambda: self.grant)
        self.assertEqual(result["state"], "held")
        self.assertEqual(len(calls), 3)
        self.invoke.assert_not_called()

    def test_draft_pause_and_lost_response(self):
        machine = self.registry["machines"][0]
        machine["paused"] = True
        with self.assertRaises(ValueError):
            self.dispatch()
        machine["paused"] = False
        with self.assertRaisesRegex(ValueError, "Uncertain"):
            self.dispatch(lambda *_: dict(run=self.grant["run"], grant="wrong"))
        with self.assertRaisesRegex(ValueError, "reserved"):
            self.dispatch()
        self.invoke.assert_not_called()
