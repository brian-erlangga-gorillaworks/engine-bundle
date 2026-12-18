"""Linear progress for an explicitly approved Desk feature. Runs only on the dispatcher."""
from pathlib import Path
import time
import uuid

import gwstack_worker as worker

r = worker.r
require = worker.require
digest = worker.digest
held = worker.desk.ready.ticket.held

READ = """query Progress($id:String!) {
  issue(id:$id) {
    id identifier updatedAt archivedAt project { id } parent { identifier }
    state { name type } team { key states(first:100){nodes{id name type} pageInfo{hasNextPage}} }
    labels(first:100){nodes{id name} pageInfo{hasNextPage}}
    children(first:100){nodes{identifier} pageInfo{hasNextPage}}
    inverseRelations(first:100){nodes{type issue{identifier state{type}}} pageInfo{hasNextPage}}
  }
}"""
LABEL = """query Blocked($team:String!){
  issueLabels(first:100,filter:{name:{eq:"agent-blocked"},or:[{team:{key:{eq:$team}}},{team:{null:true}}]}) {
    nodes { id name } pageInfo { hasNextPage }
  }
}"""
UPDATE = """mutation Progress($id:String!, $input:IssueUpdateInput!) {
  issueUpdate(id:$id,input:$input){success issue{id identifier updatedAt}}
}"""
COMMENT = """mutation Reason($input:CommentCreateInput!) {
  commentCreate(input:$input){success comment{id}}
}"""
REASONS = {
    "uncommitted": "Uncommitted product changes remain. Inspect the checkout before retrying.",
    "build": "Implementation stopped before verification. Inspect the builder report.",
    "verification": "Verification or independent review could not finish. Inspect the latest evidence.",
    "budget": "Run or repair allowance exhausted. Review the remaining work and budget.",
    "hold": "Run held. Reconcile the worker state and approval before resuming.",
}
ACTIVE, REVIEW = "In Progress", "In Review"


def nodes(page):
    require(page["pageInfo"]["hasNextPage"] is False and isinstance(page["nodes"], list),
            "Incomplete Linear data.")
    return page["nodes"]


def labels(row):
    return {item["name"].strip().casefold(): item["id"] for item in nodes(row["labels"])}


def read_issue(query, project, team, key):
    row = query(READ, {"id": key})["issue"]
    require(row["identifier"] == key and key.startswith(team + "-")
            and row["project"]["id"] == project and row["team"]["key"] == team
            and not row["archivedAt"] and row["updatedAt"] and row["id"], "Linear scope changed.")
    for field in ("children", "labels", "inverseRelations"):
        nodes(row[field])
    nodes(row["team"]["states"])
    return row


def target(row, name):
    matches = [s["id"] for s in nodes(row["team"]["states"])
               if s["name"] == name and s["type"] == ("completed" if name == "Done" else "started")]
    require(len(matches) == 1, "Missing or ambiguous team workflow state.")
    return matches[0]


def check_blockers(row, group):
    for rel in nodes(row["inverseRelations"]):
        if rel["type"] == "blocks":
            blocker = rel["issue"]
            require(blocker["state"]["type"] == "completed" or blocker["identifier"] in group,
                    "Resolve external prerequisites before starting the batch.")


def preview(project, team, tasks, *, query=r.linear_api):
    """Read-only. Only the explicit map can select tickets. Include immediate parents for approval."""
    require(isinstance(tasks, dict) and tasks and all(k and isinstance(v, list) and v for k, v in tasks.items()),
            "Expected a mapping from local plan IDs to Linear issue lists.")
    keys = [k for group in tasks.values() for k in group]
    require(0 < len(keys) <= 25 and len(keys) == len(set(keys))
            and all(r.shadow.ISSUE.fullmatch(k) for k in keys), "Duplicate, invalid or excessive issue scope.")
    rows = {key: read_issue(query, project, team, key) for key in keys}
    dependencies = {}
    task_of = {k: t for t, group in tasks.items() for k in group}
    for group in tasks.values():
        for key in group:
            row = rows[key]
            require(not nodes(row["children"]) and row["state"]["name"] == "Todo"
                    and row["state"]["type"] == "unstarted", "Expected unclaimed Todo leaves.")
            check_blockers(row, keys)
            edges = sorted({rel["issue"]["identifier"] for rel in nodes(row["inverseRelations"])
                            if rel["type"] == "blocks" and rel["issue"]["identifier"] in task_of
                            and rel["issue"]["identifier"] not in group})
            if edges:
                dependencies[key] = edges
    pending = {k: {task_of[b] for item in v for b in dependencies.get(item, [])} for k, v in tasks.items()}
    while pending:
        ready = {k for k, deps in pending.items() if not deps}
        require(ready, "Resolve the ticket dependency cycle.")
        pending = {k: deps - ready for k, deps in pending.items() if k not in ready}
    rollup = {key: row["parent"]["identifier"] for key, row in rows.items() if row["parent"]}
    parents = sorted(set(rollup.values()))
    for key in parents:
        parent = rows[key] = read_issue(query, project, team, key)
        children = {item["identifier"] for item in nodes(parent["children"])}
        check_blockers(parent, ())
        require(children == {k for k in keys if (rows[k]["parent"] or {}).get("identifier") == key}
                and parent["state"]["name"] in ("Todo", ACTIVE) and "agent-ready" not in labels(parent),
                "Reconcile the full parent scope before enabling rollup.")
    for row in rows.values():
        require(not held(set(labels(row))), "Human or external hold on mapped work.")
        target(row, ACTIVE)
        target(row, REVIEW)
    tags = nodes(query(LABEL, {"team": team})["issueLabels"])
    require(len(tags) == 1 and tags[0]["name"] == "agent-blocked", "Confirm the existing blocked label.")
    return dict(project=project, team=team, tasks=tasks, parents=parents, rollup=rollup, blocked=tags[0]["id"],
                **({"dependencies": dependencies} if dependencies else {}),
                versions={key: [row["id"], row["updatedAt"]] for key, row in rows.items()})


def post_hold(query, ref, issue_id, body):
    """The Linear CommentCreateInput contract accepts custom UUID v4 IDs only."""
    require(str(uuid.UUID(ref)) == ref and uuid.UUID(ref).version == 4, "Expected a UUID v4 comment ID.")
    comment = query(COMMENT, {"input": dict(id=ref, issueId=issue_id, body=body)})["commentCreate"]
    require(comment["success"] is True and comment["comment"]["id"] == ref, "Unconfirmed hold reason.")


class Tracker:
    """Single writer under Desk's claim. A failed or uncertain write stops the stream."""
    def __init__(self, grant, current, journal, query=r.linear_api):
        worker.validate(grant, time.time())
        self.grant, self.current, self.query = grant, current, query
        policy = grant["linear_progress"]
        self.plan = plan = policy["plan"]
        self.project, self.team = plan["project"], plan["team"]
        require(policy["approved"] is True and policy["approval"].strip()
                and self.project == grant["execution"]["project"], "Missing Linear maintenance authority.")
        current()
        require(digest(preview(self.project, self.team, plan["tasks"], query=query)) == digest(plan),
                "Linear changed since approval.")
        self.versions = dict(plan["versions"])
        self.groups = {k: group for group in plan["tasks"].values() for k in group}
        self.path = Path(journal) / ("linear-" + grant["run"] + ".json")
        self.path.parent.mkdir(exist_ok=True, parents=True)
        with self.path.open("x", encoding="utf-8") as stream:
            stream.write("{}")
        self.seq, self.events, self.active, self.finished = 0, [], set(), set()
        self.closed = False
        self.head = self.start = grant["execution"]["head"]

    def read(self, key):
        row = read_issue(self.query, self.project, self.team, key)
        require(self.versions[key] == [row["id"], row["updatedAt"]] and not held(set(labels(row))),
                "Ticket changed or held. Reconcile before continuing.")
        deps = self.plan.get("dependencies", {}).get(key, [])
        check_blockers(row, list(self.groups.get(key, ())) + deps)
        if key in self.groups:
            require(not nodes(row["children"]) and (row["parent"] or {}).get("identifier")
                    == self.plan["rollup"].get(key), "Task hierarchy changed.")
        else:
            require({child["identifier"] for child in nodes(row["children"])}
                    == {c for c, parent in self.plan["rollup"].items() if parent == key},
                    "Parent scope changed.")
        return row

    def save(self, **extra):
        r.atomic_json(self.path, dict(run=self.grant["run"], grant=digest(self.grant),
                                      events=self.events, **extra))

    def write(self, row, name=None, reason=None):
        key = row["identifier"]
        changes = {}
        if name and name != row["state"]["name"]:
            changes["stateId"] = target(row, name)
        ready = labels(row).get("agent-ready")
        if ready:
            changes["removedLabelIds"] = [ready]
        if reason:
            changes["addedLabelIds"] = [self.plan["blocked"]]
        if not changes:
            return
        # An earlier write in this batch may have changed a dependency's state.
        # Recheck issue version, holds and active blockers immediately before writing.
        live = self.read(key)
        require(all(row[k] == live[k] for k in ("state", "labels", "parent", "children", "team")),
                "Linear changed during update.")
        self.current()
        self.save(pending=key, pending_stage="issue-update")
        result = self.query(UPDATE, dict(id=row["id"], input=changes))["issueUpdate"]
        require(result["success"] is True and result["issue"]["id"] == row["id"]
                and result["issue"]["identifier"] == key, "Unconfirmed Linear update.")
        self.versions[key] = [row["id"], result["issue"]["updatedAt"]]
        self.save(pending=key, pending_stage="issue-readback")
        after = read_issue(self.query, self.project, self.team, key)
        require(self.versions[key] == [after["id"], after["updatedAt"]]
                and after["state"]["name"] == (name or row["state"]["name"])
                and "agent-ready" not in labels(after)
                and set(labels(after)) == ((set(labels(row)) - {"agent-ready"}) |
                                           ({"agent-blocked"} if reason else set())), "Linear readback failed.")
        if reason:
            run = self.grant["run"]
            ref = str(uuid.uuid4())
            body = (f"Headless run `{run}` stopped at `{self.events[-1]['head']}`. "
                    + REASONS[reason] + " See the run evidence in Runner Desk.")
            self.current()
            self.save(pending=key, pending_stage="hold-comment", comment_id=ref)
            try:
                post_hold(self.query, ref, row["id"], body)
            except Exception as exc:
                # Keep the intent for reconciliation. Do not retry a possible write.
                self.save(pending=key, pending_stage="hold-comment", comment_id=ref,
                          error_type=type(exc).__name__, http_status=getattr(exc, "code", None)
                          if type(getattr(exc, "code", None)) is int else None)
                raise
            self.events[-1].setdefault("comments", {})[key] = ref
        self.events[-1]["writes"].append(key)
        self.save()

    def apply(self, event):
        self.current()
        require(not self.closed and event["grant"] == digest(self.grant) and event["seq"] == self.seq + 1
                and r.shadow.SHA.fullmatch(event["head"]), "Stale progress event.")
        stage, batch = event["stage"], set(event["tasks"])
        tasks = self.plan["tasks"]
        require(batch and batch <= tasks.keys() and stage in ("build", "review", "unit-build", "unit-review", "check", "held", "qa-ready")
                and (stage == "held" or not event.get("reason")),
                "Invalid progress event.")
        if stage in ("build", "unit-build"):
            verified = {k for task in self.finished for k in tasks[task]}
            require(all(set(self.plan.get("dependencies", {}).get(k, [])) <= verified
                        for t in batch for k in tasks[t]), "Prerequisites still need independent verification.")
        if stage == "unit-build":
            require(len(batch) == 1 and event["head"] == self.head and not batch & (self.active | self.finished),
                    "Invalid isolated claim.")
            self.active.update(batch)
        elif stage == "unit-review":
            require(len(batch) == 1 and batch <= self.active and event["head"] != self.head,
                    "Missing isolated revision.")
            self.finished.update(batch)
            self.active -= batch
        elif stage == "build":
            require((not self.active and event["head"] == self.head) or self.active == batch,
                    "Another batch is active or its revision changed.")
            if not self.active:
                self.start = self.head
            self.active = batch
        elif stage == "review":
            require(batch == self.active and event["head"] != self.start,
                    "Missing claimed implementation.")
            self.finished.update(batch)
            self.active = set()
        elif stage in ("check", "qa-ready"):
            require(not self.active and batch == self.finished == set(tasks) and event["head"] == self.head,
                    "Incomplete verification scope or changed revision.")
        else:
            require(batch == (self.active or self.finished) and event["reason"] in REASONS, "Invalid hold.")
        self.head = event["head"]
        self.seq += 1
        self.events.append(dict(seq=self.seq, stage=stage, head=event["head"], tasks=sorted(batch),
                                reason=event.get("reason", ""), writes=[]))
        keys = sorted(k for t in batch for k in tasks[t])
        rows = {key: self.read(key) for key in self.versions}
        if stage in ("check", "qa-ready"):
            require(all(row["state"]["name"] == REVIEW for row in rows.values()), "Review state changed.")
            self.closed = stage == "qa-ready"
            self.save(terminal=self.closed)
            return digest(event)
        for key in keys:
            if stage == "held":
                self.write(rows[key], reason=event["reason"])
            else:
                self.write(rows[key], ACTIVE if stage in ("build", "unit-build") else REVIEW)
        for parent in self.plan["parents"]:
            children = {c["identifier"] for c in nodes(rows[parent]["children"])}
            if stage != "held" and children.intersection(keys):
                statuses = [self.read(k)["state"]["name"] for k in children]
                self.write(rows[parent], REVIEW if all(s == REVIEW for s in statuses) else ACTIVE)
        self.closed = stage == "held"
        self.save(terminal=self.closed)
        return digest(event)


def finish(cfg, args, project, snapshot, plan, query, paused, save):
    """Optional autodeliver action. One confirmed issue transition per invocation."""
    rule = cfg["delivery"]
    mapping = rule["linear_completion"]
    team, project_id = rule["linear_team"], rule["linear_project_id"]
    settings = project.get("linear") or {}
    leaves, parents = mapping["issues"], mapping.get("parents", {})
    require(settings.get("team") == team and settings.get("project")
            and settings["project"] == rule["linear_project"] and project_id
            and isinstance(leaves, list) and 0 < len(leaves) <= 25 and len(set(leaves)) == len(leaves)
            and isinstance(parents, dict) and not set(leaves).intersection(parents)
            and all(r.shadow.ISSUE.fullmatch(k) and k.startswith(team+"-") for k in [*leaves, *parents])
            and all(isinstance(v, list) and v and set(v) <= set(leaves) for v in parents.values()),
            "Invalid completion scope.")
    if args.apply:
        require(rule["autonomous"] is True and rule["enabled"] is True and "move" in rule["allow"],
                "No completion authority.")
    head, feature = snapshot["head"], snapshot["feature"]
    if (snapshot["ci"] != "green" or plan["local"]["action"] != "up_to_date"
            or plan["local"]["head"] != snapshot["head"] or snapshot["feature"] != rule["feature"]
            or snapshot["repository"] != rule["repository"]):
        return None
    blocks = []
    qa = r.shadow._receipt(cfg["repo"], cfg["state_dir"], feature, head, blocks)
    if blocks or qa.get("risk") != "low":
        return None
    subjects = r.shadow.git(cfg["repo"], "log", "-100", "--format=%s", head)
    landed = r.shadow.tickets(subjects, r.shadow.links(cfg["repo"]), team)
    eligible = set(landed).intersection(qa["tickets"], leaves)
    for pr in snapshot["prs"]:
        eligible.difference_update(pr["tickets"])
        if set(pr["tickets"]).intersection(parents):
            return None
    rows = {k: read_issue(query, project_id, team, k) for k in [*leaves, *parents]}

    def safe(k):
        tags = set(labels(rows[k]))
        return (not held(tags) and not tags.intersection({"agent-ready", "high-risk", "prod-touch", "security"})
                and not r.delivery.owner_flow(rule, k)
                and all(edge["issue"]["state"]["type"] == "completed"
                        for edge in nodes(rows[k]["inverseRelations"]) if edge["type"] == "blocks"))

    for key in [*leaves, *parents]:
        row = rows[key]
        if row["state"]["name"] != REVIEW or row["state"]["type"] != "started" or not safe(key):
            continue
        children = {item["identifier"] for item in nodes(row["children"])}
        if key in parents:
            if (children != set(parents[key]) or not children <= eligible or any(
                    not safe(c) or rows[c]["state"]["type"] != "completed"
                    or (rows[c]["parent"] or {}).get("identifier") != key for c in children)):
                continue
        elif (children or key not in eligible or
              (row["parent"] and (row["parent"]["identifier"] not in parents
                                  or key not in parents[row["parent"]["identifier"]]
                                  or not safe(row["parent"]["identifier"])))):
            continue
        result = dict(action="move", ticket=key, target="Done", head=head, feature=feature,
                      repository=snapshot["repository"], status="preview")
        ci = project.get("ci") or {}
        if "landed_workflows" in ci:
            config = dict(project, ci={"required_workflows": ci["landed_workflows"]})
            result["landed_ci"] = r.shadow.pr_ci.landed_ci(
                snapshot["repository"], feature, head, config,
                lambda path: r.delivery.api(snapshot["repository"], path))
        if not args.apply:
            return result
        require(not paused(cfg) and r.delivery.context(cfg, args) == (project, snapshot["repository"], feature, head),
                "Delivery paused or changed.")
        latest = r.shadow.github(cfg["repo"], feature, team)
        require(latest["head"] == head and latest["ci"] == "green" and latest["prs"] == snapshot["prs"]
                and r.shadow._receipt(cfg["repo"], cfg["state_dir"], feature, head, blocks) == qa and not blocks,
                "Review or publication changed.")
        related = sorted(children)
        if row["parent"] and key in leaves:
            related.append(row["parent"]["identifier"])
        for k in [*related, key]:
            require(read_issue(query, project_id, team, k) == rows[k], "Linear changed during completion.")
        r.delivery.check_ref(snapshot["repository"], feature, head)
        require(not paused(cfg), "Delivery paused.")
        journal = Path(cfg["state_dir"]) / "last-delivery.json"
        save(journal, dict(result, status="unconfirmed", at=r.gwstack.now()))
        reply = query(UPDATE, dict(id=row["id"], input={"stateId": target(row, "Done")}))["issueUpdate"]
        require(reply["success"] is True and reply["issue"]["id"] == row["id"]
                and read_issue(query, project_id, team, key)["state"]["name"] == "Done",
                "Unconfirmed completion.")
        result.update(status="confirmed", at=r.gwstack.now())
        save(journal, result)
        return result
    return None


if __name__ == "__main__":
    import argparse
    import json
    parser = argparse.ArgumentParser(description="Preview the Desk issue mapping. Read-only.")
    parser.add_argument("--project", required=True, help="Linear project ID")
    parser.add_argument("--team", required=True)
    parser.add_argument("--map", type=Path, required=True, help="JSON task to issue map")
    options = parser.parse_args()
    mapping = json.loads(options.map.read_text(encoding="utf-8-sig"))
    print(json.dumps(preview(options.project, options.team, mapping), indent=2))
