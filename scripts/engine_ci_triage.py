#!/usr/bin/env python3
"""Sort a PR's failed checks into infra (the runner broke) and code (a real red).

  engine-ci-triage.sh <owner/repo> <pr number> [--sha <sha>]

Reads the check runs on the PR head (or --sha) and, for each failed one, its job and job log.
The failed steps come from the job's `steps` list (name and conclusion), never from the log. A
failure is `infra` only when every failed step's part of the log shows an infra pattern inside a
setup step (`INFRA` below, the one list), or a cancelled step shows GitHub's shutdown line. A
`run:` step is `code` even when its command or output holds such a pattern. GitHub's "lost
communication" message counts only from the check run's annotations, and only when no step failed.
The job's steps meet the log by position: the n-th step that ran (not `Set up job`, `Complete
job`, `Initialize containers`, `Stop containers`, `Post` or skipped) owns the n-th `##[group]Run`
part, and its setup test reads that part's `Run <action>@` header, so a step with its own `name:`
still counts. If the counts differ, or a step named `Run ...` (GitHub's name for a step without
`name:`) is not its part's header, the failure is `code`. A step with its own `name:` counts as
matched only when the steps that ran just before and after it (if any) are `Run ...` steps; a
composite action's inner steps add parts, so an unmatched step is `code`. `Set up job` is the part
before the first marker; `Post` steps and `Complete job` are the part from the first `Post job
cleanup`/`Complete job` line after the last marker. A check whose app is not github-actions, a
failed check run with no Actions job behind it (an action's own check, the jobs API says 404),
and a failed commit status, is `unknown` and counts as code.

Output: one JSON line {"head", "failed": [{name, job_id, run_id, attempt, class, pattern,
runner}], "rerun": [run ids], "suspect_runners": [names]}. `rerun` holds the runs of infra
failures still on their first attempt. For an ordinary configured workflow, rerun all its
jobs once with `gh api -X POST repos/<owner>/<repo>/actions/runs/<run_id>/rerun` so the
current attempt reports every required job. Where the publication policy allows carried jobs,
use the `rerun-failed-jobs` endpoint. An infra
failure already on attempt 2 or later is not listed again. `suspect_runners` names each
runner with 2 or more infra failures in this output.

Exit codes:
  0  no failed checks
  30 infra failures only (re-run them)
  31 at least one code or unknown failure (a real red)
  2  error: bad input or the API could not be read
Reads only; it never re-runs anything. Uses `gh api` (REST).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from typing import Any, Callable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine_merge_check import GOOD, Fetch, gh_fetch, pages  # noqa: E402

# (pattern, scope). "note" counts only in an annotation, where GitHub writes it, and only when no
# step failed. "cancelled" counts in an annotation the same way, or in a failed step whose
# conclusion is `cancelled` (a `run:` step can echo it, but then fails, not cancels). "step" counts
# only in a setup step: an `actions/checkout`, `actions/setup-*` or `actions/cache` step by its
# log header (or its Post step), or GitHub's own "Set up job" and "Complete job".
INFRA = [
    (r"^##\[error\]The runner has received a shutdown signal", "cancelled"),
    (r"^(##\[error\])?The (self-)?hosted runner: .+? lost communication with the server", "note"),
    (r"not a git repository", "step"),
    (r"--local can only be used inside a git repository", "step"),
    (r"/git' failed with exit code 128|git\S* failed with exit code 128", "step"),
    (r"No space left on device", "step"),
    (r"Permission denied|EACCES", "step"),
    (r"Could not resolve host|getaddrinfo|Failed to download action|unable to access 'https?://", "step"),
]
INFRA_STEP = re.compile(r"^(Post )?Run (actions/checkout|actions/setup-[\w-]+|actions/cache)@|^(Set up job|Complete job)$")
STAMP = re.compile(r"^\S*\d{4}-\d\d-\d\dT[\d:.]+Z ")


def gh_text(path: str) -> str:
    res = subprocess.run(["gh", "api", path], capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"gh api {path}: {res.stderr.strip()[:300]}")
    return res.stdout


def segments(log: str) -> list[tuple[str, list[str]]]:
    """The log cut into (step name, lines) at GitHub's `##[group]Run` markers only.

    The first part is `Set up job`. A bare line, which any step can print, never starts a part."""
    out: list[tuple[str, list[str]]] = [("Set up job", [])]
    for raw in log.splitlines():
        line = STAMP.sub("", raw)
        m = re.match(r"##\[group\](Run .+)", line)
        if m:
            out.append((m.group(1).strip(), []))
        out[-1][1].append(line)
    return out


NO_MARKER = ("Set up job", "Complete job", "Initialize containers", "Stop containers")


def step_parts(steps: list[dict], parts: list[tuple[str, list[str]]]) -> list[tuple[str, list[str], bool]] | None:
    """(log header, lines, matched) for each of the job's `steps`, by position; None if the counts
    differ or a `Run ...` step is not its part's header."""
    names = [s.get("name") or "" for s in steps]
    ran = [i for i, s in enumerate(steps) if names[i] not in NO_MARKER and not names[i].startswith("Post ")
           and s.get("conclusion") not in (None, "skipped")]
    if len(ran) != len(parts) - 1:
        return None
    head = {i: parts[k + 1] for k, i in enumerate(ran)}
    if any(names[i].startswith("Run ") and names[i] != head[i][0] for i in ran):
        return None

    def pinned(k: int) -> bool:     # a job edge, or a `Run ...` step matched by its header
        return k < 0 or k >= len(ran) or names[ran[k]].startswith("Run ")
    ok = {i: names[i].startswith("Run ") or (pinned(k - 1) and pinned(k + 1)) for k, i in enumerate(ran)}
    tail = parts[-1][1] if len(parts) > 1 else []
    start = next((i for i, x in enumerate(tail) if x.startswith(("Post job cleanup", "Complete job"))), None)
    tail = [] if start is None else tail[start:]
    out: list[tuple[str, list[str], bool]] = []
    for i, name in enumerate(names):
        if i in head:
            out.append((*head[i], ok[i]))
        elif name == "Set up job":
            out.append((name, parts[0][1], True))
        elif name == "Complete job":
            out.append((name, tail, True))
        elif name.startswith("Post "):
            main = [j for j in ran if names[j] == name[5:]]
            one = len(main) == 1
            out.append(("Post " + head[main[0]][0] if one else "", tail, one and ok[main[0]]))
        else:
            out.append(("", [], False))
    return out


def classify(log: str, notes: list[str], steps: list[dict]) -> tuple[str, str | None]:
    """(class, pattern) for one failed job's log, its annotation messages and its `steps`.

    Annotations count only when no step failed (a lost runner often leaves no log): a problem
    matcher turns test output into annotations, so they never override a step."""
    failed = [i for i, s in enumerate(steps) if s.get("conclusion") in ("failure", "cancelled", "timed_out")]
    if not failed:
        hit = next((pat for text in notes for pat, scope in INFRA
                    if scope != "step" and re.search(pat, text, re.M)), None)
        return ("infra", hit) if hit else ("code", None)
    mapped, found = step_parts(steps, segments(log)), None
    if mapped is None:
        return "code", None
    for i in failed:
        header, lines, matched = mapped[i]
        if not matched:
            return "code", None
        text, cancelled = "\n".join(lines), steps[i].get("conclusion") == "cancelled"
        hit = next((pat for pat, scope in INFRA if re.search(pat, text, re.M)
                    and ((scope == "step" and INFRA_STEP.search(header)) or (scope == "cancelled" and cancelled))),
                   None)
        if hit is None:
            return "code", None
        found = found or hit
    return "infra", found


def triage(repo: str, number: int, sha: str | None, fetch: Fetch, text: Callable[[str], str]) -> dict:
    head = sha or fetch(f"repos/{repo}/pulls/{number}")["head"]["sha"]
    runs = pages(fetch, f"repos/{repo}/commits/{head}/check-runs", "check_runs")
    status = fetch(f"repos/{repo}/commits/{head}/status")
    failed: list[dict[str, Any]] = []
    for run in runs:
        if run.get("status") != "completed" or run.get("conclusion") in GOOD:
            continue
        row: dict[str, Any] = {"name": run.get("name"), "job_id": None, "run_id": None, "attempt": None,
                               "class": "unknown", "pattern": None, "runner": None}
        if (run.get("app") or {}).get("slug") == "github-actions":
            try:
                job = fetch(f"repos/{repo}/actions/jobs/{run['id']}")
            except RuntimeError as err:
                if not re.search(r"HTTP 404|Not Found", str(err)):
                    raise
                failed.append(row)      # an action's own check (e.g. a test reporter): no job
                continue
            try:
                log = text(f"repos/{repo}/actions/jobs/{run['id']}/logs")
            except RuntimeError:
                log = ""        # an expired or missing log never makes a failure infra by itself
            notes = [a.get("message") or "" for a in fetch(f"repos/{repo}/check-runs/{run['id']}/annotations")]
            m = re.search(r"Runner name: '([^']*)'", log)
            row.update(job_id=run["id"], run_id=job.get("run_id"), attempt=job.get("run_attempt"),
                       runner=m.group(1) if m else job.get("runner_name"))
            row["class"], row["pattern"] = classify(log, notes, job.get("steps") or [])
        failed.append(row)
    failed += [{"name": s.get("context"), "job_id": None, "run_id": None, "attempt": None,
                "class": "unknown", "pattern": None, "runner": None}
               for s in status.get("statuses", []) if s.get("state") in ("failure", "error")]
    infra = [f for f in failed if f["class"] == "infra"]
    counts: dict[str, int] = {}
    for f in infra:
        if f["runner"]:
            counts[f["runner"]] = counts.get(f["runner"], 0) + 1
    rerun = sorted({f["run_id"] for f in infra if f["run_id"] and (f["attempt"] or 1) < 2})
    return {"head": head, "failed": failed, "rerun": rerun,
            "suspect_runners": sorted(r for r, n in counts.items() if n >= 2)}


def main(argv: list[str], fetch: Fetch = gh_fetch, text: Callable[[str], str] = gh_text) -> int:
    sha = None
    if "--sha" in argv:
        i = argv.index("--sha")
        sha = argv[i + 1] if i + 1 < len(argv) else ""
        argv = argv[:i] + argv[i + 2:]
        if not re.fullmatch(r"[0-9a-fA-F]{7,40}", sha):
            argv = []
    if len(argv) != 2 or "/" not in argv[0] or not argv[1].isdigit():
        print("usage: engine-ci-triage.sh <owner/repo> <pr number> [--sha <sha>]", file=sys.stderr)
        return 2
    try:
        result = triage(argv[0], int(argv[1]), sha, fetch, text)
    except (RuntimeError, KeyError, TypeError, ValueError) as err:
        print(f"engine-ci-triage: {err}", file=sys.stderr)
        return 2
    print(json.dumps(result))
    if not result["failed"]:
        return 0
    return 30 if all(f["class"] == "infra" for f in result["failed"]) else 31


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
