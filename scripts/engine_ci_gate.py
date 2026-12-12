#!/usr/bin/env python3
"""Turn engine-merge-check's verdict into the engine-summary CI job's pass or fail.

  engine-ci-gate.sh <merge-check exit code> <file with merge-check's JSON line>

Used by templates/ci/engine-checks.yml, job engine-summary. The job runs on PR open, before the
coordinator fills in triage and cost.tokens, and editing a comment re-runs nothing, so a gap only in those, or no
summary verified at the head, must not leave the PR red. The coordinator's own merge check (Gate 6)
still stops a merge on both. A `cost` map that will not read (gap `cost`) fails here like `findings`:
the builder writes that map at open. Fix it in both the summary comment and the PR body, the body
last: the merge check reads every block, a comment edit re-runs nothing, and the body edit re-runs the job.

Prints one GitHub annotation line. Exit:
  0   pass: merge-check exit 0, 10-17 or 19, or 18 when the only gaps are triage and cost.tokens
  18  incomplete-summary with a gap other than those
  20  triage-mismatch
  1   any other exit (2 error, a crash, a missing script): never a pass
"""
from __future__ import annotations

import json
import sys

PASS = {0, 10, 11, 12, 13, 14, 15, 16, 17, 19}
COORDINATOR_FILLS = {"triage", "cost.tokens"}     # filled at triage, after the PR opens


def gaps(result: dict) -> list[str]:
    """The keys the summary is missing, from merge check's `missing` list (none: not triage-only)."""
    missing = result.get("missing")
    return [str(k) for k in missing] if isinstance(missing, list) else []


def gate(code: int, output: str) -> tuple[int, str]:
    """The job's exit code and one annotation line for merge-check's exit code and stdout."""
    try:
        result = json.loads(output.strip().splitlines()[-1]) if output.strip() else {}
    except (ValueError, IndexError):
        result = {}
    reason = result.get("reason") or "no output"
    if code == 11:
        return 0, f"::notice::not verified at this head, summary not checked here ({reason})"
    if code in PASS:
        return 0, f"::notice::merge check exit {code}: not this job's to stop ({reason})"
    if code == 18:
        missing = gaps(result)
        if missing and set(missing) <= COORDINATOR_FILLS:
            return 0, f"::notice::{', '.join(missing)} not filled in yet; the coordinator's merge check still needs it"
        return 18, f"::error::incomplete summary: {reason}"
    if code == 20:
        return 20, f"::error::triage mismatch: {reason}"
    return 1, f"::error::merge check exit {code}, not a known verdict: {reason}"


def main(argv: list[str]) -> int:
    if len(argv) != 2 or not argv[0].lstrip("-").isdigit():
        print("usage: engine-ci-gate.sh <merge-check exit code> <json file>", file=sys.stderr)
        return 1
    try:
        with open(argv[1], encoding="utf-8") as fh:
            output = fh.read()
    except OSError:
        output = ""
    code, line = gate(int(argv[0]), output)
    print(line)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
