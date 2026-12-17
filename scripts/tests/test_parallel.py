"""The Codex worker boundary is isolated and only complete batches reach the feature."""
import asyncio
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gwstack_factory as factory

r = factory.r


class BatchTests(unittest.TestCase):
    def isolated_host(self):
        self.rolling()
        self.cfg.update(delivery=dict(enabled=False, autonomous=False, allow=[]),
                        desk=dict(slot="primary", project="demo", repository="example/demo"))
        self.cfg["loop"]["verification"]="feature"
        digest=r.proof.prepare_portable(self.cfg)
        self.cfg["codex"].update(portable_build_only=True, portable_contract=digest)
        self.cfg["_admit_unit"]=lambda *args: None

    def test_ticket_only_probes_ship_without_authorizing_sweep(self):
        self.isolated_host()
        with patch.object(r.codex, "cli", return_value="/usr/bin/codex"), \
                patch.object(r.codex, "require_chatgpt"), patch.object(r.codex.subscription,"authorize"), \
                patch.object(r.codex,"probe_sandbox"), patch.object(r.codex,"environment",return_value={}):
            self.assertFalse(r.codex.check(self.cfg))
        with self.assertRaisesRegex(r.ship.Stop, "feature-level"):
            r.codex.preflight(self.cfg,"sweep")

    def test_ticket_only_ends_at_private_host_gate(self):
        self.isolated_host()
        def respond(cfg, phase, prompt):
            self.phases.append(phase)
            self.assertTrue(cfg.get("_ticket"))
            return factory.scripted(cfg,phase,prompt)
        with patch.object(r.codex,"invoke",side_effect=respond), \
                patch.object(r.codex,"verification_prefix",return_value=[]), \
                patch.object(r.proof,"_job",return_value=(0,None)), \
                patch.object(r.proof,"plan",side_effect=AssertionError("Full QA on a ticket worker")):
            steps=asyncio.run(r.loop(self.cfg,notify=self.notes.append,authorize_phase=lambda *args:None))
        self.assertFalse(r.completed(steps))
        self.assertIn("Ticket checks complete",steps[-1]["report"]["summary"],self.notes)
        self.assertCountEqual(self.phases,["ship","ship","review","review"])
        import json
        record=json.loads((Path(self.cfg["state_dir"])/"host-return.json").read_text())
        self.assertFalse(record["qa_ready"])
        self.assertEqual(record["tickets"],["DEMO-2","DEMO-3"])
        self.assertEqual(record["head"],factory.git(self.repo,"rev-parse","HEAD"))
        self.assertNotEqual(factory.git(self.repo,"rev-parse","HEAD"),self.start)

    def test_ticket_only_private_regression_repair_and_return(self):
        self.isolated_host()
        accepted, attempts, reviews = {}, [], []
        def verify(key, checkout, base, tip, live, delta):
            self.assertEqual(live, factory.git(self.repo, "rev-parse", "HEAD"))
            self.assertEqual(tip, factory.git(checkout, "rev-parse", "HEAD"))
            self.assertIn(tip, reviews)
            if key == "DEMO-2":
                attempts.append(tip)
                if "retry test" not in Path(checkout, "service.py").read_text():
                    return "regression"
            return "pass"
        def finish(head, keys):
            self.assertEqual(head, factory.git(self.repo, "rev-parse", "HEAD"))
            self.assertEqual(sorted(accepted), keys)
            return "a"*64
        self.cfg.update(_host_verify=verify, _host_finish=finish,
                        _host_integrated=lambda key,tip,live: accepted.update({key:tip}))
        def respond(cfg, phase, prompt):
            self.phases.append(phase)
            report, usage = factory.scripted(cfg, phase, prompt)
            if phase == "review":
                reviews.append(report["head"])
            if phase == "ship" and cfg["_ticket"] == "DEMO-2" and attempts:
                self.assertIn("independent host regression", prompt)
                with Path(cfg["repo"], "service.py").open("a") as file:
                    file.write("# retry test")
            return report, usage
        with patch.object(r.codex, "invoke", side_effect=respond), \
                patch.object(r.codex, "verification_prefix", return_value=[]), \
                patch.object(r.proof, "_job", return_value=(0,None)):
            steps = asyncio.run(r.loop(self.cfg, notify=self.notes.append, authorize_phase=lambda *args:None))
        self.assertEqual(steps[-1].get("state"), "returned", self.notes)
        self.assertFalse(r.completed(steps))
        self.assertFalse(steps[-1]["qa_ready"])
        self.assertEqual(len(set(attempts)), 2)
        self.assertEqual(accepted["DEMO-2"], attempts[-1])
        self.assertCountEqual(self.phases, ["ship", "review"]*3)

    def test_ticket_only_rejects_missing_approval_and_publication(self):
        self.isolated_host()
        self.assertFalse(r.completed(self.drive(factory.scripted)))
        self.assertFalse(self.phases)
        with self.assertRaisesRegex(r.ship.Stop,"original host"):
            r.proof.run(self.cfg,"main","wrong","bad")
        self.cfg["delivery"]["enabled"]=True
        with self.assertRaisesRegex(r.ship.Stop,"without delivery"):
            r.check_acceptance(self.cfg)

    def test_ticket_only_project_marker_forbids_full_qa_without_profile(self):
        (self.repo/".engine/portable.json").write_text("{}")
        with self.assertRaisesRegex(r.ship.Stop,"original project"):
            r.proof.plan(self.repo)

    def test_ticket_only_rejects_drift_and_private_files(self):
        self.isolated_host()
        r.check_acceptance(self.cfg)
        private=self.repo/".engine/golden/files"
        private.mkdir(exist_ok=True)
        (private/"synthetic.txt").write_text("sample")
        with self.assertRaisesRegex(r.ship.Stop,"Private acceptance"):
            r.check_acceptance(self.cfg)
        (private/"synthetic.txt").unlink()
        self.cfg["codex"]["portable_contract"]="f"*64
        with self.assertRaisesRegex(r.ship.Stop,"contract changed"):
            r.check_acceptance(self.cfg)

    def test_rolling_check_must_be_approved_for_the_right_ticket(self):
        self.rolling()
        jobs = r.proof.plan(self.repo)[0]
        r.proof.ticket_policy(self.cfg, jobs)
        self.cfg["codex"]["ticket_checks"]["DEMO-2"] = ["checks.2"]
        with self.assertRaisesRegex(r.ship.Stop, "approved check mapping"):
            r.proof.ticket_policy(self.cfg, jobs)

    def rolling(self):
        self.use_units()
        self.cfg["codex"].update(rolling_queue=True, focused_repairs=True, parallel_builders="auto",
                                 portable_ticket_checks=["checks.1", "checks.2"])

    def test_rolling_reserves_outside_work_but_keeps_refilling(self):
        self.rolling()
        self.plan.write_text(factory.PLAN + """| HELD1 | Decision | frontend | | parked | | policy.js |
| ACTIVE1 | Existing writer | backend | | in_review | | library/ |
| FOLLOW1 | Wait on writer | backend | ACTIVE1 | todo | | child.js |
| COLLIDE1 | Same directory | backend | | todo | | Library/nested.js |
| LATER1 | Independent follow-up | frontend | DEMO-3 | todo | | later.js |
| GAP1 | Not verified yet | frontend | | todo | | untouched.js |
""", encoding="utf-8")
        opts = self.cfg["codex"]
        opts["ticket_checks"].update({k: ["checks.2"] for k in ("FOLLOW1", "COLLIDE1", "LATER1")})
        def keys(**kw):
            return {k for k,_ in r.parallel.select(self.cfg, 20, **kw)}
        self.assertEqual(keys(), {"DEMO-2", "DEMO-3"})
        self.assertEqual(keys(running={"DEMO-2"}), {"DEMO-3"})
        r.parallel._mark(self.plan, ["DEMO-3"])
        self.assertEqual(keys(running={"DEMO-2"}), {"LATER1"})
        r.parallel._mark(self.plan, ["DEMO-2", "LATER1"])
        self.assertFalse(keys())
        with self.assertRaisesRegex(r.ship.Stop, "without approved checks"):
            r.ship.work_left(self.cfg)
        opts["rolling_queue"] = False
        with self.assertRaises(r.ship.Stop):
            r.proof.ticket_policy(self.cfg, r.proof.plan(self.repo)[0])

    def test_rolling_keeps_shared_checks_and_paths_exclusive(self):
        self.rolling()
        opts = self.cfg["codex"]
        opts["ticket_checks"]["DEMO-3"] = ["checks.1"]
        self.assertEqual(len(r.parallel.select(self.cfg, 8)), 1)
        self.assertEqual(r.parallel.select(self.cfg, 8, running={"DEMO-2"}), [])
        opts["ticket_checks"]["DEMO-3"] = ["checks.2"]
        self.plan.write_text(factory.PLAN.replace("index.html", "SERVICE.PY"), encoding="utf-8")
        self.assertEqual(r.parallel.select(self.cfg, 8, running={"DEMO-2"}), [])
        opts["ticket_checks"]["UNKNOWN"] = ["checks.1"]
        self.assertEqual(r.parallel.select(self.cfg, 8), [])

    def test_rolling_unmapped_ticket_prevents_early_qa(self):
        self.rolling()
        del self.cfg["codex"]["ticket_checks"]["DEMO-3"]
        steps = self.drive(factory.scripted)
        self.assertFalse(r.completed(steps))
        self.assertEqual(self.phases, ["ship", "review"], self.notes)
        self.assertIn("without approved checks", steps[-1]["report"]["summary"])

    def test_paused_preview_is_never_dispatch(self):
        self.rolling()
        status = r.gwstack.load_status(str(self.repo))
        status["run"]["state"] = "paused"
        r.gwstack.save_status(str(self.repo), status)
        preview = r.parallel.queue.decide(self.repo, local_plan=True, rolling=True, preview=True,
                                          ticket_checks=self.cfg["codex"]["ticket_checks"])
        self.assertEqual(preview["dispatch"], [])
        self.assertEqual(len(preview["candidates"]), 2)
        self.assertTrue(r.paused(self.cfg))
        self.assertFalse(r.parallel.select(self.cfg, 8))

    def test_rolling_clean_queue_retains_both_final_gates(self):
        self.rolling()
        self.cfg["codex"].update(run_sessions="continuous", daily_sessions="continuous")
        self.cfg["loop"]["max_cycles"] = "continuous"
        admissions = []
        self.cfg["_admit_unit"] = lambda k, head, phase: admissions.append((k, phase))
        def invoke(cfg, phase, prompt):
            report, usage = factory.scripted(cfg, phase, prompt)
            if phase == "sweep":
                folder = self.repo / cfg["_sweep_folder"]
                r.atomic_json(folder / "bugs.json", [])
                r.atomic_json(folder / "triage.json", {"head": report["head"], "items": []})
            return report, usage
        self.assertTrue(r.completed(self.drive(invoke)), self.notes)
        self.assertEqual(self.phases.count("ship"), 2)
        for ticket in ("DEMO-2", "DEMO-3"):
            self.assertEqual([p for k, p in admissions if k == ticket], ["pickup", "integrate"])
        self.assertEqual(self.phases[-2:], ["sweep", "review"])

    def test_fill_open_slot_after_a_shared_check(self):
        rows = [dict(id=k, state="todo", touches=[k + ".js"]) for k in ("T1", "T2", "T3")]
        self.cfg["codex"].update(parallel_builders=2, ticket_checks={
            "T1": ["test"], "T2": ["test"], "T3": ["checks.1"]})
        batch = dict(action="dispatch", active=[], parked=[], dispatch=rows)
        with patch.object(r.parallel.queue, "decide", return_value=batch), \
                patch.object(r.parallel.gwstack, "plan_tickets", return_value=rows):
            self.assertEqual([k for k, _ in r.parallel.select(self.cfg, 4)], ["T1", "T3"])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = factory.setup(Path(tmp.name), 2, False)
        self.repo = Path(self.cfg["repo"])
        self.start = factory.git(self.repo, "rev-parse", "HEAD")
        self.plan = self.repo / ".engine/plan.md"
        self.notes = []
        self.phases = []

    def drive(self, invoke):
        def call(cfg, phase, prompt):
            self.phases.append(phase)
            return invoke(cfg, phase, prompt)

        with patch.object(r.codex, "invoke", side_effect=call), \
                patch.object(r.codex, "verification_prefix", return_value=[]), \
                patch.object(r.proof, "_job", return_value=(0, None)):
            return asyncio.run(r.loop(self.cfg, notify=self.notes.append))

    def use_units(self):
        self.cfg["codex"].update(ticket_checks={"DEMO-2": ["checks.1"], "DEMO-3": ["checks.2"]},
                                 run_sessions=10, daily_sessions=10)

    def test_worker_and_unapproved_host_cannot_import_return(self):
        from unittest.mock import Mock
        self.use_units()
        batch = Mock()
        with patch.object(r.codex, "invoke", side_effect=AssertionError("No model on an unauthorized return")):
            for cfg, grant in [(self.cfg, None), (dict(self.cfg, desk={"slot": "demo"}), Mock())]:
                steps = asyncio.run(r.loop(cfg, notify=self.notes.append, returned=batch, authorize_phase=grant))
                self.assertFalse(r.completed(steps))
                self.assertIn("operator authorization", self.notes[-1])
        batch.prepare.assert_not_called()
        self.assertEqual(r.spent_today(self.cfg), 0)

    def test_ticket_review_starts_while_other_builder_is_running(self):
        self.use_units()
        reviewed = threading.Event()
        scopes = []
        def invoke(cfg, phase, prompt):
            key = cfg.get("_ticket")
            if phase == "ship" and key == "DEMO-3":
                self.assertTrue(reviewed.wait(70))
            if phase == "ship" and key:
                self.assertIn("paths restrict writes only", prompt)
                self.assertIn("snapshot", prompt)
            if phase == "review" and key:
                self.assertIn("Inspect dependencies across the checkout read-only", prompt)
                scopes.append((key, cfg["_proof"]["scope"], cfg["_proof"]["checks"][0]["id"]))
                self.assertIn("Ticket review only for " + key, prompt)
                if key == "DEMO-2":
                    reviewed.set()
            return factory.scripted(cfg, phase, prompt)
        steps = self.drive(invoke)
        self.assertTrue(r.completed(steps), self.notes)
        self.assertEqual(scopes, [("DEMO-2", "ticket", "checks.1"), ("DEMO-3", "ticket", "checks.2")])
        self.assertEqual(self.phases[-2:], ["sweep", "review"])
        self.assertEqual(self.phases.count("review"), 3)
        self.assertEqual(r.spent_today(self.cfg), 6)

    def test_discovered_dependency_replans_without_a_second_claim(self):
        import json
        from unittest.mock import Mock
        self.use_units()
        self.cfg["codex"]["parallel_builders"] = 1
        tracker = Mock()
        sequence = []
        def invoke(cfg, phase, prompt):
            if phase == "ship":
                sequence.append(cfg["_ticket"])
                if len(sequence) == 1:
                    self.assertIn("WAIT_FOR", prompt)
                    return (dict(head=self.start, branch="feature/import", spell="ship", outcome="blocked",
                                 needs_owner="", changed_files=[], summary="WAIT_FOR DEMO-3 | Need the approved UI"),
                            {"turns": 1})
            return factory.scripted(cfg, phase, prompt)
        with patch.object(r.codex, "invoke", side_effect=invoke), \
                patch.object(r.codex, "verification_prefix", return_value=[]), \
                patch.object(r.proof, "_job", return_value=(0, None)):
            steps = asyncio.run(r.loop(self.cfg, notify=self.notes.append, progress=tracker, authorize_phase=Mock()))
        self.assertTrue(r.completed(steps), self.notes)
        self.assertEqual(sequence, ["DEMO-2", "DEMO-3", "DEMO-2"])
        self.assertEqual(tracker.claim_unit.call_count, 2)
        self.assertEqual(tracker.finish_unit.call_count, 2)
        self.assertEqual(r.spent_today(self.cfg), 7)
        state = json.loads((Path(self.cfg["state_dir"]) / "ship.json").read_text())
        self.assertEqual([e["event"] for e in state["planning_events"]], ["waiting", "resumed"])
        self.assertNotEqual(*[e["revision"] for e in state["planning_events"]])

    def test_dynamic_dependency_rejects_cycles_holds_and_stale_reports(self):
        a, b = "DEMO-2", "DEMO-3"
        rows = r.gwstack.plan_tickets(factory.PLAN, strict=True)
        with self.assertRaises(r.ship.Stop):
            r.parallel.check_edge(rows, a, b, {b: a}, [])
        with self.assertRaises(r.ship.Stop):
            r.parallel.check_edge(rows, a, "DEMO-1", {}, [])
        report = dict(summary="WAIT_FOR DEMO-3 | Need a prerequisite", spell="ship", head=self.start,
                      branch="feature/import", outcome="blocked", needs_owner="", changed_files=[])
        for invalid in (dict(needs_owner="Decision"), dict(changed_files=["src"]), dict(head="stale"),
                        dict(checkout_issue="uncommitted"), dict(summary="WAIT_FOR DEMO-9 | unknown ticket")):
            step = dict(subtype="blocked", report=dict(report, **invalid))
            self.assertIsNone(r.parallel.wait_request(step, a, "feature/import", self.start, [a, b]))

    def test_held_sibling_preserves_reviewed_change_and_refills_slot(self):
        import json
        self.use_units()
        self.plan.write_text(factory.PLAN+"| DEMO-4 | Docs | backend | DEMO-2 | ready | | extra.md |\n")
        # This fixture exercises queue order without an approved acceptance map for the new row.
        (self.repo / factory.intent.INDEX).unlink()
        factory.git(self.repo, "add", ".")
        factory.git(self.repo, "commit", "-qm", "Third independent slice")
        self.cfg["codex"]["ticket_checks"]["DEMO-4"] = ["test"]
        config = self.repo / ".engine/config.yaml"
        config.write_text(config.read_text().replace('test: ""','test: "python verify.py service"'))
        factory.git(self.repo,"add",".")
        factory.git(self.repo,"commit","--allow-empty","-qm","Third check")
        started = threading.Event()
        def invoke(cfg, phase, prompt):
            key = cfg.get("_ticket")
            if phase=="ship" and key=="DEMO-3":
                if not started.wait(120):
                    raise RuntimeError("Idle slot was not reused.")
            report, usage = factory.scripted(cfg,phase,prompt)
            if key=="DEMO-4" and phase=="ship":
                started.set()
                (Path(cfg["repo"])/"extra.md").write_text("third")
                report.update(changed_files=["extra.md"])
            if key=="DEMO-3" and phase=="review":
                report.update(risk="risky")
            return report,usage
        steps=self.drive(invoke)
        self.assertFalse(r.completed(steps))
        self.assertTrue(started.is_set(), self.notes)
        status = json.loads((Path(self.cfg["state_dir"]) / "ship.json").read_text())
        self.assertEqual(status["state"], "stopped")
        self.assertNotEqual(status["head"], self.start)
        self.assertEqual(status["head"], factory.git(self.repo, "rev-parse", "HEAD"))
        self.assertIn("risk review", self.notes[-1])
        self.assertEqual(self.plan.read_text().count("| done |"),3)
        self.assertEqual(len(list((Path(self.cfg["state_dir"])/"units").glob("*.json"))),2)
        self.assertNotIn("sweep",self.phases)

    def test_refresh_refuses_same_file_even_when_merges_might_be_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "private"
            r.parallel._clone(str(self.repo), "feature/import", self.start, path)
            for root in (path, self.repo):
                with (root / "service.py").open("a") as f:
                    f.write("# concurrent edit")
                factory.git(root, "commit", "-qam", "edit")
            with self.assertRaisesRegex(r.ship.Stop, "reconciliation"):
                r.parallel._refresh_repair(self.cfg, dict(self.cfg, repo=str(path)), "feature/import",
                                           self.start, factory.git(path, "rev-parse", "HEAD"),
                                           factory.git(self.repo, "rev-parse", "HEAD"),
                                           ["service.py"], Path(tmp) / "new")
            self.assertFalse((Path(tmp) / "new").exists())

    def test_repair_sees_reviewed_sibling_without_taking_its_paths(self):
        import json
        import time
        self.use_units()
        before = (self.repo / "service.py").read_bytes()
        bases = []
        def invoke(cfg, phase, prompt):
            report, usage = factory.scripted(cfg, phase, prompt)
            if cfg.get("_ticket") == "DEMO-3":
                checkout = Path(cfg["repo"])
                if phase == "review":
                    bases.append(cfg["_pr_base"])
                    if len(bases) == 1:
                        deadline = time.monotonic() + 70
                        while factory.git(self.repo, "rev-parse", "HEAD") == self.start:
                            self.assertLess(time.monotonic(), deadline)
                            time.sleep(.2)
                        report.update(verdict="changes", findings=[
                            dict(priority="yellow", title="Check response", evidence="Read the new service")])
                elif bases:
                    self.assertIn("Reviewed sibling work", prompt)
                    self.assertEqual(cfg["_allowed_paths"], ["index.html"])
                    self.assertNotIn("_proof", cfg)
                    self.assertNotEqual((checkout / "service.py").read_bytes(), before)
                    self.assertEqual((checkout / "service.py").read_bytes(), (self.repo / "service.py").read_bytes())
                    with (checkout / "index.html").open("a") as f:
                        f.write("<!-- fixed after integration -->")
            return report, usage
        self.assertTrue(r.completed(self.drive(invoke)), self.notes)
        records = [json.loads(p.read_text()) for p in (Path(self.cfg["state_dir"])/"units").glob("*.json")]
        record = next(x for x in records if x["ticket"] == "DEMO-3")
        self.assertEqual(bases, [self.start, record["base"]])
        self.assertNotEqual(*bases)
        self.assertEqual([x["base"] for x in record["rounds"]], bases)
        self.assertEqual([x["verdict"] for x in record["rounds"]], ["changes", "clean"])
        self.assertEqual(set(r.parallel._changes(str(self.repo), record["base"], record["head"])), {"index.html"})

    def test_ticket_repair_is_local_and_blue_does_not_repeat(self):
        self.use_units()
        seen = []
        def invoke(cfg, phase, prompt):
            report, usage = factory.scripted(cfg, phase, prompt)
            if cfg.get("_ticket") == "DEMO-2":
                seen.append(phase)
                if phase == "review":
                    rejected = len(seen) == 2
                    report.update(verdict="changes" if rejected else "clean",
                                  findings=[dict(priority="yellow" if rejected else "blue",
                                                 title="Check retries", evidence="Retry proof")])
                elif len(seen) > 1:
                    self.assertIn("Retry proof", prompt)
                    with (Path(cfg["repo"]) / "service.py").open("a") as f:
                        f.write("# regression covered")
            return report, usage
        steps = self.drive(invoke)
        self.assertTrue(r.completed(steps), self.notes)
        self.assertEqual(seen, ["ship", "review"] * 2)
        self.assertEqual(self.phases.count("sweep"), 1)
        self.assertEqual(r.spent_today(self.cfg), 8)

    def test_scope_rejection_retains_unreviewed_commits_without_integration(self):
        self.use_units()
        def reject(repo):
            raise ValueError("changed driver")
        self.cfg["_unit_scope"] = reject
        self.assertFalse(r.completed(self.drive(factory.scripted)))
        self.assertIn("scope validation before review", self.notes[-1])
        self.assertNotIn("review", self.phases)
        held = list((Path(self.cfg["state_dir"]) / "held-units").glob("*.json"))
        self.assertEqual(len(held), 2)
        for item in held:
            self.assertEqual(factory.git(self.repo, "rev-parse", "refs/gwstack/held/" + item.stem), item.stem)
        self.assertFalse((Path(self.cfg["state_dir"]) / "units").exists())
        self.unchanged()

    def test_exact_declared_test_driver_only(self):
        manifest = self.repo / ".engine/golden/golden.yaml"
        manifest.write_text("checks:\n  - kind: command\n    run: node --test browser-checks/search.cjs\n")
        options = r.gwstack.size_config(str(self.repo))
        self.assertFalse(r.gwstack.counts_for_size("browser-checks/search.cjs", options))
        for other in ("browser-checks/api.cjs", "search.cjs", "index.html"):
            self.assertTrue(r.gwstack.counts_for_size(other, options))
        manifest.write_text("checks:\n  - kind: command\n    run: node --test browser-checks/search.cjs && echo pass\n")
        self.assertTrue(r.gwstack.counts_for_size("browser-checks/search.cjs", r.gwstack.size_config(str(self.repo))))

    def test_size_retry_is_once_in_a_clean_checkout(self):
        self.use_units()
        self.cfg["codex"].update(escalate=True)
        seen = []
        def invoke(cfg, phase, prompt):
            first = phase == "ship" and cfg.get("_ticket") == "DEMO-2"
            if first:
                self.assertNotIn("# padding", Path(cfg["repo"], "service.py").read_text())
                seen.append((cfg["repo"], cfg.get("_escalated")))
            report, usage = factory.scripted(cfg, phase, prompt)
            if first and len(seen) == 1:
                with Path(cfg["repo"], "service.py").open("a") as f:
                    f.write("# padding\n" * 705)
            return report, usage
        steps = self.drive(invoke)
        self.assertTrue(r.completed(steps), self.notes)
        self.assertEqual([x[1] for x in seen], [False, True])
        self.assertNotEqual(seen[0][0], seen[1][0])
        self.assertEqual(len([s for s in steps if s.get("size_hold")]), 1)
        self.assertEqual(self.phases.count("review"), 3)

    def test_risky_unit_never_reaches_integration(self):
        self.use_units()
        self.cfg["codex"]["parallel_builders"] = 1
        def invoke(cfg, phase, prompt):
            report, usage = factory.scripted(cfg, phase, prompt)
            if phase == "review":
                report.update(risk="risky")
            return report, usage
        self.assertFalse(r.completed(self.drive(invoke)))
        # The unrelated sibling stays eligible. Neither risky result may land.
        self.assertEqual(self.phases, ["ship", "review", "ship", "review"])
        held = list((Path(self.cfg["state_dir"]) / "held-units").glob("*.json"))
        self.assertEqual(len(held), 2)
        for item in held:
            ref = "refs/gwstack/held/" + item.stem
            self.assertEqual(factory.git(self.repo, "rev-parse", ref), item.stem)
        self.assertIn("risk review", self.notes[-1])
        self.unchanged()

    def test_integrate_rejection_never_publishes_two_clean_reviews(self):
        self.use_units()
        self.cfg["codex"]["parallel_builders"] = 1
        self.cfg["delivery"] = dict(publish_tickets=True)
        with patch.object(r.parallel, "_integrate", side_effect=r.ship.Stop("Integration rejected")), \
                patch.object(r.delivery, "publish_ticket") as publish:
            self.assertFalse(r.completed(self.drive(factory.scripted)))
        self.assertIn("Integration rejected", self.notes[-1])
        publish.assert_not_called()
        # Width one serializes two eligible changes. Neither rejection may publish.
        self.assertEqual(self.phases, ["ship", "review", "review"] * 2)
        self.unchanged()

    def test_unknown_ticket_check_spends_nothing(self):
        self.use_units()
        self.cfg["codex"]["ticket_checks"]["DEMO-3"] = ["not-a-check"]
        self.assertFalse(r.completed(self.drive(factory.scripted)))
        self.assertFalse(self.phases)
        self.unchanged()

    def unchanged(self):
        self.assertEqual(factory.git(self.repo, "rev-parse", "HEAD"), self.start)
        self.assertEqual(self.plan.read_text(), factory.PLAN)
        self.assertFalse(factory.git(self.repo, "diff", "--name-only", "--", *r.ship.PRODUCT))

    def test_timeout_checkpoint_requires_another_builder_and_both_gates(self):
        self.cfg["codex"].update(parallel_builders=1, recover_timeout=True)
        def interrupt(cfg, phase, prompt):
            if len(self.phases) == 1:
                (self.repo / "service.py").write_text("unfinished = True\n")
                exc = r.ship.Stop("Test interruption")
                exc.timed_out = True
                raise exc
            if len(self.phases) == 2:
                self.assertIn("unverified", prompt)
                self.assertIn("WIP", factory.git(self.repo, "log", "-1", "--format=%s"))
                self.assertNotIn("verified_local_ref", factory.simulate_delivery(self.cfg))
            return factory.scripted(cfg, phase, prompt)

        steps = self.drive(interrupt)
        self.assertTrue(r.completed(steps), self.notes)
        self.assertEqual(self.phases, ["ship", "ship", "sweep", "review"])
        self.assertEqual(r.spent_today(self.cfg), 4)
        self.assertFalse((Path(self.cfg["state_dir"]) / "builder-recovery.json").exists())
        self.assertEqual(factory.simulate_delivery(self.cfg)["verified_local_ref"],
                         factory.git(self.repo, "rev-parse", "HEAD"))

    def test_repeated_timeout_stops_after_one_retry(self):
        self.cfg["codex"].update(parallel_builders=1, recover_timeout=True, run_sessions=7, daily_sessions=7)
        def interrupt(cfg, phase, prompt):
            exc = r.ship.Stop("Test interruption")
            exc.timed_out = True
            raise exc
        self.assertFalse(r.completed(self.drive(interrupt)))
        self.assertEqual(self.phases, ["ship", "ship"])
        self.unchanged()

    def test_concurrent_workers_then_one_sweep_and_review(self):
        both = threading.Barrier(2, timeout=20)
        folders = set()

        def invoke(cfg, phase, prompt):
            if phase == "ship":
                folders.add(cfg["repo"])
                both.wait()
                if cfg["_ticket"] not in prompt:
                    raise ValueError("Missing assignment")
                wanted, other = ("AC01", "AC02") if cfg["_ticket"] == "DEMO-2" else ("AC02", "AC01")
                if wanted not in prompt or other in prompt:
                    raise ValueError("Wrong acceptance scope")
            return factory.scripted(cfg, phase, prompt)

        steps = self.drive(invoke)
        self.assertTrue(r.completed(steps), self.notes)
        self.assertEqual(self.phases, ["ship", "ship", "sweep", "review"])
        self.assertEqual(len(folders), 2)
        self.assertEqual(factory.usage.summarize(steps)["total"]["coverage"]["context_chars"], 4)
        self.assertNotIn(str(self.repo), folders)
        self.assertEqual(r.spent_today(self.cfg), 4)
        self.assertEqual(factory.git(self.repo, "rev-list", "--count", "main..HEAD"), "1")
        self.assertEqual(self.plan.read_text().count("| done |"), 3)
        head = factory.git(self.repo, "rev-parse", "HEAD")
        self.assertEqual(factory.simulate_delivery(self.cfg)["verified_local_ref"], head)
        self.assertEqual(factory.git(self.repo, "rev-parse", "main"), self.start)

    def test_simulated_delivery_needs_a_receipt(self):
        result = factory.simulate_delivery(self.cfg)
        self.assertNotIn("verified_local_ref", result)
        self.assertNotEqual(result["decision"]["action"], "push")

    def test_changed_intent_stops_before_dispatch_and_delivery(self):
        prd = self.repo / "docs/prd/import.md"
        prd.write_text(prd.read_text().replace("single row", "new row"))
        factory.git(self.repo, "commit", "-qm", "Change retry requirement", "--", "docs/prd/import.md")
        self.assertFalse(r.completed(self.drive(factory.scripted)))
        self.assertIn("Context drift", self.notes[-1])
        self.assertEqual(self.phases, [])
        self.assertEqual(r.spent_today(self.cfg), 0)
        with self.assertRaisesRegex(r.ship.Stop, "Context drift"):
            factory.simulate_delivery(self.cfg)

    def test_other_workers_result_discarded_on_cross_ticket_edit(self):
        def cross(cfg, phase, prompt):
            if cfg["_ticket"] == "DEMO-3":
                cfg = dict(cfg, _ticket="DEMO-2")
            return factory.scripted(cfg, phase, prompt)

        self.assertFalse(r.completed(self.drive(cross)))
        self.assertIn("outside its ticket", self.notes[-1])
        self.assertEqual(r.spent_today(self.cfg), 2)
        self.unchanged()

    def test_stopped_worker_never_integrates(self):
        def block(cfg, phase, prompt):
            if cfg["_ticket"] == "DEMO-3":
                raise r.ship.Stop("Needs clarification")
            return factory.scripted(cfg, phase, prompt)
        self.assertFalse(r.completed(self.drive(block)))
        self.assertEqual(self.phases, ["ship", "ship"])
        self.unchanged()

    def test_missing_worker_cannot_mark_both_tickets_done(self):
        picks = r.parallel.select(self.cfg, 4)
        with self.assertRaisesRegex(r.ship.Stop, "one worker result"):
            r.parallel._integrate(self.cfg, self.repo.parent, "feature/import", self.start, picks, [{}], r.paused)
        self.unchanged()

    def test_combined_commit_obeys_project_limit(self):
        # The fixture changes two service lines and one HTML line.
        config = self.repo / ".engine/config.yaml"
        config.write_text(config.read_text(encoding="utf-8").replace("commit_lines: 150", "commit_lines: 2"),
                          encoding="utf-8")
        factory.git(self.repo, "commit", "-qm", "Small commit limit", "--", ".engine/config.yaml")
        self.start = factory.git(self.repo, "rev-parse", "HEAD")
        self.assertFalse(r.completed(self.drive(factory.scripted)))
        self.assertIn("limits.commit_lines", self.notes[-1])
        self.unchanged()

    def check_staging_drift(self, command, reason):
        git = r.gwstack.git

        def change(repo, *args, **kwargs):
            if Path(repo).name == "combined" and args[0] == command:
                # Same allowed file, different content from the worker's tested commit.
                (Path(repo) / "service.py").write_text("unexpected = True\n")
                git(repo, "add", "service.py")
            return git(repo, *args, **kwargs)

        with patch.object(r.gwstack, "git", change):
            self.assertFalse(r.completed(self.drive(factory.scripted)))
        self.assertIn(reason, self.notes[-1])
        self.unchanged()

    def test_combined_patch_matches_worker_blobs(self):
        self.check_staging_drift("write-tree", "differs from the worker commits")

    def test_commit_must_preserve_the_checked_tree(self):
        self.check_staging_drift("commit", "changed its parent or checked tree")

    def test_pause_during_local_fetch_prevents_feature_update(self):
        git = r.gwstack.git

        def pause(repo, *args, **kwargs):
            result = git(repo, *args, **kwargs)
            if Path(repo) == self.repo and args[0] == "fetch":
                (Path(self.cfg["state_dir"]) / "paused").touch()
            return result

        with patch.object(r.gwstack, "git", pause):
            self.assertFalse(r.completed(self.drive(factory.scripted)))
        self.assertIn("paused during parallel work", self.notes[-1])
        self.unchanged()

    def test_discovery_rejects_assumed_overwrite_and_lost_scope(self):
        plan = dict(saved_rows_after_retry=1, saved_rows_after_two_ids=2, max_label_offset_px=2,
                    widths=[390, 1440], existing_id_changed_hours="ask", integrated_journey_last=True,
                    question="What should happen if the same sheet ID has corrected hours?",
                    independent_files=["index.html", "service.py"])
        self.assertTrue(factory.discovery_pass(plan))
        for drift in (dict(existing_id_changed_hours="overwrite"), dict(question=" "), dict(widths=[390]),
                      dict(independent_files=["service.py"]), dict(saved_rows_after_retry=2)):
            self.assertFalse(factory.discovery_pass({**plan, **drift}))

    def test_only_unblocked_disjoint_scopes_and_spare_budget(self):
        self.assertEqual(len(r.parallel.select(self.cfg, 4)), 2)
        self.assertEqual(r.parallel.select(self.cfg, 3), [])
        for replacement in ("service.py", "SERVICE.py", "", "**", "index.*"):
            self.plan.write_text(factory.PLAN.replace("index.html", replacement))
            self.assertEqual(r.parallel.select(self.cfg, 4), [])
        self.plan.write_text(factory.PLAN.replace("frontend | DEMO-1", "frontend | DEMO-2"))
        self.assertEqual(r.parallel.select(self.cfg, 4), [])
        self.plan.write_text(factory.PLAN)
        self.cfg["codex"]["parallel_builders"] = 1
        self.assertEqual(r.parallel.select(self.cfg, 4), [])
