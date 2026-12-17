"""Exercise the portable scorer plus a real pipeline round in a disposable checkout."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "codex/skills/gwstack-hillclimb/scripts"))
sys.path.insert(0, str(ROOT / "scripts"))
import hillclimb as hill
import gwstack_pipeline_eval as pipeline
import gwstack_evals as ev


def example(name="original", good=False):
    return dict(revision=name, contract="pinned", repeat=3, seconds=[1, 2, 1],
                policy=dict(objective="quality", max_seconds=2),
                guards=dict(no_unsafe_save=True),
                cases={k: dict(group=k, split=k, checks=dict(correct=[good]*3, unchanged=[True]*3))
                       for k in ("dev", "validation")})


class Scoring(unittest.TestCase):
    def test_signal_flags_ceiling_and_masked_variation(self):
        self.assertEqual(hill.signal(example())["action"], "measure")
        self.assertEqual(hill.signal(example(good=True))["action"], "review")
        data = example()
        data["cases"]["validation"]["checks"]["correct"] = [True, False, True]
        data["cases"]["other"] = dict(split="validation", group="other", checks=dict(correct=[False, True, False]))
        result = hill.signal(data)
        self.assertEqual((result["spread"], result["unstable_validation_cases"]), (0, 2))
        self.assertEqual(result["action"], "review")
        data["policy"].update(objective="tokens", min_gain=0.1)
        data["tokens"] = [100, 112, 109]
        self.assertEqual(hill.signal(data)["required_gain"], 10)
        self.assertNotIn("other", str(hill.signal(data)))

    def test_training_gain_noise_and_guard_cannot_mask_regressions(self):
        base = example()
        good = example("better", True)
        self.assertEqual(hill.compare(base, good)["decision"], "keep")
        self.assertRaises(ValueError, hill.validate, dict(base, guards=dict(ran=False)))
        for change in ("dev", "noise", "tradeoff", "guard", "field"):
            trial = deepcopy(good)
            if change == "dev":
                trial["cases"]["validation"]["checks"]["correct"] = [False]*3
            elif change == "noise":
                trial["cases"]["validation"]["checks"]["correct"][0] = False
            elif change == "tradeoff":
                trial["seconds"][1] = 3
            elif change == "guard":
                trial["guards"]["no_unsafe_save"] = False
            else:
                trial["cases"]["dev"]["checks"]["unchanged"][0] = False
            self.assertEqual(hill.compare(base, trial)["decision"], "reject", change)

    def test_ambiguous_or_incomplete_evidence_holds(self):
        for change in ("family", "contract", "zero", "short", "partial", "empty", "missing", "invalid"):
            trial = example("v1", True)
            case = trial["cases"]["dev"]
            if change == "family":
                case["group"] = "validation"
            elif change == "contract":
                trial["contract"] = "changed"
            elif change == "zero":
                trial["repeat"] = 0
            elif change == "short":
                case["checks"]["correct"].pop()
            elif change == "partial":
                case["checks"].pop("correct")
            elif change == "empty":
                case["checks"].clear()
            elif change == "missing":
                trial.pop("seconds")
            else:
                trial["seconds"][1] = float("nan")
            with self.assertRaises(ValueError, msg=change):
                hill.compare(example(), trial)

    def test_budget_and_incumbent(self):
        results = [example(), example("first", True), example("second"), example("third", True)]
        trajectory = hill.trajectory(results)
        self.assertTrue(trajectory["stop"])
        self.assertEqual(trajectory["best_index"], 1)
        self.assertEqual(trajectory["rounds"][-1]["compared_with"], 1)
        self.assertRaises(ValueError, hill.trajectory, [example(), example("a"), example("b"), example("c")])
        self.assertRaises(ValueError, hill.trajectory, [example(), example()])

    def test_task_adapter_requires_measured_evidence(self):
        plan = dict(repeat=3, policy=dict(objective="tokens", min_gain=0.2),
                    tasks={s:dict(group=s, split=s) for s in ("dev", "validation")})
        result = dict(engine="abc", dry_run=False, contract="frozen", tasks=plan["tasks"],
                      runs=[dict(id=k, seconds=7, tokens=100, usage_complete=True,
                                 checks=[dict(name="case", ok=True, bugs=0)], **{"pass":True})
                            for k in plan["tasks"] for _ in range(3)])
        before = hill.from_tasks(result, plan)
        for row in result["runs"]:
            row["tokens"] = 75
        self.assertEqual(hill.compare(before, hill.from_tasks(result, plan))["decision"], "keep")
        result["runs"][0]["usage_complete"] = False
        self.assertRaises(ValueError, hill.from_tasks, result, plan)
        self.assertRaises(ValueError, hill.from_tasks, dict(result, dry_run=True), plan)
        self.assertTrue(ev.compare({"tasks":{}}, {"tasks":{"x": {}}}))

    def test_missing_measurements_are_not_savings(self):
        row = {"id":"trial", "pass":True, "bugs":0, "minutes":1, "tokens":100, "cost_usd":1}
        before = ev.aggregate([row, row])
        now = ev.aggregate([row, dict(row, tokens=None, cost_usd=None)])
        self.assertIsNone(now["total"]["tokens"])
        self.assertIn("unknown", ev.table(now, before))
        self.assertEqual(len(ev.compare(now, before)), 2)

    def test_empty_or_shrunk_gate_cannot_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = pipeline.evaluate(tmp, {"run":"unused"})
            self.assertIsNone(report["metrics"]["case_pass"])
            self.assertTrue(pipeline.gate(report, {}, None))
            self.assertEqual(len(pipeline.regressions(report, {"cases":{"removed":{}}, "smoke":{"s":True}})), 2)

    def test_pipeline_trial_preserves_answers_and_detects_leakage(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            repo = folder / "reader"
            shutil.copytree(ROOT / "evals/fixtures/reader-app", repo)
            cfg = folder / "pipeline.yaml"
            text = """run: "python3 reader.py {input}"
repeat: 1
hillclimb:
  deterministic: true
cases:
  - input: files/ts-a.txt
    group: alpha
    split: dev
    expect: {total_hours: 37.5}
  - input: files/ts-b.txt
    group: beta
    split: validation
    expect: {total_hours: 22.25}
smoke_glob: "files/*.txt"
required_fields: [worker]
"""
            cfg.write_text(text)
            reader = repo / "reader.py"
            source = reader.read_text()
            reader.write_text(source.replace("round(sum(hours), 2)", "0"))
            def trial(rev, *extra):
                return subprocess.run([sys.executable, "-B", str(ROOT / "scripts/gwstack_pipeline_eval.py"),
                                      "run", "--config", str(cfg), "--repo", str(repo), "--revision", rev,
                                      "--trial", str(folder / rev), *extra], capture_output=True, text=True)
            cfg.write_text(text.replace("reader.py", "nonexistent-reader.py"))
            self.assertEqual(trial("failed").returncode, 2)
            self.assertFalse((folder / "failed").exists())
            cfg.write_text(text)
            self.assertEqual(trial("baseline.json").returncode, 2)
            self.assertFalse((folder / "baseline.json").exists())
            cfg.write_text(text + "baseline: missing.json\n")
            self.assertEqual(trial("missing").returncode, 2)
            cfg.write_text(text)
            self.assertEqual(trial("bad").returncode, 1)
            reader.write_text(source)
            output = trial("good")
            self.assertEqual(output.returncode, 0, output.stderr)
            self.assertFalse((folder / "runs").exists())
            self.assertFalse((folder / "baseline.json").exists())
            good = (folder / "good").read_text()
            for secret in ("37.5", "ts-a.txt", "alpha", "total_hours"):
                self.assertNotIn(secret, good + output.stdout)
            result = subprocess.run([sys.executable, "-B", hill.__file__, str(folder/"bad"), str(folder/"good")],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["best_index"], 1)
            self.assertEqual(trial("good").returncode, 2)
            self.assertEqual(trial("new", "--update-baseline").returncode, 2)
            cfg.write_text(text.replace("beta", "alpha"))
            self.assertEqual(trial("overlap").returncode, 2)
            cfg.write_text(text)
            files = repo / ".engine/golden/files"
            shutil.copyfile(files / "ts-a.txt", files / "ts-b.txt")
            self.assertEqual(trial("same").returncode, 2)
