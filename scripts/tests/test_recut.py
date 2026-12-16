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
        self.record = dict(project="example", branch="feature/demo", contract="interface.md",
                           references=["mock.html"], inputs=recut.fingerprint(self.root, self.inputs),
                           jobs=recut.job_map(self.root), basis="isolated regression controls",
                           surfaces=[dict(goal="Produce " + k, criteria=["AC0" + str(i)], route="web",
                                          suite=f"test/{k}.test.mjs", writes=[k + ".js"], resources=[],
                                          oracle="known response", control="bad URL", reads=[], checks=[], effort=8)
                                     for i, k in enumerate(("export", "link"), 1)],
                           integration=dict(goal="Deliver a URL", route="web", writes=["start.js"],
                                            reads=["export.js", "link.js"], resources=[], effort=1),
                           single_effort=16, costs=dict(integration=1, coordination=1, final=5, review=1))

    def write(self, path, body):
        (self.root / path).write_text(body, encoding="utf8")

    def test_rerun_derives_independent_work_and_preserves_integration(self):
        out = recut.compare(self.root, self.record)
        self.assertEqual(out["old_roots"], ["X-6"])
        self.assertEqual(out["existing"][0]["local_state"], "in_progress")
        self.assertEqual(out["existing"][1]["criteria"], ["AC01", "AC02"])
        self.assertEqual(out["first"], ["P1", "P2"])
        self.assertEqual(out["current_project_cap"], 1)
        self.assertEqual(out["proposed_profile"]["parallel_builders"], "auto")
        self.assertFalse(out["approved"] or out["dispatch"])
        mapping = out["proposed_profile"]["ticket_checks"]
        self.assertFalse(set(mapping["P1"]) & set(mapping["P2"]))
        self.assertEqual(set(mapping["P3"]), {"e2e", "checks.1", "checks.2", "checks.3"})
        self.assertIn("P1, P2", out["draft"])

    def test_coupled_or_tiny_changes_keep_one_owner(self):
        for key, value in [("writes", ["EXPORT.js"]), ("reads", ["export.js"]), ("resources", ["db"])]:
            with self.subTest(key=key), patch.dict(self.record["surfaces"][1], {key: value}), \
                    patch.dict(self.record["surfaces"][0], resources=["db"]):
                out = recut.compare(self.root, self.record)
                self.assertEqual(out["projected_peak"], 1)
                self.assertTrue(out["collisions"])
                self.assertEqual(len(out["proposed_profile"]["ticket_checks"]["P1"]), 4)
        self.record["single_effort"] = 3
        self.assertEqual(recut.compare(self.root, self.record)["projected_peak"], 1)

    def test_changed_approval_or_missing_proof_is_not_reused(self):
        for key, value in [("control", ""), ("criteria", ["AC01"]), ("route", "other"), ("suite", "../test")]:
            with patch.dict(self.record["surfaces"][1], {key: value}):
                self.assertEqual(recut.preview(self.root, self.record)["action"], "revalidate", key)
        for name in self.inputs:
            old = recut.read(self.root, name)
            self.write(name, "changed")
            self.assertEqual(recut.preview(self.root, self.record)["action"], "revalidate", name)
            self.write(name, old)
        self.write("link.js", "previous work")
        self.assertEqual(recut.preview(self.root, self.record)["action"], "revalidate")

    def test_skill_preview_is_read_only_and_invalidates_stale_cache(self):
        subprocess.run(["git", "init", "-q", "-b", "feature/demo"], cwd=self.root, check=True)
        path = self.root / ".gwstack-runner/handoffs/ticket-evidence"
        path.mkdir(parents=True)
        def preview():
            raw = subprocess.check_output([sys.executable, "-B", str(ROOT / "codex/skills/gwstack-chat/scripts/preview.py"),
                                          "--repo", str(self.root), "--action", "ticket"],
                                          env=dict(os.environ, HOME=str(self.root), USERPROFILE=str(self.root)))
            return json.loads(raw)["ticket_recut"]["action"]
        plan = self.root / ".engine/plan.md"
        before = plan.read_bytes()
        self.assertEqual(preview(), "derive")
        (path / "example.json").write_text(json.dumps([self.record]), encoding="utf8")
        self.assertEqual(preview(), "proposal_only")
        self.write("mock.html", "new")
        self.assertEqual(preview(), "revalidate")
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
