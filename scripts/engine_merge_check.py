#!/usr/bin/env python3
"""Read a PR and print one typed merge verdict for the coordinator (Gate 6).

  engine-merge-check.sh <owner/repo> <pr number> <reviewed sha> --run .engine/runs/<slug>/run.yaml
                        [--config <team config.yaml>] [--trust login,login] [--no-ci]
                        [--owner-yes <link to the owner's own yes for this PR>] [--ci-base <tested sha>]
                        [--ready-event <GitHub event id | 0 for opened ready>]

--run is required: the run's overrides can tighten triage (review.human_review.always). The team
config is read from .engine/config.yaml beside the run's folder (two levels above run.yaml's
folder) unless --config names it; a missing one is a usage error, never a silent default.

The engine summary is read only from the PR body and from comments by the PR's author (all
engine threads post as one account) or by a login named with --trust, so an outside comment
cannot mark a PR verified.

Output: one JSON line {"verdict": ..., "reason": ..., "fix": ..., ...}; "fix" is what the
coordinator does next for that verdict (FIX below). Exit code per verdict:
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
                     (the JSON lists them under "missing")
                     (ticket, rounds, findings.red, fresh_start, triage as `auto` or `human: <trigger>`,
                     cost.tokens as a number, or `"unknown: <reason>"` when a sum is truly unknown;
                     a bare `unknown` is always a gap, and so is a re-verify copy's template text
                     or no tokens after an earlier block's number; the reason says what to write)
                     (a `cost` map that will not read is listed as `cost`, like `findings`;
                     on an auto triage also lines_non_test, shared_contract, high_risk and
                     codebase.contract_changed, which the triage recheck reads)
  19 human-lane       triage says human and no --owner-yes was given: the owner merges, or says yes to this PR
  20 triage-mismatch  triage says auto but a human-lane trigger fires on the summary or the PR's files,
                     or the summary's lines_non_test is below the PR's measured size (lines_under_reported)

Triage is rechecked from the summary against review.human_review in the merged config (engine
defaults < team config < run overrides): always,
high_risk, lines_over, shared_contract, rounds_over, red_found_in_loop (trust.level new, read
from the config and never from the summary, widens lines_over and red_found_in_loop as
skills/review-loop-runner section 4 says), and the always-human ones: fresh_start, a contract
change, and any changed file (or a rename's old path) matching review.human_review.paths (CI,
infrastructure, deploy). A team's paths add to the engine's defaults; they never remove one.
The PR's counted lines are measured from its files as scripts/engine-pr-size.sh measures them;
lines_non_test more than 20 lines or 10% (whichever is more) below that fires lines_under_reported,
and lines_over reads the larger of the two, so a low self-report never keeps a PR in the auto lane.

--owner-yes must be a link (http or https) to the owner's own message or card for this PR.

The CI inventory is ci.required_workflows. --ci-base permits a disjoint target advance only
after the engine checks every intervening commit. --no-ci is for repos whose owner recorded
no hosted CI and only works with an empty inventory and no observed checks.
--summary-only is the hosted engine-summary job's mode. It cannot issue a merge-ready verdict.
  2 error             bad input, the API could not be read, or GitHub listed fewer files than the PR changed (3000 cap)
Reads only. Uses `gh api` (REST), so it works wherever gh is signed in.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import sys
from urllib.parse import quote

EXIT = {"ready": 0, "head-moved": 10, "not-verified": 11, "conflicts": 12,
        "changes-requested": 13, "failing-checks": 14, "pending-checks": 15, "behind": 16, "blocked": 17,
        "incomplete-summary": 18, "human-lane": 19, "triage-mismatch": 20, "summary-checked": 0}
# What the coordinator does next, per verdict (skills/review-loop-runner section 5 points here).
FIX = {
    "ready": "Merge with the gh api squash command at the reviewed sha.",
    "summary-checked": "Run the ordinary merge check before merging.",
    "head-moved": "Merge nothing. If the latest re-verify comment names this head, run again with that sha. If the push was an engine merge-in or a CI fix, a short re-verify of just that push (Gate 6). Any other push: human lane (label needs-human-review), to the owner with the PR link; --owner-yes does not clear this verdict: the owner merges it themselves or names the next step (such as a re-verify).",
    "not-verified": "Merge nothing until the verifier's summary or re-verify comment names the reviewed sha.",
    "conflicts": "Merge-in (review-loop-runner section 3b): a clerical builder merges the feature branch in, then a short re-verify.",
    "changes-requested": "Merge nothing. The PR goes to the human lane (label needs-human-review): to the owner with the review's link; the request blocks until that reviewer approves or it is dismissed.",
    "failing-checks": "Run scripts/engine-ci-triage.sh <owner/repo> <n> and act on its exit (review-loop-runner section 5).",
    "pending-checks": "Wait for the checks and run again. Resolve missing workflow evidence before merging. If DECISIONS.md says the repo has no CI and the inventory and observed checks are empty, run again now with --no-ci.",
    "behind": "Merge-in (review-loop-runner section 3b): a clerical builder merges the feature branch in, then a short re-verify.",
    "blocked": "An Intake: draft is the person's: never mark it ready or merge it. Any other draft engine PR whose latest round is clean at this head (an adopted one: or its own review was clean, skills/adopt-project section 4), with its summary posted, and that needs nothing not yet on the feature branch (an unmerged Linear blocker, or a route or contract it calls, open PR or not): mark it ready yourself now and run this check again in the same wake. A clean draft that needs one waits: its In flight row says `waiting: <that PR or ticket>, since <time>, none` (no Waiting at comment: nothing is open), and in the wake that one merges you mark it ready, no new pair (then the usual merge-in if it is behind). No other clean draft waits. A draft with a red open goes back to its review loop. Not a draft (a required review): send the owner the reason.",
    "incomplete-summary": "Fill triage and cost.tokens yourself (the ticket's Workers rows plus its Engine threads comment, or \"unknown: <reason>\"); take other missing keys from the verifier's summary and round lines, or start a short verifier thread.",
    "human-lane": "Wait for the owner: they merge it, or you run again with --owner-yes <link to their yes>.",
    "triage-mismatch": "Do what the reason says: human triage, the needs-human-review label, and the owner asked.",
    "error": "Fix the input or the gh sign-in and run again; still failing, tell the owner.",
}
GOOD = {"success", "neutral", "skipped"}

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine_config import load_merged, read  # noqa: E402
from engine_pr_ci import Fetch, SHA, configured_target, disjoint_base, gh_fetch, pages, readiness, required_ci, workload  # noqa: E402
from engine_pr_size import complete, github_rows, measure  # noqa: E402
from engine_report import blocks, merge_blocks, parse_block, tokens_unknown, _num, _placeholder  # noqa: E402

def verified_at(texts: list[str]) -> str | None:
    """The verify.verified_at sha from the last engine-summary block found."""
    found = None
    for text in texts:
        for block in re.findall(r"<!--\s*engine-summary(.*?)-->", text or "", re.S):
            m = re.search(r"^verify:.*?verified_at:\s*([0-9a-fA-F]{7,40})", block, re.M)
            if m:
                found = m.group(1).lower()
    return found


def _bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    return {"true": True, "yes": True, "on": True, "y": True,
            "false": False, "no": False, "off": False, "n": False}.get(text)


def _filled(value: Any) -> bool:
    return value is not None and not _placeholder(value) and str(value).strip().lower() not in ("", "unknown")


TOKENS_HOW = ("; cost.tokens is the sum of the Tokens cells of the ticket's Workers rows and its Engine threads"
              " comment, or `\"unknown: <reason>\"` when a cell is unknown or the platform shows no counts")


def summary_gaps(texts: list[str], cfg: dict | None = None) -> tuple[list[str], dict]:
    """Keys the merge depends on that are missing or unreadable in the merged summary, and the summary."""
    parsed = []
    for block in blocks(texts):
        try:
            parsed.append(parse_block(block))
        except ValueError:
            continue
    if not parsed:
        return ["the whole summary"], {}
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
    if "fresh_start" not in gaps and _bool(data.get("fresh_start")) is None:
        gaps.append("fresh_start")
    cost = data.get("cost")
    tokens = cost.get("tokens") if isinstance(cost, dict) else None
    each = [(b.get("cost") or {}).get("tokens") if isinstance(b.get("cost"), dict) else None for b, _ in parsed]
    # A re-verify copy's template text or no tokens at all after a number is a sum not yet written
    # (merge_blocks would keep the old number). A bare `unknown` may be a verifier's, or a copy's:
    # only the coordinator states a sum that is truly unknown, as `"unknown: <reason>"`.
    last = each[-1]
    stale = (last is None or _placeholder(last)) and any(_num(t) is not None for t in each[:-1])
    if "cost" in bad:
        gaps.append("cost")           # the map will not read: rewrite it, as with findings
    elif stale or (_num(tokens) is None and not tokens_unknown(tokens, reason=True)):
        gaps.append("cost.tokens")    # the report's cost per PR reads it; `unknown` is counted there
    triage = str(data.get("triage") or "").strip()
    if "triage" not in gaps and not re.fullmatch(r"auto|human:\s*\S.*", triage, re.I):
        gaps.append("triage")
    if triage.lower() == "auto":
        # The triage recheck reads these; an unreadable one would silently never fire.
        if _num(data.get("lines_non_test")) is None:
            gaps.append("lines_non_test")
        if _bool(data.get("shared_contract")) is None:
            gaps.append("shared_contract")
        if not _filled(data.get("high_risk")):
            gaps.append("high_risk (false or the area)")
        codebase = data.get("codebase")
        if not (isinstance(codebase, dict) and _bool(codebase.get("contract_changed")) is not None):
            gaps.append("codebase.contract_changed")
    return gaps, data


def _switch(hr: dict, key: str, default: bool) -> bool:
    """A review.human_review on/off key; a value that is not clearly on or off is a config error."""
    value = hr.get(key)
    if value is None:
        return default
    flag = _bool(value)
    if flag is None:
        raise ValueError(f"review.human_review.{key} is {value!r}: write true or false")
    return flag


def human_triggers(data: dict, cfg: dict, files: list[str], measured: int | None = None) -> list[str]:
    """The human-lane triggers that fire, per skills/review-loop-runner section 4.

    measured: the PR's counted lines (engine_pr_size.measure), checked against lines_non_test."""
    hr = (cfg.get("review") or {}).get("human_review") or {}
    trust = str((cfg.get("trust") or {}).get("level") or "new").strip().lower()
    fired = []
    if _switch(hr, "always", False):
        fired.append("always (review.human_review.always)")
    risk = data.get("high_risk")
    if _switch(hr, "high_risk", True) and _bool(risk) is not False and str(risk).strip().lower() not in ("none", ""):
        fired.append(f"high_risk ({risk})")
    lines, limit = _num(data.get("lines_non_test")), _num(hr.get("lines_over"))
    if measured is not None and lines is not None and lines < measured - max(20, measured * 0.1):
        fired.append(f"lines_under_reported (lines_non_test {lines:g}, measured {measured})")
    if measured is not None and lines is not None:
        lines = max(lines, measured)
    if trust == "new":
        limit = 300 if limit in (None, 0) else min(limit, 300)
    if limit and lines is not None and lines > limit:
        fired.append(f"lines_over ({lines:g} > {limit:g})")
    if _switch(hr, "shared_contract", True) and _bool(data.get("shared_contract")):
        fired.append("shared_contract")
    rounds, over = _num(data.get("rounds")), _num(hr.get("rounds_over"))
    if over and rounds is not None and rounds > over:
        fired.append(f"rounds_over ({rounds:g} > {over:g})")
    red = _num((data.get("findings") or {}).get("red"))
    if (_switch(hr, "red_found_in_loop", False) or trust == "new") and red:
        fired.append(f"red_found_in_loop ({red:g})")
    if _bool(data.get("fresh_start")):
        fired.append("fresh_start")
    if _bool((data.get("codebase") or {}).get("contract_changed")):
        fired.append("contract_changed")
    defaults = ((load_merged(None, None).get("review") or {}).get("human_review") or {}).get("paths") or []
    patterns = list(defaults) + [p for p in (hr.get("paths") or []) if p not in defaults]
    touched = [f for f in files if f and any(fnmatch.fnmatch(f, p) for p in patterns)]
    if touched:
        fired.append("paths (" + ", ".join(touched[:3]) + ")")
    return fired


def decide(repo: str, number: int, reviewed: str, fetch: Fetch, trusted: frozenset[str] = frozenset(),
           no_ci: bool = False, owner_yes: str | None = None, cfg: dict | None = None,
           tested_base: str | None = None, summary_only: bool = False, expected_target: str | None = None,
           expected_ready: int | None = None) -> dict:
    reviewed = reviewed.lower()
    root = f"repos/{repo}"
    route = f"{root}/pulls/{number}"
    pr = fetch(route)
    head = pr["head"]["sha"].lower()
    base = {"pr": number, "head": head, "reviewed": reviewed}
    if pr.get("draft") is not False or pr.get("state") != "open":
        return {**base, "verdict": "blocked", "reason": "the PR must be open and ready; it is a draft or closed"}
    if re.search(r"^\s*```engine-local-integration", pr.get("body") or "", re.M):
        return {**base, "verdict": "blocked", "reason": "use the local integration publication gate for this PR"}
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
    cfg = cfg if cfg is not None else load_merged(None, None)
    gaps, data = summary_gaps(texts, cfg)
    if gaps:
        return {**base, "verdict": "incomplete-summary", "missing": gaps,
                "reason": "fill these in the last machine block, then run the check again: " + ", ".join(gaps)
                + (TOKENS_HOW if "cost.tokens" in gaps else "")}
    triage = str(data["triage"]).strip()
    listed = None
    if triage.lower() == "auto":
        listed = complete(pages(fetch, f"repos/{repo}/pulls/{number}/files"), pr)
        files = [name for f in listed for name in (f.get("filename", ""), f.get("previous_filename", ""))]
        measured = measure(github_rows(listed), cfg)["counted"]
        fired = human_triggers(data, cfg, files, measured)
        if fired:
            return {**base, "verdict": "triage-mismatch",
                    "reason": "triage says auto but these send it to the human lane: " + ", ".join(fired)
                    + f"; set `triage: \"human: {fired[0].split(' (')[0]}\"` in the last machine block, label it needs-human-review, and ask the owner"}

    if summary_only:
        return {**base, "verdict": "summary-checked", "reason": "review summary checked"}

    if pr.get("mergeable") is False or pr.get("mergeable_state") == "dirty":
        return {**base, "verdict": "conflicts", "reason": "GitHub reports a merge conflict"}

    latest: dict[str, str] = {}
    for review in pages(fetch, f"repos/{repo}/pulls/{number}/reviews"):
        if review.get("state") in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            latest[(review.get("user") or {}).get("login", "?")] = review["state"]
    blocking = sorted(u for u, s in latest.items() if s == "CHANGES_REQUESTED")
    if blocking:
        return {**base, "verdict": "changes-requested", "reason": f"changes requested by {', '.join(blocking)}"}

    spec = workload(cfg)
    if spec and no_ci:
        return {**base, "verdict": "blocked", "reason": "--no-ci cannot bypass declared required workflows"}
    target = pr["base"]
    if (number != pr["number"] or target["repo"]["full_name"].lower() != repo.lower()
            or target["ref"] != expected_target):
        raise ValueError("PR metadata differs from the run's authorized repository or feature branch")
    ref = f"{root}/branches/{quote(target['ref'], safe='')}"
    live_branch = fetch(ref)
    live = live_branch["commit"]["sha"]
    tested = tested_base or live
    if not SHA.fullmatch(head) or not SHA.fullmatch(live) or not SHA.fullmatch(tested):
        raise ValueError("head, target and tested base must be full commit SHAs")
    base.update(tested_base=tested, target_head=live, protected=live_branch.get("protected"))
    epoch = readiness(root, pr, fetch)
    if epoch is None:
        return {**base, "verdict": "pending-checks", "reason": "GitHub readiness transition is missing or ambiguous"}
    if any(item["freshness"] == "ready" for item in spec) and expected_ready is None:
        return {**base, "verdict": "pending-checks", "reason": "pass --ready-event for the recorded Ready epoch"}
    if expected_ready is not None and epoch[1] != expected_ready:
        return {**base, "verdict": "pending-checks", "reason": "GitHub has not reported the expected Ready epoch"}
    if live != tested:
        if listed is None:
            listed = complete(pages(fetch, f"{route}/files"), pr)
        if not disjoint_base(root, tested, live, listed, fetch):
            return {**base, "verdict": "behind", "reason": "cannot prove intervening target commits are disjoint"}
    failed_work, pending_work, accepted = required_ci(repo, pr, tested, spec, epoch, fetch)

    runs = pages(fetch, f"{root}/commits/{head}/check-runs", "check_runs")
    statuses = pages(fetch, f"{root}/commits/{head}/statuses")
    failed = [r["name"] for r in runs if r.get("status") == "completed" and r.get("conclusion") not in GOOD]
    # The status endpoint returns newest first. Older attempts cannot override the latest one.
    latest_status: dict[str, str] = {}
    for status in statuses:
        latest_status.setdefault(status["context"], status["state"])
    failed += [name for name, state in latest_status.items() if state in ("failure", "error")]
    failed += failed_work
    if failed:
        return {**base, "verdict": "failing-checks", "reason": "failed: " + ", ".join(sorted(failed))}
    pending = [r["name"] for r in runs if r.get("status") != "completed"]
    pending += [name for name, state in latest_status.items() if state not in ("success", "failure", "error")]
    pending += pending_work
    if pending:
        return {**base, "verdict": "pending-checks", "reason": "waiting for: " + ", ".join(sorted(pending))}
    if no_ci and (runs or latest_status):
        return {**base, "verdict": "blocked", "reason": "--no-ci cannot bypass observed hosted checks"}
    if not runs and not latest_status and not no_ci:
        return {**base, "verdict": "pending-checks", "reason": "no checks have reported on this head yet"}
    if not spec and not no_ci:
        return {**base, "verdict": "pending-checks", "reason": "set ci.required_workflows to the complete applicable inventory"}

    for run in accepted.values():
        current_run = fetch(f"{root}/actions/runs/{run['id']}")
        if (current_run.get("id") != run["id"] or current_run.get("run_attempt") != run["attempt"]
                or current_run.get("status") != "completed" or current_run.get("conclusion") != "success"):
            return {**base, "verdict": "pending-checks", "reason": "required workflow changed while observing CI"}
    latest_pr = fetch(route)
    latest_epoch = readiness(root, latest_pr, fetch)
    latest_live = fetch(ref)["commit"]["sha"]

    def revision(side: dict) -> tuple:
        return side["sha"], side["ref"], side["repo"]["id"]

    if revision(latest_pr["head"]) != revision(pr["head"]):
        return {**base, "verdict": "head-moved", "reason": "PR head moved during the merge check"}
    if (revision(latest_pr["base"]) != revision(target) or latest_live != live or latest_pr.get("draft") is not False
            or latest_pr.get("state") != "open" or latest_epoch != epoch):
        return {**base, "verdict": "pending-checks", "reason": "PR readiness or target moved during the merge check"}
    pr = latest_pr
    if pr.get("mergeable") is None:
        return {**base, "verdict": "pending-checks", "reason": "GitHub is still computing mergeability"}
    if pr.get("mergeable") is False or pr.get("mergeable_state") == "dirty":
        return {**base, "verdict": "conflicts", "reason": "GitHub reports a merge conflict"}
    if pr.get("mergeable_state") == "behind":
        return {**base, "verdict": "behind", "reason": "protection requires the branch to be up to date: merge the feature branch in (Gate 6)"}
    if pr.get("mergeable_state") == "blocked":
        return {**base, "verdict": "blocked", "reason": "branch protection blocks the merge (for example a required review)"}
    if triage.lower().startswith("human") and not owner_yes:
        return {**base, "verdict": "human-lane",
                "reason": f"triage is `{triage}`: merge only with --owner-yes <link to the owner's own yes for this PR>"}
    ready = {**base, "verdict": "ready", "reason": "observed all required checks at the reviewed head",
             "workflow_runs": accepted, "ready_event": epoch[1]}
    return {**ready, "owner_yes": owner_yes} if owner_yes else ready


def main(argv: list[str], fetch: Fetch = gh_fetch) -> int:
    trusted: frozenset[str] = frozenset()
    owner_yes: str | None = None
    no_ci = "--no-ci" in argv
    summary_only = "--summary-only" in argv
    argv = [a for a in argv if a not in ("--no-ci", "--summary-only")]
    paths: dict[str, str | None] = {"--run": None, "--config": None, "--ci-base": None,
                                   "--target": None, "--ready-event": None}
    for flag in paths:
        if flag in argv:
            i = argv.index(flag)
            if i + 1 >= len(argv) or argv[i + 1].startswith("--"):
                argv = []
                break
            paths[flag] = argv[i + 1]
            argv = argv[:i] + argv[i + 2:]
            if flag in ("--run", "--config") and not os.path.isfile(paths[flag] or ""):
                print(f"engine-merge-check: {flag} {paths[flag]}: no such file", file=sys.stderr)
                return 2
    if "--owner-yes" in argv:
        i = argv.index("--owner-yes")
        owner_yes = argv[i + 1] if i + 1 < len(argv) and not argv[i + 1].startswith("--") else ""
        argv = argv[:i] + argv[i + 2:]
        if not re.fullmatch(r"https?://\S+", owner_yes):
            argv = []      # a yes is a link to the owner's own words, never a bare word
    if "--trust" in argv:
        i = argv.index("--trust")
        if i + 1 >= len(argv) or argv[i + 1].startswith("--"):
            argv = []
        else:
            trusted = frozenset(x for x in argv[i + 1].split(",") if x)
            argv = argv[:i] + argv[i + 2:]
    if (len(argv) != 3 or "/" not in argv[0] or not argv[1].isdigit()
            or not re.fullmatch(r"[0-9a-fA-F]{7,40}", argv[2])
            or paths["--ci-base"] is not None and not SHA.fullmatch(paths["--ci-base"] or "")
            or paths["--ready-event"] is not None and not re.fullmatch(r"[0-9]+", paths["--ready-event"] or "")):
        print("usage: engine-merge-check.sh <owner/repo> <pr number> <reviewed sha> --run <run.yaml> [--trust login,login] [--no-ci] "
              "[--owner-yes <link>] [--config <config.yaml>] [--target <feature branch>] "
              "[--ci-base <tested sha>] [--ready-event <id>] [--summary-only]", file=sys.stderr)
        return 2
    if not paths["--run"]:
        print("engine-merge-check: --run <run.yaml> is required (its overrides can tighten triage)", file=sys.stderr)
        return 2
    if not paths["--config"]:
        paths["--config"] = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(paths["--run"])))), "config.yaml")
        if not os.path.isfile(paths["--config"]):
            print(f"engine-merge-check: no team config at {paths['--config']}; pass --config", file=sys.stderr)
            return 2
    try:
        cfg = load_merged(paths["--config"], paths["--run"])
        expected_target = None if summary_only else configured_target(argv[0], read(paths["--run"]), paths["--target"])
        expected_ready = int(paths["--ready-event"]) if paths["--ready-event"] is not None else None
        result = decide(argv[0], int(argv[1]), argv[2], fetch, trusted, no_ci, owner_yes, cfg,
                        paths["--ci-base"], summary_only, expected_target, expected_ready)
    except (RuntimeError, KeyError, ValueError, TypeError, AttributeError, OSError) as exc:
        print(json.dumps({"verdict": "error", "reason": str(exc), "fix": FIX["error"]}))
        return 2
    print(json.dumps({**result, "fix": FIX[result["verdict"]]}))
    return EXIT[result["verdict"]]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
