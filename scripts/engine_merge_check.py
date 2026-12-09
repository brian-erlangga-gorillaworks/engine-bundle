#!/usr/bin/env python3
"""Read a PR and print one typed merge verdict for the coordinator (Gate 6).

  engine-merge-check.sh <owner/repo> <pr number> <reviewed sha> [--trust login,login] [--no-ci]
                        [--owner-yes <link to the owner's own yes for this PR>]

The engine summary is read only from the PR body and from comments by the PR's author (all
engine threads post as one account) or by a login named with --trust, so an outside comment
cannot mark a PR verified.

Output: one JSON line {"verdict": ..., "reason": ..., ...}. Exit code per verdict:
  0 ready             head is the reviewed sha, verified there, mergeable, every check green
  10 head-moved       the PR head is not the reviewed sha
  11 not-verified     no engine summary, or its verify.verified_at is not the reviewed sha
  12 conflicts        GitHub reports a merge conflict
  13 changes-requested a reviewer's latest review requests changes
  14 failing-checks   a check run or status failed on the head
  15 pending-checks   checks still running, or GitHub has not computed mergeability yet
  16 behind           branch protection requires the PR to be up to date with its base
  17 blocked          the PR is a draft, or branch protection blocks the merge for another reason (a required review)
  18 incomplete-summary the summary is missing a key the merge depends on, or a value will not read
                     (ticket, rounds, findings.red, fresh_start, triage as `auto` or `human: <trigger>`)
  19 human-lane       triage says human and no --owner-yes was given: the owner merges, or says yes to this PR

--no-ci accepts a head with no checks at all, for a repo that has no CI (engine-setup records
that in DECISIONS.md). A check that ran and failed or is still running is never accepted.
  2 error             bad input or the API could not be read
Reads only. Uses `gh api` (REST), so it works wherever gh is signed in.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from typing import Any, Callable

EXIT = {"ready": 0, "head-moved": 10, "not-verified": 11, "conflicts": 12,
        "changes-requested": 13, "failing-checks": 14, "pending-checks": 15, "behind": 16, "blocked": 17,
        "incomplete-summary": 18, "human-lane": 19}
GOOD = {"success", "neutral", "skipped"}

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine_report import blocks, merge_blocks, parse_block, _num, _placeholder  # noqa: E402

Fetch = Callable[[str], Any]


def gh_fetch(path: str) -> Any:
    res = subprocess.run(["gh", "api", path], capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"gh api {path}: {res.stderr.strip()[:300]}")
    return json.loads(res.stdout or "null")


def pages(fetch: Fetch, path: str, key: str | None = None) -> list:
    items, page = [], 1
    sep = "&" if "?" in path else "?"
    while True:
        data = fetch(f"{path}{sep}per_page=100&page={page}")
        batch = data.get(key, []) if key else data
        items.extend(batch)
        if len(batch) < 100:
            return items
        page += 1


def verified_at(texts: list[str]) -> str | None:
    """The verify.verified_at sha from the last engine-summary block found."""
    found = None
    for text in texts:
        for block in re.findall(r"<!--\s*engine-summary(.*?)-->", text or "", re.S):
            m = re.search(r"^verify:.*?verified_at:\s*([0-9a-fA-F]{7,40})", block, re.M)
            if m:
                found = m.group(1).lower()
    return found


def summary_gaps(texts: list[str]) -> tuple[list[str], str]:
    """Keys the merge depends on that are missing or unreadable in the merged summary, and the triage."""
    parsed = []
    for block in blocks(texts):
        try:
            parsed.append(parse_block(block))
        except ValueError:
            continue
    if not parsed:
        return ["the whole summary"], ""
    data, bad = merge_blocks(parsed)
    gaps = [k for k in bad if k in ("ticket", "rounds", "findings", "fresh_start", "triage")]
    present = lambda key: key in data and not _placeholder(data[key]) and str(data[key]).strip() not in ("", "unknown")  # noqa: E731
    for key in ("ticket", "rounds", "fresh_start", "triage"):
        if key not in gaps and not present(key):
            gaps.append(key)
    if "rounds" not in gaps and _num(data.get("rounds")) is None:
        gaps.append("rounds")
    findings = data.get("findings")
    if "findings" not in gaps and not (isinstance(findings, dict) and _num(findings.get("red")) is not None):
        gaps.append("findings.red")
    if "fresh_start" not in gaps and not isinstance(data.get("fresh_start"), bool):
        gaps.append("fresh_start")
    triage = str(data.get("triage") or "").strip()
    if "triage" not in gaps and not re.fullmatch(r"auto|human:\s*\S.*", triage, re.I):
        gaps.append("triage")
    return gaps, triage


def decide(repo: str, number: int, reviewed: str, fetch: Fetch, trusted: frozenset[str] = frozenset(),
           no_ci: bool = False, owner_yes: str | None = None) -> dict:
    reviewed = reviewed.lower()
    pr = fetch(f"repos/{repo}/pulls/{number}")
    head = pr["head"]["sha"].lower()
    base = {"pr": number, "head": head, "reviewed": reviewed}
    if pr.get("draft"):
        return {**base, "verdict": "blocked", "reason": "the PR is a draft; drafts are never merged by the engine"}
    if not head.startswith(reviewed) and not reviewed.startswith(head):
        return {**base, "verdict": "head-moved", "reason": "the PR head is not the sha the verifier cleared"}

    author = (pr.get("user") or {}).get("login")
    allowed = set(trusted) | ({author} if author else set())
    comments = [c for c in pages(fetch, f"repos/{repo}/issues/{number}/comments")
                if (c.get("user") or {}).get("login") in allowed]
    texts = [pr.get("body") or ""] + [c.get("body") or "" for c in comments]
    sha = verified_at(texts)
    if not sha or not (head.startswith(sha) or sha.startswith(head)):
        return {**base, "verdict": "not-verified", "reason": f"engine summary verified_at is {sha or 'missing'}"}
    gaps, triage = summary_gaps(texts)
    if gaps:
        return {**base, "verdict": "incomplete-summary",
                "reason": "fill these in the last machine block, then run the check again: " + ", ".join(gaps)}

    if pr.get("mergeable") is False or pr.get("mergeable_state") == "dirty":
        return {**base, "verdict": "conflicts", "reason": "GitHub reports a merge conflict"}

    latest: dict[str, str] = {}
    for review in pages(fetch, f"repos/{repo}/pulls/{number}/reviews"):
        if review.get("state") in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            latest[(review.get("user") or {}).get("login", "?")] = review["state"]
    blocking = sorted(u for u, s in latest.items() if s == "CHANGES_REQUESTED")
    if blocking:
        return {**base, "verdict": "changes-requested", "reason": f"changes requested by {', '.join(blocking)}"}

    runs = pages(fetch, f"repos/{repo}/commits/{head}/check-runs", "check_runs")
    status = fetch(f"repos/{repo}/commits/{head}/status")
    failed = [r["name"] for r in runs if r.get("status") == "completed" and r.get("conclusion") not in GOOD]
    failed += [s["context"] for s in status.get("statuses", []) if s.get("state") in ("failure", "error")]
    if failed:
        return {**base, "verdict": "failing-checks", "reason": "failed: " + ", ".join(sorted(failed))}
    pending = [r["name"] for r in runs if r.get("status") != "completed"]
    pending += [s["context"] for s in status.get("statuses", []) if s.get("state") == "pending"]
    if pending or pr.get("mergeable") is None:
        why = "running: " + ", ".join(sorted(pending)) if pending else "GitHub is still computing mergeability"
        return {**base, "verdict": "pending-checks", "reason": why}
    if not runs and not status.get("statuses") and not no_ci:
        return {**base, "verdict": "pending-checks", "reason": "no checks have reported on this head yet"}
    if pr.get("mergeable_state") == "behind":
        return {**base, "verdict": "behind", "reason": "protection requires the branch to be up to date: merge the feature branch in (Gate 6)"}
    if pr.get("mergeable_state") == "blocked":
        return {**base, "verdict": "blocked", "reason": "branch protection blocks the merge (for example a required review)"}
    if triage.lower().startswith("human") and not owner_yes:
        return {**base, "verdict": "human-lane",
                "reason": f"triage is `{triage}`: merge only with --owner-yes <link to the owner's own yes for this PR>"}
    ready = {**base, "verdict": "ready", "reason": f"{len(runs)} check runs green, verified at the head"}
    return {**ready, "owner_yes": owner_yes} if owner_yes else ready


def main(argv: list[str], fetch: Fetch = gh_fetch) -> int:
    trusted: frozenset[str] = frozenset()
    owner_yes: str | None = None
    no_ci = "--no-ci" in argv
    argv = [a for a in argv if a != "--no-ci"]
    if "--owner-yes" in argv:
        i = argv.index("--owner-yes")
        owner_yes = argv[i + 1] if i + 1 < len(argv) and not argv[i + 1].startswith("--") else ""
        argv = argv[:i] + argv[i + 2:]
        if not owner_yes:
            argv = []      # an empty yes is a usage error, never a yes
    if len(argv) == 5 and argv[3] == "--trust":
        trusted = frozenset(x for x in argv[4].split(",") if x)
        argv = argv[:3]
    if len(argv) != 3 or "/" not in argv[0] or not argv[1].isdigit() or not re.fullmatch(r"[0-9a-fA-F]{7,40}", argv[2]):
        print("usage: engine-merge-check.sh <owner/repo> <pr number> <reviewed sha> [--trust login,login] [--no-ci] "
              "[--owner-yes <link>]", file=sys.stderr)
        return 2
    try:
        result = decide(argv[0], int(argv[1]), argv[2], fetch, trusted, no_ci, owner_yes)
    except (RuntimeError, KeyError, ValueError) as exc:
        print(json.dumps({"verdict": "error", "reason": str(exc)}))
        return 2
    print(json.dumps(result))
    return EXIT[result["verdict"]]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
