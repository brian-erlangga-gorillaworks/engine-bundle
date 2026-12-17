"""Offline tests for the static proposal renderer."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import desk_ticket_plan as view


class PlanTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.page = Path(temp.name) / "index.html"
        self.source = Path(temp.name) / "plan.json"
        self.page.write_bytes(b"prefix\r\n" + view.START + view.END + b"\r\nsuffix")
        self.data = dict(
            title="Example", revision="head123", status="Pending", summary="Two parts",
            tickets=[dict(id="A", title="First", needs=[], files=["src/a"], proof="Check A", criteria=["One"]),
                     dict(id="B", title="Second", needs=["A"], files=["src/b"], proof="Check B", criteria=["Two"])],
            gates=["Owner review"], alternatives=["Single ticket"], changes=[dict(id="OLD", action="Keep")])

    def update(self):
        self.source.write_text(json.dumps(self.data), encoding="utf-8")
        view.install(self.source, self.page)
        return self.page.read_text(encoding="utf-8")

    def test_replace_only_slot_and_clear(self):
        output = self.update()
        for expected in ("head123", "First assignments", "Requires First", "Check B", "Two",
                         "src/a", "Owner review", "Single ticket", "OLD", "Keep"):
            self.assertIn(expected, output)
        self.assertEqual(output, self.update())
        self.data["title"] = "Changed"
        self.assertNotIn("Example", self.update())
        view.install(None, self.page)
        result = self.page.read_bytes()
        self.assertTrue(result.startswith(b"prefix\r\n" + view.START))
        self.assertTrue(result.endswith(view.END + b"\r\nsuffix"))
        self.assertNotIn(b"Changed", result)

    def test_text_only(self):
        self.data["summary"] = "</main><script>fetch('/api/build')</script>"
        self.data["tickets"][1]["criteria"] = ["<!-- ticket-plan:end --><img src=x>"]
        output = self.update()
        self.assertIn("&lt;script&gt;", output)
        for forbidden in ("<script", "<img", "<button", "<form", " href="):
            self.assertNotIn(forbidden, output)
        self.assertEqual(output, self.update())

    def test_parallel_assignments_group_existing_issues(self):
        first, last = self.data["tickets"]
        first.update(issues=["DEMO-1"])
        last.update(needs=["A", "C"], issues=["DEMO-3", "DEMO-4"])
        second = dict(first, id="C", title="Parallel", issues=["DEMO-2"])
        self.data.update(projectId="e4c2dd8f-a8a3-5785-8f85-a3e918dd46c6", peak=2,
                         existingCount=4, newCount=0, parentCount=1, tickets=[last, first, second],
                         changes=[dict(id="DEMO-3", action="B · Integrate")])
        output = self.update()
        self.assertIn('data-project="' + self.data["projectId"] + '"', output)
        self.assertIn("Start together", output)
        self.assertEqual(output.count("Planned review loop"), 3)
        self.assertIn("Reviews can overlap", output)
        self.assertIn("Resolve red blockers and yellow required fixes", output)
        self.assertIn("After both pass review", output)
        self.assertIn("0</strong>New Linear issues", output)
        self.assertEqual(output.count("DEMO-3"), 1)
        self.assertIn("<strong>DEMO-3</strong><span>Integrate</span>", output)
        self.assertLess(output.index("DEMO-2"), output.index("DEMO-3"))
        self.assertNotIn("Proposed tickets", output)
        self.data["peak"] = 1
        self.assertNotIn("Start together", self.update())
        first["needs"] = ["B"]
        with self.assertRaises(ValueError):
            self.update()

    def test_invalid_data_or_slot_preserves_previous_snapshot(self):
        self.update()
        previous = self.page.read_bytes()
        self.data["tickets"][0]["id"] = "B"
        with self.assertRaises(ValueError):
            self.update()
        self.assertEqual(previous, self.page.read_bytes())
        self.page.write_bytes(previous + view.END)
        with self.assertRaises(ValueError):
            view.install(None, self.page)
        self.assertEqual(previous + view.END, self.page.read_bytes())
