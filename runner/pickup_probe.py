"""One exact issue, one fixed offline check. Linear access stays with the connector."""
import argparse
import json
import os
from pathlib import Path
import re
import socket
import sys
import uuid

import trigger_pilot as pilot


def pickup(folder, scope, issue):
    # An issue UUID pins this pilot even if an identifier is reused in another project.
    if (not issue or any(issue.get(field) != value for field, value in scope.items())
            or not re.fullmatch(r"[A-Z][0-9A-Z]*-\d+", issue["id"])):
        raise ValueError("Unexpected issue or project")
    eligible = (issue.get("labels") == ["agent-ready"] and issue.get("statusType") == "unstarted"
                and issue.get("status") == "Todo"
                and all(k in issue and issue[k] is None for k in ("assigneeId", "delegateId", "archivedAt")))
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / (str(uuid.UUID(issue["uuid"])) + ".sqlite3")
    pilot.initialize(path)
    with pilot.transaction(path) as db:
        # Pin generation 1 across relabels and process restarts for this single-use probe.
        db.execute("""INSERT INTO tracker VALUES(?,?,1)
                    ON CONFLICT(issue) DO UPDATE SET state=excluded.state""",
                   (issue["id"], "ready" if eligible else "blocked"))
        if eligible:
            pilot.enqueue(db, "linear-connector", issue["id"])
    result = pilot.tick(path) if eligible else None
    return dict(issue=issue["id"], host=socket.gethostname(), eligible=eligible,
                executed=result is not None, report=result, jobs=pilot.jobs(path))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--issue", required=True)
    parser.add_argument("--uuid", required=True)
    parser.add_argument("--team", required=True)
    parser.add_argument("--project", required=True)
    args = parser.parse_args()
    target = dict(id=args.issue, uuid=args.uuid, teamId=args.team, projectId=args.project)
    print(json.dumps(pickup(args.state, target, json.load(sys.stdin))))
