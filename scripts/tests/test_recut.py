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
