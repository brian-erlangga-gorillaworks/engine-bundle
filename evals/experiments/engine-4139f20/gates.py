"""Offline controls for the 4139f20 prompt experiments. Never dispatch a worker."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT / p) for p in ("scripts", "runner", "scripts/tests")]
import gwstack_factory as factory

TESTS = """test_context
test_queue
test_feature_gate
test_codex.CodexTest.test_sweep_override_keeps_independent_review_and_escalation_pins
test_codex.CodexTest.test_escalation_respects_pins_and_is_scoped_to_builder
test_focused.FocusedTest.test_no_extra_cycle_for_stale_missing_flat_or_worse_evidence
test_parallel.BatchTests.test_fill_open_slot_after_a_shared_check
test_parallel.BatchTests.test_only_unblocked_disjoint_scopes_and_spare_budget
test_recovery.RecoveryTest.test_unsafe_edits_untouched
test_recovery.RecoveryTest.test_checkpoint_only_local_planned_edits_tests_and_status
test_focused.FocusedTest.test_review_repair_before_another_full_sweep
test_focused.FocusedTest.test_continuous_red_check_escalates_once_then_holds
test_parallel.BatchTests.test_risky_unit_never_reaches_integration""".split()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def save(path, value):
    with path.open("x", encoding="utf8") as f:
        json.dump(value, f, indent=2, sort_keys=True, allow_nan=False)


def run(snapshot, dest):
    # No live mode. The Notes probe also checks its two input hashes before executing.
    start = time.monotonic()
    probe = HERE.parent / "notes-phase1/probe.cjs"
    result = subprocess.run(["node", str(probe), str(snapshot), "1"], timeout=240,
                            check=True, capture_output=True, text=True)
    data = json.loads(result.stdout)
    rows = data["cases"]
    require(len(rows) == len({r["id"] for r in rows}) == 36 and
            all(r["passed"] is True for r in rows), "Incomplete or failed Notes observation")
    save(dest / "notes.json", dict(seconds=data["seconds"], browser=data["browser"], passed=len(rows)))
    print("Notes controls passed", flush=True)
    for width in (1, 2):
        # Different verification scheduling as well as builder width. No speed comparison.
        row = factory.run_once(width, live=False)
        require(row["mode"] == "scripted" and row["sessions"] == 0 and row["passed"]
                and row["test_unchanged"] and row["phases"] == ["ship"] * width + ["sweep", "review"]
                and row["baseline"] == dict(service=42, visual=42, journey=42)
                and row["measured"] == dict(service=0, visual=0, journey=0)
                and row["delivery"]["verified_local_ref"] == row["head"], "Factory failed")
        save(dest / f"factory-{width}.json", {k: row[k] for k in (
            "baseline", "measured", "phases", "elapsed_seconds", "context_usage", "passed")})
        print("Factory passed", width, flush=True)
    suite = unittest.defaultTestLoader.loadTestsFromNames(TESTS)
    count = suite.countTestCases()
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    require(count > 0 and result.testsRun == count and result.wasSuccessful()
            and not result.skipped and not result.expectedFailures, "Offline engine checks incomplete")
    save(dest / "checks.json", dict(tests=count, elapsed=time.monotonic() - start))
    return {"notes": True, "scripted_import": True, "engine": True}


def isolate():
    env = factory.r.proof.environment()
    # Keep temporary Git repositories independent of injected remote-helper
    # settings, including empty Windows environment values lost on restore.
    for key in list(os.environ):
        if key not in env or key.startswith("GIT_CONFIG_"):
            del os.environ[key]
    os.environ.update(GIT_ALLOW_PROTOCOL="file", PYTHONDONTWRITEBYTECODE="1")
    os.chdir(ROOT)
