"""Read-only timing evidence for one Actions run including all attempts. Never a merge gate."""
import argparse
from datetime import datetime
import json
import re
import subprocess
from urllib.parse import quote


def span(start, end):
    if not start or not end:
        return None
    a, b = (datetime.fromisoformat(x.replace("Z", "+00:00")) for x in (start, end))
    if not a.tzinfo or not b.tzinfo or a > b:
        raise ValueError("Inconsistent interval")
    return (b-a).total_seconds()


def report(get, run_id):
    url = f"actions/runs/{run_id}"
    run = get(url)
    if run["id"] != run_id or run["status"] != "completed" or run["run_attempt"] < 1:
        raise ValueError("Wait for a complete run")
    out = dict(run=run_id, head=run["head_sha"], event=run["event"], attempts=[])
    for n in range(1, run["run_attempt"]+1):
        path = f"{url}/attempts/{n}"
        attempt = get(path)
        batch = get(path + "/jobs?per_page=100")
        if (attempt["run_attempt"] != n or attempt["id"] != run_id or attempt["status"] != "completed"
                or attempt["head_sha"] != out["head"] or batch["total_count"] != len(batch["jobs"])):
            raise ValueError("Partial or mismatched attempt")
        jobs = []
        for job in batch["jobs"]:
            if job["run_id"] != run_id or job["head_sha"] != out["head"] or job["status"] != "completed":
                raise ValueError("Unconfirmed job")
            jobs.append(dict(name=job["name"], conclusion=job["conclusion"],
                             waiting=span(job.get("created_at"), job["started_at"]),
                             running=span(job["started_at"], job["completed_at"]),
                             steps=[dict(name=s["name"], result=s["conclusion"],
                                         seconds=span(s.get("started_at"), s.get("completed_at")))
                                    for s in job["steps"]]))
        out["attempts"].append(dict(number=n, conclusion=attempt["conclusion"], jobs=jobs))
    if get(url)["run_attempt"] != run["run_attempt"]:
        raise ValueError("New attempt during collection")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository")
    parser.add_argument("run_id", type=int)
    args = parser.parse_args()
    if not re.fullmatch(r"[\w-]+/[\w][\w.-]*", args.repository) or args.run_id <= 0:
        parser.error("Expected owner/repo and a positive run ID")

    def read(path):
        return json.loads(subprocess.check_output(
            ["gh", "api", "--hostname", "github.com", "--method", "GET",
             f"repos/{quote(args.repository)}/{path}"], timeout=30))

    print(json.dumps(report(read, args.run_id), indent=2))
