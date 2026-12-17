"""Full-plan tracker rehearsal. No approvals, writes or network calls outside fixtures."""
from copy import deepcopy
from contextlib import redirect_stdout
import io
import json
from unittest.mock import patch
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_progress as fixture
import gwstack_batches as batches
import gwstack_progress as p

page = fixture.page


class FullQueue(unittest.TestCase):
    def setUp(self):
        self.live = fixture.Linear()
        self.live.setUp()
        self.addCleanup(self.live.doCleanups)
        self.rows = self.live.rows
        template = deepcopy(self.rows["DEMO-4"])
        self.rows.clear()
        self.keys = [f"DEMO-{i}" for i in range(1, 55)]
        for key in self.keys:
            self.rows[key] = dict(deepcopy(template), identifier=key, id=key, assignee=None)
        self.checks = {f"T{i}": [f"checks.{i}"] for i in range(1, 55)}
        self.contracts = {v[0]: k for k, v in self.checks.items()}
        self.blockers, self.claims = {}, []

    def project_query(self, doc, data):
        if doc == batches.OPEN:
            self.assertEqual(data["scope"]["project"]["id"]["eq"], "demo")
            return dict(issues=page(*self.rows.values()))
        return self.live.query(doc, data)

    def test_project_growth_across_pages_then_authorized_rolling_windows(self):
        for i in range(55, 318):
            key = f"DEMO-{i}"
            self.keys.append(key)
            self.rows[key] = dict(deepcopy(self.rows["DEMO-1"]), id=key, identifier=key)
            self.checks[f"T{i}"] = [f"checks.{i}"]
            self.contracts[f"checks.{i}"] = f"T{i}"
        calls = []
        def query(doc, variables):
            self.assertEqual(doc, batches.OPEN)
            start = int(variables["after"] or 0)
            calls.append(start)
            return dict(issues=dict(nodes=list(self.rows.values())[start:start+100],
                                    pageInfo=dict(hasNextPage=start+100 < 317, endCursor=str(start+100))))
        prior = [dict(tracker_id=k, state="todo") for k in self.keys[:100]]
        growth = batches.planning_delta(prior, "demo", query)
        self.assertEqual(calls, [0, 100, 200, 300])
        self.assertEqual(set(growth["changes"]["outside_plan"]), set(self.keys[100:]))
        self.assertFalse(growth["dispatch"])
        self.rows["DEMO-5"]["updatedAt"] = "unrelated"
        self.assertEqual(growth, batches.planning_delta(prior, "demo", query))
        self.rows["DEMO-301"]["updatedAt"] = "new"
        self.assertNotEqual(growth["event"], batches.planning_delta(prior, "demo", query)["event"])
        current = [dict(tracker_id=k, state="todo") for k in self.keys]
        self.assertIsNone(batches.planning_delta(current, "demo", query)["event"])
        # Now supply a separate explicit scope and simulate completion of every window.
        finished, sizes = set(), []
        while len(finished) < 317:
            report = self.run_plan(scope=sorted(set(self.keys)-finished), completed=finished, rolling=True)
            chosen = {i for ids in report["next"]["plan"]["tasks"].values() for i in ids}
            self.assertTrue(chosen and chosen.isdisjoint(finished))
            sizes.append(len(chosen))
            for issue in chosen:
                self.rows[issue]["state"] = self.live.states["Done"]
            finished.update(chosen)
        self.assertEqual(sizes, [25]*12+[17])
        self.assertEqual(self.live.changes, [])

    def test_project_missing_reopened_shared_and_private_holds(self):
        rows = [dict(tracker_id=k, state="parked") for k in self.keys]
        rows[0]["state"] = "done"
        rows[1]["state"] = "cancelled"
        rows.append(dict(tracker_id="DEMO-3", state="todo"))
        rows.append(dict(tracker_id="DEMO-999", state="in_review"))
        delta = batches.planning_delta(rows, "demo", self.project_query, missing=["DEMO-4"])
        self.assertEqual(delta["changes"], dict(reopened=["DEMO-1","DEMO-2"], ambiguous=["DEMO-3"],
                         no_longer_open=["DEMO-999"], outside_plan=[], missing_checks=["DEMO-4"]))
        self.assertTrue(delta["reconcile"])
        self.assertFalse(delta["dispatch"])

    def test_discovery_rejects_bad_cursor_foreign_and_duplicate_rows(self):
        row = self.rows["DEMO-1"]
        for bad in (dict(row, project={"id":"other"}), row, dict(row,identifier="DEMO-99"),
                    dict(row,id="two"),dict(row,updatedAt="")):
            with self.assertRaises(ValueError):
                batches.planning_delta([], "demo", lambda *_: dict(issues=page(row, bad)))
        for cursor in ("loop", "", None):
            items = iter(self.rows.values())
            with self.assertRaises(ValueError):
                batches.planning_delta([], "demo", lambda *_: dict(issues=dict(
                    nodes=[next(items)],pageInfo=dict(hasNextPage=True,endCursor=cursor))))

    def siblings(self, numbers):
        children = [f"DEMO-{i}" for i in numbers]
        parent = "DEMO-200"
        self.rows[parent] = dict(deepcopy(self.rows["DEMO-1"]), identifier=parent, id=parent,
                                 children=page(*(dict(identifier=k) for k in children)))
        for key in children:
            self.rows[key]["parent"] = dict(identifier=parent)

    def edge(self, child, blocker, state="unstarted"):
        self.rows[f"DEMO-{child}"]["inverseRelations"]["nodes"].append(dict(
            type="blocks", issue=dict(identifier=f"DEMO-{blocker}", state={"type": state})))

    def run_plan(self, scope=None, read=None, completed=(), rolling=False, capacity=None):
        plan = "## Milestone 0\n| Id | Title | Department | Blockers | State | Owner | Linear | Touches |\n"
        for i, issue in enumerate(self.keys, 1):
            state = "done" if issue in completed else "todo"
            plan += f"| T{i} | Example | | {self.blockers.get(i, '')} | {state} | | {issue} | src/{i}.ts |\n"
        def query(doc, variables):
            self.assertIn(doc, (p.READ, p.LABEL))
            return (read or self.live.query)(doc, variables)
        return batches.inspect_plan(plan, scope=scope if scope is not None else self.keys, checks=self.checks,
                                    claims=self.claims, contracts=self.contracts, project="demo", team="DEMO",
                                    query=query, rolling=rolling, capacity=capacity)

    def test_capacity_applies_before_tracker_binding_and_keeps_siblings_together(self):
        self.siblings([1, 2])
        self.rows["DEMO-4"]["assignee"] = {"id": "someone"}
        def capacity(checks):
            self.assertNotIn("T4", checks)
            return {"T1", "T3", "T5"}
        report = self.run_plan(rolling=True, capacity=capacity)
        self.assertEqual(set(report["next"]["plan"]["tasks"]), {"T3", "T5"})
        self.assertEqual(report["next"]["remaining"], 52)
        for issue in ["DEMO-1", "DEMO-2"]:
            self.assertEqual(report["deferred"][issue], ["worker_capacity"])
        self.assertIsNone(self.run_plan(rolling=True, capacity=lambda _: set())["next"])
        with self.assertRaises(ValueError):
            self.run_plan(rolling=True, capacity=lambda _: {"T4"})
        self.assertFalse(self.live.changes)

    def test_capacity_keeps_worker_order_and_respects_parallel_limit(self):
        proposed = dict(list(self.checks.items())[:3])
        preview = dict(action="preview", candidates=[dict(id="T2"), dict(id="T1")])
        with patch.object(batches.queue, "decide", return_value=preview) as decide:
            self.assertEqual(batches._capacity("repo", dict(parallel_builders="auto"), proposed), {"T1", "T2"})
            decide.assert_called_once_with("repo", local_plan=True, preview=True, rolling=True, ticket_checks=proposed)
            self.assertEqual(batches._capacity("repo", dict(parallel_builders=1), proposed), {"T2"})
            preview["candidates"].append(dict(id="T4"))
            with self.assertRaises(ValueError):
                batches._capacity("repo", {}, proposed)
            preview["action"] = "stopped"
            with self.assertRaises(ValueError):
                batches._capacity("repo", {}, proposed)

    def test_full_operator_defers_conflicts_while_keeping_authorized_scope(self):
        self.siblings([1, 2])
        self.edge(3, 4)
        self.blockers[5] = "T6"
        self.rows["DEMO-7"]["assignee"] = {"id": "owner"}
        self.rows["DEMO-8"]["labels"] = page(dict(name="needs-human-review", id="hold"))
        self.claims = [dict(tickets=[], checks=[], paths=["src/9.ts"], state="running")]
        del self.checks["T10"]
        report = self.run_plan(rolling=True)
        chosen = set(report["next"]["plan"]["tasks"])
        self.assertEqual(len(chosen), 25)
        self.assertTrue({"T1", "T2", "T4", "T6"} <= chosen)
        self.assertFalse(chosen.intersection({"T3", "T5", "T7", "T8", "T9", "T10"}))
        self.assertEqual(report["holds"]["DEMO-9"], ["reserved"])
        self.assertEqual(len(report["deferred"]), 29)
        self.assertFalse(report["complete"])
        rule = dict(tickets=self.keys, linear_team="DEMO", linear_project_id="demo",
                    linear_completion=dict(issues=self.keys, parents={"DEMO-200": self.keys[:2]}))
        cfg = dict(delivery=rule, codex=dict(ticket_checks=self.checks))
        result = batches.window_config(cfg, report)
        self.assertEqual(set(result["codex"]["ticket_checks"]), chosen)
        self.assertEqual(len(result["delivery"]["tickets"]), 25)
        self.assertEqual(len(rule["tickets"]), 54)
        rule["linear_completion"]["parents"].clear()
        with self.assertRaisesRegex(ValueError, "parent"):
            batches.window_config(cfg, report)
        rule["linear_completion"] = False
        with self.assertRaisesRegex(ValueError, "authority"):
            batches.window_config(cfg, report)
        self.assertEqual(self.live.changes, [])

    def test_rolling_never_trims_a_family_or_uses_unknown_work(self):
        self.siblings([1, 2])
        self.rows["DEMO-1"]["assignee"] = {"id": "someone"}
        self.edge(4, 501, "canceled")
        report = self.run_plan(rolling=True)
        self.assertEqual(report["deferred"]["DEMO-2"], ["DEMO-1"])
        self.assertIn("DEMO-4", report["deferred"])
        self.checks.clear()
        self.assertIsNone(self.run_plan(rolling=True)["next"])
        with self.assertRaises(ValueError):
            self.run_plan(scope=self.keys[:4], rolling=True)
        self.assertFalse(self.live.changes)

    def test_rolling_rejects_shared_files_and_nested_paths(self):
        keys = self.keys[:4]
        groups = {k: [k] for k in keys}
        bindings = {k: dict(id=f"T{i}", touches=[path]) for i, (k, path) in
                    enumerate(zip(keys, ["src/a", "src/A/part.ts", "docs", "docs"]), 1)}
        chosen, waiting = batches._available(groups, {k: set() for k in keys}, {}, bindings, self.checks)
        self.assertEqual(chosen, keys[::2])
        self.assertEqual(set(waiting), set(keys[1::2]))

    def test_other_project_refills_past_the_tracker_limit_without_releasing_dependencies(self):
        template = self.rows["DEMO-1"]
        keys = [f"STOCK-{n}" for n in range(201, 274)]
        checks, contracts, claims = {}, {}, []
        text = "## Milestone 0\n| Id | Title | Department | Blockers | State | Owner | Linear | Touches |\n"
        for i, issue in enumerate(keys):
            ticket, label = f"SKU{i}", f"checks.{501+i}"
            row = self.rows[issue] = dict(deepcopy(template), identifier=issue, id=issue)
            row["team"]["key"] = "STOCK"
            row["project"]["id"] = "warehouse"
            checks[ticket], contracts[label] = [label], ticket
            # Two tickets share a writer. The final one needs the first ticket landed.
            path = f"warehouse/zones/{0 if i == 71 else i}/stock.go"
            dep = "SKU0" if i == 72 else ""
            text += f"| {ticket} | Zone {i} | | {dep} | todo | | {issue} | {path} |\n"
        def preview():
            return batches.inspect_plan(text, scope=keys, checks=checks, claims=claims,
                contracts=contracts, project="warehouse", team="STOCK", query=self.live.query,
                rolling=True, capacity=lambda proposed: set(list(proposed)[:7]))
        observed = set()
        for _ in range(12):
            result = preview()
            if result["next"] is None:
                break
            tasks = result["next"]["plan"]["tasks"]
            self.assertLessEqual(len(tasks), 7)
            self.assertFalse(observed.intersection(tasks))
            for ticket, (issue,) in tasks.items():
                self.rows[issue]["state"] = self.live.states["In Review"]
                claims.append(dict(state="integrated", tickets=[ticket], checks=checks[ticket],
                                   paths=[f"warehouse/zones/{keys.index(issue)}/stock.go"]))
            observed.update(tasks)
        self.assertEqual(observed, set(list(checks)[:71]))
        self.assertIsNone(result["next"])
        self.assertIn("reserved", result["holds"][keys[71]])
        self.assertIn(keys[0], result["deferred"][keys[72]])
        self.assertFalse(self.live.changes)

    def test_whole_queue_and_preserved_siblings(self):
        self.siblings([24, 25, 26])
        self.edge(1, 54)
        self.blockers[2] = "T53"
        report = self.run_plan()
        self.assertEqual(report["window_sizes"], [25, 25, 4])
        plan = report["next"]["plan"]
        self.assertEqual(len(plan["tasks"]), 25)
        self.assertTrue({"T1", "T2", "T53", "T54"} <= plan["tasks"].keys())
        self.assertFalse({"T24", "T25", "T26"} & plan["tasks"].keys())
        self.assertEqual(plan["dependencies"], {"DEMO-1": ["DEMO-54"], "DEMO-2": ["DEMO-53"]})
        self.assertEqual(self.live.changes, [])
        with self.assertRaises(ValueError):
            self.run_plan(scope=self.keys[:25])

    def test_tracker_enforces_stronger_local_order(self):
        self.blockers[1] = "T2"
        self.edge(1, 3)
        plan = self.run_plan()["next"]["plan"]
        self.live.grant["linear_progress"]["plan"] = plan
        tracker = self.live.tracker()
        with self.assertRaisesRegex(ValueError, "Prerequisites"):
            tracker.apply(self.live.event(stage="unit-build", tasks=["T1"]))
        self.assertEqual(self.live.changes, [])
        tracker.apply(self.live.event(stage="unit-build", tasks=["T2"]))
        self.assertEqual(self.live.changes[0][0], "DEMO-2")
        self.assertEqual(plan["dependencies"]["DEMO-1"], ["DEMO-2", "DEMO-3"])

    def test_no_preview_for_unqualified_tail(self):
        self.edge(54, 500, "canceled")
        self.rows["DEMO-51"]["assignee"] = {"id": "someone"}
        self.rows["DEMO-52"]["labels"] = page(dict(name="agent-blocked", id="hold"))
        self.contracts["checks.53"] = "T52"
        self.claims = [dict(tickets=[], checks=["checks.49"], paths=["reserved"], state="running")]
        report = self.run_plan()
        self.assertIsNone(report["next"])
        self.assertEqual(report["holds"], {"DEMO-54": ["external:DEMO-500"], "DEMO-51": ["assigned"],
                                         "DEMO-52": ["hold"], "DEMO-53": ["acceptance_mapping"],
                                         "DEMO-49": ["reserved"]})
        self.assertEqual(self.live.changes, [])

    def test_truncated_reads_cycles_and_changed_version_stop(self):
        self.rows["DEMO-54"]["inverseRelations"]["pageInfo"]["hasNextPage"] = True
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.run_plan()
        self.rows["DEMO-54"]["inverseRelations"] = page()
        self.blockers[54] = "T2"
        self.edge(2, 54)
        with self.assertRaisesRegex(ValueError, "cycle"):
            self.run_plan()
        self.blockers.clear()
        calls = []
        def read(doc, variables):
            item = self.live.query(doc, variables)
            if variables.get("id") == "DEMO-2":
                if calls:
                    item["issue"]["updatedAt"] = "changed"
                calls.append(1)
            return item
        with self.assertRaisesRegex(ValueError, "changed"):
            self.run_plan(read=read)

    def test_parent_scope_cannot_be_trimmed(self):
        self.siblings([1, 2])
        self.rows["DEMO-200"]["children"]["nodes"].append({"identifier": "DEMO-999"})
        report = self.run_plan()
        self.assertIsNone(report["next"])
        self.assertEqual(report["holds"], {"DEMO-200": ["parent_scope"]})
        self.siblings(range(1, 27))
        with self.assertRaisesRegex(ValueError, "exceeds"):
            self.run_plan()

    def test_invalid_order_and_assignee_drift(self):
        mapping = {"T1": ["DEMO-1"], "T2": ["DEMO-2"]}
        for order in ({"DEMO-1": ["DEMO-2", "DEMO-2"]}, {"DEMO-1": ["DEMO-1"]},
                      {"DEMO-2": ["DEMO-3"]}, {"DEMO-1": ["DEMO-2"], "DEMO-2": ["DEMO-1"]}):
            with self.assertRaises(ValueError):
                p.preview("demo", "DEMO", mapping, order=order, query=self.live.query)
        self.live.grant["linear_progress"]["plan"] = self.run_plan()["next"]["plan"]
        tracker = self.live.tracker()
        self.rows["DEMO-1"]["assignee"] = {"id": "developer"}
        with self.assertRaises(ValueError):
            tracker.apply(self.live.event(stage="unit-build", tasks=["T1"]))
        self.assertEqual(self.live.changes, [])

    def test_recompute_after_each_group_and_dont_replay_completed(self):
        completed, sizes = set(), []
        self.blockers[54] = "T1"
        while len(completed) != len(self.keys):
            report = self.run_plan(scope=sorted(set(self.keys) - completed), completed=completed)
            tasks = report["next"]["plan"]["tasks"]
            window = {k for group in tasks.values() for k in group}
            self.assertTrue(window and not window & completed)
            sizes.append(len(window))
            for k in window:
                self.rows[k]["state"] = self.live.states["Done"]
            completed.update(window)
        self.assertEqual(sizes, [25, 25, 4])
        self.assertEqual(self.live.changes, [])
        self.rows["DEMO-1"]["state"] = self.live.states["Todo"]
        self.rows["DEMO-54"]["state"] = self.live.states["Todo"]
        result = self.run_plan(scope=["DEMO-54"], completed=completed - {"DEMO-54"})
        self.assertIsNone(result["next"])
        self.assertEqual(result["holds"], {"DEMO-54": ["local:T1"]})

    def test_coverage_preview_keeps_external_holds_and_never_yields_a_grant(self):
        import gwstack_coverage as coverage
        policy = dict(repository="demo/app", feature="feature/a", tickets=["DEMO-1"],
                      linear_team="DEMO", linear_project_id="demo", linear_project="Example")
        cfg = dict(repo="repo", delivery=policy)
        project = dict(linear={"team": "DEMO", "project": "Example"})
        plan = ("## Milestone 0\n| Id | Title | Team | Blockers | State | Linear | Touches |\n"
                "| T1 | Outcome | | | todo | DEMO-1 | src/app.ts |\n")
        result = dict(tickets={"T1": {"issue": "DEMO-1"}}, proposed_worker_checks={"T1": ["checks.1"]},
                      host_only_checks={}, additions=[{"accepts_ticket": "T1"}])
        with patch.object(batches.r.gwstack, "load_config", return_value=project), \
                patch.object(batches.r.shadow, "origin", return_value="demo/app"), \
                patch.object(batches.r.owners, "load", return_value=[]):
            def preview():
                return coverage.preview(cfg, plan, result, {"checks": []}, self.project_query)
            self.assertIsNone(preview()["next"])
            self.assertEqual(len(preview()["planning"]["changes"]["outside_plan"]), 53)
            self.assertEqual(preview()["holds"], {})
            result["host_only_checks"] = result.pop("proposed_worker_checks")
            result["proposed_worker_checks"] = {}
            self.rows["DEMO-1"]["assignee"] = {"id": "owner"}
            self.assertEqual(preview()["holds"], {"DEMO-1": ["assigned", "owner_review"]})
            self.assertEqual(self.live.changes, [])

    def test_recompute_dependent_window_from_verified_landing_without_rewriting_plan(self):
        import gwstack_operator as operator
        r = batches.r
        repo = str(self.live.root)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(r.gwstack.main(["--repo", repo, "init"]), 0)
        plan = ("## Milestone 0\n| Id | Title | Department | Blockers | State | PR | Linear | Touches |\n"
                "| T1 | First | backend | | todo | | DEMO-1 | src/common.py |\n"
                "## Milestone 1\n| Id | Title | Department | Blockers | State | PR | Linear | Touches |\n")
        for i in range(2,55):
            need = "T1" if i < 4 else "T2"
            plan += f"| T{i} | Later | backend | {need} | todo | | DEMO-{i} | src/common.py |\n"
        file = Path(repo)/".engine/plan.md"
        file.write_text(plan, encoding="utf-8")
        golden = "checks:\n" + "".join(f"  - accepts_ticket: T{i}\n    run: python check.py\n"
                                       for i in range(1,55))
        head = "e"*40
        policy = dict(repository="demo/app", feature="feature/a", tickets=self.keys, rolling_delivery=True,
                      linear_team="DEMO", linear_project_id="demo", linear_project="Example",
                      linear_completion={"issues": list(self.keys)})
        cfg = dict(repo=repo, delivery=policy, codex={"parallel_builders":"auto","ticket_checks":self.checks,
                                                  "portable_ticket_checks": list(self.contracts)})
        self.rows["DEMO-1"]["state"] = self.live.states["Done"]
        self.rows["DEMO-3"]["assignee"] = {"id":"owner"}
        self.edge(2, 1, "completed")
        def query(doc, args):
            if doc == batches.OPEN:
                return dict(issues=page(*(row for row in self.rows.values()
                                          if row["state"]["type"] != "completed")))
            return self.live.query(doc, args)
        def git(root, *args):
            self.assertEqual(root, repo)
            self.assertEqual(args[:2], ("--no-replace-objects","show"))
            return {head+":.engine/plan.md":plan,head+":.engine/golden/golden.yaml":golden}[args[2]]
        previous = object.__new__(operator.Window)
        previous.cfg = deepcopy(cfg)
        previous.policy = previous.cfg["delivery"]
        previous.policy.update(tickets=["DEMO-1"], linear_completion={"issues":["DEMO-1"]})
        previous.bindings = r.gwstack.plan_bindings(plan, ["DEMO-1"])
        previous.query = query
        checkpoint = dict(head=head, tickets=["DEMO-1"], checkpoint="a"*64)
        self.enterContext(patch.object(previous,"confirmed_base",return_value=checkpoint))
        self.enterContext(patch.object(operator,"landing_config",return_value=cfg))
        self.enterContext(patch.object(r,"paused",return_value=False))
        self.enterContext(patch.object(r.ship,"pin"))
        self.enterContext(patch.object(r.shadow,"origin",return_value="demo/app"))
        self.enterContext(patch.object(r.shadow,"git",side_effect=git))
        self.enterContext(patch.object(operator.subprocess,"check_output",
                                      return_value=b"100644 blob "+b"b"*40+b"\tsrc/common.py\0"))
        self.enterContext(patch.object(r.delivery,"api",return_value=[]))
        self.enterContext(patch.object(r.owners,"load",return_value=[]))
        settings = r.gwstack.load_config(repo)
        settings["linear"] = dict(team="DEMO",project="Example")
        self.enterContext(patch.object(r.gwstack,"load_config",return_value=settings))
        def run():
            return previous.remaining_plan(cfg, "external")
        result = run()
        self.assertEqual(result["candidates"], {"T2":dict(issue="DEMO-2",paths=["src/common.py"],checks=["checks.2"])})
        self.assertEqual(result["remaining"], self.keys[1:])
        self.assertEqual(result["package_inputs"]["blobs"], {"src/common.py": "b"*40})
        self.assertEqual(list(result["package_inputs"]["commands"]), ["checks.2"])
        self.assertEqual(result["holds"]["DEMO-3"], ["assigned"])
        self.assertEqual(result["deferred"]["DEMO-54"], ["DEMO-2"])
        self.assertFalse(result["dispatch"])
        self.assertNotIn("next", result)
        self.assertEqual(run(), result)
        claim = dict(state="running", tickets=["T2"], checks=[], paths=[])
        with patch.object(batches, "reservations", side_effect=[[claim], [], [], [claim]]):
            held = run()
            self.assertFalse(held["candidates"])
            self.assertIn("reserved", held["holds"]["DEMO-2"])
        with patch.object(batches, "reservations", side_effect=[[], [], [], [claim]]), \
                self.assertRaisesRegex(ValueError, "changed during planning"):
            run()
        with patch.dict(policy["linear_completion"], parents={"DEMO-300": ["DEMO-2"]}), \
                self.assertRaisesRegex(ValueError, "parent completion authority"):
            run()
        with patch.object(operator.preparation, "check_pickup", side_effect=ValueError("open PR")), \
                self.assertRaisesRegex(ValueError, "open PR"):
            run()
        with patch.dict(self.rows, {"DEMO-55":dict(self.rows["DEMO-2"],identifier="DEMO-55",id="new")}):
            drift = run()
            self.assertTrue(drift["planning"]["reconcile"])
            self.assertFalse(drift["candidates"])
        with patch.dict(self.rows["DEMO-1"],state=self.live.states["Todo"]):
            self.assertFalse(run()["candidates"])
        with patch.dict(policy, tickets=self.keys[:-1]), self.assertRaises(ValueError):
            run()
        with patch.object(previous,"confirmed_base",side_effect=[checkpoint, dict(checkpoint,head="f"*40)]), \
                self.assertRaisesRegex(ValueError, "changed during planning"):
            run()
        self.assertEqual(file.read_text(encoding="utf-8"), plan)
        self.assertFalse(self.live.changes)

    def test_checkout_uses_committed_map_and_preserves_other_holds(self):
        r = batches.r
        head = "f" * 40
        policy = dict(repository="demo/app", feature="feature/a", tickets=["DEMO-1"],
                      linear_team="DEMO", linear_project_id="demo", linear_project="Example")
        cfg = dict(repo="repo", delivery=policy, linear={"api_key_env": "TEST"},
                   codex={"ticket_checks": {"T1": ["checks.1"]}})
        project = dict(linear={"team": "DEMO", "project": "Example"})
        plan = ("## Milestone 0\n| Id | Title | Team | Blockers | State | Linear | Touches |\n"
                "| T1 | Outcome | | | todo | DEMO-1 | src/app.ts |\n")

        def git(repo, *args):
            self.assertEqual(args[:2], ("--no-replace-objects", "show"))
            self.assertTrue(args[2].startswith(head + ":.engine/"))
            if args[2].endswith("plan.md"):
                return plan
            self.assertTrue(args[2].endswith("golden/golden.yaml"))
            return "checks:\n  - accepts_ticket: T1\n    run: python test.py\n"

        def query(doc, data, key):
            self.assertIn(doc, (p.READ, p.LABEL, batches.OPEN))
            self.assertEqual(key, "TEST")
            return self.project_query(doc, data)

        def run(holds):
            output = io.StringIO()
            report = dict(holds=holds, local_head=head, status="prerequisites_present")
            with patch.object(r.delivery, "delivery_preflight", return_value=report), redirect_stdout(output):
                code = r.main(["delivery-preflight", "--config", "operator.yaml", "--full-queue"])
            return code, json.loads(output.getvalue())

        with patch.object(r, "load_config", return_value=cfg), \
                patch.object(r.gwstack, "load_config", return_value=project), \
                patch.object(r.shadow, "git", side_effect=git), patch.object(r.ship, "pin"), \
                patch.object(r.shadow, "origin", return_value="demo/app"), \
                patch.object(r.owners, "load", return_value=[]), patch.object(r, "linear_api", side_effect=query):
            code, response = run([])
            self.assertEqual(code, 0, response)
            self.assertEqual(response["queue"]["coverage"]["mapped"], 1)
            self.assertEqual(response["queue"]["next"]["plan"]["tasks"], {"T1": ["DEMO-1"]})
            self.assertTrue(response["queue"]["planning"]["reconcile"])
            self.assertFalse(response["queue"]["planning"]["dispatch"])
            code, response = run(["owner_pause_or_stop"])
            self.assertEqual(code, 2)
            self.assertIsNone(response["queue"]["next"])
            policy["flow_issues"] = ["DEMO-1"]
            code, response = run([])
            self.assertEqual(code, 2)
            self.assertEqual(response["queue"]["holds"], {"DEMO-1": ["owner_review"]})
            policy["flow_issues"] = []
            policy["host_only_checks"] = cfg["codex"].pop("ticket_checks")
            code, response = run([])
            self.assertEqual(code, 2)
            self.assertEqual(response["queue"]["holds"], {"DEMO-1": ["owner_review"]})
            self.assertEqual(response["queue"]["coverage"]["host_only"], ["T1"])
            self.assertEqual(response["queue"]["coverage"]["missing"], [])
            cfg["codex"]["ticket_checks"] = policy["host_only_checks"]
            self.assertIn("full_queue_unverified", run([])[1]["holds"])
            del policy["host_only_checks"]
            policy["tickets"] = ["DEMO-2"]
            code, response = run([])
            self.assertEqual(code, 2)
            self.assertIn("full_queue_unverified", response["holds"])
            self.assertEqual(self.live.changes, [])
