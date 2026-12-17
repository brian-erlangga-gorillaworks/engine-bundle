"""Event-driven policy for a trusted, approved feature session. No credential or network access."""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from graphlib import TopologicalSorter

import gwstack_queue as queue
import gwstack_ownership as owners
import gwstack_review as review
import gwstack_ticket as ticket

READY = "agent-ready"
HUMAN = {"agent-blocked", "needs-human-review"}
EVENTS = {"ticket", "completion", "verification", "finding", "pr_change", "unblock", "pickup", "timer"}
BOUND = ("run", "repository", "feature", "team", "project", "scope")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def approved_targets(grant, live, now):
    """Validate a grant from outside the checkout and a complete, connector-owned view."""
    require(grant.get("approved") is True and grant.get("active") is True
            and ticket.text(grant.get("approval_ref")), "no active approved run")
    require(all(ticket.text(grant.get(k)) and grant[k] == live.get(k) for k in BOUND)
            and grant["feature"] not in ("main", "master", "production"), "wrong feature or scope")
    require(live.get("complete") is True and live.get("run_active") is True
            and type(live.get("read_at")) in (int, float) and 0 <= now - live["read_at"] <= 60
            and re.fullmatch("[a-f0-9]{40}", live["head"]), "stale, paused or incomplete snapshot")
    goals = grant["criteria"]
    require(isinstance(goals, dict) and goals and ticket.digest(goals) == grant["scope"],
            "criteria changed since approval")
    for key, goal in goals.items():
        require(ticket.text(key) and all(ticket.text(goal[k]) for k in ("spec", "goal", "proof"))
                and ticket.strings(goal["depends"]) and set(goal["depends"]) <= goals.keys()
                and ticket.strings(goal["paths"]) and queue._paths(goal["paths"])
                and type(goal["critical"]) is bool, "incomplete criterion or unknown dependency")
    return list(TopologicalSorter({k: v["depends"] for k, v in goals.items()}).static_order())


def resolved(item, hold, critical, head, scope):
    """Never infer manual intervention from a green check, a vote or a missing label."""
    receipt = item.get("resolution") or {}
    pr = item["pr"] or {}
    revision = pr.get("head", head)
    if not (receipt.get("verified_human") is True and ticket.text(receipt.get("ref"))
            and receipt.get("hold") == hold and receipt.get("revision") == revision
            and receipt.get("scope") == scope and receipt.get("issue") == item["id"]
            and receipt.get("readded_ready") is True and receipt.get("removed_hold") is True):
        return False
    if critical:
        return (pr.get("human_merged") is True and pr.get("merged_head") == revision
                and pr.get("landed_at_head") == head and ticket.text(pr.get("merge_ref")))
    if pr:
        return pr.get("approved_head") == revision and pr.get("base_current") is True
    return True


def reconcile(grant, live, event, *, claim=None, now=time.time, repo=None):
    """Return conditional, idempotent effects. Apply only through the approved connector session."""
    require(event in EVENTS and (event == "pickup") == bool(claim), "invalid event or pickup")
    stamp = now()
    order = approved_targets(grant, live, stamp)
    reservations = owners.load(repo) if repo else []
    if event == "timer":
        last, idle = live["last_check"], live["idle_checks"]
        require(type(last) in (float, int) and stamp - last >= 300 and type(idle) is int and 0 <= idle < 3,
                "catch-up interval or idle limit reached")
    goals, head = grant["criteria"], live["head"]
    items, seen, active = {}, set(), []
    changes, waits, proven = [], [], set()
    for row in live["issues"]:
        require(ticket.text(row["id"]) and row["id"] not in seen, "duplicate issue identity")
        seen.add(row["id"])
        if row["state"] in ("in_progress", "in_review"):
            active.append((row["id"], queue._paths(row["touches"])))
        if row["criterion"] not in goals:
            continue
        require(ticket.strings(row["labels"]) and ticket.text(row["version"]) and ticket.text(row["url"])
                and row["state"] in ("todo", "in_progress", "in_review", "done", "cancelled")
                and row["history_complete"] is True, "incomplete tracker or hold history")
        items.setdefault(row["criterion"], []).append(row)
    require(not claim or claim in seen, "unknown claim")
    facts = live["proof"]
    def result(key):
        fact = facts.get(key, {})
        if fact.get("head") != head or not ticket.text(fact.get("link")):
            return "unknown"
        if fact.get("result") == "pass":
            return "pass" if fact.get("independent") is True else "unknown"
        return "gap" if fact.get("result") in ("missing", "fail") else "unknown"

    for key in order:
        goal, rows, outcome = goals[key], items.get(key, []), result(key)
        links = dict(spec=goal["spec"], evidence=facts.get(key, {}).get("link"))
        if not rows and any(owners.conflicts(c, key, goal["paths"]) for c in reservations):
            waits.append(dict(criterion=key, reason="reserved for hill-climb integration", plan=True))
            continue
        if not rows:
            if outcome == "pass":
                proven.add(key)
            if outcome == "gap" and live["dedup_checked"].get(key) is True:
                changes.append(dict(action="create", criterion=key, goal=goal, links=links,
                                    dedup=ticket.digest([grant["run"], key])))
            elif outcome != "pass":
                waits.append(dict(criterion=key, reason="verify coverage and match existing work", plan=True))
            continue
        for row in rows:
            uid, pr = row["id"], row["pr"] or {}
            tags = {v.strip().casefold() for v in row["labels"]}
            ref = dict(criterion=key, issue=uid, version=row["version"],
                       links=dict(links, issue=row["url"], pr=pr.get("url")))
            def emit(action, **fields):
                changes.append(dict(ref, action=action, **fields))

            def wait(reason, *, plan=False, human=None):
                waits.append(dict(ref, reason=reason, plan=plan))
                if READY in tags:
                    emit("remove_ready", reason=reason)
                if human and not tags.intersection(HUMAN):
                    emit("hold", label=human, reason=reason)

            if len(rows) != 1 or row["scope"] != grant["scope"]:
                wait("duplicate mapping or scope drift", plan=True)
                continue
            if ticket.held(tags):
                wait("existing hold requires resolution")
                continue
            if any(owners.conflicts(c, uid, row["touches"]) for c in reservations):
                wait("reserved for hill-climb integration")
                continue
            if row["state"] == "cancelled":
                wait("cancelled work requires reconciliation", plan=outcome != "pass")
                continue
            if pr:
                require(ticket.text(pr.get("url")) and re.fullmatch("[a-f0-9]{40}", pr["head"])
                        and ticket.strings(pr["files"]) and pr["files"] and type(pr["critical"]) is bool,
                        "incomplete PR")
            critical = bool(pr) and (goal["critical"] or pr["critical"]
                                     or review.critical(pr["files"], {}))
            hold = row["last_human_hold"]
            if hold is not None and row["hold_requires_merge"] is True:
                critical = True
            if hold is not None:
                if not ticket.text(hold) or not resolved(row, hold, critical, head, grant["scope"]):
                    wait("verify developer resolution and readiness on this revision",
                         human="needs-human-review" if pr else "agent-blocked")
                    continue
            elif critical or (pr and (pr.get("review_required") is True or
                                       pr.get("approved_head") not in (None, pr["head"]))):
                wait("human merge required" if critical else "human review required on current revision",
                     human="needs-human-review")
                continue
            if row["decision"] is not None and row["decision"] != "":
                require(ticket.text(row["decision"]), "unresolved decision needs a reason")
                wait(str(row["decision"]), human="agent-blocked")
                continue
            if outcome == "unknown":
                wait("verify actual product on current revision")
                continue
            if outcome == "pass":
                if row["state"] == "done" and set(goal["depends"]) <= proven:
                    proven.add(key)
                wait("verified at current revision")
                continue
            if row["state"] == "done":
                wait("confirmed regression", plan=True)
                if row["owner_flow"] is False:
                    emit("reopen")
                continue
            if row["state"] != "todo" or pr:
                wait("already claimed or PR requires verification", plan=row["state"] == "in_review")
                continue
            edges = row["blocked_by"]
            require(isinstance(edges, dict), "missing blocker relations")
            parents = [items.get(k, []) for k in goal["depends"]]
            expected = {p[0]["id"] for p in parents if len(p) == 1}
            if expected - edges.keys():
                wait("record required dependencies")
                emit("link", blockers=sorted(expected - edges.keys()))
                continue
            if (any(v != "completed" for v in edges.values())
                    or not set(goal["depends"]) <= proven
                    or any(len(p) > 1 or (p and (p[0]["state"] != "done"
                               or ticket.held(set(p[0]["labels"])))) for p in parents)):
                wait("prerequisite not complete or not proven")
                continue
            paths = queue._paths(row["touches"])
            if (not paths or not set(row["touches"]) <= set(goal["paths"])
                    or any(row.get(k) is not True for k in ("access", "context_current", "conflict_free",
                                                             "eligible", "review_capacity"))
                    or any(queue._overlap(paths, other) for _, other in active)):
                wait("access, readiness, paths, conflict or capacity check failed")
                continue
            if READY not in tags:
                if hold is not None:
                    wait("developer must restore readiness")
                else:
                    emit("ready")
            elif uid == claim and row.get("slot_available") is True:
                emit("claim", remove=READY)
    if claim:
        changes = [c for c in changes if c.get("issue") == claim and c["action"] != "ready"]
    return dict(run=grant["run"], head=head, scope=grant["scope"], changes=changes, waits=waits)


def run_event(read, apply, event, *, claim=None, limit=12, now=time.time, repo=None):
    """For trusted adapters. No waiting. Re-read authority and state before each conditional write."""
    require(type(limit) is int and 1 <= limit <= 32, "invalid work bound")
    applied, seen = [], set()
    binding = None
    for _ in range(limit):
        grant, live = read()
        if binding is None:
            binding = ticket.digest(grant)
        require(ticket.digest(grant) == binding, "changed run authority")
        plan = reconcile(grant, live, event, claim=claim, now=now, repo=repo)
        if not plan["changes"]:
            break
        change = plan["changes"][0]
        identity = ticket.digest(change)
        if identity in seen:
            break
        seen.add(identity)
        # Never use a cached plan, even when an unchanged issue has a newly reopened dependency.
        latest, snapshot = read()
        fresh = reconcile(latest, snapshot, event, claim=claim, now=now, repo=repo)
        if (grant != latest or fresh["head"] != plan["head"] or change not in fresh["changes"]
                or apply(latest, snapshot, change) is not True):
            break
        applied.append(change)
        if change["action"] == "claim":
            break
    return applied


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("event", choices=sorted(EVENTS))
    parser.add_argument("--claim")
    parser.add_argument("--repo", default=".")
    args = parser.parse_args()
    try:
        data = json.load(sys.stdin)
        result = reconcile(data["grant"], data["live"], args.event, claim=args.claim, repo=args.repo)
    except (KeyError, TypeError, AttributeError, ValueError, OSError) as exc:
        print(json.dumps(dict(action="hold", changes=[], reason=str(exc)[:160])))
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
