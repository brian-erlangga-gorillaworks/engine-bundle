import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
ROOT = os.path.dirname(SCRIPTS)
sys.path.insert(0, SCRIPTS)
import gwstack_pipeline_eval as pe  # noqa: E402

READER_APP = os.path.join(ROOT, "evals", "fixtures", "reader-app")
CONFIG = """name: reader
run: "python3 reader.py {input}"
timeout_seconds: 30
cases:
  - input: files/ts-a.txt
    expect: {worker: "sam example", period_start: "02/03/2026", total_hours: 37.5, daily_hours: [8, 7.5, 8, 8, 6]}
  - input: files/ts-b.txt
    expect: {worker: "Alex Sample", period_end: "2026-03-13", total_hours: 22.25}
smoke_glob: "files/*.txt"
required_fields: [worker, period_start, period_end, total_hours]
compare:
  worker: {type: text}
  period_start: {type: date}
  period_end: {type: date}
  total_hours: {type: number, tolerance: 0.01}
  daily_hours: {type: numbers, tolerance: 0.01}
gate:
  min_case_pass: 1.0
  min_field_accuracy: 1.0
  min_smoke_pass: 1.0
"""


class FieldTest(unittest.TestCase):
    def test_compare_types(self) -> None:
        self.assertTrue(pe.field_matches("  Sam   EXAMPLE", "sam example", {"type": "text"}))
        self.assertTrue(pe.field_matches(37.504, "37.5", {"type": "number", "tolerance": 0.01}))
        self.assertFalse(pe.field_matches(3.75, 37.5, {"type": "number", "tolerance": 0.01}))
        self.assertTrue(pe.field_matches("2026-03-02", "02/03/2026", {"type": "date"}))
        self.assertFalse(pe.field_matches([8, 7], [8], {"type": "numbers"}))
        self.assertFalse(pe.field_matches(None, "x", {"type": "text"}))
        with self.assertRaises(pe.ConfigError):
            pe.field_matches(1, 1, {"type": "fuzzy"})

    def test_parse_output_takes_last_json_line(self) -> None:
        self.assertEqual(pe.parse_output('loading model\n{"a": 1}\n'), {"a": 1})
        self.assertIsNone(pe.parse_output("no json here"))


class EvalTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = tempfile.mkdtemp(prefix="gw eval & %TEMP% ")
        self.addCleanup(shutil.rmtree, self.repo)
        shutil.copytree(READER_APP, self.repo, dirs_exist_ok=True)
        os.makedirs(os.path.join(self.repo, ".engine", "evals"), exist_ok=True)
        with open(os.path.join(self.repo, ".engine", "evals", "pipeline.yaml"), "w") as fh:
            fh.write(CONFIG)

    def run_cli(self, *extra: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, os.path.join(SCRIPTS, "gwstack_pipeline_eval.py"), "run", "--repo", self.repo, *extra],
                              capture_output=True, text=True)

    def break_reader(self) -> None:
        path = os.path.join(self.repo, "reader.py")
        with open(path, encoding="utf-8") as fh:
            src = fh.read().replace("round(sum(hours), 2)", "round(sum(hours) / 10, 2)")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(src)

    def test_passes_then_baseline_then_catches_regression(self) -> None:
        ok = self.run_cli("--update-baseline")
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        self.assertIn("2/2 known-answer files, 4/4 smoke", ok.stdout)
        with open(os.path.join(self.repo, ".engine", "evals", "baseline.json"), encoding="utf-8") as fh:
            base = json.load(fh)
        self.assertIn("files/ts-a.txt", base["smoke"])
        self.assertNotIn("Sam", json.dumps(base))  # pass/fail only, never values
        self.break_reader()
        bad = self.run_cli()
        self.assertEqual(bad.returncode, 1)
        self.assertIn("field total_hours passed in the baseline and fails now", bad.stdout)
        self.assertNotIn("37.5", bad.stdout)
        self.assertNotIn("Sam", bad.stdout)

    def test_smoke_catches_a_crash(self) -> None:
        with open(os.path.join(self.repo, ".engine", "golden", "files", "broken.txt"), "w") as fh:
            fh.write("nothing useful")
        out = self.run_cli()
        self.assertEqual(out.returncode, 1)
        self.assertIn("smoke fail files/broken.txt", out.stdout)

    def test_bad_config_is_exit_2(self) -> None:
        with open(os.path.join(self.repo, ".engine", "evals", "pipeline.yaml"), "w") as fh:
            fh.write('run: "python3 reader.py"\n')
        self.assertEqual(self.run_cli().returncode, 2)

    def test_eval_check_passes_on_a_good_eval(self) -> None:
        check = subprocess.run([sys.executable, os.path.join(ROOT, "evals", "checks", "pipeline_check.py"), self.repo, ROOT],
                               capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, check.stdout)
        self.assertIn("bugs=0", check.stdout)


if __name__ == "__main__":
    unittest.main()
