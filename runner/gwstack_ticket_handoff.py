"""Local planning for /ticket. Reads the feature, never executes checks or writes to Linear."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import gwstack
import gwstack_context as context
import gwstack_coverage as coverage
import gwstack_ship as ship

require = coverage.require
ERRORS = (ship.Stop, ValueError, TypeError, KeyError, AttributeError, OSError, subprocess.SubprocessError)


def inspect(repo, *, rolling=False, projects=(), host=(), policy=None, installed=None):
    """Build the same proposal before approval and check it again after IDs are assigned."""
    root = Path(repo).resolve()
    plan = context.source(root, context.PLAN)
    rows = gwstack.plan_tickets(plan, strict=True, include_tracker=True)
    keys = {row["id"] for row in rows}
    require(rows and len(keys) == len(rows), "Expected a plan with unique ticket keys")
    pending = [r for r in rows if r["state"] in ("ready", "todo")]
    ids = [r["tracker_id"] for r in pending]
    policy = policy or {}
    if rolling:
        if ids:
            gwstack.plan_bindings(plan, ids)
        if "tickets" in policy:
            require(sorted(ids) == sorted(policy["tickets"]), "Reconcile the full pending queue")
    raw = context.source(root, context.GOLDEN)
    golden = gwstack.load_yaml(raw)
    require(isinstance(golden.get("checks"), list), "Expected a golden checks list")
    index = root / context.INDEX
    exists = index.exists() or index.is_symlink()
    source = context.source(root, context.INDEX) if exists else None
    record = json.loads(source) if exists else None
    data = context.catalog(root, record["sources"] if exists else None)
    if not exists:
        record = context.propose(data)
    elif record.get("approved") is True:
        context.load(root)
        if rolling:
            require(record.get("tracker_hash") == data["tracker_hash"], "Review the current tracker bindings")
    else:
        require(record["version"] == 1 and record["approved"] is False and
                record["hashes"] == data["hashes"] and record.get("tracker_hash") == data["tracker_hash"]
                and set(record["links"]) == set(data["requirements"]), "Reconcile outdated draft context")
    require(data["requirements"], "Identify acceptance criteria from the spec")
    # Older projects can omit IDs. Use the catalog's stable IDs only in memory.
    cases = [dict(case, id=key) for case, key in zip(golden["checks"], data["checks"], strict=True)]
    contract = dict(golden, checks=cases)
    files = set(gwstack.git(str(root), "ls-files", "-z", "--cached").split("\0"))
    host = coverage.host_tickets(rows, contract, policy, host)
    result, links = coverage.compile_plan(rows, contract, contract, record, installed or {}, files,
                                          repo=root, host=host, projects=projects, planning=True,
                                          integrated=not rolling and record["approved"] is True)
    diff = ""
    if result["additions"] or not exists:
        diff = coverage.patch(raw, source or "", result["additions"], links,
                              new_record=None if exists else record)
    if not exists:
        result["suggested_context"] = record
    result["patch_sha256"] = context.digest(diff)
    result["context_approved"] = record["approved"] is True
    result["needs_review"] = (not result["context_approved"] or bool(result["additions"])
                              or any(t.get("needs_requirement") for t in result["tickets"].values()))
    result["integrated_verification_required"] = True
    # Full-feature runs may share the complete suite. Isolated builders need a focused check.
    result["scope_holds"] = [r["id"] for r in pending if not r["touches"] or
                              result["tickets"][r["id"]]["protected"]]
    result["rolling"] = rolling
    # A standalone checkout cannot know which otherwise portable commands an
    # operator reserved on a private machine. Keep local suggestions provisional.
    result["operator_policy_checked"] = bool(rolling and "tickets" in policy and "host_only_checks" in policy)
    return result, diff


def planning_preview(cfg, query):
    """Dashboard projection even when the previous authorized ticket set is stale."""
    import gwstack_batches as batches
    repo, policy = cfg["repo"], cfg["delivery"]
    project = policy["linear_project_id"]
    settings = gwstack.load_config(repo)["linear"]
    require(not cfg.get("desk") and settings["project"] and settings["project"] == policy["linear_project"]
            and settings["team"] == policy["linear_team"] and batches.r.shadow.origin(repo) == policy["repository"],
            "Confirm the project, team and repository before planning")
    git = lambda *args: gwstack.git(str(repo), "--no-replace-objects", *args).strip()
    head = git("rev-parse", "HEAD")
    require(not git("status", "--porcelain", "--", ".engine", "docs"), "Use a clean planning checkout")
    rows = gwstack.plan_tickets(context.source(Path(repo), context.PLAN), strict=True, include_tracker=True)
    delta = batches.planning_delta(rows, project, query)
    pending = {row["tracker_id"] for row in rows if row["state"] in ("todo", "ready")}
    allowed = set(policy["tickets"])
    require(None not in pending and len(allowed) == len(policy["tickets"]), "Reconcile missing or repeated IDs")
    # Use the current rows for *proposal only*. Never rewrite cfg or the grant.
    installed = cfg["codex"].get("ticket_checks") or {}
    proposal, _ = inspect(repo, rolling=True, policy=dict(policy, tickets=sorted(pending)), installed=installed)
    require(head == git("rev-parse", "HEAD") and not git("status", "--porcelain", "--", ".engine", "docs"),
            "Planning inputs changed")
    worker, host = proposal["proposed_worker_checks"], proposal["host_only_checks"]
    changes = delta["changes"]
    changes.update(added_to_queue=sorted(pending - allowed), removed_from_queue=sorted(allowed - pending),
                   missing_checks=sorted(proposal["unresolved"]), scope_holds=sorted(proposal["scope_holds"]),
                   proposed_checks=sorted(k for k in worker if installed.get(k) != worker[k]),
                   obsolete_checks=sorted(set(installed) - worker.keys()),
                   host_changes=sorted(k for k in host if policy.get("host_only_checks", {}).get(k) != host[k]))
    actions = []
    if any(changes[k] for k in ("outside_plan", "reopened", "ambiguous", "no_longer_open",
                                "added_to_queue", "removed_from_queue")):
        actions.append("reconcile_scope")
    if incomplete(proposal) or any(changes[k] for k in ("proposed_checks", "obsolete_checks", "host_changes")):
        actions.append("prepare_verification")
    if not proposal["operator_policy_checked"]:
        actions.append("confirm_execution_targets")
    event = batches.progress.digest([project, head, delta["event"], changes, actions]) if actions else None
    return dict(read_only=True, dispatch=False, deployable=False, project=project, revision=head,
                status="reconcile" if actions else "plan_aligned", actions=actions, event=event,
                open_count=delta["open_count"], queued=proposal["count"], changes=changes,
                worker_proposals=len(worker), host_proposals=sorted(host),
                integrated_verification_required=True)


def incomplete(result):
    return result["needs_review"] or (result["rolling"] and
                                       bool(result["unresolved"] or result["scope_holds"]))


def finish(cfg, spell, text, step):
    """A successful planner session alone cannot certify a connected handoff."""
    words = (spell + " " + text).split()[1:]
    report = step.get("report") or {}
    if (not step.get("ok") or report.get("spell") != "ticket" or report.get("outcome") != "done"
            or report.get("needs_owner") or "--report-only" in words
            or words[:1] in (["pickup"], ["reconcile"])):
        return
    options = cfg.get("codex") or {}
    policy = cfg.get("delivery") or {}
    rolling = options.get("rolling_queue") is True or policy.get("rolling_delivery") is True
    try:
        connected = (gwstack.load_config(cfg["repo"]).get("linear") or {}).get("project")
        if not rolling and not connected and not (Path(cfg["repo"]) / context.INDEX).exists():
            # Legacy serial projects keep their existing integrated workflow.
            step["verification"] = {"mode": "integrated", "integrated_verification_required": True}
            return
        result, _ = inspect(cfg["repo"], rolling=rolling, policy=policy,
                            installed=options.get("ticket_checks"))
        # Keep commands and local references out of reports posted to a tracker.
        step["verification"] = {k: result[k] for k in (
            "count", "proposed_worker_checks", "host_only_checks", "unresolved", "scope_holds",
            "needs_review", "rolling", "integrated_verification_required", "review_only", "deployable")}
        if not incomplete(result):
            return
    except ERRORS:
        step["verification"] = {"review_only": True, "deployable": False, "needs_review": True}
    step["ok"] = False
    report.update(outcome="blocked", summary="The planner still needs to reconcile local verification with the plan.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--rolling", action="store_true")
    parser.add_argument("--host-only", nargs="+", default=[])
    parser.add_argument("--browser-projects", nargs="+", default=[])
    parser.add_argument("--patch", action="store_true")
    args = parser.parse_args(argv)
    try:
        result, diff = inspect(args.repo, rolling=args.rolling, projects=args.browser_projects, host=args.host_only)
    except ERRORS as exc:
        print("Ticket planning held:", exc, file=sys.stderr)
        return 2
    if args.patch:
        sys.stdout.buffer.write(diff.encode("utf-8"))
    else:
        print(json.dumps(result, indent=2))
    return 2 if incomplete(result) else 0


if __name__ == "__main__":
    sys.exit(main())
