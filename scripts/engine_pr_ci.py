"""Read GitHub workflow evidence for the ordinary PR merge gate."""
from __future__ import annotations

import base64
from datetime import datetime
import json
import re
import subprocess
from typing import Any, Callable
from urllib.parse import quote


Fetch = Callable[[str], Any]
SHA = re.compile(r"[a-f0-9]{40}")
WORKFLOW = re.compile(r"[\w.-]+\.ya?ml")
WITNESS = re.compile(
    r"engine-ci/v1 (opened|ready_for_review|synchronize|reopened|edited|labeled) "
    r"(true|false) ([0-9]+) ([a-f0-9]{40}) ([a-f0-9]{40}) (\S+) (\S+)"
)
WORKFLOW_WITNESS = ('run-name: "engine-ci/v1 ${{ github.event.action }} ${{ github.event.pull_request.draft }} '
                    '${{ github.event.pull_request.number }} ${{ github.event.pull_request.head.sha }} '
                    '${{ github.event.pull_request.base.sha }} ${{ github.event.pull_request.base.ref }} '
                    '${{ github.event.pull_request.updated_at }}"')
TRANSITIONS = {"ready_for_review", "convert_to_draft", "reopened", "closed"}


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
        batch = data[key] if key else data
        if not isinstance(batch, list):
            raise ValueError(f"GitHub returned an invalid list for {path}")
        items.extend(batch)
        if len(batch) < 100:
            return items
        page += 1


def workload(config: dict) -> list[dict]:
    """The full applicable inventory is configured, including on unprotected targets."""
    spec = (config.get("ci") or {}).get("required_workflows", [])
    if not isinstance(spec, list):
        raise ValueError("ci.required_workflows must be a list of workflow, freshness and jobs entries")
    seen = set()
    for item in spec:
        if not isinstance(item, dict) or item.keys() != {"workflow", "freshness", "jobs"}:
            raise ValueError("each ci.required_workflows entry needs workflow, freshness and jobs")
        file, freshness, jobs = item["workflow"], item["freshness"], item["jobs"]
        if not isinstance(file, str) or not WORKFLOW.fullmatch(file) or file in seen:
            raise ValueError("ci.required_workflows needs unique workflow filenames")
        if (freshness not in ("ready", "head") or not isinstance(jobs, list) or not jobs
                or not all(isinstance(j, str) and j.strip() == j and j for j in jobs)
                or len(set(jobs)) != len(jobs)):
            raise ValueError(f"{file}: set freshness to ready or head and list unique required job names")
        seen.add(file)
    return spec


def configured_target(repo: str, run: dict, explicit: str | None) -> str:
    targets = set()
    declared = run.get("repos") or []
    for item in declared:
        url = item["url"].rstrip("/")
        slug = re.sub(r"^(https://github\.com/|git@github\.com:)|\.git$", "", url, flags=re.I)
        if slug.casefold() == repo.casefold():
            targets.add(item["feature_branch"])
    if (declared and not targets) or len(targets) > 1 or targets and explicit and explicit not in targets:
        raise ValueError("target does not match the run's authorized feature branch")
    target = next(iter(targets), explicit)
    if not isinstance(target, str) or not target or re.search(r"\s", target):
        raise ValueError("record the repository and feature branch in run.yaml, or pass its authorized --target")
    return target


def timestamp(text: str) -> datetime:
    stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("GitHub returned a timestamp without a time zone")
    return stamp


def readiness(root: str, pr: dict, fetch: Fetch) -> tuple[str, int, datetime] | None:
    events = pages(fetch, f"{root}/issues/{pr['number']}/timeline")
    states = [(event["event"], event["id"], timestamp(event["created_at"]))
              for event in events if event.get("event") in TRANSITIONS]
    if not states:
        return ("opened", 0, timestamp(pr["created_at"]))
    latest = max(states, key=lambda event: (event[2], event[1]))
    if latest[0] in ("convert_to_draft", "closed") or sum(event[2] == latest[2] for event in states) > 1:
        return None
    return latest


def witnessed(run: dict, pr: dict, repo: str, file: str, head: str, base: str,
              freshness: str, epoch: tuple[str, int, datetime]) -> bool:
    title = WITNESS.fullmatch(run.get("display_title") or "")
    if title is None:
        return False
    action, draft, number, witnessed_head, witnessed_base, target, event_at = title.groups()
    if (run.get("event") != "pull_request" or run.get("path", "").split("@", 1)[0] != f".github/workflows/{file}"
            or (number, witnessed_head, witnessed_base, target) != (str(pr["number"]), head, base, pr["base"]["ref"])
            or run.get("head_sha") != head or run.get("head_branch") != pr["head"]["ref"]
            or (run.get("head_repository") or {}).get("full_name", "").casefold() != pr["head"]["repo"]["full_name"].casefold()
            or (run.get("repository") or {}).get("full_name", "").casefold() != repo.casefold()):
        return False
    try:
        occurred, created = timestamp(event_at), timestamp(run["created_at"])
    except ValueError:
        return False
    if occurred > created:
        return False
    associations = run.get("pull_requests") or []
    if not any(
            p.get("number") == pr["number"]
            and all(p[side]["sha"] == commit and p[side]["ref"] == pr[side]["ref"]
                    and p[side]["repo"]["id"] == pr[side]["repo"]["id"]
                    for side, commit in (("head", head), ("base", base)))
            for p in associations):
        return False
    if freshness == "head":
        return True
    transition, _, marked_at = epoch
    return (draft == "false" and occurred >= marked_at
            and (action == transition or (action == "synchronize" and created > marked_at)))


def approved_workflow(root: str, file: str, head: str, base: str, fetch: Fetch) -> bool:
    path = f"{root}/contents/.github/workflows/{file}"
    source = fetch(f"{path}?ref={base}")
    if source.get("type") != "file" or source.get("encoding") != "base64":
        return False
    definition = base64.b64decode(source["content"]).decode("utf-8")
    if WORKFLOW_WITNESS not in definition.splitlines():
        return False
    reviewed = fetch(f"{path}?ref={head}")
    return bool(source.get("sha")) and reviewed.get("type") == "file" and reviewed.get("sha") == source["sha"]


def workflow_jobs(root: str, run_id: int, head: str, fetch: Fetch) -> dict[str, list[dict]]:
    jobs = {}
    for job in pages(fetch, f"{root}/actions/runs/{run_id}/jobs?filter=all", "jobs"):
        if job.get("run_id") == run_id and job.get("head_sha") == head and type(job.get("run_attempt")) is int:
            jobs.setdefault(job["name"], []).append(job)
    return jobs


def required_ci(repo: str, pr: dict, tested_base: str, spec: list[dict],
                epoch: tuple[str, int, datetime], fetch: Fetch) -> tuple[list[str], list[str], dict[str, dict]]:
    failed, pending, accepted = [], [], {}
    root, head = f"repos/{repo}", pr["head"]["sha"]
    for item in spec:
        file = item["workflow"]
        if not approved_workflow(root, file, head, tested_base, fetch):
            pending.append(f"{file} (install the approved event witness on the target first)")
            continue
        route = f"{root}/actions/workflows/{quote(file, safe='')}/runs?event=pull_request&head_sha={head}"
        eligible = [run for run in pages(fetch, route, "workflow_runs")
                    if witnessed(run, pr, repo, file, head, tested_base, item["freshness"], epoch)]
        if not eligible:
            pending.append(f"{file} (no matching {item['freshness']} workflow execution)")
            continue
        run = max(eligible, key=lambda row: (timestamp(row["created_at"]), row["id"]))
        if run.get("status") != "completed":
            pending.append(file)
            continue
        if run.get("conclusion") != "success":
            failed.append(f"{file} ({run.get('conclusion') or 'no conclusion'})")
            continue
        if type(run.get("run_attempt")) is not int:
            pending.append(f"{file} (missing workflow attempt)")
            continue
        jobs = workflow_jobs(root, run["id"], head, fetch)
        accepted_jobs = {}
        for name in item["jobs"]:
            named = jobs.get(name, [])
            latest = [job for job in named if job["run_attempt"] == max(row["run_attempt"] for row in named)]
            label = f"{file} / {name}"
            red = [job for job in latest if job.get("status") == "completed" and job.get("conclusion") != "success"]
            if red:
                failed.append(f"{label} ({red[0].get('conclusion') or 'no conclusion'})")
            elif len(latest) != 1 or latest[0].get("status") != "completed":
                pending.append(label)
            elif latest[0]["run_attempt"] > run["run_attempt"]:
                pending.append(label)
            else:
                accepted_jobs[name] = latest[0]["id"]
        if len(accepted_jobs) == len(item["jobs"]):
            accepted[file] = {"id": run["id"], "attempt": run["run_attempt"], "jobs": accepted_jobs}
    return failed, pending, accepted


def paths(rows: list[dict]) -> set[str]:
    return {row[key] for row in rows for key in ("filename", "previous_filename") if row.get(key)}


def disjoint_base(root: str, tested: str, live: str, pr_files: list[dict], fetch: Fetch) -> bool:
    compare = f"{root}/compare/{tested}...{live}"
    first = fetch(f"{compare}?per_page=100&page=1")
    if first.get("status") != "ahead" or first.get("behind_by") != 0:
        return False
    commits = list(first["commits"])
    for page in range(2, (first["total_commits"] + 99) // 100 + 1):
        commits.extend(fetch(f"{compare}?per_page=100&page={page}")["commits"])
    shas = {commit["sha"] for commit in commits}
    if not (0 < len(shas) == len(commits) == first["total_commits"] and live in shas and tested not in shas
            and all(SHA.fullmatch(s) for s in shas)):
        return False
    changed = paths(pr_files)
    for sha in shas:
        def commit_page(path: str) -> dict:
            result = fetch(path)
            if result["sha"] != sha:
                raise ValueError("intervening commit metadata has the wrong SHA")
            return result

        renamed = pages(commit_page, f"{root}/commits/{sha}", "files")
        if len(renamed) >= 3000 or not all(row.get("filename") for row in renamed):
            return False
        moved = paths(renamed)
        if not moved.isdisjoint(changed) or any(
                p.startswith(".github/workflows/") or p == ".engine/config.yaml"
                or p.startswith(".engine/runs/") and p.endswith("/run.yaml") for p in moved):
            return False
    return True
