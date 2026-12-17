"""No model, tracker, project writes or worker. Test both direct and installed entry paths."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import gwstack_recut as recut


class RecutTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / ".engine/golden").mkdir(parents=True)
        self.write(".engine/config.yaml", """spec: requirements.md
goal: Publish an export
linear: {project: example}
branch: {feature: feature/demo, base: main}
swarm: {max_agents: 1}
commands: {e2e: node flow.mjs}
""")
        self.write(".engine/plan.md", """## Milestone 0
| Id | Title | Department | Blocked by | State | PR | Touches |
| --- | --- | --- | --- | --- | --- | --- |
| X-6 | Export | web | | in_progress | | export.js |
| X-7 | Test | web | X-6 | todo | | export.test.js |

### [X-6]
AC01
### [X-7]
AC01–02
""")
        self.write("requirements.md", "AC01 Export data\nAC02 Show the link")
        self.write("interface.md", "Accepted. Return a URL.")
        self.write("mock.html", "link")
        self.write("flow.mjs", "fixture")
        self.write(".engine/golden/golden.yaml", """files: []
checks:
  - check: AC01 and AC02 save a valid export
    kind: flow
    run: node flow.mjs
""")
        self.inputs = ["requirements.md", "interface.md", "mock.html", "flow.mjs", ".engine/golden/golden.yaml"]
        self.record = dict(sources=self.inputs, source_digest=recut.inventory(self.root, self.inputs)["source_digest"],
                           criteria=["AC01", "AC02"], available={"protocol": "interface.md"}, slots=3, auto=True,
                           interfaces={"protocol": "reference"},
                           proposed_checks={"api": ["go", "test", "./export"], "ui": ["pytest", "test_view.py"]},
                           alternatives=[dict(name="independent", work=[
                               self.part("export", "AC01", "api"), self.part("link", "AC02", "ui"),
                               self.part("serve", "AC01", "e2e", ["export","link"])])],
                           costs=dict(integration=1, coordination=1, final=5, review=1))
        self.work = self.record["alternatives"][0]["work"]

    def part(self, name, criterion, check, requires=None):
        return dict(goal="Deliver " + name, outcome="Publish", criteria=[criterion], route="web",
                    provides=[name], requires=requires or ["protocol"], writes=[name + ".go"], resources=[],
                    oracle="known response", control="bad URL", reads=[], checks=[check], effort=8)

    def write(self, path, body):
        (self.root / path).write_text(body, encoding="utf8")

    def test_rerun_derives_independent_work_and_preserves_integration(self):
        out = recut.compare(self.root, self.record)
        self.assertEqual(out["existing"][0]["local_state"], "in_progress")
        self.assertEqual(out["first"], ["P1", "P2"])
        self.assertEqual(out["current_project_cap"], 1)
        self.assertEqual(out["proposed_profile"]["parallel_builders"], "auto")
        self.assertFalse(out["approved"] or out["dispatch"])
        self.assertEqual(set(out["final_jobs"]), {"api", "ui", "e2e", "checks.1"})
        self.assertIn("P1, P2", out["draft"])

    def test_parallel_interface_requires_two_regressions_and_combined_repair(self):
        self.record.pop("interfaces")
        result = recut.preview(self.root, self.record)
        self.assertEqual(result["action"], "revalidate")
        self.assertIn("Classify shared input protocol", result["reason"])
        self.record["interfaces"] = {"protocol": "reference"}
        self.assertFalse(recut.compare(self.root, self.record)["gates"])
        self.record["interfaces"]["protocol"] = dict(criteria=["AC01"], success="Unique export URL",
                                                      recovery="After a lost response reuse the same export")
        def rejected(message):
            result = recut.preview(self.root, self.record)
            self.assertEqual(result["action"], "revalidate")
            self.assertIn(message, result["reason"])
        rejected("writable regression")
        for i in range(2):
            path = f"tests/regression{i}.go"
            self.work[i].update(regression=path)
            self.work[i]["writes"].append(path)
        rejected("lacks acceptance coverage")
        self.work[1]["criteria"].append("AC01")
        rejected("integration owner")
        self.work[2]["requires"].append("protocol")
        for p in self.work[:2]:
            self.work[2]["writes"].extend(p["writes"])
        result = recut.compare(self.root, self.record)
        self.assertEqual(result["first"], ["P1", "P2"])
        self.assertIn("combined repair P3", result["draft"])
        self.assertIn("After a lost response", result["draft"])
        other = self.work[1]
        with patch.dict(other, regression="Tests/REGRESSION0.go", writes=other["writes"] + ["Tests/REGRESSION0.go"]):
            rejected("Separate the regression paths")
        self.work[1].update(regression="flow.mjs")
        self.work[1]["writes"].append("flow.mjs")
        rejected("frozen check")

    def test_unresolved_parallel_boundary_yields_to_valid_single_owner(self):
        self.record.pop("interfaces")
        one = self.part("all", "AC01", "e2e")
        one.update(criteria=["AC01", "AC02"], effort=100)
        self.record["alternatives"].append(dict(name="combined", work=[one]))
        out = recut.compare(self.root, self.record)
        self.assertEqual(out["recommendation"], "combined")
        self.assertTrue(out["alternatives"][0]["interface_gates"])

    def test_fresh_unconfigured_project_without_tracker_node_or_numbered_criteria(self):
        other = self.root / "new"
        other.mkdir()
        (other/"story.txt").write_text("Migrate then backfill", encoding="utf8")
        p = self.part("data", "populate rows", "ui", ["schema"])
        q = self.part("schema", "new column", "api")
        q.update(route="database", writes=["001.sql"])
        data = dict(self.record, sources=["story.txt"], source_digest=recut.inventory(other, ["story.txt"])["source_digest"],
                    criteria=["new column","populate rows"], alternatives=[dict(name="schema first", work=[p,q])])
        out = recut.compare(other, data)
        self.assertEqual(out["first"], ["P2"])
        self.assertEqual(out["projected_peak"], 1)
        self.assertTrue(out["gates"])
        self.assertEqual(out["existing"], [])

    def test_tracker_joins_legacy_links_by_identity_across_milestones(self):
        body = """## Milestone 0
| Id | Title | Team | Blocked by | State | Linear | Touches |
| T1 | Export | a | | todo | [DEMO-934](https://example.org/DEMO-934) | a |
| T2 | Upload | b | T1 | todo | DEMO-7 DEMO-8 | b |
| T3 | Verify | b | T1 | todo | DEMO-934 | b |
## Milestone 1
| Id | Title | Team | Blocked by | State | Touches |
| DEMO-808 | Migrate | a | T1 | todo | a |
"""
        self.write(".engine/plan.md", body)
        self.assertNotIn("tracker_id", recut.gwstack.plan_tickets(body)[0])
        rows = recut.inventory(self.root)["existing"]
        issues = [dict(id=k, project="export", state=v) for k, v in
                  [("DEMO-808", "Todo"), ("DEMO-934", "Done"), ("DEMO-7", "Pending")]]
        def join():
            return recut.reconcile(rows, dict(project="export", issues=issues))
        joined = join()
        self.assertEqual(joined["unmatched_local"], ["T2"])
        self.assertEqual(joined["outside_plan"], ["DEMO-7"])
        self.assertEqual(joined["shared_links"], ["DEMO-934"])
        self.assertEqual(joined["matches"][0]["tracker_state"], "Done")
        self.assertFalse(joined["dispatch"])
        for change in (dict(project="other"), dict(id="DEMO-7")):
            with patch.dict(issues[0], change), self.assertRaises((ValueError, recut.cut.ship.Stop)):
                join()

    def test_missing_case_preserves_declared_checks_and_blocks_replacement(self):
        self.write(".engine/golden/golden.yaml", """files:
  - file: fixtures/private.csv
    run: python import.py
checks:
  - id: EXPORT
    check: Expected rows
    run: python validate.py
    broken_run: python bad.py
""")
        snap = recut.inventory(self.root, self.inputs)
        self.assertFalse(snap["verification_bound"])
        self.assertEqual(snap["missing_files"], 1)
        self.assertNotIn("private.csv", json.dumps(snap))
        self.record["source_digest"] = snap["source_digest"]
        for label in ("EXPORT", "checks.1", "checks.1.broken", "files.1", "e2e"):
            with patch.dict(self.record["proposed_checks"], {label: ["true"]}):
                self.assertEqual(recut.preview(self.root, self.record)["action"], "revalidate")
        self.assertEqual(recut.preview(self.root, self.record)["action"], "revalidate")
        self.work[2]["checks"] = ["compat"]
        self.record["proposed_checks"]["compat"] = ["python", "compatibility.py"]
        proposal = recut.compare(self.root, self.record)
        self.assertFalse(proposal["dispatch"])
        self.assertIn("checks.1.broken", proposal["final_jobs"])
        (self.root / ".engine/golden/fixtures").mkdir()
        self.write(".engine/golden/fixtures/private.csv", "a,b")
        self.assertEqual(recut.preview(self.root, self.record)["action"], "revalidate")

    def test_three_independent_outputs_no_forced_join(self):
        self.work[2].update(requires=[], route="reporting")
        self.assertEqual(recut.compare(self.root,self.record)["projected_peak"], 3)

    def test_binary_mock_drift_and_no_unused_jobs_or_cross_project_recipe(self):
        mock = self.root / "design.png"
        mock.write_bytes(bytes([137,80,78,71,255]))
        self.inputs.append(mock.name)
        self.record["source_digest"] = recut.inventory(self.root, self.inputs)["source_digest"]
        self.record["proposed_checks"]["unrelated"] = ["dotnet", "test"]
        self.assertNotIn("unrelated", recut.compare(self.root,self.record)["final_jobs"])
        mock.write_bytes(bytes([137,80,78,71]))
        self.assertEqual(recut.preview(self.root,self.record)["action"], "revalidate")

    def test_alias_commands_are_not_independent(self):
        a = recut.cut.command_key
        self.assertEqual(a("pytest    -k 'new item'"), a('pytest -k "new item"'))
        self.assertEqual(a("pytest tests"), a('[["pytest", "tests"], 0]'))
        self.assertNotEqual(a("pytest -k 'new item'"), a("pytest -k new item"))
        with self.assertRaises(ValueError):
            a("pytest 'unfinished")

    def test_coupled_or_tiny_changes_keep_one_owner_or_serialize(self):
        for key, value in [("writes", ["EXPORT.go"]), ("reads", ["export.go"]), ("resources", ["db"])]:
            with self.subTest(key=key), patch.dict(self.work[1], {key: value}), patch.dict(self.work[0], resources=["db"]):
                out = recut.compare(self.root,self.record)
                self.assertEqual(out["projected_peak"], 1)
                self.assertTrue(out["alternatives"][0]["collisions"])
        single = dict(self.work[0], criteria=self.record["criteria"], checks=["api","ui","e2e"], effort=5)
        self.record["alternatives"].append(dict(name="single", work=[single]))
        self.assertEqual(recut.compare(self.root, self.record)["recommendation"], "single")

    def test_missing_proof_cycles_stale_evidence_and_attempted_job_override(self):
        for key, value in [("control", ""), ("criteria", ["AC01"]), ("requires", ["serve"]),
                           ("requires", ["unknown-input"]), ("provides", ["export"]), ("needs", {})]:
            with patch.dict(self.work[1], {key: value}):
                self.assertEqual(recut.preview(self.root, self.record)["action"], "revalidate", key)
        for name in self.inputs + [".engine/plan.md", ".engine/config.yaml"]:
            old = recut.read(self.root, name)
            self.write(name, old + "\n")
            self.assertEqual(recut.preview(self.root, self.record)["action"], "revalidate", name)
            self.write(name, old)
        self.record["proposed_checks"]["e2e"] = ["true"]
        self.assertEqual(recut.preview(self.root, self.record)["action"], "revalidate")

    def test_skill_preview_ignores_saved_project_recipes(self):
        subprocess.run(["git","init","-q","-b","feature/demo"], cwd=self.root, check=True)
        path = self.root / ".gwstack-runner/handoffs/ticket-evidence"
        path.mkdir(parents=True)
        (path / "example.json").write_text("not even JSON", encoding="utf8")
        plan = self.root / ".engine/plan.md"
        before = plan.read_bytes()
        raw = subprocess.check_output([sys.executable, "-B", str(ROOT / "codex/skills/gwstack-chat/scripts/preview.py"),
                                      "--repo", str(self.root), "--action", "ticket"],
                                      env=dict(os.environ, HOME=str(self.root), USERPROFILE=str(self.root)))
        out = json.loads(raw)["ticket_recut"]
        self.assertEqual(out["action"], "derive")
        self.assertNotIn("draft",out)
        self.assertEqual(before, plan.read_bytes())

    def test_scoped_test_driver_rejects_missing_empty_skips_and_failures(self):
        (self.root / "test").mkdir()
        for body, ok in [(None, False), ("", False), ("test.skip('x', () => {});", False),
                         ("test('x', () => { throw Error() });", False), ("test('x', () => {});", True)]:
            if body is not None:
                self.write("test/item.test.mjs", "import test from 'node:test';\n" + body)
            result = subprocess.run(["node", str(ROOT/"evals/checks/node-suite.mjs"), "--file=test/item.test.mjs"],
                                    cwd=self.root, capture_output=True)
            self.assertEqual(result.returncode == 0, ok, (body, result.stdout[-300:]))
