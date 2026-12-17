"""Read GitHub workflow evidence for the ordinary PR merge gate."""
from __future__ import annotations

import base64
from datetime import datetime
import re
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


def pages(fetch: Fetch, path: str, key: str | None = None) -> list:
    """Use bounded reads and hold if GitHub truncated a page."""
    sep = "&" if "?" in path else "?"
    data = fetch(f"{path}{sep}per_page=100")
    rows = data[key] if key else data
    if (not isinstance(rows, list) or len(rows) >= 100
            or key and data.get("total_count") != len(rows)):
        raise ValueError("Incomplete GitHub evidence")
    return rows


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


def timestamp(text: str) -> datetime:
    stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("GitHub returned a timestamp without a time zone")
    return stamp


def readiness(root: str, pr: dict, fetch: Fetch) -> tuple[str, int, datetime] | None:
    events = pages(fetch, f"{root}/issues/{pr['number']}/events")
    if any(not event.get("event") for event in events):
        return None
    states = [(event["event"], event["id"], timestamp(event["created_at"]))
              for event in events if event.get("event") in TRANSITIONS]
    if any(type(i) is not int or i <= 0 or when < timestamp(pr["created_at"]) for _, i, when in states):
        return None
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
    if occurred > created or occurred < timestamp(pr["created_at"]):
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
    return bool(SHA.fullmatch(source.get("sha", "")) and reviewed.get("type") == "file"
                and reviewed.get("sha") == source["sha"])


def workflow_jobs(root: str, run_id: int, attempt: int, head: str, fetch: Fetch) -> dict[str, list[dict]]:
    jobs = {}
    for job in pages(fetch, f"{root}/actions/runs/{run_id}/attempts/{attempt}/jobs", "jobs"):
        if job.get("run_id") == run_id and job.get("head_sha") == head and job.get("run_attempt") == attempt:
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
        if not eligible or len({row["id"] for row in eligible}) != len(eligible):
            pending.append(f"{file} (no matching {item['freshness']} workflow execution)")
            continue
        run = max(eligible, key=lambda row: (timestamp(row["created_at"]), row["id"]))
        if run.get("status") != "completed":
            pending.append(file)
            continue
        if run.get("conclusion") != "success":
            failed.append(f"{file} ({run.get('conclusion') or 'no conclusion'})")
            continue
        if (type(run.get("run_attempt")) is not int or run["run_attempt"] < 1
                or type(run.get("id")) is not int or run["id"] < 1):
            pending.append(f"{file} (missing workflow attempt)")
            continue
        jobs = workflow_jobs(root, run["id"], run["run_attempt"], head, fetch)
        accepted_jobs = {}
        for name in item["jobs"]:
            named = jobs.get(name, [])
            label = f"{file} / {name}"
            red = [job for job in named if job.get("status") == "completed" and job.get("conclusion") != "success"]
            if red:
                failed.append(f"{label} ({red[0].get('conclusion') or 'no conclusion'})")
            elif (len(named) != 1 or named[0].get("status") != "completed"
                  or type(named[0].get("id")) is not int or named[0]["id"] <= 0):
                pending.append(label)
            else:
                accepted_jobs[name] = named[0]["id"]
        if len(accepted_jobs) == len(item["jobs"]):
            accepted[file] = {"id": run["id"], "attempt": run["run_attempt"], "jobs": accepted_jobs}
    return failed, pending, accepted


def landed_ci(repo: str, feature: str, head: str, config: dict, get: Fetch) -> dict:
    """Require a push run on the actual feature revision, independent of any PR checks."""
    spec = workload(config)
    if (not spec or feature != config["branch"]["feature"] or not SHA.fullmatch(head)):
        raise ValueError("Missing landed CI inventory or invalid destination")

    def inventory():
        return pages(get, f"actions/runs?event=push&head_sha={head}", "workflow_runs")

    def latest(rows, name):
        runs = [r for r in rows if r["path"].split("@")[0] == ".github/workflows/" + name
                and r["event"] == "push" and r["head_branch"] == feature and r["head_sha"] == head
                and all((r.get(k) or {}).get("full_name", "").casefold() == repo.casefold()
                        for k in ("repository", "head_repository"))]
        if not runs:
            raise ValueError("Missing landed workflow " + name)
        run = max(runs, key=lambda r: (timestamp(r["created_at"]), r["id"]))
        if (run["status"] != "completed" or run["conclusion"] != "success"
                or type(run["id"]) is not int or run["id"] <= 0
                or type(run["run_attempt"]) is not int or run["run_attempt"] <= 0):
            raise ValueError("Landed workflow pending or unsuccessful " + name)
        return run["id"], run["run_attempt"]

    rows, accepted = inventory(), {}
    for item in spec:
        name = item["workflow"]
        run, attempt = latest(rows, name)
        root = f"repos/{repo}"
        jobs = workflow_jobs(root, run, attempt, head, lambda path: get(path.removeprefix(root + "/")))
        required = {}
        for job in item["jobs"]:
            matches = jobs.get(job, [])
            if (len(matches) != 1 or matches[0]["status"] != "completed"
                    or matches[0]["conclusion"] != "success" or type(matches[0]["id"]) is not int
                    or matches[0]["id"] <= 0):
                raise ValueError("Unconfirmed landed job " + job)
            required[job] = matches[0]["id"]
        accepted[name] = dict(id=run, attempt=attempt, jobs=required)
    checks = get(f"commits/{head}/check-runs?per_page=100")
    statuses = get(f"commits/{head}/status?per_page=100")
    if (statuses.get("sha") != head or any(row.get("head_sha") != head for row in checks["check_runs"])
            or summary(checks, statuses) != "green"):
        raise ValueError("Landed checks stale or incomplete")
    again = inventory()
    if any(latest(again, name) != (v["id"], v["attempt"]) for name, v in accepted.items()):
        raise ValueError("Landed CI changed during verification")
    return accepted


def summary(runs, statuses):
    """A skipped-only check suite or a truncated page cannot establish a passing build."""
    if runs["total_count"] != len(runs["check_runs"]) or statuses["total_count"] != len(statuses["statuses"]):
        return "incomplete"
    states = [r["conclusion"] if r["status"] == "completed" else "pending" for r in runs["check_runs"]]
    states.extend(x["state"] for x in statuses["statuses"])
    if any(x in ("failure", "error", "cancelled", "timed_out", "action_required", "startup_failure")
           for x in states):
        return "failed"
    if any(x not in ("success", "neutral", "skipped") for x in states):
        return "pending"
    return "green" if "success" in states else "missing"


def evidence(remote: str, pr: dict, config: dict, get: Fetch) -> tuple[str, dict]:
    """Check a complete inventory on the exact approved feature base. Reads are repository-relative."""
    spec = workload(config)
    if not spec:
        return "missing required workflow inventory", {}
    head, base = pr["head"]["sha"], pr["base"]["sha"]
    if (pr["state"] != "open" or pr["draft"] is not False or not SHA.fullmatch(head)
            or not SHA.fullmatch(base) or head == base or type(pr["number"]) is not int or pr["number"] <= 0
            or pr["base"]["ref"] != config["branch"]["feature"]
            or pr["head"]["repo"]["id"] != pr["base"]["repo"]["id"]
            or pr["base"]["repo"]["full_name"].casefold() != remote.casefold()):
        return "outside CI scope", {}
    root = f"repos/{remote}"

    def fetch(path):
        return get(path.removeprefix(root + "/"))

    epoch = readiness(root, pr, fetch)
    if not epoch:
        return "ambiguous Ready event", {}
    failed, pending, runs = required_ci(remote, pr, base, spec, epoch, fetch)
    if failed or pending:
        return ("failed " if failed else "pending ") + ", ".join(failed or pending), {}
    checks = get(f"commits/{head}/check-runs?per_page=100")
    statuses = get(f"commits/{head}/status?per_page=100")
    if statuses.get("sha") != head or any(r.get("head_sha") != head for r in checks["check_runs"]):
        return "stale checks", {}
    state = summary(checks, statuses)
    if state != "green":
        return state, {}
    for accepted in runs.values():
        now = get(f"actions/runs/{accepted['id']}")
        if (now["id"] != accepted["id"] or now["run_attempt"] != accepted["attempt"]
                or now["head_sha"] != head or now["status"] != "completed" or now["conclusion"] != "success"):
            return "workflow attempt changed", {}
    if readiness(root, pr, fetch) != epoch:
        return "Ready event changed", {}
    return "green", dict(ready_event=epoch[1], workflow_runs=runs)
