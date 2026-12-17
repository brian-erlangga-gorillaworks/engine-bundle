"""Read GitHub workflow evidence for the ordinary PR merge gate."""
from __future__ import annotations

import base64
from datetime import datetime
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
        if not isinstance(item, dict) or item.keys() - {"additional_jobs"} != {"workflow", "freshness", "jobs"}:
            raise ValueError("each ci.required_workflows entry needs workflow, freshness and jobs")
        file, freshness, jobs = item["workflow"], item["freshness"], item["jobs"]
        if not isinstance(file, str) or not WORKFLOW.fullmatch(file) or file in seen:
            raise ValueError("ci.required_workflows needs unique workflow filenames")
        if (freshness not in ("ready", "head", "integrated") or not isinstance(jobs, list) or not jobs
                or not all(isinstance(j, str) and j.strip() == j and j for j in jobs)
                or len(set(jobs)) != len(jobs)):
            raise ValueError(f"{file}: set freshness to ready, head or integrated and list unique required job names")
        if "additional_jobs" in item:
            extra = item["additional_jobs"]
            if not isinstance(extra, list) or not extra:
                raise ValueError("Use a non-empty list of additional job rules")
            for rule in extra:
                if (not isinstance(rule, dict) or rule.keys() != {"paths", "jobs"}
                        or any(not isinstance(group, list) or not group or
                               not all(isinstance(value, str) and value and value == value.strip()
                                       for value in group) for group in rule.values())
                        or any(re.search(r"[\\*?\[\]{}:]", path) or
                               any(part in ("", ".", "..") for part in path.split("/")) for path in rule["paths"])):
                    raise ValueError("Use literal relative file or directory paths and exact required job names")
        seen.add(file)
    return spec


def applicable(spec, files):
    """Only add required jobs. Always require every job in the baseline inventory."""
    if not isinstance(files, list) or not 0 < len(files) < 100:
        raise ValueError("Incomplete changed file inventory")
    changes = set()
    for row in files:
        status = row["status"]
        if status not in ("added", "modified", "removed", "renamed", "copied", "changed"):
            raise ValueError("Unknown changed path status")
        for field in (("filename", "previous_filename") if status in ("renamed", "copied") else ("filename",)):
            path = row.get(field)
            if (not isinstance(path, str) or "\\" in path or any(part in ("", ".", "..") for part in path.split("/"))):
                raise ValueError("Missing changed path")
            changes.add(path.casefold())
    result = []
    for item in spec:
        jobs = list(item["jobs"])
        for rule in item.get("additional_jobs", []):
            if any(path == prefix.casefold() or path.startswith(prefix.casefold() + "/")
                   for prefix in rule["paths"] for path in changes):
                jobs.extend(rule["jobs"])
        result.append(dict(item, jobs=list(dict.fromkeys(jobs))))
    return result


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


def integrated_tree(root, pr, fetch):
    """Only accept a single reviewed commit built directly on the current feature tip."""
    head, base, merge = pr["head"]["sha"], pr["base"]["sha"], pr.get("merge_commit_sha")
    if (not SHA.fullmatch(merge or "") or pr.get("mergeable") is not True
            or pr.get("commits") != 1 or merge in {head, base}):
        return None
    # Pin the full GitHub control tree, including reusable workflows and local actions.
    controls = []
    for ref in (base, head):
        listing = fetch(f"{root}/git/trees/{ref}")
        entries = [item for item in listing["tree"] if item["path"] == ".github"]
        if (listing.get("truncated") is not False or len(entries) != 1
                or entries[0]["type"] != "tree" or not SHA.fullmatch(entries[0]["sha"])):
            return None
        controls.append(entries[0]["sha"])
    if controls[0] != controls[1]:
        return None
    candidate = fetch(f"{root}/git/commits/{head}")
    result = fetch(f"{root}/git/commits/{merge}")
    tree = candidate["tree"]["sha"]
    if (candidate["sha"] == head and [p["sha"] for p in candidate["parents"]] == [base]
            and result["sha"] == merge and [p["sha"] for p in result["parents"]] == [base, head]
            and SHA.fullmatch(tree) and result["tree"]["sha"] == tree):
        return merge
    return None


def checkout_proof(log: str, merge: str, head: str, base: str) -> bool:
    """Read only the first pinned checkout. Never persist or display a build log."""
    lines = [line.partition(" ")[2] for line in log.splitlines()]
    action = next((line for line in lines if line.startswith("##[group]Run ")), "")
    if not re.fullmatch(r"##\[group\]Run actions/checkout@[a-f0-9]{40}", action):
        return False
    start = lines.index(action)
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("##[group]Run ")), len(lines))
    matches = [lines[i + 1] for i in range(start, min(end, len(lines) - 1))
               if re.fullmatch(r"\[command\](?:/[^ ]*/)?git log -1 --format=%H", lines[i])]
    if matches == [merge]:
        return True
    # Some selectors explicitly check out head and pass the event's base to the next step.
    if matches != [head] or end == len(lines):
        return False
    group = lines[end:]
    if "##[endgroup]" not in group:
        return False
    env = group[:group.index("##[endgroup]")]
    return "  PR_BASE: " + base in env and sum(line.startswith("  PR_BASE: ") for line in env) == 1


def integrated_run(run, pr, repo, merge, job, logs):
    refs = run.get("referenced_workflows")
    if not isinstance(refs, list):
        return False
    if refs:
        # GitHub records the immutable source revision of local reusable workflows.
        return all(ref.get("sha") == merge and ref.get("ref") == f"refs/pull/{pr['number']}/merge"
                   and ref.get("path", "").startswith(repo + "/.github/workflows/")
                   and ref["path"].endswith("@" + merge) for ref in refs)
    steps = job.get("steps") or []
    if (logs is None or len(steps) < 2 or steps[0].get("name") != "Set up job"
            or not re.fullmatch(r"Run actions/checkout@[a-f0-9]{40}", steps[1].get("name", ""))
            or any(s.get("conclusion") != "success" for s in steps[:2])):
        return False
    return checkout_proof(logs(job["id"]), merge, pr["head"]["sha"], pr["base"]["sha"])


def github_log(remote, job_id):
    """Capture output privately. The CLI must never print third-party logs to the terminal."""
    if type(job_id) is not int or job_id <= 0 or not re.fullmatch(r"[\w.-]+/[\w.-]+", remote):
        raise ValueError("Invalid CI job")
    result = subprocess.run(["gh", "api", "--hostname", "github.com", "--method", "GET",
                             f"repos/{remote}/actions/jobs/{job_id}/logs", "--allow-escape-sequences"],
                            capture_output=True, stdin=subprocess.DEVNULL, timeout=45)
    if result.returncode or len(result.stdout) > 16 * 1024 * 1024:
        raise ValueError("Checkout evidence unavailable")
    return result.stdout.decode("utf-8-sig", errors="replace")


def witnessed(run: dict, pr: dict, repo: str, file: str, head: str, base: str,
              freshness: str, epoch: tuple[str, int, datetime]) -> bool:
    title = WITNESS.fullmatch(run.get("display_title") or "")
    if freshness == "integrated":
        if (timestamp(run["created_at"]) < timestamp(pr["created_at"])
                or len(run.get("pull_requests") or []) != 1
                or run["pull_requests"][0].get("id") != pr["id"]
                or run["repository"]["id"] != pr["base"]["repo"]["id"]
                or run["head_repository"]["id"] != pr["head"]["repo"]["id"]):
            return False
    elif title is None:
        return False
    if (run.get("event") != "pull_request" or run.get("path", "").split("@", 1)[0] != f".github/workflows/{file}"
            or run.get("head_sha") != head or run.get("head_branch") != pr["head"]["ref"]
            or (run.get("head_repository") or {}).get("full_name", "").casefold() != pr["head"]["repo"]["full_name"].casefold()
            or (run.get("repository") or {}).get("full_name", "").casefold() != repo.casefold()):
        return False
    associations = run.get("pull_requests") or []
    if not any(
            p.get("number") == pr["number"]
            and all(p[side]["sha"] == commit and p[side]["ref"] == pr[side]["ref"]
                    and p[side]["repo"]["id"] == pr[side]["repo"]["id"]
                    for side, commit in (("head", head), ("base", base)))
            for p in associations):
        return False
    if freshness == "integrated":
        return True
    action, draft, number, witnessed_head, witnessed_base, target, event_at = title.groups()
    if (number, witnessed_head, witnessed_base, target) != (str(pr["number"]), head, base, pr["base"]["ref"]):
        return False
    try:
        occurred, created = timestamp(event_at), timestamp(run["created_at"])
    except ValueError:
        return False
    if occurred > created or occurred < timestamp(pr["created_at"]):
        return False
    if freshness == "head":
        return True
    transition, _, marked_at = epoch
    return (draft == "false" and occurred >= marked_at
            and (action == transition or (action == "synchronize" and created > marked_at)))


def approved_workflow(root: str, file: str, head: str, base: str, fetch: Fetch, *, integrated=False) -> bool:
    path = f"{root}/contents/.github/workflows/{file}"
    source = fetch(f"{path}?ref={base}")
    if source.get("type") != "file" or source.get("encoding") != "base64":
        return False
    definition = base64.b64decode(source["content"]).decode("utf-8")
    if not integrated and WORKFLOW_WITNESS not in definition.splitlines():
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
                epoch: tuple[str, int, datetime], fetch: Fetch, logs=None) -> tuple[list[str], list[str], dict[str, dict]]:
    failed, pending, accepted = [], [], {}
    root, head = f"repos/{repo}", pr["head"]["sha"]
    merge = None
    if any(item["freshness"] == "integrated" for item in spec):
        merge = integrated_tree(root, pr, fetch)
        if merge is None or tested_base != pr["base"]["sha"]:
            return [], ["current integrated tree unverified"], {}
    for item in spec:
        file = item["workflow"]
        native = item["freshness"] == "integrated"
        if not approved_workflow(root, file, head, tested_base, fetch, integrated=native):
            pending.append(f"{file} (changed workflow)" if native else
                           f"{file} (install the approved event witness on the target first)")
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
            if native and not integrated_run(run, pr, repo, merge, jobs[item["jobs"][0]][0], logs):
                pending.append(f"{file} (missing integrated checkout proof)")
                continue
            accepted[file] = {"id": run["id"], "attempt": run["run_attempt"], "jobs": accepted_jobs}
            if native:
                accepted[file]["merge"] = merge
    return failed, pending, accepted


class LandedPending(ValueError):
    """A matching push run exists and has not reached a conclusion."""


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
        if (type(run["id"]) is not int or run["id"] <= 0
                or type(run["run_attempt"]) is not int or run["run_attempt"] <= 0):
            raise ValueError("Invalid landed workflow identity " + name)
        if run["status"] in ("queued", "in_progress", "requested", "waiting", "pending") and run["conclusion"] is None:
            raise LandedPending("Landed workflow pending " + name)
        if run["status"] != "completed" or run["conclusion"] != "success":
            raise ValueError("Landed workflow unsuccessful " + name)
        return run["id"], run["run_attempt"]

    if any("additional_jobs" in item for item in spec):
        commit = get(f"commits/{head}?per_page=100")
        if commit["sha"] != head or len(commit["parents"]) != 1:
            raise ValueError("Expected one landed squash commit")
        spec = applicable(spec, commit["files"])
    rows, accepted, pending = inventory(), {}, []
    for item in spec:
        name = item["workflow"]
        try:
            run, attempt = latest(rows, name)
        except LandedPending:
            pending.append(name)
            continue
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
    if pending:
        raise LandedPending("Landed workflows pending " + ", ".join(pending))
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


def evidence(remote: str, pr: dict, config: dict, get: Fetch, *, logs=None) -> tuple[str, dict]:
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

    if any("additional_jobs" in item for item in spec):
        files = pages(get, f"pulls/{pr['number']}/files")
        if len(files) != pr["changed_files"]:
            return "incomplete changed file inventory", {}
        spec = applicable(spec, files)
    epoch = readiness(root, pr, fetch)
    if not epoch:
        return "ambiguous Ready event", {}
    failed, pending, runs = required_ci(remote, pr, base, spec, epoch, fetch, logs)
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
    if any("merge" in value for value in runs.values()):
        current = get(f"pulls/{pr['number']}")
        if (any(current[k] != pr[k] for k in ("id", "draft", "state", "mergeable", "merge_commit_sha", "updated_at"))
                or any(current[side][key] != pr[side][key] for side in ("head", "base") for key in ("sha", "ref"))):
            return "integrated revision changed", {}
    if readiness(root, pr, fetch) != epoch:
        return "Ready event changed", {}
    return "green", dict(ready_event=epoch[1], workflow_runs=runs)
