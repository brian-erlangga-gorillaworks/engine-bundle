#!/usr/bin/env python3
"""Turn engine-merge-check's verdict into the engine-summary CI job's pass or fail.

  engine-ci-gate.sh <merge-check exit code> <file with merge-check's JSON line>

Used by templates/ci/engine-checks.yml, job engine-summary. The job runs on PR open, before the
coordinator fills in triage, and editing a comment re-runs nothing, so a gap only in triage, or no
summary verified at the head, must not leave the PR red. The coordinator's own merge check (Gate 6)
still stops a merge on both.

Prints one GitHub annotation line. Exit:
  0   pass: merge-check exit 0, 10-17 or 19, or 18 when the only gap is triage
  18  incomplete-summary with a gap other than triage
  20  triage-mismatch
  1   any other exit (2 error, a crash, a missing script): never a pass
"""
from __future__ import annotations

import json
import sys

PASS = {0, 10, 11, 12, 13, 14, 15, 16, 17, 19}
PREFIX = "run the check again: "   # engine_merge_check's incomplete-summary reason, before the gaps


def gaps(result: dict) -> list[str]:
    """The keys the summary is missing: the `missing` list, or the reason's tail on older engines."""
    if isinstance(result.get("missing"), list):
        return [str(k) for k in result["missing"]]
    reason = str(result.get("reason") or "")
    if PREFIX not in reason:
        return []
    return [k.strip() for k in reason.split(PREFIX, 1)[1].split(",") if k.strip()]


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
        if missing == ["triage"]:
            return 0, "::notice::triage not filled in yet; the coordinator's merge check still needs it"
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
