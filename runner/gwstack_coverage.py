"""Prepare a review-only verification contract from the complete bound ticket plan."""
from collections import defaultdict
import copy
import difflib
import json
from pathlib import Path, PurePosixPath
import re
import shlex

import gwstack
import gwstack_context as context
import gwstack_evidence as evidence
import gwstack_proof as proof
import gwstack_ship as ship

require = evidence.require


def inventory(rows, checks, contract):
    """Account for every pending leaf, even when no mappings have been installed yet."""
    declared = defaultdict(list)
    for n, case in enumerate(contract.get("checks", []), 1):
        key = case.get("accepts_ticket")
        run = case.get("run")
        if key and isinstance(run, str) and run.strip():
            declared[key].append("checks." + str(n))
    result = {}
    for row in rows:
        if row["state"] not in ("ready", "todo"):
            continue
        key = row["id"]
        labels = checks.get(key, [])
        valid = (isinstance(labels, list) and labels and all(x in declared[key] for x in labels)
                 and len(set(labels)) == len(labels))
        result[key] = dict(issue=row["tracker_id"], declared=declared[key],
                           mapped=labels if valid else [], protected=[p for p in row["touches"] if p.startswith(".")])
    return result


def recipes(ticket, paths, files, projects):
    """Generate commands only for explicit, unambiguous project-owned test targets."""
    for name in paths:
        if not evidence.safe(name):
            continue
        parents = list(PurePosixPath(name).parents)
        if re.search(r"Tests(?:\.[\w-]+)?\.cs$", name):
            options = [p for p in files if p.endswith(".csproj") and PurePosixPath(p).parent in parents]
            require(len(options) == 1, "Resolve the test project for " + name)
            yield name, evidence.command("dotnet", ticket, options[0], name)
        elif name.endswith(".spec.ts") and "e2e" in PurePosixPath(name).parts:
            options = [str(p / "playwright.config.ts") for p in parents if str(p / "playwright.config.ts") in files]
            require(options and projects, "Pin one browser config and its projects for " + name)
            yield name, evidence.command("playwright", ticket, options[0], name, projects)


def instructions(cases, ticket):
    lines = []
    for case in cases:
        if case.get("accepts_ticket") != ticket:
            continue
        args = case.get("run", "").split()
        if args[:3] != ["python", "-B", evidence.DRIVER]:
            continue
        kind, key, config, option, *projects = args[3:]
        path = option.removeprefix("--test=")
        require(key == ticket and evidence.command(kind, key, config, path, projects) == case["run"],
                "Reconcile the proof command for " + ticket)
        if kind == "dotnet":
            markers = " and ".join(evidence.markers(key))
            lines.append(f"{path} requires distinct test methods starting with {markers} in "
                         f"{PurePosixPath(path).name.split('.')[0]}.")
        else:
            lines.append(f"{path} requires separate @{key}-journey and @{key}-control title tags "
                         f"in every project ({', '.join(projects)}).")
    if not lines:
        return ""
    return "\n" + "\n".join(lines) + (
        "\nExercise the assigned product behavior and its rejection path with real assertions. "
        "Demonstrate the regression before the fix and rerun it after the fix. "
        "Test names and discovery alone cannot establish acceptance. "
        "Never edit the verification driver, protected paths or the acceptance contract.\n")


def assigned(repo, ticket):
    path = Path(repo) / context.GOLDEN
    return instructions(gwstack.read_yaml(path).get("checks", []), ticket) if path.is_file() else ""


def host_tickets(rows, golden, policy, explicit=()):
    pending = {r["id"]: r["tracker_id"] for r in rows if r["state"] in ("ready", "todo")}
    protected = policy.get("flow_issues", [])
    require(isinstance(protected, list), "Reconcile protected flow issues")
    approved = policy.get("host_only_checks", {})
    require(isinstance(approved, dict), "Reconcile operator host bindings")
    if approved:
        accounted = inventory(rows, approved, golden)
        require(all(key in accounted and accounted[key]["mapped"]
                    and set(accounted[key]["mapped"]) == set(accounted[key]["declared"])
                    for key in approved), "Reconcile stale or partial operator host bindings")
    return (set(approved) | set(explicit) | {key for key, issue in pending.items() if issue and issue in protected}
            | {case["accepts_ticket"] for case in golden["checks"]
               if case.get("execution") == "host" and case.get("accepts_ticket") in pending})


def compile_plan(rows, golden, original, record, checks, files, *, repo, reuse=(), host=(), projects=(),
                 planning=False, integrated=False):
    cases = golden["checks"]
    n = len(original["checks"])
    require(cases[:n] == original["checks"] and dict(golden, checks=[]) == dict(original, checks=[]),
            "Only append verification declarations to the pinned baseline")
    todo = inventory(rows, checks, golden)
    require(not (set(reuse) & set(host)) and (set(reuse) | set(host)) <= todo.keys(),
            "Unknown or conflicting execution target")
    cases_by_id = {case["id"]: case for case in cases}
    require(len(cases_by_id) == len(cases), "Duplicate check ID")
    links = copy.deepcopy(record["links"])
    new, worker, local, unresolved = [], {}, {}, []
    by_key = {row["id"]: row for row in rows}
    for key, item in todo.items():
        refs = [label for label, link in links.items() if key in link["tickets"]]
        item["requirements"] = refs
        if planning and not refs:
            item["needs_requirement"] = True
            unresolved.append(key)
            continue
        require(refs, "No linked acceptance criteria for " + key)
        linked = {cid for ref in refs for cid in links[ref]["checks"]}
        require(key not in checks or item["mapped"], "Stale installed mapping for " + key)
        chosen = list(item["mapped"])
        if planning and not chosen and key not in host:
            # Only propose explicitly linked product checks. Leave prototype work in full QA.
            for label in item["declared"]:
                case = cases[int(label.split(".")[1]) - 1]
                if case["id"] in linked and not any(
                        ".engine/mocks/" in case.get(field, "").replace("\\", "/").lower()
                        for field in ("run", "broken_run")):
                    chosen.append(label)
        if key in reuse or key in host:
            require(not chosen, "Do not replace an existing binding")
            chosen = list(item["declared"])
            require(chosen, "No declared checks for " + key)
        # New declarations from a candidate are proposals only, never runtime grants.
        for label in item["declared"]:
            if int(label.split(".")[1]) > n and label not in chosen:
                chosen.append(label)
        for label in chosen:
            case = cases[int(label.split(".")[1]) - 1]
            require(case["id"] in linked, "Unlinked check " + case["id"])
            require(case.get("execution") != "host" or key in host, "Host check on a worker for " + key)
            for field in ("run", "broken_run"):
                if field in case:
                    require(".engine/mocks/" not in case[field].replace("\\", "/").lower(),
                            "Prototype check cannot bind a ticket")
                    if key in host:
                        proof._command(case[field], label)
        if not chosen and integrated:
            item["shared_suite"] = True
        elif not chosen and planning and not projects and any(
                p.endswith(".spec.ts") for p in by_key[key]["touches"]):
            item["needs_browser_projects"] = True
        elif not chosen:
            for path, run in recipes(key, by_key[key]["touches"], files, projects):
                cid = "PAIR-" + key + "-" + context.digest(path)[:10]
                require(cid not in cases_by_id, "Duplicate generated check")
                case = dict(id=cid, check=f"{key} journey and rejection in {path}", kind="command",
                            accepts_ticket=key, run=run)
                cases_by_id[cid] = case
                new.append(case)
                chosen.append("checks." + str(len(cases) + len(new)))
                for ref in refs:
                    links[ref]["checks"].append(cid)
        item["targets_missing"] = [p for p in by_key[key]["touches"]
                                   if p not in files and p.endswith((".cs", ".spec.ts", ".pc.ts"))
                                   and ("Tests" in p or p.endswith((".spec.ts", ".pc.ts")))]
        if not chosen:
            unresolved.append(key)
        else:
            (local if key in host else worker)[key] = chosen
    all_cases = cases + new
    for i, case in enumerate(all_cases[n:], n + 1):
        key = case.get("accepts_ticket")
        require(key in todo and f"checks.{i}" in (local if key in host else worker).get(key, []),
                "Unbound draft check")
    jobs = []
    for key, labels in worker.items():
        for label in labels:
            case = all_cases[int(label.split(".")[1]) - 1]
            for field, suffix, code in (("run", "", 0), ("broken_run", ".broken", 42)):
                if field in case:
                    jobs.append((label + suffix, proof._command(case[field], label), code))
        todo[key]["instructions"] = instructions(all_cases, key)
    allowed = [x for labels in worker.values() for x in labels]
    if allowed:
        proof.portable_checks({"repo": str(repo), "codex": {"portable_ticket_checks": allowed}}, allowed, jobs)
    return dict(review_only=True, deployable=False, count=len(todo), tickets=todo,
                proposed_worker_checks=worker, host_only_checks=local, unresolved=unresolved,
                additions=new), links


def reserve(plan, golden, files, directives):
    """Remove only obsolete, absent operator paths. Keep the live launcher and every product path."""
    changes = {}
    for directive in directives:
        old, _, current = directive.partition("=")
        require(all(p.startswith(".engine/verify/") and evidence.safe(p[len(".engine/verify/"):])
                    for p in (old, current)), "Only an operator verifier may replace an obsolete driver")
        require(old not in files and current in files and old not in changes and plan.count(old) == 1,
                "Expected one missing driver and a tracked replacement")
        require(any(current in shlex.split(case.get("run", "")) for section in ("files", "checks")
                    for case in golden.get(section, [])), "Replacement must be a pinned acceptance command")
        rows = [r for r in gwstack.plan_tickets(plan, strict=True, include_tracker=True) if old in r["touches"]]
        require(len(rows) == 1 and rows[0]["state"] in ("ready", "todo") and len(rows[0]["touches"]) > 1,
                "Do not erase a ticket or change a non-pending row")
        new = plan.replace("," + old, "") if "," + old in plan else plan.replace(old + ",", "")
        before = gwstack.plan_tickets(plan, strict=True, include_tracker=True)
        next(row for row in before if row["id"] == rows[0]["id"])["touches"].remove(old)
        require(new != plan and before == gwstack.plan_tickets(new, strict=True, include_tracker=True),
                "Driver removal must preserve every other path and binding")
        changes[old] = dict(ticket=rows[0]["id"], operator=current)
        plan = new
    return plan, changes


def patch(raw, index, additions, links, *, plan="", revised="", tickets=None, new_record=None):
    """Return a unified diff against the inspected candidate. Leave the operator map pending."""
    updated = raw.rstrip() + "\n" if additions else raw
    if additions and gwstack.load_yaml(raw).get("checks") == []:
        updated = re.sub(r"(?m)^checks:[ \t]*\[\][ \t]*$", "checks:", updated)
    for case in additions:
        for i, (key, value) in enumerate(case.items()):
            updated += ("  - " if not i else "    ") + key + ": " + json.dumps(value, ensure_ascii=False) + "\n"
    before, after = gwstack.load_yaml(raw), gwstack.load_yaml(updated)
    require(after == dict(before, checks=before["checks"] + additions), "Generated contract did not round trip")
    record = copy.deepcopy(new_record) if new_record is not None else json.loads(index)
    record.update(approved=False, links=links)
    record["hashes"][context.GOLDEN] = context.digest(updated)
    if revised != plan:
        catalog = copy.deepcopy(tickets)
        for row in gwstack.plan_tickets(revised, strict=True, include_tracker=True):
            catalog[row["id"]]["paths"] = row["touches"]
        record["hashes"][context.PLAN] = context.digest(json.dumps(catalog, sort_keys=True))
    new_index = json.dumps(record, ensure_ascii=False, indent=2) + "\n"
    lines = []
    for old, new, path in ((raw, updated, context.GOLDEN), (index, new_index, context.INDEX),
                           (plan, revised, context.PLAN)):
        for line in difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                         "/dev/null" if not old else "a/" + path, "b/" + path):
            lines.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
    return "".join(lines)


def preview(cfg, plan, report, golden, query):
    """Compare the proposed scope to live tracker holds. Never return a claimable window."""
    import gwstack_batches as batches
    policy = cfg["delivery"]
    repo = cfg["repo"]
    settings = gwstack.load_config(repo)["linear"]
    require(settings["team"] == policy["linear_team"] and settings["project"]
            and settings["project"] == policy["linear_project"]
            and policy["repository"] == batches.r.shadow.origin(repo), "Confirm repository and tracker identity")
    batches.r.delivery.owner_flow(policy, "")
    claims = batches.reservations(repo, policy)
    contracts = {"checks." + str(i): case.get("accepts_ticket")
                 for i, case in enumerate(golden["checks"] + report["additions"], 1)}
    host = report["host_only_checks"]
    owner_flow = set(policy.get("flow_issues", [])) | {report["tickets"][key]["issue"] for key in host}
    summary = batches.inspect_plan(plan, scope=policy["tickets"],
                                   checks={**report["proposed_worker_checks"], **host},
                                   claims=claims, contracts=contracts, project=policy["linear_project_id"],
                                   team=settings["team"], query=query, owner_flow=owner_flow)
    rows = gwstack.plan_tickets(plan, strict=True, include_tracker=True)
    missing = [key for key, reasons in summary["holds"].items() if "acceptance_mapping" in reasons]
    delta = batches.planning_delta(rows, policy["linear_project_id"], query, missing=missing)
    require(batches.reservations(repo, policy) == claims, "Ownership changed during coverage preview")
    return dict(summary, next=None, projection_only=True, planning=delta)


def prepare(cfg, args, query=None):
    repo = cfg["repo"]
    policy = cfg["delivery"]
    branch, head = ship.feature(cfg, policy["feature"])
    ship.pin(cfg, branch, head)
    root = Path(args.candidate or repo).resolve()
    git = lambda *argv: gwstack.git(str(root), "--no-replace-objects", *argv).strip()
    candidate = git("rev-parse", "HEAD")
    require(not cfg.get("desk") and not git("status", "--porcelain", "--", *ship.PRODUCT),
            "Use a clean operator checkout")
    require(git("merge-base", head, candidate) == head, "Candidate needs the exact feature baseline")
    changed = git("diff", "--no-renames", "--name-only", head, candidate).splitlines()
    require(all(p in (context.INDEX, context.GOLDEN, context.PLAN, ".engine/.gitattributes")
                or p.startswith(".engine/verify/") for p in changed), "Unexpected product edits in proof proposal")
    raw, index = (context.source(root, p) for p in (context.GOLDEN, context.INDEX))
    record = json.loads(index)
    baseline = context.load(repo)
    require(baseline and baseline["paths"] == record["sources"], "Reconcile baseline sources")
    data = context.catalog(root, record["sources"])
    for ref, approved in baseline["links"].items():
        entry = record["links"][ref]
        require(all(entry[k] == approved[k] for k in ("tickets", "adr", "mock"))
                and set(approved["checks"]) <= set(entry["checks"]), "Preserve approved intent and checks")
    require(record["hashes"] == data["hashes"] and record["tracker_hash"] == data["tracker_hash"]
            and data["tracker_hash"] == baseline["tracker_hash"]
            and set(record["links"]) == set(data["requirements"]), "Reconcile candidate context")
    plan = context.source(root, context.PLAN)
    rows = gwstack.plan_tickets(plan, strict=True, include_tracker=True)
    ids = [row["tracker_id"] for row in rows if row["state"] in ("ready", "todo")]
    gwstack.plan_bindings(plan, ids)
    require(set(ids) == set(policy["tickets"]) and len(ids) == len(policy["tickets"]),
            "Coverage must include every pending tracker issue")
    files = set(git("ls-tree", "-r", "--name-only", candidate).splitlines())
    golden = gwstack.load_yaml(raw)
    original_golden = gwstack.read_yaml(Path(repo) / context.GOLDEN)
    require(golden["checks"][:len(original_golden["checks"])] == original_golden["checks"],
            "Preserve original checks")
    # Resolve implicit IDs only after checking the original declarations verbatim.
    for contract, catalog in ((golden, data), (original_golden, baseline)):
        contract["checks"] = [dict(case, id=key) for case, key in
                              zip(contract["checks"], catalog["checks"], strict=True)]
    host = host_tickets(rows, golden, policy, args.host_only)
    result, links = compile_plan(rows, golden, original_golden,
                                 record, cfg["codex"].get("ticket_checks", {}), files,
                                 repo=root, reuse=args.reuse, host=host, projects=args.browser_projects,
                                 planning=not args.reuse)
    original = context.source(Path(repo), context.PLAN)
    revised, repairs = reserve(original, gwstack.load_yaml(raw), files, args.reserve_driver)
    require(plan in (original, revised), "Reconcile unrelated plan edits")
    result["operator_repairs"] = repairs
    diff = (patch(raw, index, result["additions"], links, plan=plan, revised=revised, tickets=data["tickets"])
            if result["additions"] or revised != plan else "")
    if query is not None:
        result["projected_queue"] = preview(cfg, revised, result, gwstack.load_yaml(raw), query)
    ship.pin(cfg, branch, head)
    require(git("rev-parse", "HEAD") == candidate and not git("status", "--porcelain", "--", *ship.PRODUCT),
            "Candidate changed during preparation")
    return dict(result, feature_head=head, candidate=candidate, patch_sha256=context.digest(diff)), diff
