import io
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_capabilities as gate
import gwstack


class ChecklistTest(unittest.TestCase):
    def test_deletion_and_duplicate_fail(self):
        original = gate.CHECKLIST.read_text(encoding="utf-8")
        row = next(line for line in original.splitlines() if line.startswith("| escalation |"))
        for text in (original.replace(row, ""), original + "\n" + row):
            with self.assertRaises(ValueError):
                gate.mappings(text)

    def test_skipped_or_missing_tests_cannot_satisfy_gate(self):
        class Example(unittest.TestCase):
            @unittest.skip("not available")
            def test_skip(self):
                pass

        case = Example("test_skip")
        result = unittest.TextTestRunner(stream=io.StringIO(), resultclass=gate.Results).run(case)
        self.assertTrue(result.wasSuccessful())
        with self.assertRaises(ValueError):
            gate.validate({"guard": case.id()}, result.passed)

    def test_workflow_config_validation(self):
        cfg = gwstack.load_config(str(gate.ROOT / "templates"))
        cfg["ci"] = {"required_workflows": [{"workflow": "demo.yml", "freshness": "ready", "jobs": ["test"]}]}
        self.assertEqual(gwstack.check_config(cfg), [])
        cfg["ci"]["required_workflows"][0]["jobs"] = []
        self.assertTrue(gwstack.check_config(cfg))
