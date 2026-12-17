"""Engine-owned ticket coverage. The proposal never grants execution or publishes changes."""
from copy import deepcopy
from pathlib import Path
import json
import sys
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gwstack_coverage as coverage
import gwstack_evidence as driver
import gwstack_ship as ship


def case(ticket, name, command):
    return dict(id=name, kind="command", check=name, accepts_ticket=ticket, run=command)


class Planning(unittest.TestCase):
    def test_operator_uses_the_same_local_declarations_without_extra_flags(self):
        from types import SimpleNamespace
        if __package__:
            from .test_ticket_handoff import Handoff
        else:
            from test_ticket_handoff import Handoff
        example = Handoff()
        example.setUp()
        self.addCleanup(example.doCleanups)
        example.git("checkout", "-q", "-b", "codex/example")
        example.write(coverage.context.GOLDEN, """checks:
  - check: Retry
    kind: command
    accepts_ticket: T1
    run: python retry.py
  - id: LIVE
    check: Invoice
    kind: command
    accepts_ticket: T2
    run: python invoice.py
""")
        example.mapping()
        example.git("add", ".engine")
        example.git("-c", "user.name=Test", "-c", "user.email=fixture",
                    "commit", "-q", "--no-gpg-sign", "-m", "Approved local plan")
        example.cfg.update(protected_branches=[], base_branch="main")
        example.cfg["delivery"].update(feature="codex/example", flow_issues=["DEMO-2"])
        args = SimpleNamespace(candidate=None, host_only=[], reuse=[], browser_projects=[], reserve_driver=[])
        result, diff = coverage.prepare(example.cfg, args)
        self.assertEqual(result["proposed_worker_checks"], {"T1": ["checks.1"]})
        self.assertEqual(result["host_only_checks"], {"T2": ["checks.2"]})
        self.assertFalse(result["deployable"])
        self.assertEqual(diff, "")

    def test_worker_policy_rejects_explicit_host_check(self):
        from unittest.mock import patch
        proof = coverage.proof
        cfg = dict(repo=".", codex=dict(rolling_queue=True, ticket_checks={"T3": ["checks.2"]},
                                         portable_ticket_checks=["checks.2"]))
        self.golden["checks"][1]["execution"] = "host"
        with patch.object(proof.gwstack, "git", return_value=""), \
                patch.object(proof.gwstack, "plan_tickets", return_value=self.rows), \
                patch.object(proof.gwstack, "read_yaml", return_value=self.golden), \
                patch.object(Path, "read_text", return_value=""), self.assertRaisesRegex(ship.Stop, "mapping"):
            proof.ticket_policy(cfg, [("checks.2", ["python", "private.py"], 0)])

    def setUp(self):
        self.rows = [dict(id=f"T{i}", tracker_id=f"DEMO-{i}", state="todo", touches=[]) for i in range(1, 6)]
        self.rows[0]["touches"] = ["src/item.ts"]
        self.rows[1]["touches"] = ["api/tests/RulesTests.cs", "app/e2e/pdf/case.spec.ts"]
        self.rows[2]["touches"] = ["app/e2e/private.pc.ts"]
        self.rows[3]["touches"] = [".engine/verify/driver.py", "api/tests/OldTests.Part.cs"]
        self.rows[4]["state"] = "parked"
        self.golden = dict(files=[{"scenario": "private"}], checks=[
            case("T1", "product", "python product.py"), case("T3", "host", "python private.py"),
            case("T4", "example", "node .engine/mocks/example.js")])
        self.original = deepcopy(self.golden)
        self.record = dict(links={"REQ1": dict(tickets=[r["id"] for r in self.rows],
                                                checks=["product", "host", "example"])})
        self.files = {"api/tests/Demo.csproj", "app/e2e/pdf/playwright.config.ts",
                      "app/e2e/playwright.config.ts", "api/tests/OldTests.Part.cs"}
        self.checks = {"T1": ["checks.1"]}

    def plan(self, **options):
        args = dict(repo=Path(__file__).parent / "demo", projects=["en", "fr"], host=["T3"])
        return coverage.compile_plan(self.rows, self.golden, self.original, self.record, self.checks,
                                     self.files, **dict(args, **options))

    def test_complete_draft_no_grants_existing_order_preserved(self):
        result, links = self.plan()
        self.assertEqual(result["count"], 4)
        self.assertTrue(result["review_only"])
        self.assertFalse(result["deployable"])
        self.assertEqual(result["host_only_checks"], {"T3": ["checks.2"]})
        self.assertEqual(result["proposed_worker_checks"], {
            "T1": ["checks.1"], "T2": ["checks.4", "checks.5"], "T4": ["checks.6"]})
        self.assertIn("app/e2e/pdf/playwright.config.ts", result["additions"][1]["run"])
        self.assertIn("T2_Rejects_", result["tickets"]["T2"]["instructions"])
        self.assertIn("@T2-control", result["tickets"]["T2"]["instructions"])
        self.assertEqual(result["tickets"]["T4"]["protected"], [".engine/verify/driver.py"])
        self.assertEqual(len(links["REQ1"]["checks"]), 6)
        self.assertEqual(self.golden, self.original)
        self.assertEqual(self.checks, {"T1": ["checks.1"]})
        self.assertEqual(len(self.record["links"]["REQ1"]["checks"]), 3)

    def test_no_guesses_or_weakening(self):
        self.rows[1]["touches"] = ["src/item.ts"]
        self.assertEqual(self.plan()[0]["unresolved"], ["T2"])
        with self.assertRaises(ValueError):
            self.plan(reuse=["T4"])
        with self.assertRaises(ValueError):
            self.plan(host=["T3"], reuse=["T3"])
        self.golden["checks"][0]["run"] = "python different.py"
        with self.assertRaises(ValueError):
            self.plan()

    def test_draft_cannot_rebind_replace_or_drop_reviewed_evidence(self):
        self.golden["checks"].append(case("T2", "new", "python new.py"))
        with self.assertRaises(ValueError):
            self.plan()
        self.record["links"]["REQ1"]["checks"].append("new")
        self.assertEqual(self.plan()[0]["proposed_worker_checks"]["T2"], ["checks.4"])
        self.checks["T1"] = ["checks.4"]
        with self.assertRaises(ValueError):
            self.plan()

    def test_missing_project_and_ambiguous_project(self):
        self.files.remove("api/tests/Demo.csproj")
        with self.assertRaises(ValueError):
            self.plan()
        self.files.update(["api/tests/A.csproj", "api/tests/B.csproj"])
        with self.assertRaises(ValueError):
            self.plan()

    def test_no_private_commands(self):
        self.original["checks"][0]["run"] = self.golden["checks"][0]["run"] = "python script.py .engine/golden/files/hidden"
        with self.assertRaises(ship.Stop):
            self.plan()

    def test_patch_round_trip_keeps_review_pending(self):
        raw = 'checks:\n  - id: "existing"\n    run: "python old.py"\n'
        record = json.dumps(dict(approved=True, hashes={}, links={}), indent=2) + "\n"
        diff = coverage.patch(raw, record, self.plan()[0]["additions"], {"REQ1": {}})
        self.assertIn('+  "approved": false', diff)
        self.assertIn('accepts_ticket: "T2"', diff)
        self.assertNotIn('-    run:', diff)

    def test_reserve_requires_a_pinned_replacement_and_preserves_product_paths(self):
        old = ".engine/verify/old.ps1"
        new = ".engine/verify/accept.py"
        plan = ("## Milestone 0\n| Id | Title | Team | Blockers | State | Linear | Touches |\n"
                "| T1 | Outcome | | | todo | DEMO-1 | src/a.ts," + old + ",src/b.ts |\n")
        golden = {"files": [{"run": "python -B " + new + " E00"}]}
        revised, changes = coverage.reserve(plan, golden, {new}, [old + "=" + new])
        self.assertEqual(revised, plan.replace("," + old, ""))
        self.assertEqual(changes[old], {"operator": new, "ticket": "T1"})
        for files, source, target in [({new}, "src/a.ts", new), ({new, old}, old, new),
                                      (set(), old, new), ({new+"x"}, old, new+"x")]:
            with self.assertRaises(ValueError):
                coverage.reserve(plan, golden, files, [source + "=" + target])

    def test_unsupported_or_conflicting_declarations_never_authorize(self):
        self.assertFalse(coverage.inventory(self.rows, {"T1": ["checks.1", "checks.1"]},
                                            self.golden)["T1"]["mapped"])
        self.golden["checks"][0].pop("run")
        self.assertFalse(coverage.inventory(self.rows, self.checks, self.golden)["T1"]["mapped"])
        with self.assertRaises(ValueError):
            self.plan()

    def test_unsafe_arguments(self):
        for name in ("../x.cs", ".engine/test.cs", "a/../b.cs", "a\\x.cs", "x;do.cs", "/x.cs"):
            with self.assertRaises(ValueError):
                driver.command("dotnet", "T2", "a/A.csproj", name)
        with self.assertRaises(ValueError):
            driver.command("playwright", "T1", "e2e/playwright.config.ts", "e2e/a.spec.ts", ["en", "en"])
        with self.assertRaises(ValueError):
            coverage.instructions([case("T1", "id", driver.command(
                "dotnet", "T10", "a/App.csproj", "a/Test.cs"))], "T1")


class Reports(unittest.TestCase):
    def test_trx_checks_identity_and_rejection(self):
        doc = ET.fromstring("""<TestRun xmlns="urn:trx"><TestDefinitions>
        <UnitTest id="1"><TestMethod className="Sample.AmountTests" name="T1_Journey_Saves" /></UnitTest>
        <UnitTest id="2"><TestMethod className="Sample.AmountTests" name="T1_Rejects_Blank(0)" /></UnitTest>
        </TestDefinitions><Results>
        <UnitTestResult testId="1" outcome="Passed"/><UnitTestResult testId="2" outcome="Passed"/>
        </Results></TestRun>""")
        self.assertEqual(driver.trx(doc, "T1", "AmountTests"), 2)
        for field, value in (("name", "T10_Rejects_Blank"), ("className", "Sample.OtherTests"),
                             ("name", "T1_Journey_Undo")):
            bad = deepcopy(doc)
            bad[0][1][0].set(field, value)
            with self.assertRaises(ValueError):
                driver.trx(bad, "T1", "AmountTests")
        for status in ("Failed", "NotExecuted", "Inconclusive"):
            doc[1][1].set("outcome", status)
            with self.assertRaises(ValueError):
                driver.trx(doc, "T1", "AmountTests")

    def test_browser_exact_matrix_and_no_skips(self):
        report = {"errors": [], "suites": [{"specs": [dict(title="@T1-" + tag, file="example.spec.ts",
            tests=[dict(expectedStatus="passed", status="expected", projectName=p,
                        results=[dict(status="passed", retry=0)]) for p in ("en", "fr")])
            for tag in ("journey", "control")]}]}
        def verify(data):
            return driver.browser(data, "T1", "example.spec.ts", ["en", "fr"])
        self.assertEqual(verify(report), 4)
        for change in (dict(title="@T10-control"), dict(title="@T1-journey @T1-control"),
                       dict(file="other.spec.ts"), dict(tests=[])):
            bad = deepcopy(report)
            bad["suites"][0]["specs"][1].update(change)
            with self.assertRaises(ValueError):
                verify(bad)
        for change in (dict(results=[]), dict(status="skipped"), dict(expectedStatus="failed"),
                       dict(results=[dict(status="passed", retry=1)]), dict(projectName="en")):
            bad = deepcopy(report)
            bad["suites"][0]["specs"][1]["tests"][1].update(change)
            with self.assertRaises(ValueError):
                verify(bad)


if __name__ == "__main__":
    unittest.main()
