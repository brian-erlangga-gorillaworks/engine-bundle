"""The runner earns one complete cycle at a time without another coordinator session."""
import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gwstack_factory as factory

r = factory.r


class AdaptiveTest(unittest.TestCase):
    def test_adaptive_budget_covers_the_required_review_without_crossing_caps(self):
        cases = {("stock", "B1")}
        checks = [{"id": "prevent.stock.B1.broken", "exit": 42},
                  {"id": "prevent.stock", "exit": 0}]
        for review in (False, True):
            cycle = 4 if review else 3
            for left in range(6):
                for daily in (2, 3, 4, 8):
                    for cap in (7, 8, 11):
                        with self.subTest(review=review, left=left, daily=daily, cap=cap):
                            reserve = r.repair.Reserve(cap, 7)
                            reserve.consider("a", {"first"}, cases, None, 6, daily, False,
                                             review_changes=review)
                            added = reserve.consider("b", {"second"}, set(), dict(head="b", checks=checks),
                                                     left, daily, False, review_changes=review)
                            need = max(0, cycle - left)
                            expected = need if daily >= cycle and cap >= 7 + need else 0
                            self.assertEqual(added, expected)
                            self.assertEqual(reserve.limit, 7 + expected)
                            self.assertEqual(len(reserve.grants), int(expected > 0))

    def test_early_review_never_earns_a_session_for_unverified_progress(self):
        cases = {("stock", "B1")}
        for scenario in ("stale", "missing", "repeated", "same", "broken", "current"):
            with self.subTest(scenario=scenario):
                reserve = r.repair.Reserve(8, 7)
                reserve.consider("a", {"first"}, cases, None, 6, 8, False, review_changes=True)
                checks = [{"id": "prevent.stock.B1.broken", "exit": 0 if scenario == "broken" else 42},
                          {"id": "prevent.stock", "exit": 1 if scenario == "current" else 0}]
                proof = dict(head="a" if scenario == "stale" else "b", checks=checks)
                added = reserve.consider("b", {"first" if scenario == "same" else "second"}, set(),
                                         None if scenario == "missing" else proof, 3, 4, scenario == "repeated",
                                         review_changes=True)
                self.assertEqual(added, 0)
                self.assertEqual(reserve.limit, 7)
                self.assertFalse(reserve.grants)

    def test_exact_controls_and_fresh_head_required(self):
        for scenario in ("daily", "repeat", "stale", "broken", "current", "no-proof", "same", "cap"):
            with self.subTest(scenario=scenario):
                reserve = r.repair.Reserve(8 if scenario == "cap" else 11, 7)
                cases = {("stale", "A")}
                self.assertEqual(reserve.consider("a", {"x"}, cases, None, 3, 8, False), 0)
                checks = [{"id": "prevent.stale.A.broken", "exit": 42}, {"id": "prevent.stale", "exit": 0}]
                if scenario in ("broken", "current"):
                    checks[int(scenario == "current")]["exit"] = 1
                evidence = dict(head="a" if scenario == "stale" else "b", checks=checks)
                self.assertEqual(reserve.consider(
                    "b", {"x" if scenario == "same" else "y"}, cases,
                    None if scenario == "no-proof" else evidence, 1, 2 if scenario == "daily" else 8,
                    scenario == "repeat"), 0)
                self.assertEqual(reserve.limit, 7)
                self.assertFalse(reserve.grants)

    def test_trial_gpu_diagnostics_preserved_and_other_edits_still_block(self):
        with tempfile.TemporaryDirectory() as temp:
            cfg = factory.setup(Path(temp), 1, False)
            repo = Path(cfg["repo"])
            leaf = ".engine/sweep/test-run"
            (repo / leaf).mkdir(parents=True, exist_ok=True)
            log = repo / "debug.log"
            target = repo / leaf / "chromium-gpu.log"
            branch, head = r.ship.feature(cfg)
            line = b"[1215/130655.477:ERROR:gpu\\ipc\\client\\foo.cc:122] Context failed.\r\n"
            for rejected in (b"other application log", line + b"unexpected text\n", line * 1300):
                log.write_bytes(rejected)
                factory.archive_trial_log(repo, leaf)
                self.assertEqual(log.read_bytes(), rejected)
                self.assertFalse(target.exists())
            log.write_bytes(line)
            factory.archive_trial_log(repo, "../outside")
            self.assertTrue(log.exists())
            factory.archive_trial_log(repo, leaf)
            self.assertEqual(target.read_bytes(), line)
            r.ship.pin(cfg, branch, head)
            log.write_bytes(line * 2)
            factory.archive_trial_log(repo, leaf)
            self.assertEqual(target.read_bytes(), line)
            self.assertEqual(log.read_bytes(), line * 2)
            with self.assertRaises(r.ship.Stop):
                r.ship.pin(cfg, branch, head)

    def test_trial_preserves_only_new_chromium_shutdown_logs_during_verification(self):
        with tempfile.TemporaryDirectory() as temp:
            cfg = factory.setup(Path(temp), 1, False)
            repo = Path(cfg["repo"])
            log = repo / "debug.log"
            warning = (br"[1215/135424.144:WARNING:net\extras\sqlite\sqlite_persistent_store_backend_base.cc:176] "
                       br"Failed to post task from operator()@net\extras\sqlite\sqlite_persistent_shared_dictionary_store.cc:259 "
                       b"to client_task_runner_.\r\n")
            branch, head = r.ship.feature(cfg)
            key = r.proof.plan(repo)[2]
            cfg["_trial_diagnostics"] = factory.archive_trial_log

            def emit(*args):
                log.write_bytes(warning)
                return 0, None

            with patch.object(r.proof, "_job", side_effect=emit):
                proof = r.proof.run(cfg, branch, head, key)
            saved = list((repo / ".engine/evals/runs").glob("chromium-*.log"))
            self.assertEqual(len(saved), len(proof["checks"]))
            self.assertTrue(all(path.read_bytes() == warning for path in saved))
            for payload in (warning, warning + b"application error", warning.replace(b"sqlite", b"other")):
                log.write_bytes(payload)
                with self.assertRaises(r.ship.Stop):
                    r.proof.run(cfg, branch, head, key)
                self.assertEqual(log.read_bytes(), payload)
            log.unlink()
            cfg.pop("_trial_diagnostics")
            with patch.object(r.proof, "_job", side_effect=emit), self.assertRaises(r.ship.Stop):
                r.proof.run(cfg, branch, head, key)
            self.assertEqual(log.read_bytes(), warning)

    def test_budget_rejects_invalid_thresholds(self):
        for threshold in (-1, 0, True, 1.5, "2", 12):
            with self.assertRaises(r.ship.Stop):
                r.repair.Reserve(11, threshold)

    def test_red_proof_never_reaches_review_as_a_cached_success(self):
        with tempfile.TemporaryDirectory() as temp:
            cfg = factory.setup(Path(temp), 1, False)
            cfg["codex"]["compact_sweep"] = True
            phases, notes = [], []

            def invoke(scoped, phase, prompt):
                phases.append(phase)
                if phase == "sweep":
                    self.assertNotIn("The host already ran", prompt)
                    self.assertNotIn("_verified_cases", scoped)
                return factory.scripted(scoped, phase, prompt)

            with patch.object(r.codex, "invoke", side_effect=invoke), \
                    patch.object(r.codex, "verification_prefix", return_value=[]), \
                    patch.object(r.proof, "_job", return_value=(9, None)) as command:
                steps = asyncio.run(r.loop(cfg, notify=notes.append))
            self.assertFalse(r.completed(steps))
            self.assertEqual(phases, ["ship", "sweep"])
            self.assertEqual(command.call_count, 2)
            self.assertIn("returned exit 9", notes[-1])
            self.assertFalse((Path(temp) / "state/qa-delivery.json").exists())

    def test_changed_golden_input_discards_preverified_result(self):
        with tempfile.TemporaryDirectory() as temp:
            cfg = factory.setup(Path(temp), 1, False)
            cfg["codex"]["compact_sweep"] = True
            phases, notes = [], []

            def invoke(scoped, phase, prompt):
                phases.append(phase)
                if phase == "sweep":
                    self.assertIn("The host already ran", prompt)
                    with (Path(temp) / "app/.engine/golden/golden.yaml").open("a") as stream:
                        stream.write("\n# drift\n")
                return factory.scripted(scoped, phase, prompt)

            with patch.object(r.codex, "invoke", side_effect=invoke), \
                    patch.object(r.codex, "verification_prefix", return_value=[]), \
                    patch.object(r.proof, "_job", return_value=(0, None)):
                steps = asyncio.run(r.loop(cfg, notify=notes.append))
            self.assertFalse(r.completed(steps))
            self.assertEqual(phases, ["ship", "sweep"])
            self.assertFalse((Path(temp) / "state/qa-delivery.json").exists())

    def test_new_findings_release_only_enough_for_full_cycle(self):
        with tempfile.TemporaryDirectory() as temp:
            cfg = factory.setup(Path(temp), 1, False, resilience=True, adaptive=True)
            repo = Path(cfg["repo"])
            self.assertEqual(cfg["codex"]["run_sessions"], 11)
            phases, notes, proof_runs = [], [], []
            def invoke(scoped, phase, prompt):
                phases.append(phase)
                report, usage = factory.scripted(scoped, phase, prompt)
                if phase == "sweep":
                    self.assertIn("All 6", prompt)
                    self.assertNotIn("Split the app across a swarm", prompt)
                    report["golden"] = {"pass": 6, "total": 6}
                    if len(phases) <= 8:
                        case = "B" + str(len(phases))
                        folder = repo / scoped["_sweep_folder"]
                        folder.mkdir(parents=True, exist_ok=True)
                        (folder / "bugs.json").write_text(json.dumps([dict(
                            id=case, title="Distinct case " + case, severity="blocking")]))
                        report.update(open_bugs=1, sweep_clean=False)
                if phase == "ship" and len(phases) > 1:
                    kind = "sweep-" + report["head"][:12]
                    folder = repo / "tests/gwstack" / kind
                    folder.mkdir(parents=True)
                    (folder / "rule.json").write_text(json.dumps(dict(
                        cases=["B" + str(len(phases)-1)], reason="fixture", layer="test")))
                    (folder / "check.py").write_text("# synthetic driver, mocked below\n")
                    report["changed_files"] = [p.relative_to(repo).as_posix() for p in folder.iterdir()]
                return report, usage

            def job(argv, repo, env, timeout, label, prefix):
                if label == "e2e":
                    proof_runs.append(label)
                return (42 if label.endswith(".broken") else 0), None

            with patch.object(r.codex, "invoke", side_effect=invoke), \
                    patch.object(r.codex, "verification_prefix", return_value=[]), \
                    patch.object(r.proof, "_job", side_effect=job):
                steps = asyncio.run(r.loop(cfg, notify=notes.append))
            self.assertTrue(r.completed(steps), notes)
            self.assertEqual(phases, ["ship", "sweep"] * 5 + ["review"])
            self.assertEqual(len(proof_runs), 5)
            state = json.loads((Path(temp) / "state/ship.json").read_text())
            self.assertEqual([grant["limit"] for grant in state["extensions"]], [9, 11])
            self.assertEqual(state["sessions"], 11)
            self.assertEqual(r.spent_today(cfg), 11)
