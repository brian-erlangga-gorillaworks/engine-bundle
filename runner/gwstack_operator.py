"""Run a reviewed return on the operator. Worker grants never carry delivery credentials."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import shlex
from types import SimpleNamespace
import shutil
import subprocess
import tempfile

import gwstack_batches as batches
import gwstack_private_progress as relay
import gwstack_prepare as preparation
import gwstack_sequence as sequence

r = batches.r
require = relay.require
digest = relay.digest


def _join_groups(destination, branch, base, groups, guard):
    """Assemble disjoint checkpoint trees in a new local clone. No receipt or publication."""
    git = r.gwstack.git
    dest = str(destination)
    require(len(groups) >= 2 and not destination.exists(), "Use a new combined checkout.")
    guard()
    first = groups[0]
    r.parallel._clone(first["repo"], branch, first["head"], destination)
    all_changes, tickets = {}, set()
    plan = ".engine/plan.md"
    for index, group in enumerate(groups):
        source, head = group["repo"], group["head"]
        guard()
        require(git(source, "--no-replace-objects", "merge-base", base, head).strip() == base,
                "Checkpoint does not descend from the approved base.")
        expected = {}
        for unit in group["units"]:
            key, tip = unit["ticket"], unit["head"]
            ref = "refs/gwstack/reviewed/" + tip
            require(key not in tickets and tip and unit["base"] == base and unit["ref"] == ref
                    and git(source, "rev-parse", "--verify", ref).strip() == tip
                    and git(source, "--no-replace-objects", "rev-list", "--parents", "-1", tip).split() == [tip, base],
                    "Missing or stale reviewed ticket.")
            delta = r.parallel._changes(source, base, tip)
            paths = group["paths"][key]
            require(delta and all(not path.startswith(".engine/") and
                    any(path == p or path.startswith(p.rstrip("/") + "/") for p in paths) for path in delta)
                    and not delta.keys() & (expected.keys() | all_changes.keys()),
                    "Ticket overlap or changed file outside the approved scope.")
            expected.update(delta)
            tickets.add(key)
        actual = r.parallel._changes(source, base, head)
        require(actual.pop(plan, None) and expected and actual == expected, "Unreviewed checkpoint changes.")
        if index:
            patch = subprocess.check_output(["git", "-C", source, "--no-replace-objects", "diff", "--binary",
                   "--no-ext-diff", "--no-textconv", "--no-renames", base, head, "--", ".", ":(exclude)" + plan])
            subprocess.run(["git", "-C", dest, "apply", "--index", "-"], input=patch,
                           check=True, capture_output=True)
        all_changes.update(expected)
    # Recreate the only permitted metadata update directly from the approved base.
    git(dest, "restore", "--source", base, "--worktree", "--staged", "--", plan)
    r.parallel._mark(destination / plan, tickets)
    git(dest, "add", "--", plan)
    tree = git(dest, "write-tree").strip()
    actual = r.parallel._changes(dest, base, tree)
    require(actual.pop(plan,None) and actual == all_changes, "Joint tree differs from the reviewed tickets.")
    guard()
    git(dest, "commit", "-qm", "Combine independently reviewed groups for integrated verification")
    head, parent, committed = git(dest, "show", "-s", "--format=%H %P %T", "HEAD").split()
    require(parent == first["head"] and committed == tree and not git(dest,"status","--porcelain").strip(),
            "Joint checkout changed.")
    guard()
    return dict(head=head, tree=tree, base=base, tickets=sorted(tickets), qa_ready=False, dispatch=False)


def _host_checks(cfg, candidate, report, inputs, guard):
    """Full host checks in a disposable local join. No model, remote or tracker access."""
    source = Path(cfg["repo"]).resolve()
    branch, head = cfg["delivery"]["feature"], report["head"]
    require(cfg["provider"] == "codex" and not cfg.get("desk") and not r.proof.portable_only(cfg)
            and not any(k.startswith("_") for k in cfg) and source != candidate
            and not r.gwstack.git(str(candidate), "remote").strip(),
            "Use an isolated host checkout and operator profile.")
    local = dict(cfg, repo=str(candidate))
    guard()
    r.ship.pin(local, branch, head)
    r.proof.confirm(cfg, branch, report["base"], inputs)
    _host_samples(source, candidate)
    r.proof.confirm(local, branch, head, inputs)
    return _verify_host(cfg, local, branch, head, report, inputs, guard)


def _host_samples(source, candidate):
    """Only materialize the approved ignored inputs in a disposable host checkout."""
    hashes = r.proof._inputs(str(source))[3]
    for name, expected in hashes:
        path = Path(name)
        if path.parts[:2] != ("golden", "files"):
            continue
        rel = Path(".engine") / path
        original, target = source / rel, candidate / rel
        require(original.resolve() == original and original.is_file()
                and target.resolve() == target and not os.path.lexists(target)
                and r.gwstack.git(str(candidate), "check-ignore", "--", rel.as_posix()).strip()
                and r.proof._digest(original) == expected, "Private fixture is missing, tracked or redirected.")
        target.parent.mkdir(parents=True, exist_ok=True)
        with original.open("rb") as src, target.open("xb") as dst:
            shutil.copyfileobj(src, dst)


def _verify_host(cfg, local, branch, head, report, inputs, guard):
    prefix = r.codex.verification_prefix(local)
    require(prefix, "Host verification requires a sandbox.")
    env = r.proof.environment([cfg["linear"]["api_key_env"]])
    env.update(GWSTACK_PHASE="verification", GWSTACK_HEADLESS="1", GWSTACK_LINEAR="off")

    def authorize(command):
        guard()
        return r.guard_bash(command, cfg["protected_branches"])

    checks = r.proof.run(local, branch, head, inputs, prefix=prefix, env=env, guard=authorize)
    guard()
    r.proof.confirm(cfg, branch, report["base"], inputs)
    r.proof.confirm(local, branch, head, inputs)
    require(checks["head"] == head and checks["inputs"] == inputs and checks["checks"]
            and "scope" not in checks, "Incomplete integrated checks.")
    # A pass is evidence for this assembly only. A feature sweep and independent
    # review on the actual delivery checkout are still mandatory.
    return dict(**report, checks=checks["checks"], cases=checks["cases"], inputs=inputs)


def worker_scope(cfg, report, probe):
    """Match the staged worker against the complete Git tree, including deliberately new tests."""
    require(report.get("status") == "window_checked" and not report["holds"]
            and probe.get("state") == "ready", "Refresh both operator and worker preflight.")
    plan = report["queue"]["next"]["plan"]
    cfg = batches.window_config(cfg, report["queue"])
    ids = {key: group[0] for key, group in plan["tasks"].items()}
    allowed = sorted(ids.values())
    require(probe["ids"] == ids and sorted(probe["tickets"]) == allowed
            and sorted(probe["initial"]) == allowed, "Worker package does not match this window.")
    head = report["head"]
    r.ship.pin(cfg, cfg["delivery"]["feature"], head)
    rows = r.delivery.publication_scope(cfg, head)
    scope, _ = source_scope(cfg["repo"], head, rows)
    declared = relay.files.fields(scope)
    require(declared.get("new_tests", {}) == probe.get("test_candidates", {})
            and declared.get("new_sources", {}) == probe.get("source_candidates", {})
            and probe["host_return"] == relay.files.version(declared),
            "Filtered or undeclared file in worker scope.")
    r.ship.pin(cfg, cfg["delivery"]["feature"], head)
    return scope


def _source_tree(repo, head):
    require(r.shadow.SHA.fullmatch(head), "Missing ticket source revision.")
    raw = subprocess.check_output(["git", "--no-replace-objects", "-C", str(repo),
                                   "ls-tree", "-rz", "--full-tree", head],
                                  timeout=90, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    tree = {}
    for line in raw.rstrip(b"\0").split(b"\0"):
        meta, name = line.split(b"\t", 1)
        tree[name.decode()] = meta.split()
    return tree


def source_scope(repo, head, rows):
    """Derive the return shape from Git before filtering the worker's source archive."""
    require(rows, "Missing ticket source revision.")
    tree = _source_tree(repo, head)
    scope = {}
    for issue, row in rows.items():
        paths = sorted(row["touches"])
        r.owners.path_scope(paths)
        missing = [p for p in paths if p not in tree]
        require(len(set(paths)) == len(paths) and all(tree[p][0] == b"100644" for p in paths if p in tree),
                "Only regular approved product sources can enter the return channel.")
        entry = dict(key=row["id"], paths=paths)
        entry.update(relay.files.classify(missing))
        scope[issue] = entry
    declared = relay.files.fields(scope)
    relay.files.check_absent(lambda *_: b"\0".join(n.encode() for n in tree) + b"\0",
                             relay.files.names(declared.get("new_tests", {})),
                             sources=relay.files.names(declared.get("new_sources", {})))
    blobs = {name: tree[name][2].decode() for row in scope.values() for name in row["paths"] if name in tree}
    return scope, blobs


def package_inputs(cfg, head, tasks):
    """Derive comparable host and worker identities without exporting any fixture or command."""
    policy = cfg["delivery"]
    require(tasks and all(isinstance(v, list) and len(v) == 1 for v in tasks.values())
            and r.shadow.SHA.fullmatch(head), "Missing exact package selection.")
    issues = [v[0] for v in tasks.values()]
    require(set(issues) <= set(policy["tickets"]) and len(set(issues)) == len(tasks)
            and not any(r.delivery.owner_flow(policy, key) for key in issues), "Unexpected worker tickets.")
    repo = cfg["repo"]
    plan = r.shadow.git(repo, "--no-replace-objects", "show", head + ":.engine/plan.md").lstrip("\ufeff")
    bindings = r.gwstack.plan_bindings(plan, issues)
    require({row["id"]: [key] for key, row in bindings.items()} == tasks,
            "Task identity differs from the committed plan.")
    scope, blobs = source_scope(repo, head, bindings)
    contract = r.gwstack.load_yaml(r.shadow.git(repo, "--no-replace-objects", "show",
                                                head + ":.engine/golden/golden.yaml").lstrip("\ufeff"))
    checks = cfg["codex"]["ticket_checks"]
    selected = {key: checks[key] for key in tasks}
    commands = _command_ids(contract["checks"], selected)
    allowed = cfg["codex"].get("portable_ticket_checks")
    require(isinstance(allowed, list) and set(commands) <= set(allowed)
            and not set(tasks).intersection(policy.get("host_only_checks", {})),
            "Keep operator checks on the original host.")
    return dict(head=head, scope=scope, blobs=blobs, commands=commands, dispatch=False)


def _command_ids(cases, mapping):
    result = {}
    for key, labels in mapping.items():
        require(type(labels) is list and labels, "Missing worker checks.")
        for label in labels:
            suffix = label.removeprefix("checks.")
            require(suffix.isascii() and suffix.isdecimal() and 1 <= int(suffix) <= len(cases)
                    and label == "checks." + str(int(suffix)) and label not in result,
                    "Ambiguous portable check label.")
            case = cases[int(suffix)-1]
            require(case.get("execution") != "host" and case.get("accepts_ticket") == key,
                    "Check belongs to a different ticket or to the private host.")
            for field in ("run", "broken_run"):
                if field == "run" or field in case:
                    r.proof._command(case.get(field), label)
            result[label] = digest([key, case["run"], case.get("broken_run")])
    require(len(result) == len(set(result.values())), "Duplicate ticket commands need explicit reconciliation.")
    return result


def match_package_checks(inputs, cases, mapping):
    """Match a renumbered portable inventory by ticket and both commands, never by position."""
    worker = _command_ids(cases, mapping)
    require(len(worker) == len(cases) and set(worker.values()) == set(inputs["commands"].values()),
            "Filtered check inventory differs from the approved host commands.")
    inverse = {value: key for key, value in worker.items()}
    return {key: inverse[value] for key, value in inputs["commands"].items()}


def check_package_sources(inputs, entries, read):
    """Compare writable source bytes with the pinned Git tree. Never fill omissions from disk."""
    names = {}
    for name in entries:
        require(name.casefold() not in names, "Duplicate or ambiguous worker path.")
        names[name.casefold()] = name
    missing, changed = [], []
    for name, oid in inputs["blobs"].items():
        if names.get(name.casefold()) != name:
            missing.append(name)
            continue
        data = read(name)
        actual = hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()
        if actual != oid:
            changed.append(name)
    require(not missing and not changed, f"Refresh worker sources. Missing {len(missing)}, changed {len(changed)}.")
    additions = relay.files.fields(inputs["scope"])
    relay.files.check_absent(lambda *_: b"\0".join(n.encode() for n in names.values()) + b"\0",
                             relay.files.names(additions.get("new_tests", {})),
                             sources=relay.files.names(additions.get("new_sources", {})))


def _driver_paths(command, tree, tests):
    """Collect explicit inputs. Runtime dependencies still need a real sandbox trial."""
    parts = shlex.split(command)
    for i, part in enumerate(parts):
        flag, _, value = part.partition("=") if part.startswith("-") else ("", "", part)
        if not value:
            continue
        if flag == "--prefix" or (i and parts[i-1] == "--prefix"):
            prefix = value.rstrip("/")
            value = "package.json" if prefix == "." else prefix + "/package.json"
        if value.startswith("./"):
            value = value[2:]
        engine = value.startswith("<engine>/")
        path = value.removeprefix("<engine>/")
        if not (engine or path in tree or path in tests or flag == "--test" or
                path.lower().endswith((".py", ".js", ".ts", ".mjs", ".cjs", ".csproj",
                                       ".sln", ".ps1", ".sh", ".cs", ".json"))):
            continue
        require(not set(path.split("/")).intersection({"", ".", ".."}) and not any(
                c in path for c in "\\:\0"), "Nonportable command input.")
        if engine:
            require(path.startswith("scripts/") and path.endswith(".py"), "Invalid engine driver.")
            yield "engine", path
        elif path in tree:
            require(tree[path][0] in (b"100644", b"100755"), "Expected a regular check input.")
            yield "source", path
        else:
            require(path in tests and flag == "--test", "Missing check driver or undeclared test input.")


def qualify_package(repo, inputs, cases, mapping, entries, read, engine_files):
    """Read-only preflight for explicitly referenced files in the filtered worker input."""
    labels = match_package_checks(inputs, cases, mapping)
    tree = _source_tree(repo, inputs["head"])
    tests = {entry["key"]: entry.get("new_tests", []) for entry in inputs["scope"].values()}
    require(set(tests) == set(mapping), "Different check and return scopes.")
    drivers, engine = {}, {}
    for case in cases:
        for command in ("run", "broken_run"):
            if command not in case:
                continue
            for kind, path in _driver_paths(case[command], tree, tests[case["accepts_ticket"]]):
                if kind == "source":
                    drivers[path] = tree[path][2].decode()
                else:
                    source = Path(r.gwstack.ROOT) / path
                    require(source.is_file() and source.resolve() == source,
                            "Missing pinned engine driver.")
                    engine[path] = hashlib.sha256(source.read_bytes()).hexdigest()
                    require(engine_files.get(path) == engine[path], "Worker engine driver changed.")
    check_package_sources(dict(inputs, blobs={**inputs["blobs"], **drivers}), entries, read)
    return dict(head=inputs["head"], checks=labels, drivers=drivers, engine=engine, dispatch=False)


def _project(cfg):
    # Independent groups use clean clones at the same published revision. All other
    # settings (including the external state and exact policies) must stay pinned.
    return digest({k: v for k, v in cfg.items() if k != "repo"})


def _assignment(record):
    return {k: record[k] for k in ("project", "repository", "host", "slot", "engine")}


def north_star_preview(cfg, record, remote, query, *, previous=None):
    """Desk check and recheck. Never reuse an offer from a local-only worker."""
    report = (batches.preflight(cfg, query) if previous is None
              else previous.next_report(cfg, record, query))
    queue = report["queue"]
    coverage = queue["coverage"]
    policy = cfg["delivery"]
    require(report["status"] == "window_checked" and not report["holds"]
            and coverage["mapped"] == coverage["total"] == queue["count"]
            and not coverage["missing"] and policy["repository"] == record["repository"]
            and policy["linear_project_id"] == record["project"],
            "Reconcile the approved full queue and operator release before activation.")
    first = queue["next"]["plan"]["tasks"]
    preparation.check_pickup(policy,[issue for group in first.values() for issue in group],r.delivery.api)
    probe = remote(record, "check")
    execution = probe["execution"]
    if previous is not None:
        previous.validate_successor(cfg, execution, report)
    require(all(record[k] == execution[k] for k in (
        "project", "host", "slot", "repository", "branch", "head", "base", "config", "engine", "scope"))
        and execution["targets"] == policy["worker_targets"]
        and execution["session_limit"] == cfg["codex"]["run_sessions"],
        "Worker assignment or runtime changed.")
    paths = worker_scope(cfg, report, probe)
    binding = approval_inputs(cfg, report, execution, paths)
    if "landing_repo" in policy:
        landing_config(cfg, report["head"])
    return dict(binding=binding, report=report, paths=paths, execution=execution)


def landing_config(cfg, expected):
    """Keep the combined local review tree intact while CI tracks the published feature."""
    rule = cfg["delivery"]
    root = Path(rule.get("landing_repo", cfg["repo"]))
    require(root.is_absolute() and root.resolve() == root and root.is_dir()
            and not Path(cfg["state_dir"]).resolve().is_relative_to(root),
            "Pin an external, existing delivery checkout.")
    if "landing_repo" in rule:
        review = Path(cfg["repo"]).resolve()
        require(not root.is_relative_to(review) and not review.is_relative_to(root),
                "Keep the delivery checkout separate from the review tree.")
    selected = dict(cfg, repo=str(root))
    require(not r.paused(selected) and r.shadow.origin(str(root)) == rule["repository"],
            "Delivery checkout paused or unrelated.")
    r.ship.pin(selected, rule["feature"], expected)
    r.delivery.check_ref(rule["repository"], rule["feature"], expected)
    return selected


async def north_star_run(cfg, record, remote, query, approval, grant, current, make_session, notify,
                         *, previous=None, delivery_config=None, check_offer=None):
    """One Desk-owned dispatch under the caller's held fleet claim. No independent launch path."""
    seal = digest(approval)
    require(current(seal) is True and approval["approved"] is True
            and digest(grant) == approval["grant"] and approval["run"] == grant["run"],
            "Recheck the full delivery consent.")
    preview = north_star_preview(cfg, record, remote, query, previous=previous)
    if check_offer is not None:
        check_offer(preview["report"])
    if delivery_config is not None:
        policy = cfg["delivery"]
        require(delivery_config and policy.get("landing_repo") and policy.get("engine_ci")
                and policy.get("open_ready_prs") is True and not previous
                and not preview["report"]["queue"]["deferred"],
                "Automatic delivery needs the complete reviewed scope and a verified landing checkout.")
    paths = preview["paths"]
    additions = relay.files.fields(paths)
    permitted = {"execution", "run", "approval", "expires", "active"} | additions.keys()
    require(preview["binding"] == approval["inputs"] and preview["execution"] == grant["execution"]
            and set(grant) == permitted and all(grant[key] == rows for key, rows in additions.items())
            and current(seal) is True and digest(approval) == seal,
            "Offer or worker scope changed. Check again.")
    session = make_session(paths, grant)
    window = Window(cfg, preview["report"], grant, session, query, approval, current, previous=previous)
    status = window.exchange(lambda worker, receive: remote(record, "run", worker, receive))
    if status == "returned":
        await window.review(notify)
    if window.state == "ci" and delivery_config is not None:
        await window.deliver(delivery_config)
    return window


async def north_star_groups(cfg, provision, remote, query, make_session, notify, config, destination):
    """Drive independent groups under a held fleet claim. Never mint or reuse a grant here.

    provision(previous, remaining) returns the next isolated operator config, machine
    record, approval, worker grant and live revocation callback. Policy is immutable.
    A group is eligible only when later groups wait for capacity, not a real dependency.
    """
    rule = cfg["delivery"]
    require(config and rule.get("landing_repo") and rule.get("engine_ci") and
            rule.get("open_ready_prs") is True and not Path(destination).exists(),
            "Supply the complete approved release profile and a fresh assembly path.")
    profile = _project(cfg)
    remaining = set(rule["tickets"])
    require(remaining and len(remaining) == len(rule["tickets"]), "Missing full delivery scope.")
    previous, used = None, set()
    while remaining:
        candidate, record, approval, grant, current = provision(previous, tuple(sorted(remaining)))
        require(_project(cfg) == profile == _project(candidate) and grant["run"] not in used,
                "Profile changed or worker grant repeated.")
        used.add(grant["run"])
        admitted = set()

        def check(report):
            queue = report["queue"]
            selected = {v[0] for v in queue["next"]["plan"]["tasks"].values()}
            if previous is None and selected != remaining:
                labels, paths = set(), []
                for row in r.delivery.publication_scope(candidate, report["head"]).values():
                    checks = candidate["codex"]["ticket_checks"][row["id"]]
                    owned = batches.queue._paths(row["touches"])
                    require(owned and not (paths and batches.queue._overlap(paths, owned))
                            and not labels.intersection(checks),
                            "The queue needs a dependency-aware plan before dispatch.")
                    labels.update(checks)
                    paths.extend(owned)
            require(selected and selected <= remaining and not set(queue["holds"]).intersection(remaining)
                    and all(queue["deferred"].get(k) in (["worker_capacity"], ["separate_window"])
                            for k in remaining - selected), "A dependency or hold prevents independent grouping.")
            admitted.update(selected)

        window = await north_star_run(candidate, record, remote, query, approval, grant, current,
                                      make_session, notify, previous=previous, check_offer=check)
        require(admitted and set(window.bindings) == admitted, "Unexpected worker assignment.")
        remaining.difference_update(admitted)
        if window.state == "ci":
            require(not remaining and previous is None, "Partial release cannot enter delivery.")
            await window.deliver(config)
            return window
        if window.state != "integrated":
            return window
        previous = window
    release = JoinedRelease(cfg, previous, destination)
    await release.run(config)
    return release


def approval_inputs(cfg, report, execution, scope):
    """Pin the queue, eligibility and machine independently of the later worker run ID."""
    require(report.get("status") == "window_checked" and not report["holds"]
            and report["delivery"]["status"] == "prerequisites_present"
            and report["head"] == report["queue"]["head"] == report["delivery"]["remote_head"],
            "Full run preflight is not current.")
    profile = batches.window_config(cfg, report["queue"])
    policy = profile["delivery"]
    require(execution["project"] == policy["linear_project_id"]
            and execution["repository"] == policy["repository"]
            and execution["provider"] == "codex" and execution["action"] == "feature-ship"
            and execution["branch"] == policy.get("worker_branch", policy["feature"]) and not cfg.get("desk")
            and policy.get("rolling_delivery") is True and policy.get("enabled") is True
            and policy.get("autonomous") is True and policy.get("publish_tickets") is True
            and set(policy["allow"]) == {"ticket-pr", "merge", "move"},
            "Worker and operator authority differ.")
    plan = report["queue"]["next"]["plan"]
    require({v["key"]: [k] for k, v in scope.items()} == plan["tasks"]
            and len(scope) == len(plan["tasks"]), "Worker and tracker assignment differ.")
    assignments = r.delivery.publication_scope(profile, report["head"])
    require(set(assignments) == set(scope), "Worker scope drift.")
    for issue, item in scope.items():
        row = assignments[issue]
        require(row["id"] == item["key"] and sorted(row["touches"]) == sorted(item["paths"]),
                "Worker writes differ from the reviewed plan.")
    return dict(profile=digest(cfg), projection=digest(report), execution=digest(execution),
                paths=digest(scope), base=report["head"], project=plan["project"])


class Window:
    """One operator-owned exchange. The caller holds the fleet claim for its whole lifetime."""

    def __init__(self, cfg, report, grant, session, query, approval, current, *, previous=None):
        self.full_profile = _project(cfg)
        self.previous = previous
        self.lineage = report.get("predecessor")
        require((self.lineage is None) == (previous is None), "Missing previous window evidence.")
        self.cfg = batches.window_config(cfg, report["queue"])
        self.binding = approval_inputs(cfg, report, grant["execution"], session.scope)
        require(approval["inputs"] == self.binding and approval["run"] == grant["run"]
                and approval["grant"] == digest(grant) and approval["approved"] is True
                and approval["approval"].strip(), "Missing scoped operator approval.")
        self.approval = approval
        self.seal = digest(approval)
        self.current = current
        self.base = report["head"]
        self.deferred = sorted(report["queue"]["deferred"])
        self.published = self.base
        self.prs = {}
        self.publications = {}
        self.landings = {}
        self.series = None
        self.finished_delivery = []
        self.completions = {}
        self.policy = self.cfg["delivery"]
        self.profile = digest(self.cfg)
        self.query = query
        self.bindings = r.delivery.publication_scope(self.cfg, self.base)
        relay.worker.validate(grant, relay.time.time())
        self.path = Path(self.cfg["state_dir"]) / ("operator-" + grant["run"] + ".json")
        self.successor = self.path.with_suffix(".next")
        self.guard()
        r.delivery.check_ref(self.policy["repository"], self.policy["feature"], self.base)
        policy = dict(mode=f"private-return-v{relay.files.version(grant)}",
                      scope=digest(session.scope), plan=report["queue"]["next"]["plan"],
                      approved=True, approval=approval["approval"])
        operator = dict(grant, linear_progress=policy)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if previous is not None:
            # Claim this transition exactly once even on a crash before dispatch.
            previous.validate_successor(cfg, grant["execution"], report)
            with previous.successor.open("x", encoding="utf-8") as file:
                json.dump(dict(predecessor=self.lineage, successor=self.seal), file)
        with self.path.open("x", encoding="utf-8") as file:
            json.dump(dict(state="checking", binding=self.seal), file)
        self.channel = relay.ReturnTracker(session, grant, operator, self.guard, self.path.parent, query)
        self.mark("admitted")

    def guard(self):
        require(self.current(self.seal) is True and digest(self.approval) == self.seal
                and digest(self.cfg) == self.profile and not r.paused(self.cfg),
                "Owner stopped the run or changed its approval.")
        claims = batches.reservations(self.cfg["repo"], self.policy)
        require(not any(r.owners.conflicts(c, row["id"], row["touches"],
                        self.cfg["codex"]["ticket_checks"][row["id"]])
                        for row in self.bindings.values() for c in claims), "Ownership changed during the run.")
        return True

    def mark(self, state, **fields):
        r.atomic_json(self.path, dict(state=state, binding=self.seal, published=self.published,
                                      predecessor=self.lineage, prs=self.prs, publications=self.publications,
                                      landings=self.landings, series=self.series,
                                      finished_delivery=self.finished_delivery, completions=self.completions, **fields))
        self.state = state

    def _confirmed(self):
        """Authenticate a retained integration without mistaking it for a landed dependency."""
        self.guard()
        require(self.state == "integrated" and self.channel.closed and not self.channel.failed,
                "Only a closed, reviewed window can be followed.")
        row = json.loads(self.path.read_bytes())
        tracker = self.channel.tracker
        require(digest(row) == self.checkpoint_id and row["receipt"] == digest(self.receipt)
                and row["journal"] == digest(json.loads(tracker.path.read_bytes()))
                and self.channel._return_id(self.receipt) == self.channel.return_id,
                "Reconcile changed checkpoint evidence.")
        self.channel.session.validate(self.receipt)
        for issue in tracker.versions:
            require(self.channel._read(issue)["state"]["name"] == relay.progress.REVIEW,
                    "A prior issue left review.")
        branch = self.policy["feature"]
        r.ship.pin(self.cfg, branch, row["head"])
        units = r.delivery.integrated_units(self.cfg, branch, row["head"])
        require({v["ticket"]: digest(v) for v in units} == row["units"] and len(units) == len(row["units"]),
                "A retained review changed.")
        r.delivery.check_ref(self.policy["repository"], branch, self.base)
        return [dict(state="integrated", tickets=[entry["id"]], paths=entry["touches"],
                     checks=self.cfg["codex"]["ticket_checks"][entry["id"]])
                for entry in self.bindings.values()]

    def retained(self, cfg, record):
        """Reserve every earlier change until GitHub integration has independently been verified."""
        require(not self.successor.exists(), "Reconcile the existing continuation before retrying.")
        claims, node = [], self
        root = Path(cfg["repo"]).resolve()
        while node is not None:
            prior = Path(node.cfg["repo"]).resolve()
            require(node.full_profile == _project(cfg) and not root.is_relative_to(prior)
                    and not prior.is_relative_to(root)
                    and _assignment(node.channel.grant["execution"]) == _assignment(record),
                    "Use a separate checkout on the same approved project and machine.")
            claims.extend(node._confirmed())
            if node.previous is not None:
                link = json.loads(node.previous.successor.read_bytes())
                require(link == dict(predecessor=node.previous.checkpoint_id, successor=node.seal)
                        and node.lineage == node.previous.checkpoint_id, "Continuation chain changed.")
            node = node.previous
        return claims

    def validate_successor(self, cfg, record, report):
        require(record.get("profile") and record["profile"] == self.channel.grant["execution"]["profile"],
                "Subscription profile changed between windows.")
        claims = self.retained(cfg, record)
        require(report["head"] == self.base and report["predecessor"] == self.checkpoint_id,
                "The published base or prior checkpoint changed.")
        selected = batches.window_config(cfg, report["queue"])
        assignments = r.delivery.publication_scope(selected, self.base)
        require(set(assignments) <= set(self.deferred) and not any(
            r.owners.conflicts(c, row["id"], row["touches"], selected["codex"]["ticket_checks"][row["id"]])
            for row in assignments.values() for c in claims), "Conflicting or repeated window.")

    def combined_candidate(self, destination):
        """Recheck each journal and ticket before importing reviewed blobs into a scratch tree."""
        destination = Path(destination).resolve()
        chain, node = [], self
        while node is not None:
            require(node.base == self.base and node.full_profile == self.full_profile
                    and not destination.is_relative_to(Path(node.cfg["repo"]).resolve()),
                    "Use a separate destination and a single approved profile.")
            chain.append(node)
            node = node.previous

        def current():
            require(not self.successor.exists(), "A newer group exists.")
            self.confirm_chain()
            self._confirmed()

        current()
        branch = self.policy["feature"]
        groups = []
        for node in reversed(chain):
            head = json.loads(node.path.read_bytes())["head"]
            groups.append(dict(repo=node.cfg["repo"], head=head,
                          paths={b["id"]: b["touches"] for b in node.bindings.values()},
                          units=r.delivery.integrated_units(node.cfg,branch,head)))
        return _join_groups(destination,branch,self.base,groups,current)

    def verify_combined(self, cfg, inputs):
        """Recheck retained groups on the original PC before requesting feature QA."""
        require(self.previous is not None and _project(cfg) == self.full_profile
                and r.shadow.origin(cfg["repo"]) == self.policy["repository"]
                and not r.paused(cfg), "Recheck the original host and full delivery profile.")
        def current():
            require(not self.successor.exists() and not r.paused(cfg)
                    and _project(cfg) == self.full_profile, "Host approval or newest window changed.")
            self.confirm_chain()
            self._confirmed()

        with r.project_lock(cfg), tempfile.TemporaryDirectory(prefix="gwstack-host-") as folder:
            candidate = Path(folder).resolve() / "candidate"
            current()
            report = self.combined_candidate(candidate)
            return _host_checks(cfg, candidate, report, inputs, current)

    def next_report(self, cfg, record, query):
        """Re-read the whole queue. Dependent work still waits for genuine completion."""
        claims = self.retained(cfg, record)
        report = batches.preflight(cfg, query, reviewed=claims)
        require(report["head"] == self.base, "Reconcile the new published base before continuing.")
        report["predecessor"] = self.checkpoint_id
        return report

    def confirm_chain(self):
        """Check earlier holds again at the worker boundary, even after approved setup."""
        child = self
        while child.previous is not None:
            prior = child.previous
            require(json.loads(prior.successor.read_bytes()) ==
                    dict(predecessor=prior.checkpoint_id, successor=child.seal)
                    and prior.checkpoint_id == child.lineage, "Reconcile changed continuation.")
            prior._confirmed()
            child = prior

    def exchange(self, launch):
        """Transport gets the worker grant and acknowledgment function only. Never replay uncertain writes."""
        require(self.state == "admitted", "Reconcile the previous dispatch.")
        self.guard()
        self.confirm_chain()
        self.mark("unconfirmed")
        def receive(event):
            if event.get("phase") == "pickup":
                require(event.get("ticket") in self.bindings, "Unapproved ticket pickup.")
                preparation.check_pickup(self.policy, [event["ticket"]], r.delivery.api)
            if event.get("phase") == "finish":
                self.confirm_chain()
            if event.get("phase") in ("pickup", "integrate", "finish"):
                r.delivery.check_ref(self.policy["repository"], self.policy["feature"], self.base)
            return self.channel.receive(event)
        receipt = launch(self.channel.grant, receive)
        self.channel.close(receipt)
        self.receipt = receipt
        self.mark(receipt["state"], receipt=digest(receipt), journal=self.channel.journal_id)
        return self.state

    def checkpoint(self, branch, head):
        """Save the independent rounds for the next planning pass. Never write a QA receipt."""
        self.guard()
        self.confirm_chain()
        require(self.state == "reviewing" and self.deferred and branch == self.policy["feature"]
                and head != self.base, "Unexpected intermediate integration.")
        rows = r.delivery.integrated_units(self.cfg, branch, head)
        require(len(rows) == len(self.bindings)
                and {row["ticket"] for row in rows} == {b["id"] for b in self.bindings.values()}
                and all(row["base"] == self.base for row in rows),
                "Incomplete or stale group evidence.")
        r.ship.pin(self.cfg, branch, head)
        r.delivery.check_ref(self.policy["repository"], branch, self.base)
        self.guard()
        self.mark("integrated", head=head, deferred=self.deferred, qa_ready=False,
                  units={row["ticket"]: digest(row) for row in rows},
                  receipt=digest(self.receipt), journal=self.channel.journal_id)
        self.checkpoint_id = digest(json.loads(self.path.read_bytes()))

    async def review(self, notify):
        require(self.state == "returned", "No closed private return for review.")
        self.guard()
        policy = self.policy
        def current(issue, feature, head, worker):
            self.guard()
            require(feature == policy["feature"] and head == self.base and issue in policy["tickets"]
                    and worker == self.approval["grant"], "Returned scope changed.")
            r.delivery.check_ref(policy["repository"], feature, head)
            return True

        def authorize(phase, branch, head):
            self.guard()
            require(branch == policy["feature"], "Unexpected branch during host review.")

        with r.project_lock(self.cfg):
            self.mark("reviewing", receipt=digest(self.receipt))
            batch = self.channel.operator_batch(self.receipt, self.cfg["repo"], policy["feature"], self.base, current)
            serial = (len(policy["tickets"]) > 1 and policy.get("open_ready_prs") is True
                      and "engine_ci" in policy)
            history = await r.loop(self.cfg, notify=notify, returned=batch, authorize_phase=authorize,
                                   checkpoint_return=self.checkpoint if self.deferred else None,
                                   publication=self.begin_series if serial else None)
            if self.state == "integrated":
                return self.state
            if not r.completed(history):
                self.mark("host-held", receipt=digest(self.receipt))
                return self.state
            self.guard()
            prs, publications = {}, {}
            require(not serial or self.series is not None, "Missing reviewed publication sequence.")
            for issue in policy["tickets"][:1] if serial else policy["tickets"]:
                file = r.delivery.ticket_receipt(self.cfg, policy["repository"], policy["feature"], issue)
                row = json.loads(file.read_bytes())
                require(row["status"] == "confirmed" and row["base"] == self.base
                        and row["branch"] == r.delivery.ticket_branch(policy["feature"], issue)
                        and r.shadow.SHA.fullmatch(row["head"]) and type(row["pr"]) is int and row["pr"] > 0,
                        "Reconcile ticket publication before checking CI.")
                prs[issue] = row["pr"]
                publications[issue] = dict(pr=row["pr"], head=row["head"], base=row["base"])
            require(len(set(prs.values())) == len(prs), "Ambiguous ticket publication.")
            self.prs = prs
            self.publications = publications
            self.mark("ci")
            return self.state

    def begin_series(self, cfg, branch, head, guard, save):
        """Freeze all independent results before opening just the first PR."""
        require(self.state == "reviewing" and not self.deferred and self.series is None
                and branch == self.policy["feature"] and cfg["repo"] == self.cfg["repo"]
                and cfg["delivery"] == self.policy and self.policy.get("landing_repo"),
                "Use the complete operator scope with a separate delivery checkout.")
        guard()
        records = self._release_records(branch, head)
        queue = sequence.projection(cfg, self.base, head, records)
        qa = json.loads((Path(cfg["state_dir"])/"qa-delivery.json").read_bytes())
        r.delivery.confirm_ticket_evidence(cfg, qa)
        require(qa["head"] == head and qa["approved"] is True and qa["risk"] == "low",
                "Missing integrated approval.")
        issue = self.policy["tickets"][0]
        row = queue[issue]["record"]
        # The combined result can be green only because a later ticket fixes a failing
        # baseline. Check the actual first PR locally before contacting a writer.
        with tempfile.TemporaryDirectory(prefix="gwstack-first-") as folder:
            path = Path(folder).resolve()/"first"
            source = landing_config(self.cfg, self.base)
            r.parallel._clone(source["repo"], branch, self.base, path)
            r.gwstack.git(str(path),"fetch","--no-tags",cfg["repo"],row["ref"])
            r.gwstack.git(str(path),"merge","--ff-only",row["head"])
            _host_samples(Path(cfg["repo"]).resolve(),path)
            target = dict(self.cfg,repo=str(path))
            def current():
                self.guard()
                require(not r.paused(target), "First ticket checkout paused.")
                r.ship.pin(target, branch, row["head"])
            current()
            try:
                _verify_host(self.cfg, target, branch, row["head"],
                             dict(base=head), qa["inputs"], current)
            except r.proof.CheckFailed as exc:
                raise r.ship.Stop("First ticket requires another change to pass the full checks. "
                                  "Reconcile the release order before publication.") from exc
            guard()
        self.series = dict(head=head, units=digest(queue), proof=digest(qa))
        self.mark("publishing")
        def first():
            guard()
            self._publication_guard()
            preparation.check_pickup(self.policy, self.policy["tickets"], r.delivery.api)
        r.delivery.publish_ticket(cfg, row, first, save, expected_head=head)

    def _release_records(self, branch, head):
        return r.delivery.integrated_units(self.cfg, branch, head)

    def _publication_guard(self):
        self.guard()
        saved = json.loads(self.path.read_bytes())
        require(saved["binding"] == self.seal and saved["state"] == self.state
                and saved["published"] == self.published and saved["prs"] == self.prs
                and saved["publications"] == self.publications and saved["landings"] == self.landings
                and saved["series"] == self.series and saved["finished_delivery"] == self.finished_delivery
                and saved["completions"] == self.completions and set(self.finished_delivery) == self.completions.keys()
                and set(self.prs) == set(self.publications) and all(
                    self.publications[k]["pr"] == pr for k, pr in self.prs.items()),
                "Reconcile the operator publication journal before delivery.")
        if self.series:
            require(list(self.prs) == self.policy["tickets"][:len(self.prs)]
                    and set(self.landings) <= set(self.prs) and 0 <= len(self.prs)-len(self.landings) <= 1,
                    "Missing or unordered ticket publications.")
        else:
            require(set(self.policy["tickets"]) == set(self.prs), "Incomplete publication scope.")

    def _release_inputs(self, landing):
        branch = self.policy["feature"]
        head = self.series["head"]
        records = self._release_records(branch, head)
        queue = sequence.projection(self.cfg, self.base, head, records)
        proof = json.loads((Path(self.cfg["state_dir"])/"qa-delivery.json").read_bytes())
        require(digest(queue) == self.series["units"] and digest(proof) == self.series["proof"]
                and not r.ship.work_left(self.cfg), "Reconcile changed integrated evidence.")
        r.proof.confirm(self.cfg, branch, head, proof["inputs"])
        queue = {issue:queue[issue] for issue in self.policy["tickets"]}
        sequence.landed_prefix(landing["repo"], branch, self.base, queue, self.landings, self.published)
        return queue, proof["inputs"]

    def _landed(self, target, *, project=None):
        branch, remote, head = self.policy["feature"], self.policy["repository"], self.published
        if project is None:
            project = r.delivery.delivery_project(target, r.gwstack.load_config(target["repo"]), remote, branch)
        evidence = r.delivery.landed_evidence(project, remote, branch, head)
        r.delivery.check_ref(remote, branch, head)
        return head, evidence

    async def next_publication(self, landed):
        """Only after a confirmed squash and a separate synchronized landing checkout."""
        require(self.state == "landed" and self.series and self.landings
                and len(self.prs) == len(self.landings) < len(self.policy["tickets"]),
                "No approved follow-on ticket.")
        issue = self.policy["tickets"][len(self.prs)]
        branch, remote = self.policy["feature"], self.policy["repository"]
        with r.project_lock(self.cfg), r.owners.lock(self.cfg["repo"], "ship"):
            self._publication_guard()
            landing = landing_config(self.cfg, self.published)
            queue, inputs = self._release_inputs(landing)
            entry = queue[issue]
            def current():
                self._publication_guard()
                r.ship.pin(landing, branch, self.published)
                require(not r.paused(landing), "Landing checkout paused.")
            def live(*, recheck=True):
                current()
                if recheck:
                    require(self._landed(landing) == landed, "Landed CI changed before publication.")
                require(self.channel._read(issue)["state"]["name"] == relay.progress.REVIEW,
                        "Ticket left review.")
                parent = self.channel.tracker.plan["rollup"].get(issue)
                if parent:
                    self.channel._read(parent)
                preparation.check_pickup(self.policy, [issue], r.delivery.api)
            live(recheck=False)
            with tempfile.TemporaryDirectory(prefix="gwstack-next-") as folder:
                root = Path(folder).resolve() / "ticket"
                tip = sequence.restage(self.cfg["repo"], landing["repo"], branch,
                                       self.published, entry, root, current)
                _host_samples(Path(self.cfg["repo"]).resolve(), root)
                staged = dict(self.cfg, repo=str(root))
                r.proof.confirm(staged, branch, tip, inputs)
                key = entry["record"]["ticket"]
                rounds, qa = await sequence.fresh_checks(staged, branch, tip, self.published, current, ticket=key)
                live()
                self._release_inputs(landing)
                ref = "refs/gwstack/reviewed/" + tip
                r.gwstack.git(str(root), "update-ref", ref, tip)
                r.gwstack.git(str(root), "remote", "add", "origin",
                              r.shadow.git(self.cfg["repo"], "remote","get-url","origin"))
                fresh = dict(status="integrated", repo=str(root), ticket=key, tracker_id=issue,
                             branch=branch, head=tip, ref=ref, integrated=tip, base=self.published, rounds=rounds)
                # Retain committed code and evidence outside the transient fixture checkout.
                r.gwstack.git(self.cfg["repo"], "fetch","--no-tags","--no-write-fetch-head",
                              str(root), ref + ":" + ref)
                state = Path(self.cfg["state_dir"])
                r.atomic_json(state/("qa-next-" + tip + ".json"), qa)
                r.atomic_json(state/"units"/("next-" + tip + ".json"), fresh)
                self.mark("publishing")
                result = r.delivery.publish_ticket(staged, fresh, live, r.atomic_json,
                                                   expected_head=tip, refreshed=True)
                require(result["status"] == "confirmed" and result["head"] == tip
                        and result["base"] == self.published and result["pr"] not in self.prs.values(),
                        "Reconcile the next publication.")
                self.prs[issue] = result["pr"]
                self.publications[issue] = dict(pr=result["pr"], head=tip, base=self.published)
                self.mark("ci")
                return result

    def _sync_landing(self):
        self._publication_guard()
        require(self.policy.get("landing_repo") and self.policy.get("engine_ci") and
                self.policy.get("open_ready_prs") is True and not self.deferred,
                "Use the full reviewed release and a separate landing checkout.")
        if self.landings:
            last = self.landings[next(reversed(self.landings))]
            require(last["merged"] == self.published, "Reconcile the last squash.")
            root = Path(self.policy["landing_repo"]).resolve()
            original = Path(self.cfg["repo"]).resolve()
            require(not root.is_relative_to(original) and not original.is_relative_to(root)
                    and not Path(self.cfg["state_dir"]).resolve().is_relative_to(root),
                    "Invalid landing directory.")
            sequence.synchronize(dict(self.cfg, repo=str(root)), last["base"], last, self._publication_guard)
        return landing_config(self.cfg, self.published)

    async def _confirm_topic(self, target, issue, topic):
        """Independent PR checks. The topic clone exists on the host only until the action finishes."""
        record = self.publications[issue]
        remote, feature = self.policy["repository"], self.policy["feature"]
        branch = r.delivery.ticket_branch(feature, issue)
        head, base = record["head"], record["base"]
        args = argparse.Namespace(cmd="verify-pr", pr=record["pr"], head=head, base_head=base)
        def live():
            self._publication_guard()
            require(base == self.published and issue not in self.landings and not r.paused(target),
                    "Topic base or operator state changed.")
            r.ship.pin(target, feature, base)
            require(self.channel._read(issue)["state"]["name"] == relay.progress.REVIEW,
                    "Ticket left review before merge.")
            pr = r.delivery.current_pr(remote, feature, args)
            require(pr["head"]["ref"] == branch and not pr["draft"], "PR changed or returned to draft.")
        live()
        source = self.cfg["repo"]
        r.parallel._clone(target["repo"], feature, base, topic)
        repo = str(topic)
        r.gwstack.git(repo, "fetch", "--no-tags", "--no-write-fetch-head", source,
                      "refs/gwstack/reviewed/" + head)
        require(r.shadow.git(repo, "--no-replace-objects", "rev-list", "--parents", "-1", head).split()
                == [head,base], "Topic is no longer one reviewed change.")
        r.gwstack.git(repo, "checkout", "-qb", branch, head)
        r.gwstack.git(repo, "remote", "add", "origin", r.shadow.git(source, "remote", "get-url", "origin"))
        _host_samples(Path(source).resolve(), topic)
        scoped = dict(target, repo=repo, _pr_pin=(feature,branch,head), _pr_base=base)
        _, qa = await sequence.fresh_checks(scoped,branch,head,base,self._publication_guard,topic=True)
        live()
        qa.update(repository=remote, number=args.pr, feature=feature, base_head=base, verified_at=r.gwstack.now())
        r.atomic_json(Path(target["state_dir"])/f"qa-pr-{args.pr}.json",qa)

    def _complete(self, result):
        expected = set(self.policy["tickets"]) | set(self.policy["linear_completion"].get("parents", {}))
        return (result["status"] == "idle" and result.get("head") == self.published
                and result.get("checkpoint") == digest([self.published, self.landings, self.completions])
                and set(self.landings) == set(self.policy["tickets"])
                and set(self.finished_delivery) == expected)

    def confirmed_base(self, config):
        """Revalidate a completed release for planning. Never issue a worker grant or tracker update."""
        require(self.state == "delivered" and not self.deferred, "Missing complete release.")
        with r.project_lock(self.cfg):
            self._publication_guard()
            saved = self.path.read_bytes()
            result = json.loads(saved)["result"]
            require(self._complete(result), "Delivery checkpoint changed.")
            target = landing_config(self.cfg, self.published)
            args = argparse.Namespace(cmd="autodeliver", apply=False, config=config,
                                      publications=self.publications, landings=self.landings,
                                      completions=self.completions)

            def read(doc, data):
                require(doc == relay.progress.READ, "Only scoped issue reads are allowed.")
                return self.query(doc, data)

            def no_write(*_):
                raise ValueError("A planning check cannot save a delivery.")

            current = r.delivery.autodeliver(target, args, read, r.paused, no_write)
            self._publication_guard()
            require(self._complete(current) and self.path.read_bytes() == saved,
                    "Reconcile stale delivery before planning.")
            return dict(repository=self.policy["repository"], feature=self.policy["feature"],
                        project=self.policy["linear_project_id"], head=self.published,
                        tickets=sorted(self.landings), checkpoint=result["checkpoint"], dispatch=False)

    def remaining_plan(self, cfg, config):
        """Read-only successor at the verified feature tip. The plan on disk stays unchanged."""
        policy = cfg["delivery"]
        profile = digest(cfg)
        require(not cfg.get("desk") and all(policy.get(key) == self.policy.get(key) for key in (
                "repository", "feature", "linear_project_id", "linear_project", "linear_team",
                "engine_ci", "ownership_repo", "landing_repo", "flow_issues", "host_only_checks"))
                and policy.get("rolling_delivery") is True and not r.paused(cfg),
                "Reconcile the owner, tracker and landing profile before planning.")
        checkpoint = self.confirmed_base(config)
        head = checkpoint["head"]
        target = landing_config(cfg, head)
        scope = policy["tickets"]
        completion = policy["linear_completion"]
        require(sorted(completion["issues"]) == sorted(scope) and set(self.bindings) <= set(scope),
                "Reconcile full queue completion authority.")
        for key, binding in self.bindings.items():
            ticket = binding["id"]
            require(cfg["codex"]["ticket_checks"][ticket] == self.cfg["codex"]["ticket_checks"][ticket],
                    "Check mapping changed for a completed ticket.")
        parents = self.policy["linear_completion"].get("parents", {})
        proposed = completion.get("parents", {})
        require({p: sorted(group) for p, group in proposed.items()
                 if p in parents or set(group).intersection(self.bindings)} ==
                {p: sorted(group) for p, group in parents.items()}, "Changed completed parent scope.")

        def read(doc, data):
            require(doc in (batches.OPEN, relay.progress.READ, relay.progress.LABEL), "Unexpected planning write.")
            return self.query(doc, data)

        # Landing and original operator clones need not share a Git common dir.
        claims = batches.reservations(cfg["repo"], policy)
        report = batches._checkout(target, head, read, rolling=True, reviewed=claims,
                                   settled=checkpoint["tickets"])
        candidates = [item["issue"] for item in report["candidates"].values()]
        if candidates:
            preparation.check_pickup(policy, candidates, r.delivery.api)
            tasks = {key: [row["issue"]] for key, row in report["candidates"].items()}
            report["package_inputs"] = package_inputs(target, head, tasks)
        require(self.confirmed_base(config) == checkpoint and digest(cfg) == profile and not r.paused(cfg)
                and batches.reservations(cfg["repo"], policy) == claims,
                "Landing or approved scope changed during planning.")
        return dict(report, predecessor=checkpoint["checkpoint"], profile=profile,
                    projection=digest([profile, checkpoint, report]))

    async def deliver(self, config, *, wait=asyncio.sleep):
        """Drive a closed scope under the original live claim. Poll only known pending checks."""
        require(self.state in ("ci", "landed") and config and not self.deferred,
                "Missing delivery configuration or incomplete review.")
        pending = 0
        while True:
            self._publication_guard()
            result = await self.delivery_step(config)
            if result["status"] == "waiting":
                pending = min(60, 2 * pending if pending else 10)
                self.mark(self.state, waiting=result)
                await wait(pending)
                continue
            if result["status"] == "confirmed":
                pending = 0
                continue
            self._publication_guard()
            self.mark("delivered" if self._complete(result) else "delivery-held", result=result)
            return self.state

    async def delivery_step(self, config):
        """One authorized transition. Never issue a second external write after an unknown result."""
        require(self.state in ("ci","landed"), "Reconcile before another delivery step.")
        with r.project_lock(self.cfg):
            target = self._sync_landing()
        remaining = set(self.prs) - set(self.landings)
        require(self.prs, "Missing published tickets.")
        project = r.delivery.delivery_project(target, r.gwstack.load_config(target["repo"]),
                                              self.policy["repository"], self.policy["feature"])
        snapshot = r.shadow.github(target["repo"], self.policy["feature"], self.policy["linear_team"],
                                   operator_config=project)
        self._publication_guard()
        require(snapshot["head"] == self.published, "Feature changed during CI observation.")
        landed = None
        if self.landings:
            if snapshot["ci"] not in ("green", "missing"):
                return dict(status="waiting" if snapshot["ci"] == "pending" else "held",
                            action="none", head=self.published, ci=snapshot["ci"])
            # A green summary can come entirely from unrelated checks. Verify the
            # squash before spending review sessions or releasing the next topic.
            if not self.finished_delivery:
                try:
                    landed = self._landed(target, project=project)
                except r.shadow.pr_ci.LandedPending:
                    return dict(status="waiting", action="none", head=self.published, ci="pending landed workflow")
                except ValueError:
                    return dict(status="held", action="none", head=self.published, ci="unverified landed workflow")
            if snapshot["ci"] != "green":
                return dict(status="held", action="none", head=self.published, ci=snapshot["ci"])
        if remaining:
            require(len(remaining) == 1, "Reconcile multiple live topics.")
            issue = next(iter(remaining))
            matches = [p for p in snapshot["prs"] if p["number"] == self.prs[issue]]
            require(len(matches) == 1, "Published PR missing. Reconcile its disposition.")
            pr = matches[0]
            r.delivery.check_published_ticket(target,snapshot,pr,publications=self.publications)
            if pr["ci"] != "green" or pr["draft"] or not pr["mergeable"] or pr["merge_state"] != "clean":
                pending = (pr["ci"] in ("pending", "missing") or pr["ci"].startswith("pending ")
                           or (pr["ci"] == "green" and pr["merge_state"] == "unknown"))
                return dict(status="waiting" if pending and not pr["draft"] and pr["mergeable"] is not False
                            else "held", action="none", ticket=issue, ci=pr["ci"], merge=pr["merge_state"])
            with tempfile.TemporaryDirectory(prefix="gwstack-topic-") as folder:
                with r.project_lock(self.cfg):
                    await self._confirm_topic(target, issue, Path(folder).resolve()/"topic")
                return self.advance(config, landed=landed)
        if len(self.prs) < len(self.policy["tickets"]):
            return dict(await self.next_publication(landed), action="publish")
        if not self.finished_delivery:
            with r.project_lock(self.cfg):
                self._publication_guard()
                head, feature = self.published, self.policy["feature"]
                if self.series:
                    self._release_inputs(target)
                def current():
                    self._publication_guard()
                    r.delivery.check_ref(self.policy["repository"], feature, head)
                    r.ship.pin(target, feature, head)
                current()
                _, qa = await sequence.fresh_checks(target,feature,head,self.base,current)
                current()
                require(self._landed(target) == landed, "Landed CI changed during final verification.")
                folder = Path(target["state_dir"])
                for name in ("qa-delivery", "ship"):
                    path = folder / (name + ".json")
                    if path.exists():
                        original = json.loads(path.read_bytes())
                        r.atomic_json(folder / (name + "-integrated-" + self.seal + ".json"), original)
                r.atomic_json(folder/"qa-delivery.json",qa)
                r.atomic_json(folder/"ship.json",dict(state="ready",head=head,branch=feature,
                              checked_head=head, checks="passed", binding=self.seal))
        return self.advance(config, landed=landed)

    def advance(self, config, *, landed=None):
        """One action on the separately synchronized delivery checkout. Recheck after each write."""
        require(self.state in ("ci", "landed"), "Reconcile the previous delivery outcome.")
        self.guard()
        with r.project_lock(self.cfg):
            self._publication_guard()
            require(not self.series or len(self.prs) > len(self.landings)
                    or len(self.prs) == len(self.policy["tickets"]), "Verify the next unpublished ticket.")
            args = argparse.Namespace(cmd="autodeliver", apply=True, config=config,
                                      publications=self.publications, landings=self.landings, completions=self.completions)
            def paused(cfg):
                self.guard()
                return r.paused(cfg)
            previous = self.state
            # A stale checkout is a read-only hold. Only mark the operation uncertain
            # once the checkout and the remote match and a write is possible.
            target = landing_config(self.cfg, self.published)
            with r.owners.lock(target["repo"], "ship"):
                self.guard()
                if self.series and self.landings and len(self.prs) > len(self.landings):
                    require(landed and self._landed(target) == landed, "Landed CI changed before merge.")
                self.mark("checking")
                result = r.delivery.autodeliver(target, args, self.query, paused, r.atomic_json)
            if result["status"] == "idle":
                self.mark(previous)
            else:
                require(result["status"] == "confirmed" and result["action"] in ("merge", "move"),
                        "Reconcile delivery before another attempt.")
                if result["action"] == "merge":
                    require(result["base_head"] == self.published and result["pr"] in self.prs.values()
                            and r.shadow.SHA.fullmatch(result["merged"]), "Reconcile the landed revision.")
                    issue = next(k for k, pr in self.prs.items() if pr == result["pr"])
                    require(issue not in self.landings and
                            self.publications[issue] == dict(pr=result["pr"], head=result["head"],
                                                             base=result["base_head"]),
                            "Merge does not match the reviewed ticket.")
                    self.landings[issue] = dict(**self.publications[issue], merged=result["merged"])
                    self.published = result["merged"]
                else:
                    require(result["head"] == self.published and result["ticket"] not in self.finished_delivery
                            and result.get("completion"),
                            "Reconcile the completed ticket revision.")
                    self.completions[result["ticket"]] = result["completion"]
                    self.finished_delivery.append(result["ticket"])
                self.mark("landed", action=result["action"], head=self.published)
            return result


class JoinedRelease(Window):
    """Finish a full approved queue split across independent, closed worker returns."""

    def __init__(self, cfg, newest, destination):
        self.members = []
        owners, parents = {}, {}
        node = newest
        while node:
            require(node not in self.members and node.full_profile == _project(cfg)
                    and node.base == newest.base and node.state == "integrated",
                    "Reconcile the approved checkpoint chain.")
            self.members.append(node)
            for key in node.bindings:
                require(key not in owners, "Ticket occurred twice in the checkpoint chain.")
                owners[key] = node
            for child, parent in node.channel.tracker.plan["rollup"].items():
                require(parent not in owners or owners[parent] is node, "Split parent scope.")
                parents[child] = parent
                owners[parent] = node
            node = node.previous
        self.policy = r.delivery.JoinedPolicy(cfg["delivery"],
                          closed_groups=[sorted(node.bindings) for node in reversed(self.members)])
        r.delivery.completion_scope(self.policy, r.gwstack.load_config(cfg["repo"]))
        self.base = self.published = newest.base
        self.bindings = r.delivery.publication_scope(cfg, self.base)
        require(len(self.members) > 1 and set(owners) == set(self.bindings) | set(parents.values())
                and not set(parents.values()).intersection(self.bindings)
                and self.policy.get("landing_repo") and self.policy.get("engine_ci")
                and self.policy.get("open_ready_prs") is True and not cfg.get("desk"),
                "The entire approved queue must be covered before joined delivery.")
        for issue, binding in self.bindings.items():
            r.delivery.confirm_assignment(owners[issue].bindings[issue], binding)
        self.channel = SimpleNamespace(tracker=SimpleNamespace(plan={"rollup": parents}),
                                        _read=lambda key:owners[key].channel._read(key))
        self.query = newest.query
        self.lineage = [node.checkpoint_id for node in self.members]
        self.approval = [node.approval for node in self.members]
        self.seal = digest(self.approval)
        self.destination = Path(destination).resolve()
        self.source = Path(cfg["repo"]).resolve()
        state = Path(cfg["state_dir"]).resolve()
        for root in (self.source, state, Path(self.policy["landing_repo"]).resolve()):
            require(not root.is_relative_to(self.destination) and not self.destination.is_relative_to(root),
                    "Keep the assembly separate from source, state and delivery checkouts.")
        self.cfg = dict(cfg, repo=str(self.destination),delivery=self.policy)
        self.profile = digest(self.cfg)
        self.path = state / ("joined-" + self.seal + ".json")
        self.claim = dict(release=self.seal, checkpoints=self.lineage)
        self.claimed = False
        self.prs, self.publications, self.landings = {}, {}, {}
        self.series, self.finished_delivery, self.deferred = None, [], []
        self.completions = {}
        self.state = "new"

    def current(self, seal):
        marker = self.members[0].successor
        require(seal == self.seal and (json.loads(marker.read_bytes()) == self.claim
                if self.claimed else not marker.exists()), "A newer release exists.")
        require(not r.paused(dict(self.cfg, repo=str(self.source))),
                "Owner paused the original project checkout.")
        for i, node in enumerate(self.members):
            node.guard()
            require(digest(json.loads(node.path.read_bytes())) == self.lineage[i]
                    and digest(json.loads(node.channel.tracker.path.read_bytes())) == node.channel.journal_id,
                    "A retained review or tracker journal changed.")
            if i:
                require(json.loads(node.successor.read_bytes()) == dict(
                    predecessor=self.lineage[i], successor=self.members[i-1].seal), "Retained chain changed.")
        return True

    def _release_records(self, branch, head):
        require(head == self.combined["head"] and branch == self.policy["feature"],
                "Joined candidate changed.")
        records = []
        for node in self.members:
            row = json.loads(node.path.read_bytes())
            units = r.delivery.integrated_units(node.cfg, branch, row["head"])
            require({u["ticket"]:digest(u) for u in units} == row["units"], "Original review changed.")
            sequence.projection(node.cfg, self.base, row["head"], units)
            for unit in units:
                # Preserve the exact reviewed head, base and original rounds. The new integration
                # and its source receipt are separate from the original unit record on disk.
                records.append(dict(unit, repo=self.cfg["repo"], integrated=head,
                                    source_review=digest(unit), source_checkpoint=node.checkpoint_id))
        sequence.projection(self.cfg, self.base, head, records)
        return records

    async def run(self, config, *, wait=asyncio.sleep):
        require(self.state == "new" and config and not self.destination.exists(), "Reconcile existing assembly.")
        newest = self.members[0]
        branch = self.policy["feature"]
        with r.project_lock(self.cfg):
            self.current(self.seal)
            landing_config(self.cfg, self.base)
            require(r.shadow.origin(str(self.source)) == self.policy["repository"],
                    "Changed source checkout.")
            self.combined = newest.combined_candidate(self.destination)
            with newest.successor.open("x", encoding="utf-8") as file:
                json.dump(self.claim, file)
            self.claimed = True
            self.current(self.seal)
            head = self.combined["head"]
            repo = self.cfg["repo"]
            for node in self.members:
                records = r.delivery.integrated_units(node.cfg, branch, json.loads(node.path.read_bytes())["head"])
                for record in records:
                    ref = record["ref"]
                    require(ref == "refs/gwstack/reviewed/" + record["head"]
                            and r.shadow.SHA.fullmatch(record["head"]), "Invalid retained ref.")
                    r.gwstack.git(repo, "fetch", "--no-tags", "--no-write-fetch-head",
                                  node.cfg["repo"], ref + ":" + ref)
            _host_samples(self.source, self.destination)
            self._release_records(branch, head)
            require(not r.ship.work_left(self.cfg), "The joined queue is incomplete.")
            r.gwstack.git(repo, "remote", "add", "origin", r.shadow.git(str(self.source),"remote","get-url","origin"))
            self.mark("reviewing", head=head)

            def current():
                self.guard()
                r.delivery.check_ref(self.policy["repository"], branch, self.base)
                for key in self.bindings:
                    self.channel._read(key)

            _, qa = await sequence.fresh_checks(self.cfg,branch,head,self.base,self.guard)
            current()
            r.atomic_json(self.path.parent/"qa-delivery.json",qa)
            self.begin_series(self.cfg,branch,head,current,r.atomic_json)
            issue = self.policy["tickets"][0]
            path = r.delivery.ticket_receipt(self.cfg, self.policy["repository"],branch,issue)
            item = json.loads(path.read_bytes())
            require(item["status"] == "confirmed" and item["base"] == self.base, "Unconfirmed first PR.")
            self.prs[issue] = item["pr"]
            self.publications[issue] = {key:item[key] for key in ("pr","head","base")}
            self.mark("ci")
        return await self.deliver(config, wait=wait)
