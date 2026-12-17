"""Plan the full operator queue without granting authority or issuing any writes."""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
import re

import gwstack_progress as progress
import gwstack_queue as queue

r = progress.r
require = progress.require

# This query discovers new work. It cannot select workers or change the allowed list.
OPEN = """query ProjectPlanning($scope:IssueFilter!, $after:String) {
  issues(first:100, after:$after, filter:$scope) {
    nodes { id identifier updatedAt project { id } state { type } }
    pageInfo { hasNextPage endCursor }
  }
}"""


def planning_delta(rows, project, query, *, missing=()):
    """Observe the project independently of the local plan, including after the last pickup."""
    require(isinstance(project, str) and project.strip(), "Identify the project for planning.")
    scope = {"project": {"id": {"eq": project}},
             "state": {"type": {"nin": ["completed", "canceled", "duplicate"]}}}
    cursor, cursors, seen, live = None, set(), set(), {}
    while True:
        page = query(OPEN, {"scope": scope, "after": cursor})["issues"]
        info = page["pageInfo"]
        require(type(info["hasNextPage"]) is bool and isinstance(page["nodes"], list),
                "Incomplete project inventory.")
        for item in page["nodes"]:
            key, uid = item["identifier"], item["id"]
            state, version = item["state"]["type"], item["updatedAt"]
            require(item["project"]["id"] == project and r.shadow.ISSUE.fullmatch(key)
                    and key not in live and isinstance(uid, str) and uid and uid not in seen
                    and isinstance(version, str) and version and state in ("triage", "backlog", "unstarted", "started"),
                    "Project inventory changed or incomplete. Refresh before planning.")
            seen.add(uid)
            live[key] = [uid, version, state]
        if not info["hasNextPage"]:
            break
        cursor = info["endCursor"]
        require(page["nodes"] and isinstance(cursor, str) and cursor and cursor not in cursors,
                "Incomplete project cursor.")
        cursors.add(cursor)
    known = defaultdict(list)
    for row in rows:
        if row["tracker_id"]:
            known[row["tracker_id"]].append(row["state"])
    closed = {"done", "cancelled"}
    changes = dict(
        outside_plan=sorted(live.keys() - known.keys()),
        reopened=sorted(k for k in live.keys() & known.keys() if set(known[k]) <= closed),
        ambiguous=sorted(k for k in live.keys() & known.keys() if len(known[k]) > 1),
        no_longer_open=sorted(k for k in known.keys() - live.keys() if set(known[k]) - closed - {"parked"}),
        missing_checks=sorted(set(missing)))
    # Only changed issues matter for planner deduplication. Unrelated tracker churn
    # must not cause a fresh model request for the same unresolved decision.
    affected = sorted({k for group in changes.values() for k in group})
    token = progress.digest([project, changes, [(k, live.get(k)) for k in affected]]) if affected else None
    return dict(read_only=True, dispatch=False, open_count=len(live), changes=changes,
                reconcile=bool(affected), event=token)


def _order(groups, deps):
    """Keep siblings together, with earlier windows required to land first."""
    pending = {k: set(v) for k, v in deps.items()}
    while pending:
        free = [k for k, v in pending.items() if not v]
        require(free, "Resolve dependency cycle in the full plan.")
        for k in free:
            del pending[k]
        for remaining in pending.values():
            remaining.difference_update(free)
    # Coalesce the predecessor closure when sibling groups depend on each
    # other. Leaf-level cycles have already been rejected.
    owner = {k: g for g in groups for k in groups[g]}
    needs = {g: {owner[d] for k in group for d in deps[k]} - {g} for g, group in groups.items()}
    pending = set(groups)
    windows = []
    while pending:
        chosen = set()
        for g in groups:
            if g not in pending or g in chosen:
                continue
            closure, visit = set(), [g]
            while visit:
                key = visit.pop()
                if key in pending and key not in closure:
                    closure.add(key)
                    visit.extend(needs[key])
            if sum(len(groups[i]) for i in closure | chosen) <= 25:
                chosen.update(closure)
        require(chosen, "A complete dependent sibling group exceeds the tracker window.")
        windows.append([k for k in deps if owner[k] in chosen])
        pending -= chosen
    return windows


def _available(groups, deps, errors, bindings, checks):
    """Only unblocked, disjoint roots can run on this base. Preserve parent boundaries."""
    waiting, chosen, paths, labels = {}, [], [], set()
    for parent, group in groups.items():
        reason = set()
        for issue in group:
            if issue in errors:
                reason.add(issue)
            reason.update(deps[issue])
        if parent in errors:
            reason.add(parent)
        if reason:
            for issue in group:
                waiting[issue] = sorted(reason)
            continue
        owned, used = [], set()
        for issue in group:
            row = bindings[issue]
            writes = queue._paths(row["touches"])
            checks_for_issue = set(checks[row["id"]])
            if ((paths + owned and queue._overlap(paths + owned, writes)) or
                    (labels | used).intersection(checks_for_issue)):
                break
            owned.extend(writes)
            used.update(checks_for_issue)
        else:
            if len(chosen) + len(group) <= 25:
                paths.extend(owned)
                labels.update(used)
                chosen.extend(group)
                continue
        for issue in group:
            waiting[issue] = ["separate_window"]
    return chosen, waiting


def _capacity(repo, options, proposed, *, preview_done=()):
    """Run the worker scheduler on only the eligible roots, before the tracker binds a plan."""
    projection = {"preview_done": preview_done} if preview_done else {}
    preview = queue.decide(repo, local_plan=True, preview=True, rolling=True, ticket_checks=proposed,
                           **projection)
    require(preview.get("action") == "preview" and not preview.get("error"),
            "Reconcile the local queue before assigning a delivery window.")
    keys = [item["id"] for item in preview["candidates"]]
    require(len(keys) == len(set(keys)) and set(keys) <= proposed.keys(),
            "Local worker returned an unexpected assignment.")
    limit = r.parallel.width_for(dict(options, ticket_checks=proposed))
    return set(keys[:limit])


def inspect_plan(text, *, scope, checks, claims, contracts, project, team, query, owner_flow=(), rolling=False,
                 capacity=None):
    """Read all pending leaves, local prerequisites and parents before offering any window.

    A window is tracker scope, never permission to start all its members at once.
    Recompute from the newly published plan and live tracker after each landing.
    """
    require(isinstance(team, str) and team and isinstance(project, str) and project,
            "Pin the Linear team and project.")
    all_rows = queue._index(r.gwstack.plan_tickets(text, strict=True, include_tracker=True))
    pending = {key: t for key, t in all_rows.items() if t["state"] in ("todo", "ready")}
    keys = [t["tracker_id"] for t in pending.values()]
    require(keys and isinstance(scope, list) and len(scope) == len(set(scope))
            and set(keys) == set(scope), "The full queue must name every pending issue exactly once.")
    bindings = r.gwstack.plan_bindings(text, keys)
    require(isinstance(checks, dict) and all(k.startswith(team + "-") for k in keys),
            "Reconcile the full plan against the correct team.")
    errors = defaultdict(set)
    deps = {k: set() for k in keys}
    rows = {}

    def read(key):
        if key not in rows:
            require(r.shadow.ISSUE.fullmatch(key) and key.startswith(team + "-"), "Unrelated tracker key.")
            rows[key] = progress.read_issue(query, project, team, key)
        return rows[key]

    def inspect(key, row):
        labels = set(progress.labels(row))
        if progress.held(labels) or labels.intersection({"high-risk", "prod-touch", "security"}):
            errors[key].add("hold")
        if key in owner_flow:
            errors[key].add("owner_review")
        if row["assignee"] is not None:
            errors[key].add("assigned")
        for name in (progress.ACTIVE, progress.REVIEW, "Done"):
            progress.target(row, name)
        for rel in progress.nodes(row["inverseRelations"]):
            if rel["type"] != "blocks":
                continue
            block = rel["issue"]["identifier"]
            if block in bindings and key in bindings:
                deps[key].add(block)
            elif rel["issue"]["state"]["type"] != "completed":
                errors[key].add("external:" + block)

    groups = defaultdict(list)
    active = [t for t in all_rows.values() if t["state"] in ("in_progress", "in_review")]
    skeleton = {t["tracker_id"] for t in all_rows.values() if t["milestone"] == 0
                and t["state"] not in ("done", "cancelled")}
    for key, local in bindings.items():
        ident = local["id"]
        paths = local["touches"]
        labels = checks.get(ident)
        if (not isinstance(labels, list) or not labels
                or not all(isinstance(c, str) and contracts.get(c) == ident for c in labels)
                or len(set(labels)) != len(labels)):
            errors[key].add("acceptance_mapping")
            labels = []
        if (not queue._paths(paths) or any(p.strip().strip(chr(96)).replace("\\", "/").startswith(".")
                                         or re.search(r"[*?\[\]{}:]", p) for p in paths)):
            errors[key].add("worker_path")
        if any(queue._overlap(queue._paths(paths), queue._paths(t["touches"])) for t in active):
            errors[key].add("active_path")
        if any(r.owners.conflicts(claim, ident, paths, labels) for claim in claims):
            errors[key].add("reserved")
        for prior in local["blocked_by"]:
            previous = all_rows.get(prior)
            if prior in pending:
                deps[key].add(previous["tracker_id"])
            elif not previous or previous["state"] != "done" or not previous["tracker_id"]:
                errors[key].add("local:" + prior)
            else:
                prior_key = previous["tracker_id"]
                require(r.gwstack.plan_bindings(text, [prior_key])[prior_key]["id"] == prior,
                        "Ambiguous completed prerequisite.")
                closed = read(prior_key)
                if closed["state"]["type"] != "completed" or progress.held(set(progress.labels(closed))):
                    errors[key].add("local:" + prior)
        if local["milestone"] != 0:
            if skeleton - bindings.keys():
                errors[key].add("milestone_zero")
            deps[key].update(skeleton & bindings.keys())
        row = read(key)
        if (progress.nodes(row["children"]) or row["state"]["type"] != "unstarted"
                or row["state"]["name"] != "Todo"):
            errors[key].add("not_todo_leaf")
        inspect(key, row)
        parent = (row["parent"] or {}).get("identifier")
        groups[parent or key].append(key)

    for key, group in groups.items():
        if key in bindings:
            require(group == [key] and not rows[key]["parent"], "A planned leaf cannot be a parent.")
            continue
        parent = read(key)
        inspect(key, parent)
        if ({item["identifier"] for item in progress.nodes(parent["children"])} != set(group)
                or parent["state"]["name"] not in ("Todo", progress.ACTIVE)
                or "agent-ready" in progress.labels(parent)):
            errors[key].add("parent_scope")
    require(len({row["id"] for row in rows.values()}) == len(rows), "Conflicting tracker identities.")
    windows = _order(groups, deps)
    data = dict(read_only=True, count=len(keys), window_sizes=[len(w) for w in windows],
                leaf_holds=len(errors.keys() & bindings.keys()), parent_holds=len(errors.keys() - bindings.keys()),
                holds={k: sorted(v) for k, v in errors.items()}, next=None)
    if rolling:
        first, waiting = _available(groups, deps, errors, bindings, checks)
        if first and capacity is not None:
            proposed = {bindings[k]["id"]: checks[bindings[k]["id"]] for k in first}
            admitted = capacity(proposed)
            require(isinstance(admitted, set) and admitted <= proposed.keys(),
                    "Local worker capacity is inconsistent with the tracker.")
            selected = set(first)
            for group in groups.values():
                if selected.intersection(group) and not all(bindings[k]["id"] in admitted for k in group):
                    selected.difference_update(group)
                    for key in group:
                        waiting[key] = ["worker_capacity"]
            first = [k for k in first if k in selected]
        data.update(deferred=waiting, complete=False)
        if not first:
            return data
    elif errors:
        return data
    else:
        first = windows[0]
    # Reuse the real preview including write-target discovery, enforcing the
    # ordinary 25-leaf cap. Never infer an approval for the resulting plan.
    tasks = {bindings[k]["id"]: [k] for k in first}
    expected = {k: sorted(deps[k]) for k in first if deps[k]}
    plan = progress.preview(project, team, tasks, query=query, order=expected)
    require(plan.get("dependencies", {}) == expected, "Tracker prerequisites changed during preview.")
    require(all(v == [rows[k]["id"], rows[k]["updatedAt"]] for k, v in plan["versions"].items()),
            "Tracker changed during full preview.")
    data["next"] = dict(plan=plan, remaining=len(keys) - len(first))
    return data


def reservations(repo, policy):
    # A filtered or independently cloned checkout has a different .git ledger.
    # Union in the live reservations from the operator's linked worktrees.
    authority = policy.get("ownership_repo", repo)
    if authority != repo:
        require(r.shadow.origin(authority) == policy["repository"]
                and r.gwstack.load_config(authority)["branch"]["feature"] == policy["feature"],
                "Ownership source must match the approved repository and feature.")
    return r.owners.load(repo) + (r.owners.load(authority) if authority != repo else [])


def from_checkout(cfg, head, query, *, rolling=False, reviewed=()):
    """Only an externally scoped operator may request a complete tracker projection."""
    return _checkout(cfg, head, query, rolling=rolling, reviewed=reviewed)


def _checkout(cfg, head, query, *, rolling, reviewed=(), settled=()):
    policy = cfg["delivery"]
    repo = cfg["repo"]
    settings = r.gwstack.load_config(repo)["linear"]
    require(not cfg.get("desk") and r.shadow.SHA.fullmatch(head)
            and settings["team"] == policy["linear_team"]
            and settings["project"] and settings["project"] == policy["linear_project"]
            and policy["repository"] == r.shadow.origin(repo), "Confirm operator and Linear bindings.")
    r.ship.pin(cfg, policy["feature"], head)

    def committed(path):
        return r.shadow.git(repo, "--no-replace-objects", "show", head + ":.engine/" + path).lstrip("\ufeff")

    golden = r.gwstack.load_yaml(committed("golden/golden.yaml"))
    import gwstack_coverage
    plan = committed("plan.md")
    rows = r.gwstack.plan_tickets(plan, strict=True, include_tracker=True)
    scope = policy["tickets"]
    done = []
    if settled:
        pending = [row["tracker_id"] for row in rows if row["state"] in ("todo", "ready")]
        require(len(pending) == len(scope) == len(set(scope)) and set(pending) == set(scope)
                and len(settled) == len(set(settled)) and set(settled) <= set(scope),
                "Reconcile the full approved queue against the landed plan.")
        original = r.gwstack.plan_bindings(plan, scope)
        done = [original[issue]["id"] for issue in settled]
        plan = r.parallel.marked_plan(plan, done)
        rows = r.gwstack.plan_tickets(plan, strict=True, include_tracker=True)
        scope = [key for key in scope if key not in settled]
    checks = cfg["codex"].get("ticket_checks", {})
    host = gwstack_coverage.host_tickets(rows, golden, {"host_only_checks": policy.get("host_only_checks", {})})
    require(not host.intersection(checks), "Move host-only bindings out of the worker profile.")
    inventory = gwstack_coverage.inventory(rows, {**checks, **policy.get("host_only_checks", {})}, golden)
    protected = set(policy.get("flow_issues", [])) | {inventory[key]["issue"] for key in host}
    bound = {key: item["mapped"] for key, item in inventory.items()}
    contracts = {label: key for key, item in inventory.items() for label in item["declared"]}
    claims = reservations(repo, policy)
    r.delivery.owner_flow(policy, "")  # Validate the entire external list, even on a held plan.
    if settled and not scope:
        report = dict(next=None, holds={}, deferred={})
    else:
        def capacity(proposed):
            options = {"preview_done": done} if done else {}
            return _capacity(repo, cfg["codex"], proposed, **options)
        report = inspect_plan(plan, scope=scope, checks=bound, claims=[*claims, *reviewed],
                              contracts=contracts, project=policy["linear_project_id"],
                              team=settings["team"], query=query, owner_flow=protected,
                              rolling=rolling, capacity=capacity)
    missing = [item["issue"] for item in inventory.values() if not item["mapped"]]
    delta = planning_delta(rows, policy["linear_project_id"], query, missing=missing)
    r.ship.pin(cfg, policy["feature"], head)
    require(reservations(repo, policy) == claims, "Ownership changed during planning.")
    if settled:
        # Keep this result structurally separate from an executable tracker
        # offer. Rebuild that offer only after fresh authorization at this SHA.
        selected = (report["next"] or {}).get("plan", {})
        tasks = selected.get("tasks", {}) if not delta["reconcile"] else {}
        if tasks:
            validate_parents(policy["linear_completion"], selected)
        work = {key: dict(issue=issues[0], paths=sorted(original[issues[0]]["touches"]),
                          checks=bound[key]) for key, issues in tasks.items()}
        return dict(read_only=True, dispatch=False, head=head, planning=delta,
                    remaining=scope, settled=sorted(settled), holds=report["holds"],
                    deferred=report["deferred"], candidates=work, host_only=sorted(host),
                    versions=selected.get("versions", {}) if work else {})
    return dict(report, head=head, planning=delta,
                coverage=dict(total=len(inventory), mapped=len(inventory)-len(missing), host_only=sorted(host),
                                               missing=missing, prepare="coverage-plan" if missing else None))



def validate_parents(completion, plan):
    """A proposal must retain the exact approved parent of every selected leaf."""
    chosen = {issue for group in plan["tasks"].values() for issue in group}
    parents = {k: [] for k in plan["parents"]}
    for child, parent in plan["rollup"].items():
        parents[parent].append(child)
    approved = completion.get("parents", {})
    for parent in set(approved) | set(parents):
        children = approved.get(parent, [])
        if parent in parents or set(children).intersection(chosen):
            require(parent in parents and sorted(parents[parent]) == sorted(children),
                    "Changed parent completion authority.")
    return parents


def window_config(cfg, report):
    """Derive a narrower operator profile. The full queue remains the source of authority."""
    rule = cfg["delivery"]
    scope = rule["tickets"]
    plan = report["next"]["plan"]
    tasks = plan["tasks"]
    chosen = [group[0] for group in tasks.values() if len(group) == 1]
    waiting = report["deferred"]
    require(report["count"] == len(scope) == len(set(scope))
            and 0 < len(chosen) == len(tasks) == len(set(chosen)) <= 25
            and not set(chosen).intersection(waiting)
            and set(chosen).union(waiting) == set(scope)
            and not set(chosen).intersection(report["holds"])
            and rule["linear_project_id"] == plan["project"] and rule["linear_team"] == plan["team"]
            and not plan.get("dependencies"), "Recheck the complete operator scope.")
    # Consent to the whole queue must name every permitted leaf. No widening a
    # smaller grant and no parent completion inferred from a partially mapped family.
    completion = rule.get("linear_completion")
    require(isinstance(completion, dict) and sorted(completion["issues"]) == sorted(scope),
            "Missing full queue completion authority.")
    parents = validate_parents(completion, plan)
    require(not set(parents).intersection(report["holds"]), "Reconcile parent before pickup.")
    narrowed = deepcopy(cfg)
    selected = narrowed["delivery"]
    selected.update(tickets=chosen, linear_completion=dict(issues=chosen, parents=parents))
    opts = narrowed["codex"]
    opts["ticket_checks"] = {key: opts["ticket_checks"][key] for key in tasks}
    if opts.get("portable_ticket_checks"):
        opts["portable_ticket_checks"] = sorted({label for checks in opts["ticket_checks"].values()
                                                for label in checks if label in opts["portable_ticket_checks"]})
    return narrowed


def preflight(cfg, query, *, reviewed=()):
    """Read the entire queue, then run the normal delivery gate on a fresh conflict-free window."""
    policy = cfg["delivery"]
    require(not cfg.get("desk") and policy.get("publish_tickets") is True
            and policy.get("rolling_delivery") is True and cfg["provider"] == "codex"
            and "push" not in policy.get("allow", []), "Rolling delivery is operator-only.")
    branch, head = r.ship.feature(cfg, policy["feature"])
    queue_report = from_checkout(cfg, head, query, rolling=True, reviewed=reviewed)
    result = dict(status="held", read_only=True, head=head, queue=queue_report, holds=[])
    if not queue_report["next"]:
        return dict(result, holds=["no_eligible_work"])
    selected = window_config(cfg, queue_report)
    checks = r.delivery.delivery_preflight(selected, r.paused)
    result.update(holds=checks["holds"], delivery=checks)
    require(checks.get("local_head") == head == checks.get("remote_head")
            and checks.get("feature") == branch, "Reconcile the feature tip before dispatch.")
    expected = {group[0]: key for key, group in queue_report["next"]["plan"]["tasks"].items()}
    if checks.get("plan_ids") != expected:
        result["holds"].append("assignment_drift")
    if not result["holds"]:
        result["status"] = "window_checked"
    return result
