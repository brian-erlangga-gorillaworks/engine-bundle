"""Local reconciliation contract. No network, model session or product writes."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import gwstack_context as ctx
import gwstack_reconcile as rec


class Reconcile(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.mock = ".engine/mocks/dispatch/v2/index.html"
        self.write(self.mock, "<button>Assign</button>")
        self.write("docs/prd/dispatch.md", "## Acceptance\n- AC1 Assign once\n")
        self.write(ctx.PLAN, """## Milestone 0
| Id | Title | Department | Blocked by | State | PR | Linear | Touches |
| P1 | Assign once | api | | todo | | DEMO-4 | orders.ts |
""")
        self.write(".engine/config.yaml", "linear:\n  project: dispatch\n")
        self.write(ctx.GOLDEN, """checks:
  - id: TEST
    kind: command
    check: Assign once
    accepts_ticket: P1
    run: node test/dispatch.js
""")
        self.approve()
        self.snapshot = dict(project="dispatch", issues=[dict(project="dispatch", id="DEMO-4", state="Todo")])

    def write(self, path, text):
        dst = self.root / path
        dst.parent.mkdir(exist_ok=True, parents=True)
        dst.write_text(text, encoding="utf-8")

    def approve(self):
        self.record = dict(ctx.propose(ctx.catalog(self.root)), approved=True)
        self.write(ctx.INDEX, json.dumps(self.record))

    def files(self):
        return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def test_readonly_clean_does_not_imply_approval(self):
        before = self.files()
        result = rec.report(self.root, tracker=self.snapshot)
        self.assertEqual(result["holds"], [])
        self.assertFalse(result["dispatch"] or result["approved"])
        self.assertEqual("required", result["semantic_review"])
        self.assertEqual(self.files(), before)

    def test_chat_preview_is_scoped_and_read_only(self):
        subprocess.run(["git", "init", "-q", "-b", "feature/demo"], cwd=self.root, check=True)
        preview = ROOT / "codex/skills/gwstack-chat/scripts/preview.py"
        output = subprocess.check_output([sys.executable, "-B", preview, "--repo", self.root,
                                          "--action", "reconcile"], timeout=30)
        result = json.loads(output)
        self.assertEqual(result["target"], rec.gwstack.codex_target("ticket"))
        self.assertFalse(result["reconciliation"]["dispatch"])
        self.assertEqual(result["reconciliation"]["baseline"], "current")

    def test_draft_is_not_approval_and_other_features_are_excluded(self):
        for alt in ("dispatch/v1", "dispatch/v10", "billing/v3"):
            self.write(".engine/mocks/" + alt + "/index.html", "draft")
        name = self.mock.replace("v2", "v10")
        result = rec.report(self.root, mock=name)
        self.assertEqual(result["unbound_versions"], [name])
        self.assertFalse(result["candidate"]["in_map"])
        self.assertEqual(ctx.load(self.root)["paths"]["mock"], [self.mock])
        self.assertEqual(rec.report(self.root, mock="../outside.html")["baseline"], "unavailable")

    def test_changed_criteria_and_prototype_only_proof(self):
        self.write("docs/prd/dispatch.md", "## Acceptance\n- AC2 Require authorization\n")
        self.write(ctx.GOLDEN, (self.root / ctx.GOLDEN).read_text().replace("test/dispatch.js", self.mock))
        result = rec.report(self.root)
        self.assertEqual(result["baseline"], "stale_or_pending")
        self.assertEqual(result["unlinked"], ["AC2"])
        self.assertEqual(result["retired_or_changed"], ["AC1"])
        self.assertEqual(result["prototype_only_tickets"], ["P1"])
        self.assertIn(ctx.GOLDEN, result["changed_sources"])

    def test_assignment_changes_hold_but_progress_does_not(self):
        original = (self.root / ctx.PLAN).read_text()
        self.write(ctx.PLAN, original.replace("todo", "done"))
        self.assertEqual(rec.report(self.root)["baseline"], "current")
        self.write(ctx.PLAN, original.replace("DEMO-4", "DEMO-5"))
        with self.assertRaisesRegex(ctx.ship.Stop, "identity drift"):
            ctx.fingerprint(self.root)
        self.record.pop("tracker_hash")
        self.write(ctx.INDEX, json.dumps(self.record))
        self.assertFalse(rec.report(self.root)["tracker_ids_bound"])
        self.assertTrue(ctx.load(self.root))

    def test_tracker_mismatch_foreign_input_and_unavailable(self):
        self.assertEqual(rec.report(self.root)["tracker"], "unverified")
        self.snapshot["issues"][0]["state"] = "Done"
        result = rec.report(self.root, tracker=self.snapshot)
        self.assertEqual(result["tracker"]["completion_mismatches"], ["P1"])
        self.assertTrue(result["holds"])
        self.snapshot["project"] = self.snapshot["issues"][0]["project"] = "billing"
        self.assertEqual(rec.report(self.root, tracker=self.snapshot)["baseline"], "unavailable")

    def test_no_baseline_or_broken_input(self):
        (self.root / ctx.INDEX).unlink()
        self.assertEqual(rec.report(self.root)["baseline"], "missing")
        self.write(ctx.INDEX, "not-json")
        self.assertEqual(rec.report(self.root)["baseline"], "unavailable")

    def test_short_command_identifies_unbound_candidate(self):
        candidate = self.mock.replace("v2", "v3")
        self.write(candidate, "candidate")
        before = self.files()
        proc = subprocess.run([sys.executable, "-B", ROOT / "scripts/gwstack.py", "--repo",
                               self.root, "reconcile", "--mock", candidate],
                              text=True, capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertFalse(json.loads(proc.stdout)["candidate"]["in_map"])
        self.assertEqual(before, self.files())

    def test_headless_paused_offline_and_no_post(self):
        self.write(".engine/status.json", '{"run":{"state":"paused"}}')
        cfg = self.root / "runner.yaml"
        self.write("runner.yaml", f"provider: codex\nrepo: {self.root.as_posix()}\n")
        before = self.files()
        for args in (["reconcile", "--report-only"], ["spell", "reconcile --report-only"],
                     ["spell", "/reconcile", "--report-only"],
                     ["spell", "reconcile", "--post", "linear:DEMO-4"]):
            proc = subprocess.run([sys.executable, "-B", ROOT / "runner/gwstack_runner.py",
                                   *args, "--config", cfg], text=True, capture_output=True, timeout=30)
            if "--post" in args:
                self.assertEqual(proc.returncode, 2)
            else:
                self.assertEqual(proc.returncode, 1, proc.stderr)
                self.assertEqual(json.loads(proc.stdout)["tracker"], "unverified")
        self.assertEqual(before, self.files())


if __name__ == "__main__":
    unittest.main()
