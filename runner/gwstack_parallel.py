"""Isolated Codex builders for disjoint plan tickets. The host integrates reviewed changes as they finish."""
from __future__ import annotations

import asyncio
from pathlib import Path
import re
import subprocess
import tempfile

import gwstack
import gwstack_queue as queue
import gwstack_ownership as owners
import gwstack_review as review
import gwstack_ship as ship


def width_for(opts):
    cap = opts.get("parallel_builders", 1)
    if cap == "auto" and isinstance(opts.get("ticket_checks"), dict):
        return max(1, len(opts["ticket_checks"]))
    if type(cap) is not int or cap < 1:
        raise ship.Stop("Set codex.parallel_builders to a positive integer or auto with ticket checks.")
    return cap


def select(cfg, budget, *, skip=(), running=()):
    cap = width_for(cfg["codex"])
    cap = int(min(cap, budget - 2))  # keep a sweep and fresh review
    scoped = "ticket_checks" in cfg["codex"]
    if cap < (1 if scoped else 2):
        return []
    repo = cfg["repo"]
    claims = owners.load(repo)
    if claims and not scoped:
        return []
    options = {"ticket_checks": cfg["codex"]["ticket_checks"]} if claims else {}
    rolling = cfg["codex"].get("rolling_queue") is True
    if rolling:
        if not scoped or not cfg["codex"].get("portable_ticket_checks"):
            raise ship.Stop("Rolling work requires mapped portable ticket checks.")
        options.update(ticket_checks=cfg["codex"]["ticket_checks"], rolling=True, running=running)
    batch = queue.decide(repo, local_plan=True, skip=skip, **options)
    if batch["action"] != "dispatch" or (not rolling and (batch["active"] or batch["parked"])):
        return []
    rows = gwstack.plan_tickets(Path(repo, ".engine/plan.md").read_text(encoding="utf-8-sig"), strict=True)
    by_id = {row["id"]: row for row in rows}
    picks = []
    for item in batch["dispatch"]:
        if len(picks) >= cap:
            break
        row = by_id[item["id"]]
        paths = [p.strip().strip(chr(96)).replace("\\", "/") for p in row["touches"]]
        if ((not scoped and (not row["milestone"] or item["role"] != "owner")) or row["state"] not in ("todo", "ready")
                or not paths or any(not p or p.startswith((".", "/")) or re.search(r"[*?\[\]{}:]", p)
                                    or ".." in Path(p).parts for p in paths)):
            return []
        if scoped:
            mapping = cfg["codex"]["ticket_checks"]
            if not isinstance(mapping, dict):
                raise ship.Stop("Map each ticket to the approved checks.")
            if any(set(mapping.get(k, ())).intersection(mapping.get(row["id"], ())) for k, _ in picks):
                continue
        picks.append((row["id"], paths))
    return picks if scoped or len(picks) >= 2 else []


def _clone(repo, branch, head, target):
    # Keep history inside this sandbox. Shared alternates point outside the worker workspace.
    gwstack.git(repo, "clone", "-q", *gwstack.clone_conversion(repo), "--no-local", "--no-tags", "--single-branch",
                "--branch", branch, repo, str(target))
    gwstack.git(str(target), "remote", "remove", "origin")
    for key in ("user.name", "user.email"):
        value = gwstack.git(repo, "config", "--get", key, check=False).strip()
        if value:
            gwstack.git(str(target), "config", key, value)
    if gwstack.git(str(target), "rev-parse", "HEAD").strip() != head:
        raise ship.Stop("Checkout moved before dispatch.")


def _mark(plan, keys):
    plan.write_bytes(marked_plan(plan.read_bytes().decode("utf-8"), keys).encode("utf-8"))


def marked_plan(text, keys):
    """Project only the specified row transitions without modifying a checkout."""
    lines = text.splitlines(keepends=True)
    pending = set(keys)
    in_milestone = False
    for i, line in enumerate(lines):
        if line.startswith("## "):
            in_milestone = bool(re.match(r"^## Milestone \d+", line))
        if not in_milestone:
            continue
        match = gwstack.TICKET_ROW.match(line)
        if match and match[1] in pending:
            cells = re.split(r"(?<!\\)\|", line)
            if len(cells) < 7 or cells[5].strip() not in ("ready", "todo"):
                raise ship.Stop("Plan state changed during integration.")
            cells[5] = " done "
            lines[i] = "|".join(cells)
            pending.remove(match[1])
    if pending:
        raise ship.Stop("Parallel tickets are missing from the plan.")
    return "".join(lines)


def _changes(repo, base, tip):
    """Map each changed path to both file modes, full object IDs and change type."""
    raw = gwstack.git(repo, "--no-replace-objects", "diff", "--raw", "--no-abbrev", "--no-renames",
                      "--ignore-submodules=none", "-z", base, tip, "--").split("\0")[:-1]
    return dict(zip(raw[1::2], raw[::2], strict=True))


def _project_repair(worker, sandbox, branch, base, prior, tip, key):
    """Make a repaired PR one commit before checking it. Only move a disposable lane."""
    repo = Path(worker["repo"]).resolve()

    def git(*args):
        return gwstack.git(str(repo), "--no-replace-objects", *args).strip()

    ref = "refs/heads/" + branch
    if (not repo.is_relative_to(Path(sandbox).resolve()) or repo == Path(sandbox).resolve()
            or not (repo / ".git").is_dir() or git("remote") or git("symbolic-ref", "HEAD") != ref
            or git("rev-list", "--parents", "-1", prior).split() != [prior, base]
            or git("rev-list", "--parents", "-1", tip).split() != [tip, prior]):
        raise ship.Stop("Only isolated repairs on the same approved base can be projected.")
    ship.pin(worker, branch, tip)
    tree = git("rev-parse", tip + "^{tree}")
    if tree == git("rev-parse", base + "^{tree}"):
        raise ship.Stop("Repair removed the entire ticket change.")
    result = git("commit-tree", tree, "-p", base, "-m", f"{key} Prepare local repair for verification")
    if git("show", "-s", "--format=%H %P %T", result).split() != [result, base, tree]:
        raise ship.Stop("Repair projection changed its tree or base.")
    git("update-ref", "refs/gwstack/attempts/" + tip, tip)
    git("update-ref", ref, result, tip)
    ship.pin(worker, branch, result)
    return result


def _refresh_repair(cfg, worker, branch, old, tip, live, paths, target):
    """Carry a rejected private diff onto reviewed sibling work without importing approvals."""
    source, repo = worker["repo"], cfg["repo"]
    ship.pin(worker, branch, tip)
    expected = _changes(source, old, tip)
    upstream = _changes(repo, old, live)
    if (not expected or not upstream or
            gwstack.git(repo, "merge-base", old, live).strip() != old or
            any(p.startswith(".engine/") or not any(p == a or p.startswith(a.rstrip("/") + "/")
                                                     for a in paths) for p in expected) or
            queue._overlap(queue._paths(list(expected)), queue._paths(list(upstream)))):
        raise ship.Stop("Concurrent repair needs reconciliation before changing base.")
    target.parent.mkdir(parents=True, exist_ok=True)
    _clone(repo, branch, live, target)
    stage = str(target)
    # Retain the original candidate as a parent so prior round SHAs remain inspectable.
    gwstack.git(stage, "fetch", "--no-tags", "--no-write-fetch-head", source, tip)
    gwstack.git(stage, "merge", "--no-ff", "--no-commit", tip)
    tree = gwstack.git(stage, "write-tree").strip()
    if _changes(stage, live, tree) != expected:
        raise ship.Stop("Refreshing the repair changed its approved diff.")
    gwstack.git(stage, "commit", "-qm", "gwstack: refresh private repair base")
    revision, *parents = gwstack.git(stage, "show", "-s", "--format=%H %P %T", "HEAD").split()
    if parents != [live, tip, tree]:
        raise ship.Stop("Unexpected repair parents or tree.")
    ship.pin(dict(worker, repo=stage), branch, revision)
    return revision


def _integrate(cfg, root, branch, head, picks, results, paused, *, authorize=None, base=None, guard=None, repair=False):
    repo = cfg["repo"]
    base = base or head
    keys = [k for k, _ in picks]
    if len(results) != len(keys) or len(set(keys)) != len(keys):
        raise ship.Stop("Expected one worker result per distinct ticket.")
    stage = root / "combined"
    _clone(repo, branch, head, stage)
    expected = {}
    for index, ((key, allowed), step) in enumerate(zip(picks, results)):
        worker = str(root / str(index))
        tip = gwstack.git(worker, "rev-parse", "HEAD").strip()
        report = ship.result(step, "ship", branch, tip)
        if "ticket_checks" in cfg["codex"] and not repair:
            if report["outcome"] != "done" or tip == head or step.get("reviewed_head") != tip:
                raise ship.Stop(f"Worker {key} lacks a fresh review for its current commit.")
        elif (report["outcome"] != "done" or tip == head or
                gwstack.git(worker, "--no-replace-objects", "rev-list", "--parents", "-1", tip).split() != [tip, head]):
            raise ship.Stop(f"Worker {key} did not complete one local commit.")
        ship.pin(dict(cfg, repo=worker), branch, tip)
        changed = _changes(worker, base, tip)
        if not changed or any(p.startswith(".engine/") or not any(p == a or p.startswith(a.rstrip("/") + "/")
                              for a in allowed) for p in changed):
            raise ship.Stop(f"Worker {key} changed files outside its ticket.")
        if expected.keys() & changed.keys() or sorted(changed) != sorted(report.get("changed_files", [])):
            raise ship.Stop(f"Worker {key} overlaps another ticket or differs from its reported paths.")
        expected.update(changed)
        patch = subprocess.check_output(["git", "-C", worker, "--no-replace-objects", "diff", "--binary", "--no-ext-diff",
                                         "--no-textconv", "--no-renames", base, tip])
        subprocess.run(["git", "-C", str(stage), "apply", "--index", "-"], input=patch,
                       check=True, capture_output=True)
    if not repair:
        _mark(stage / ".engine/plan.md", keys)
        gwstack.git(str(stage), "add", ".engine/plan.md")
    tree = gwstack.git(str(stage), "write-tree").strip()
    combined = _changes(str(stage), head, tree)
    paths = list(combined)
    if (not repair and not combined.pop(".engine/plan.md", None)) or combined != expected:
        raise ship.Stop("Combined patch differs from the worker commits.")
    project = gwstack.size_config(repo)
    size = gwstack.counted_lines(gwstack.git(str(stage), "diff", "--no-renames", "--numstat", head, tree), project)[0]
    limit = project["limits"]["commit_lines"]
    if type(limit) is not int or limit < 1 or size > limit:
        raise ship.Stop("Combined commit exceeds limits.commit_lines. Split the batch.")
    if review.risk_reasons(paths, size, review.review_config(repo), eval_watch=review.eval_watch_globs(repo)):
        raise ship.Stop("Combined changes require separate review.")
    gwstack.git(str(stage), "commit", "-qm", "gwstack: " + " ".join(keys))
    commit = gwstack.git(str(stage), "--no-replace-objects", "show", "-s", "--format=%H %P %T", "HEAD").split()
    if commit[1:] != [head, tree]:
        raise ship.Stop("Combined commit changed its parent or checked tree.")
    tip = commit[0]
    ship.pin(dict(cfg, repo=str(stage)), branch, tip)

    def check_target():
        if authorize:
            authorize("ship", branch, head)
        ship.pin(cfg, branch, head)
        if guard:
            guard()
        elif paused(cfg) or select(cfg, len(picks) + 2) != picks:
            raise ship.Stop("Queue changed or paused during parallel work.")

    check_target()
    gwstack.git(repo, "fetch", "--no-tags", "--no-write-fetch-head", str(stage), tip)
    check_target()
    accepted = [owners.accepted(repo, key, str(stage), tip) for key in keys]
    gwstack.git(repo, "merge", "--ff-only", "--no-edit", "--no-overwrite-ignore", tip)
    ship.pin(cfg, branch, tip)
    for row in accepted:
        owners.integrated(repo, row, tip)
    return tip


async def run(cfg, branch, head, picks, runner, paid, paused, history):
    with tempfile.TemporaryDirectory(prefix="gwstack-batch-") as tmp:
        root = Path(tmp)
        for i in range(len(picks)):
            _clone(cfg["repo"], branch, head, root / str(i))
        ship.pin(cfg, branch, head)
        if paused(cfg) or select(cfg, len(picks) + 2) != picks:
            raise ship.Stop("Queue changed or paused before dispatch.")

        async def work(i, key, paths):
            worker = dict(cfg, repo=str(root / str(i)), _phase="ship", _ticket=key)
            task = f"Only implement and test {key}. Allowed paths: {', '.join(paths)}."
            return await paid(worker, 1, lambda: runner(worker, "ship", task, 1))

        # paid() reserves synchronously before yielding. All workers join before integration.
        results = await asyncio.gather(*(work(i, *pick) for i, pick in enumerate(picks)), return_exceptions=True)
        history.extend(step for step in results if isinstance(step, dict))
        if any(isinstance(step, BaseException) for step in results):
            raise ship.Stop("A parallel builder failed. Batch discarded.")
        _integrate(cfg, root, branch, head, picks, results, paused)

def wait_request(step, key, branch, head, allowed):
    """A clean builder can narrow pickup order. No claim, approval or scope is expanded."""
    report = step.get("report") or {}
    if (step.get("subtype") != "blocked" or report.get("outcome") != "blocked"
            or report.get("needs_owner") != "" or report.get("changed_files") != []
            or report.get("checkout_issue") or report.get("spell") != "ship"
            or report.get("branch") != branch or report.get("head") != head):
        return None
    match = re.fullmatch(r"WAIT_FOR ([A-Za-z]+-?\d+) \| [^\r\n]{5,350}", report.get("summary") or "")
    if match and match[1] != key and match[1] in allowed:
        return match[1]
    return None


def check_edge(rows, key, dep, waits, finished):
    graph = {r["id"]: set(r["blocked_by"]) for r in rows}
    states = {r["id"]: r["state"] for r in rows}
    if dep not in graph or (states[dep] not in ("todo", "ready") and dep not in finished):
        raise ship.Stop(f"Unapproved or inactive prerequisite {dep}.")
    skeleton = {r["id"] for r in rows if not r["milestone"] and r["state"] not in ("done", "cancelled")}
    for r in rows:
        if r["milestone"]:
            graph[r["id"]].update(skeleton)
    for origin, target in waits.items():
        graph[origin].add(target)
    pending, seen = [dep], set()
    while pending:
        current = pending.pop()
        if current == key:
            raise ship.Stop(f"Planning cycle between {key} and {dep}.")
        if current not in seen:
            seen.add(current)
            pending.extend(graph.get(current, ()))


async def reviewed(cfg, branch, head, picks, runner, reviewer, paid, paused, history,
                   budget, authorize, check, feedback, activity, progress=None, save=None, planning=None,
                   on_integrated=None, returned=None):
    """One isolated change per checkable unit. A slow lane never delays a sibling review."""
    import json
    import itertools
    import gwstack_codex as codex
    import gwstack_proof as proof

    mapping = cfg["codex"]["ticket_checks"]
    jobs, _, fingerprint = proof.ticket_schedule(cfg)
    proof.ticket_policy(cfg, jobs)
    known = {label for label, _, _ in jobs}
    passes = 2 if (cfg.get("delivery") or {}).get("publish_tickets") is True else 1
    cost = 1 + passes
    initial_cost = passes if returned is not None else cost
    if not isinstance(mapping, dict) or not picks or budget < initial_cost * len(picks) + 2:
        raise ship.Stop("Reserve a builder and review for each change plus final verification.")
    for key, _ in picks:
        ids = mapping.get(key)
        if (not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i in known for i in ids)
                or len(set(ids)) != len(ids)):
            raise ship.Stop(f"Map {key} to distinct approved check IDs before dispatch.")
        proof.portable_checks(cfg, ids, jobs)
    if len(picks) > 1 and len({label for key, _ in picks for label in mapping[key]}) != sum(
            len(mapping[key]) for key, _ in picks):
        raise ship.Stop("Shared checks require serial ticket work or a single combined change.")
    from collections import Counter
    import gwstack_context as context
    from gwstack_runner import budget_left
    repo = cfg["repo"]
    origin = context.fingerprint(repo)
    live = head
    remaining = budget - 2 # always retain the final sweep and review
    held, running, reserved, finished = {}, {}, Counter(), []
    waits, retried, claimed = {}, set(), set()

    def note(event, key, dep):
        if planning:
            planning(dict(event=event, ticket=key, prerequisite=dep, revision=live))

    def skipped():
        return set(held) | {key for key, dep in waits.items() if dep not in finished}
    width = width_for(cfg["codex"])
    rounds = gwstack.load_config(repo)["limits"]["review_rounds"]

    def guard(phase):
        ship.pin(cfg, branch, live)
        if paused(cfg) or context.fingerprint(repo) != origin:
            raise ship.Stop("Paused or approved intent changed during review.")
        if authorize:
            authorize(phase, branch, live)

    if returned is not None:
        guard("ship")
        returned.prepare(cfg, branch, head, picks)
        guard("ship")

    def admit():
        options = select(cfg, width + 2, skip=skipped() | set(running), running=set(running))
        for key, paths in options:
            if key in held or key in running:
                continue
            if returned is not None and (key, paths) not in picks:
                continue
            labels = mapping.get(key)
            if (not isinstance(labels, list) or not labels or any(not isinstance(i,str) or i not in known for i in labels)
                    or len(labels) != len(set(labels))):
                raise ship.Stop(f"Map {key} to distinct approved check IDs before dispatch.")
            proof.portable_checks(cfg, labels, jobs)
            if any(queue._overlap(queue._paths(paths), queue._paths(p)) or set(labels) & set(mapping[k])
                   for k, (p, _) in running.items()):
                continue
            if remaining - sum(reserved.values()) < initial_cost:
                break
            if len(running) >= width:
                break
            guard("ship")
            if cfg.get("_admit_unit"):
                cfg["_admit_unit"](key, live, "pickup")
            if progress and key not in claimed:
                progress.claim_unit(key, live)
            claimed.add(key)
            if key in waits:
                note("resumed", key, waits.pop(key))
            reserved[key] = initial_cost
            running[key] = paths, asyncio.create_task(lane(key, paths, live))

    async def lane(key, paths, head):
        nonlocal remaining, live
        with tempfile.TemporaryDirectory(prefix="gwstack-unit-") as tmp:
            root = Path(tmp)
            i = 0
            guard("ship")
            _clone(repo, branch, head, root / "0")
            worker = dict(cfg, repo=str(root / str(i)), _ticket=key, _allowed_paths=paths, _pr_base=head)
            if proof.portable_checks(cfg, mapping[key], jobs):
                worker["_ticket_inputs"] = proof.TicketInputs(repo, key, mapping[key], fingerprint,
                                                             portable=cfg if proof.portable_only(cfg) else None)
            # A tracked starter status can still say paused. Only the guarded parent
            # supplies live run state to a new private checkout.
            guard("ship")
            gwstack.save_status(worker["repo"], gwstack.load_status(repo))
            attempts_log = []

            def retain_held(tip, reason):
                # Local diagnostic ref only. Ineligible for publication or a passed receipt.
                ref = "refs/gwstack/held/" + tip
                gwstack.git(repo, "fetch", "--no-tags", "--no-write-fetch-head", worker["repo"], tip + ":" + ref)
                save(Path(cfg["state_dir"]) / "held-units" / (tip + ".json"),
                     dict(ticket=key, branch=branch, base=head, head=tip, ref=ref,
                          rounds=attempts_log, status="held", reason=reason[:400]))

            previous_severity = None
            if authorize:
                worker["_before_commit"] = lambda *_: guard("commit")
            request = f"Only implement and test {key}. Allowed paths: {', '.join(paths)}."
            request += owners.supply(repo, key, worker["repo"])
            import gwstack_coverage
            acceptance = gwstack_coverage.assigned(repo, key)
            request += acceptance
            project = gwstack.size_config(repo)
            limit = min(project["limits"]["commit_lines"], review.review_config(repo)["max_auto_lines"])
            counted = [p for p in paths if gwstack.counts_for_size(p, project)]
            request += (f" Keep the change within {limit} non-test additions plus deletions. "
                        f"Counted paths: {', '.join(counted)}. Check the diff including new files. "
                        "Keep code readable, respect existing contracts, preserve all tests and acceptance criteria. "
                        "Never minify, move code into tests or suppress coverage to meet the limit.")
            tip, repair, seen, stronger = head, "", set(), False

            async def call(phase, job):
                nonlocal remaining
                guard(phase)
                if returned is not None:
                    returned.current(key)
                if not reserved[key] or remaining < 1 or budget_left(cfg) < 1:
                    raise ship.Stop("Unit allowance expired.")
                remaining -= 1
                reserved[key] -= 1
                if paused(worker):
                    raise ship.Stop("Ticket checkout is paused.")
                worker["_phase"] = phase
                worker["_cli_activity"] = lambda target: activity(key, phase, target)
                if "_ticket_inputs" in worker and callable(cfg.get("_unit_scope")):
                    cfg["_unit_scope"](worker["repo"])
                codex.preflight(worker, phase)
                step = await paid(worker, 1, job)
                step.update(unit=key, unit_phase=phase, unit_base=head)
                history.append(step)
                guard(phase)
                return step

            attempts = (itertools.count(1) if cfg["loop"]["max_cycles"] == "continuous"
                        else range(1, rounds + 1))
            for attempt in attempts:
                if attempt > 1:
                    if remaining - sum(reserved.values()) + reserved[key] < cost:
                        raise ship.Stop(f"Insufficient repair and recheck allowance for {key}.")
                    reserved[key] = cost
                    # Publication reviews must stay on the original base. Sibling changes
                    # still face overlap checks and the full integrated test suite.
                    if passes == 1 and head != live and tip != head:
                        # A repair can inspect completed siblings, but never edit outside this claim.
                        guard("ship")
                        refreshed = Path(tmp) / f"repair-{attempt}"
                        try:
                            tip = _refresh_repair(cfg, worker, branch, head, tip, live, paths, refreshed / "0")
                        except subprocess.CalledProcessError as exc:
                            raise ship.Stop(f"Cannot refresh {key} safely for repair.") from exc
                        root, head = refreshed, live
                        worker.update(repo=str(root / "0"), _pr_base=head)
                        for stale in ("_proof", "_scope_review"):
                            worker.pop(stale, None)
                        gwstack.save_status(worker["repo"], gwstack.load_status(repo))
                        proof.confirm(worker, branch, tip, fingerprint)
                        if callable(cfg.get("_unit_scope")):
                            try:
                                cfg["_unit_scope"](worker["repo"])
                            except (OSError, ValueError, RuntimeError) as exc:
                                raise ship.Stop(f"{key} failed verification scope after refresh.") from exc
                        guard("ship")
                        repair += ("\nReviewed sibling work has landed in this checkout. Inspect the new "
                                   "implementation and rerun the affected checks. Write ownership is unchanged.")
                stalled = False
                worker["_escalated"] = stronger
                if returned is not None and attempt == 1:
                    guard("ship")
                    step = returned.import_lane(worker, key, head)
                    guard("ship")
                    history.append(dict(step, spell="import", unit=key, unit_phase="import", unit_base=head))
                else:
                    step = await call("ship", lambda: runner(worker, "ship", request + repair, 1))
                worker.pop("_escalated", None)
                checkout = worker["repo"]
                start, tip = tip, gwstack.git(checkout, "rev-parse", "HEAD").strip()
                # Only a host-calculated size rejection on the first isolated attempt can
                # restart. Never carry an unreviewed dirty tree into an approved session.
                size = step.get("size_hold")
                if (size and attempt == 1 and head == tip and not step["ok"]
                        and remaining - sum(reserved.values()) + reserved[key] >= cost
                        and cfg["codex"].get("escalate", True) and (cfg["loop"]["max_cycles"] == "continuous" or rounds > 1)):
                    guard("ship")
                    stronger = True
                    codex.target(dict(worker, _escalated=True), "ship")
                    root = root / "retry"
                    root.mkdir()
                    _clone(checkout, branch, head, root / "0")
                    worker["repo"] = str(root / "0")
                    worker["_size_retry"] = True
                    gwstack.save_status(worker["repo"], gwstack.load_status(repo))
                    repair = (f"\nFresh checkout. Prior attempt exceeded the size limit: {size['counted']} "
                              f"counted lines. Simplify the implementation while meeting every requirement. "
                              "If it cannot fit safely, report the necessary split.")
                    continue
                dep = wait_request(step, key, branch, head, mapping)
                if dep and attempt == 1 and head == tip and (key, dep) not in retried:
                    ship.pin(worker, branch, head)
                    guard("ship")
                    rows = gwstack.plan_tickets(Path(repo, ".engine/plan.md").read_text(encoding="utf-8-sig"), strict=True)
                    check_edge(rows, key, dep, waits, finished)
                    retried.add((key, dep))
                    waits[key] = dep
                    note("waiting", key, dep)
                    return
                report = ship.result(step, "ship", branch, tip)
                if (report["outcome"] != "done" or
                        gwstack.git(checkout, "--no-replace-objects", "rev-list", "--parents", "-1", tip).split() != [tip, start]):
                    raise ship.Stop(f"{key} needs one tested commit per attempt.")
                changed = _changes(checkout, start, tip)
                if (not changed or sorted(changed) != sorted(report.get("changed_files", []))
                        or any(p.startswith(".engine/") or not any(p == a or p.startswith(a.rstrip("/") + "/")
                               for a in paths) for p in changed)):
                    raise ship.Stop(f"{key} exceeded its approved paths.")
                ship.pin(worker, branch, tip)
                guard("ship")
                if passes > 1 and start != head:
                    tip = _project_repair(worker, tmp, branch, head, start, tip, key)
                    report = dict(report, head=tip)
                    guard("ship")
                if callable(cfg.get("_unit_scope")):
                    try:
                        cfg["_unit_scope"](checkout)
                    except (ship.Stop, ValueError) as exc:
                        reason = f"{key} failed verification scope validation before review."
                        retain_held(tip, reason)
                        raise ship.Stop(reason) from exc
                try:
                    evidence = await check(worker, branch, tip, fingerprint, mapping[key])
                except proof.CheckFailed as exc:
                    proof.confirm(worker, branch, tip, fingerprint)
                    reason = str(exc)
                    repair = "\nRepair the failing check without weakening it. " + reason
                    reason = getattr(exc, "label", "") or reason
                else:
                    worker.update(_proof=evidence, _scope_review=(
                        f"\nTicket review only for {key}. Inspect the entire diff from {head} to {tip}, "
                        "including its tests. Inspect dependencies across the checkout read-only. Read the "
                        "plan for shared contracts. Check this side against the agreement and flag missing "
                        "ownership. Verify the assigned acceptance criteria. The listed checks "
                        "cover only this change. Full integration and release readiness are separate."
                        + acceptance + repair))
                    for _ in range(passes):
                        result = await call("review", lambda: reviewer(worker, branch, tip, 1))
                        proof.confirm(worker, branch, tip, fingerprint)
                        verdict = ship.result(result, "review", branch, tip)
                        attempts_log.append(dict(head=tip, base=head, verdict=verdict["verdict"], risk=verdict["risk"],
                                                 checks=[x["id"] for x in evidence["checks"]], findings=verdict["findings"]))
                        if verdict["verdict"] != "clean":
                            break
                        if verdict["risk"] != "low" or any(f["priority"] != "blue" for f in verdict["findings"]):
                            retain_held(tip, verdict["summary"])
                            raise ship.Stop(f"{key} needs separate risk review before integration.")
                    host = cfg.get("_host_verify")
                    if verdict["verdict"] == "clean" and host is not None:
                        # Single event loop serializes private checks with admission and fast-forward.
                        # The host stages only committed blobs on the current integration baseline.
                        guard("ship")
                        delta = _changes(checkout, head, tip)
                        if not delta or set(delta) & set(_changes(repo, head, live)):
                            raise ship.Stop(f"Concurrent work changed {key} before private verification.")
                        outcome = host(key, checkout, head, tip, live, delta)
                        guard("ship")
                        proof.confirm(worker, branch, tip, fingerprint)
                        if outcome not in ("pass", "regression"):
                            retain_held(tip, "Private verification unavailable.")
                            raise ship.Stop(f"{key} lacks confirmed independent host evidence.")
                        attempts_log[-1]["private_check"] = outcome
                        if outcome == "regression":
                            # Never forward private paths, output or fixture contents to a model.
                            verdict = dict(verdict, verdict="changes", findings=[dict(
                                priority="yellow", title=f"{key} failed the independent host regression",
                                evidence="The frozen host suite passed before this change. Reproduce the "
                                "regression with synthetic inputs for the approved acceptance criteria. "
                                "Keep coverage intact and add a regression test.")])
                    if verdict["verdict"] == "clean":
                        def current():
                            guard("ship")
                            if returned is not None:
                                returned.current(key)
                            # A newly released sibling must not evict an already reviewed lane.
                            others = (set(mapping) - {key} if cfg["codex"].get("rolling_queue") is True
                                      else set(running) - {key})
                            if (key, paths) not in select(
                                    cfg, width + 2, skip=skipped() | others,
                                    running=set(running) - {key}):
                                raise ship.Stop(f"Eligibility changed during review of {key}.")
                        current()
                        delta = _changes(checkout, head, tip)
                        if not delta or any(p in _changes(repo, head, live) for p in delta):
                            raise ship.Stop(f"Concurrent work changed {key}. Reconcile before landing.")
                        candidate = dict(step, reviewed_head=tip, report=dict(report, changed_files=sorted(delta)))
                        # Retain the exact reviewed commit after the disposable checkout closes.
                        ref = "refs/gwstack/reviewed/" + tip
                        gwstack.git(repo, "fetch", "--no-tags", "--no-write-fetch-head", checkout, tip + ":" + ref)
                        record = dict(ticket=key, branch=branch, base=head, head=tip, ref=ref, rounds=attempts_log,
                                      status="reviewed")
                        path = Path(cfg["state_dir"]) / "units" / (tip + ".json")
                        save(path, record)
                        current()
                        if cfg.get("_admit_unit"):
                            cfg["_admit_unit"](key, live, "integrate")
                        live = _integrate(cfg, root, branch, live, [(key, paths)], [candidate], paused,
                                          base=head, guard=current)
                        guard("ship")
                        save(path, dict(record, status="integrated", integrated=live, repo=str(Path(repo).resolve())))
                        if host is not None:
                            cfg["_host_integrated"](key, tip, live)
                            guard("ship")
                        if on_integrated:
                            on_integrated(live)
                        if progress:
                            progress.finish_unit(key, live)
                        finished.append(key)
                        return
                    if verdict["verdict"] != "changes":
                        raise ship.Stop(f"{key} review held. " + verdict["summary"][:400])
                    repair = feedback(verdict)
                    severity = tuple(sum(f["priority"] == p for f in verdict["findings"]) for p in ("red", "yellow"))
                    stalled = previous_severity is not None and severity >= previous_severity
                    previous_severity = severity
                    reason = json.dumps(sorted((f["priority"], f["title"].casefold()) for f in
                                              verdict["findings"] if f["priority"] != "blue"))
                if reason in seen or stalled:
                    if stronger or not cfg["codex"].get("escalate"):
                        raise ship.Stop(f"{key} repeated a failure without progress.")
                    stronger = True
                    repair += "\nReproduce this recurring root cause and add an executable regression. Check sibling paths."
                    codex.target(dict(worker, _escalated=True), "ship")
                seen.add(reason)
            raise ship.Stop(f"{key} still needs corrections after {rounds} attempts.")

    try:
        while True:
            admit()
            if not running:
                break
            done, _ = await asyncio.wait([item[1] for item in running.values()], return_when=asyncio.FIRST_COMPLETED)
            for key, (_, task) in list(running.items()):
                if task not in done:
                    continue
                del running[key], reserved[key]
                try:
                    task.result()
                except ship.Stop as exc:
                    held[key] = str(exc)
    finally:
        # Never delete an active worker checkout while its native CLI still owns it.
        if running:
            await asyncio.gather(*(task for _, task in running.values()), return_exceptions=True)
    for key, dep in waits.items():
        held[key] = f"Waiting for reviewed prerequisite {dep}. Check eligibility and remaining allowance."
    if held:
        raise ship.Stop("Held work. " + " ".join(f"{k}: {v}" for k, v in held.items())[:900])
    if not finished:
        raise ship.Stop("No eligible ticket has an approved check and budget.")
    return live
