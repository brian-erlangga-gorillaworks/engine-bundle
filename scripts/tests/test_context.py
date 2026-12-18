"""Feature context stays small, local, backed by approved source documents."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gwstack_context as ctx
import gwstack_proof as proof
import gwstack_ship as ship


class ContextTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.prd = "docs/prd/import.md"
        self.adr = "docs/adr/0001.md"
        self.mock = ".engine/mocks/ui/index.html"
        self.write(self.prd, "## Acceptance\n1. Retrying cannot duplicate time.\n2. Center text on mobile.\n## Risks\n1. Deferred.\n")
        self.write(self.adr, "# Retry\nDo not duplicate time.")
        self.write(self.mock, "<h1>Prototype</h1>")
        self.write(ctx.PLAN, """## Milestone 1
| Id | Title | Department | Blocked by | State | PR | Touches |
| F-1 | Retrying cannot duplicate time | api | | ready | | api.py |
| F-2 | Center text on mobile | web | | todo | | index.html |
""")
        self.write(ctx.GOLDEN, """checks:
  - check: Retry
    kind: command
    accepts_ticket: F-1
    run: python test_retry.py
  - check: Mobile
    kind: command
    accepts_ticket: F-2
    run: python test_mobile.py
""")
        self.write(".engine/config.yaml", "commands:\n  e2e: python journey.py\n")
        self.before = ctx.catalog(self.root)
        self.mapping = ctx.propose(self.before)
        self.entry = next(iter(self.mapping["links"].values()))

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text, encoding="utf-8")

    def approve(self):
        self.mapping["approved"] = True
        self.write(ctx.INDEX, json.dumps(self.mapping))

    def test_existing_docs_and_plain_english(self):
        self.assertIsNone(ctx.load(self.root))
        self.assertEqual(len(self.mapping["links"]), 2)
        self.assertFalse(self.mapping["approved"])
        self.assertIn("Discovery", ctx.select(self.before, "duplicate time"))
        self.approve()
        selection = ctx.select(ctx.load(self.root), "duplicate time")
        for word in ("F-1", self.mock, self.adr, "api.py", "test_retry.py"):
            self.assertIn(word, selection)
        for word in ("mobile", "F-2", "<h1>", "Deferred"):
            self.assertNotIn(word, selection)
        self.assertLessEqual(len(selection), ctx.LIMIT)

    def test_renumbering_retains_legacy_ids_and_plan_status_is_live(self):
        self.approve()
        plan = (self.root / ctx.PLAN).read_text()
        self.write(ctx.PLAN, plan.replace("ready", "done"))
        self.assertTrue(ctx.load(self.root))
        self.write(self.prd, "## Acceptance\n9. Center text on mobile.\n4. Retrying cannot duplicate time.\n")
        self.assertEqual(set(ctx.catalog(self.root)["requirements"]), set(self.mapping["links"]))
        with self.assertRaisesRegex(ship.Stop, "drift"):
            ctx.load(self.root)

    def test_plan_scope_and_all_bound_sources_invalidate_proof(self):
        self.approve()
        old = proof.plan(str(self.root))[2]
        for name in (self.prd, self.adr, self.mock, ctx.GOLDEN, ctx.PLAN):
            text = (self.root / name).read_text()
            self.write(name, text.replace("api.py", "new.py") if name == ctx.PLAN else text+"\n")
            with self.assertRaisesRegex(ship.Stop, "drift"):
                proof.plan(str(self.root))
            self.write(name, text)
        self.entry["adr"] = []
        self.approve()
        self.assertNotEqual(old, proof.plan(str(self.root))[2])

    def test_no_silent_approval_conflicts_or_broken_references(self):
        self.write(ctx.INDEX, json.dumps(self.mapping))
        with self.assertRaisesRegex(ship.Stop, "approval"):
            ctx.load(self.root)
        for ids in (["F-2"], ["UNKNOWN"], []):
            self.entry["tickets"] = ids
            self.approve()
            with self.assertRaises(ship.Stop):
                ctx.load(self.root)
        self.write(self.prd, "## Acceptance\n- AC01 Store exactly once\n- AC01 Save twice\n")
        with self.assertRaisesRegex(ship.Stop, "Duplicate"):
            ctx.load(self.root)

    def test_no_outside_paths_or_missing_mocks(self):
        with self.assertRaises(ship.Stop):
            ctx.source(self.root, "../other.md")
        self.approve()
        (self.root / self.mock).unlink()
        with self.assertRaises(ship.Stop):
            ctx.load(self.root)

    def test_bounded_full_context(self):
        self.approve()
        data = ctx.load(self.root)
        next(iter(data["requirements"].values()))["text"] *= 400
        excerpt = ctx.select(data, full=True)
        self.assertLessEqual(len(excerpt), ctx.LIMIT)
        self.assertIn("truncated", excerpt)
        self.assertIn(ctx.INDEX, excerpt)
