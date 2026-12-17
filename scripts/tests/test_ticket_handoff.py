"""Exercise actual /ticket completion without starting a model or contacting a tracker."""
import asyncio
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "runner"))
import gwstack_runner as runner
import gwstack_ticket_handoff as handoff

ctx = handoff.context


class Handoff(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.git("init", "-q")
        self.write("docs/prd/reservation.md", "## Acceptance\n1. Reservation retry cannot double charge.\n")
        self.write(ctx.PLAN, """## Milestone 1
| Id | Title | Department | Blocked by | State | Linear | Touches |
| T1 | Reservation retry | api | | todo | DEMO-1 | api/RetryTests.cs |
| T2 | Private invoice | qa | T1 | ready | DEMO-2 | invoice.py |
| T3 | Later | web | | parked | | later.py |
""")
        self.write(ctx.GOLDEN, """checks:
  - id: MOCK
    check: Prototype
    kind: command
    accepts_ticket: T1
    run: node .engine/mocks/sample/test.js
  - id: LIVE
    check: Invoice
    kind: command
    accepts_ticket: T2
    execution: host
    run: python live.py
""")
        self.write("api/Project.csproj", "<Project/>")
        self.git("add", ".")
        self.cfg = dict(repo=str(self.root), codex=dict(rolling_queue=True),
                        delivery=dict(tickets=["DEMO-2", "DEMO-1"]))
        self.mapping()

    def write(self, path, body):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8", newline="\n")

    def git(self, *args, data=None):
        subprocess.run(["git", "-C", str(self.root), "-c", "core.autocrlf=false", *args],
                       check=True, input=data)

    def mapping(self, approved=True):
        record = ctx.propose(ctx.catalog(self.root))
        for entry in record["links"].values():
            entry.update(tickets=["T1", "T2"], checks=list(ctx.catalog(self.root)["checks"]))
        record["approved"] = approved
        self.write(ctx.INDEX, json.dumps(record, indent=2) + "\n")

    def complete(self, spell="ticket", text=""):
        step = dict(ok=True, spell=spell, report=dict(spell="ticket", outcome="done", summary="Plan"),
                    seconds=1, turns=1, cost_usd=0)
        with patch.object(runner, "_session", new=AsyncMock(return_value=step)), \
                patch.object(runner, "linear_api", side_effect=AssertionError("Unexpected tracker request")):
            return asyncio.run(runner.run_spell(self.cfg, spell, text))

    def test_recut_roundtrip_preserves_old_checks_and_approval_boundary(self):
        before = (self.root / ctx.GOLDEN).read_bytes()
        result, diff = handoff.inspect(self.root, rolling=True)
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["proposed_worker_checks"], {"T1": ["checks.3"]})
        self.assertEqual(result["host_only_checks"], {"T2": ["checks.2"]})
        self.assertIn("T1_Rejects_", result["tickets"]["T1"]["instructions"])
        self.assertFalse(result["deployable"])
        self.assertFalse(self.complete("ticket recut")["ok"])
        self.assertEqual(before, (self.root / ctx.GOLDEN).read_bytes())
        self.git("apply", "-", data=diff.encode())
        self.assertTrue(ctx.source(self.root, ctx.GOLDEN).startswith(before.decode()))
        self.assertFalse(json.loads((self.root / ctx.INDEX).read_text())["approved"])
        self.assertFalse(self.complete()["ok"])
        self.mapping()
        second, patch_text = handoff.inspect(self.root, rolling=True)
        self.assertFalse(patch_text)
        self.assertFalse(handoff.incomplete(second))
        self.assertEqual(second["proposed_worker_checks"], result["proposed_worker_checks"])
        for spell in ("ticket", "ticket next", "ticket recut"):
            step = self.complete(spell)
            self.assertTrue(step["ok"])
            self.assertTrue(step["verification"]["integrated_verification_required"])
            self.assertNotIn("checks.", runner.format_result(step))
            self.assertNotIn("live.py", runner.format_result(step))

    def test_serial_project_keeps_shared_suite_rolling_requires_product_evidence(self):
        plan = (self.root / ctx.PLAN).read_text().replace("api/RetryTests.cs", "api/retry.rb")
        self.write(ctx.PLAN, plan)
        self.mapping()
        self.assertFalse(self.complete()["ok"])
        self.cfg["codex"].clear()
        step = self.complete()
        self.assertTrue(step["ok"])
        self.assertEqual(step["verification"]["unresolved"], ["T1"])
        self.assertEqual(step["verification"]["proposed_worker_checks"], {})

    def test_new_project_suggestions_cannot_certify_approval(self):
        (self.root / ctx.INDEX).unlink()
        result, diff = handoff.inspect(self.root)
        self.assertFalse(result["suggested_context"]["approved"])
        self.assertTrue(result["needs_review"])
        self.assertIn("--- /dev/null", diff)
        self.assertFalse((self.root / ctx.INDEX).exists())
        self.assertFalse(self.complete()["ok"])
        self.git("apply", "-", data=diff.encode())
        self.assertFalse(json.loads((self.root / ctx.INDEX).read_text())["approved"])
        self.assertFalse(self.complete()["ok"])

    def test_stale_or_unrelated_scope_holds_without_modifying_plan(self):
        self.cfg["delivery"]["tickets"] = ["DEMO-2"]
        self.assertFalse(self.complete()["ok"])
        self.cfg["delivery"]["tickets"].append("DEMO-1")
        self.write(ctx.PLAN, (self.root / ctx.PLAN).read_text().replace("DEMO-2", "DEMO-1"))
        self.assertFalse(self.complete()["ok"])
        with self.assertRaises(ValueError):
            handoff.inspect(self.root, rolling=True)

    def test_pickup_and_read_only_paths_do_not_prepare_or_mutate(self):
        with patch.object(handoff, "inspect", side_effect=AssertionError("unexpected planning")):
            for spell, text in [("ticket pickup DEMO-1", ""), ("ticket", "reconcile --report-only"),
                                ("ticket recut", "--report-only"), ("ticket", "pickup DEMO-1")]:
                self.assertNotIn("verification", self.complete(spell, text))

    def test_host_checks_never_become_portable_or_override_installed_scope(self):
        self.cfg["codex"]["ticket_checks"] = {"T2": ["checks.2"]}
        self.assertFalse(self.complete()["ok"])

    def test_operator_host_map_survives_legacy_declarations_and_rejects_drift(self):
        self.write(ctx.GOLDEN, ctx.source(self.root, ctx.GOLDEN).replace("    execution: host\n", ""))
        self.mapping()
        policy = dict(tickets=["DEMO-1","DEMO-2"], host_only_checks={"T2":["checks.2"]})
        result, _ = handoff.inspect(self.root, rolling=True, policy=policy)
        self.assertEqual(result["host_only_checks"], policy["host_only_checks"])
        self.assertNotIn("T2", result["proposed_worker_checks"])
        self.assertTrue(result["operator_policy_checked"])
        self.assertFalse(handoff.inspect(self.root, rolling=True)[0]["operator_policy_checked"])
        for labels in ([], ["checks.1"], ["checks.2","checks.2"]):
            with self.assertRaises(ValueError):
                handoff.inspect(self.root, rolling=True, policy=dict(host_only_checks={"T2": labels}))

    def test_modern_operator_imports_verified_map_without_a_second_manifest(self):
        import gwstack_prepare as prepare
        from copy import deepcopy
        self.cfg["delivery"]["host_only_checks"] = {"T2":["checks.2"]}
        self.write(ctx.GOLDEN,ctx.source(self.root,ctx.GOLDEN).replace(
            "node .engine/mocks/sample/test.js","python run-product.py"))
        self.mapping(approved=False)
        with self.assertRaises(ValueError):
            prepare.approved_map(self.cfg)
        self.mapping()
        before=deepcopy(self.cfg)
        m=prepare.approved_map(self.cfg)
        self.assertEqual(m["host_only_checks"],{"T2":["checks.2"]})
        self.assertEqual(m["proposed_worker_checks"],{"T1":["checks.1"]})
        self.assertEqual(self.cfg,before)
        self.cfg["delivery"]["tickets"]=["DEMO-1"]
        with self.assertRaises(ValueError):
            prepare.approved_map(self.cfg)

    def test_dashboard_projection_handles_growth_without_authorizing_or_mutating(self):
        import gwstack_batches as batches
        from copy import deepcopy
        from contextlib import redirect_stdout
        import io
        self.git("add", ctx.INDEX)
        self.git("-c","user.name=Fixture","-c","user.email=fixture","commit","-qam","proposal")
        self.cfg["delivery"].update(repository="example/book", linear_team="DEMO", linear_project="booking",
                                    linear_project_id="book", tickets=["DEMO-1"], host_only_checks={"T2":["checks.2"]})
        self.cfg["linear"] = {"api_key_env":"TEST"}
        before = deepcopy(self.cfg)
        def read(doc, variables, key):
            self.assertEqual(doc, batches.OPEN)
            self.assertEqual(variables["scope"]["project"]["id"]["eq"],"book")
            return dict(issues=dict(nodes=[dict(id=str(i),identifier=f"DEMO-{i}",updatedAt="rev",project={"id":"book"},
                                            state={"type":"unstarted"}) for i in (1,2,3)],pageInfo={"hasNextPage":False}))
        with patch.object(runner, "load_config", return_value=self.cfg), \
                patch.object(runner.gwstack,"load_config",return_value=dict(linear=dict(team="DEMO",project="booking"))), \
                patch.object(runner.shadow,"origin",return_value="example/book"), \
                patch.object(runner,"linear_api",side_effect=read), redirect_stdout(io.StringIO()) as output:
            self.assertEqual(runner.main(["planning-preview","--config","dummy"]), 2)
        result = json.loads(output.getvalue())
        self.assertEqual(result["actions"], ["reconcile_scope","prepare_verification"])
        self.assertEqual(result["changes"]["added_to_queue"],["DEMO-2"])
        self.assertEqual(result["changes"]["outside_plan"],["DEMO-3"])
        self.assertEqual(result["host_proposals"],["T2"])
        self.assertFalse(result["dispatch"])
        self.assertEqual(self.cfg, before)
        self.assertNotIn("live.py", output.getvalue())
        self.assertEqual(handoff.gwstack.git(str(self.root), "status","--porcelain").strip(),"")

    def test_approved_serial_project_does_not_acquire_extra_approvals(self):
        self.cfg["codex"].clear()
        result = self.complete()
        self.assertTrue(result["ok"])
        self.assertEqual(result["verification"]["unresolved"], ["T1"])
        self.assertTrue(result["verification"]["integrated_verification_required"])

    def test_first_project_with_empty_checks_gets_only_a_draft(self):
        (self.root / ctx.INDEX).unlink()
        self.write(ctx.GOLDEN, "checks: []")
        result, diff = handoff.inspect(self.root)
        self.assertEqual(len(result["additions"]), 1)
        self.assertIn("T2", result["unresolved"])
        self.git("apply", "-", data=diff.encode())
        record = json.loads((self.root / ctx.INDEX).read_text())
        self.assertFalse(record["approved"])
        self.assertEqual(record["hashes"], ctx.catalog(self.root)["hashes"])
        self.assertEqual(handoff.inspect(self.root)[1], "")

    def test_missing_browser_matrix_requires_reconciliation_then_generates_pair(self):
        self.write(ctx.PLAN, (self.root / ctx.PLAN).read_text().replace("api/RetryTests.cs", "e2e/a.spec.ts"))
        self.write("e2e/playwright.config.ts", "")
        self.git("add", "e2e")
        self.mapping()
        result, _ = handoff.inspect(self.root, rolling=True)
        self.assertTrue(result["tickets"]["T1"]["needs_browser_projects"])
        self.assertIn("T1", result["unresolved"])
        result, _ = handoff.inspect(self.root, rolling=True, projects=["chromium"])
        self.assertIn("@T1-control", result["tickets"]["T1"]["instructions"])
        self.assertIn("chromium", result["additions"][0]["run"])

    def test_cli_is_local_and_reports_unapproved_changes(self):
        proc = subprocess.run([sys.executable, "-B", handoff.__file__, "--repo", str(self.root), "--rolling"],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertTrue(result["review_only"])
        self.assertEqual(len(result["additions"]), 1)
