"""Validate the permanent regression inventory and optionally run the full suite."""
import argparse
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
CHECKLIST = ROOT / "docs" / "capabilities.md"
BASELINE = frozenset("""
login_policy worker_models no_fallback capacity preflight chatgpt arc_inspection sandbox_preflight feature_dispatch feature_revoke feature_proof builder_hold browser_size linear_hold linear_progress linear_completion linear_ack desk_pickup desk_hold desk_scope handoff routing eligibility recheck approval aliases triggers owner_flow approved_run human_resume human_merge critical discovery interview spec_hold traceability drift budget queue worktree parallel patch limit
ticket_cut ticket_recut tree pause isolation repair escalation resume review proof controls skips prevention
pipeline hill_signal hill_scope risk human shadow workflow ready merge parent legacy automatic selection
tracker linear outcomes gallery studio dashboard usage
evals idle accounting checkpoint recovery retry prevention_first pending_repair sweep_prevention trial adaptive reserve hours precheck trial_log gpu_log qualification recurrence variant trigger legacy_rule focused triage scope
""".split())


def mappings(text):
    rows = {}
    for line in text.splitlines():
        if not line.startswith("|") or line.startswith(("| Key |", "|---")):
            continue
        key, behavior, name = (cell.strip() for cell in line.strip("|").split("|"))
        if not key or not behavior or key in rows or name.strip("`") in rows.values():
            raise ValueError(f"Missing or duplicate capability or test in {line}")
        rows[key] = name.strip("`")
    if rows.keys() != BASELINE:
        raise ValueError(f"Review capability baseline changes: {sorted(BASELINE ^ rows.keys())}")
    return rows


def tests(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from tests(test)
        else:
            yield test


class Results(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.passed = set()

    def addSuccess(self, test):
        self.passed.add(test.id())
        super().addSuccess(test)


def validate(rows, successful):
    missing = set(rows.values()) - successful
    if missing:
        raise ValueError(f"Missing or nonpassing regressions: {sorted(missing)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="run all tests and require actual passes")
    args = parser.parse_args()
    rows = mappings(CHECKLIST.read_text(encoding="utf-8"))
    loader = unittest.TestLoader()
    suite = loader.discover(str(ROOT / "scripts" / "tests"))
    if loader.errors:
        raise ValueError("\n".join(loader.errors))
    validate(rows, {case.id() for case in tests(suite)})
    if args.run:
        result = unittest.TextTestRunner(resultclass=Results).run(suite)
        validate(rows, result.passed)
        if not result.wasSuccessful():
            return 1
    print(f"{len(rows)} required capability tests {'passed' if args.run else 'discovered'}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ValueError as exc:
        sys.exit(str(exc))
