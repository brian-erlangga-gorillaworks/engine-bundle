"""Run the trusted project's acceptance commands independently of agent reports."""
from __future__ import annotations

import argparse
from contextlib import nullcontext
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

import gwstack
import gwstack_correct as correct
import gwstack_context as context
import gwstack_ship as ship

PIPELINE = "python3 <engine>/scripts/gwstack_pipeline_eval.py run --repo ."


class CheckFailed(ship.Stop):
    """A check returned the wrong exit code. Setup errors still stop immediately."""

    sibling_checks: tuple[str, ...] = ()


def _parallel_checks(check, batch):
    """Keep the primary failure in plan order and collect only confirmed sibling defects."""
    with ThreadPoolExecutor(max_workers=len(batch)) as pool:
        if not all(label.startswith("checks.") and expected == 0 for label, _, expected in batch):
            return list(pool.map(check, batch))
        futures = [pool.submit(check, job) for job in batch]
        rows, failures = [], []
        for future in futures:
            try:
                rows.append(future.result())
            except CheckFailed as failure:
                failures.append(failure)
    if failures:
        # Only an explicit product-failure exit qualifies. Never pass command text or output.
        primary = failures[0]
        if all(f.actual == 42 for f in failures):
            primary.sibling_checks = tuple(f.label for f in failures[1:])
        raise primary
    return rows


def environment(extra=()):
    """Do not pass the runner's model, publishing or tracker credentials to tests."""
    excluded = {"ANTHROPIC_API_KEY", "OPENAI_API_KEY", "LINEAR_API_KEY", "GITHUB_TOKEN",
                "GH_TOKEN", "CODEX_API_KEY", *extra}
    excluded = {k.upper() for k in excluded}
    return {k: v for k, v in os.environ.items() if k.upper() not in excluded and
            not k.upper().startswith(("CODEX_", "OPENAI_", "ANTHROPIC_", "CLAUDE_", "AZURE_OPENAI_"))}


def _command(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ship.Stop(f"Missing executable check for {label}. Add a run command.")
    try:
        parts = shlex.split(value)
    except ValueError as exc:
        raise ship.Stop(f"Invalid quoting for {label}. Use forward slashes and quote paths with spaces.") from exc
    if not parts or not parts[0] or any(any(c in p for c in "\r\n|&;<>") for p in parts
                                       if not p.startswith("<engine>/")):
        raise ship.Stop(f"Use one executable for {label}. Put complex logic in a test script.")
    parts = [p.replace("<engine>/", str(Path(gwstack.ROOT)) + "/") for p in parts]
    if parts[0] in ("python", "python3"):
        parts[:1] = [sys.executable, "-B"]
    if os.name == "nt" and parts[0] in ("npm", "npm.cmd"):
        # Avoid cmd.exe reinterpreting arguments on Windows.
        node = shutil.which("node.exe")
        npm = Path(node).parent / "node_modules/npm/bin/npm-cli.js" if node else None
        if not npm or not npm.is_file():
            raise ship.Stop(f"Cannot locate npm-cli.js for {label}. Check the Node installation.")
        parts[:1] = [node, str(npm)]
    return parts


def _digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _validate_parallel(labels, jobs):
    if labels == []:
        return
    if (not isinstance(labels, list) or not 2 <= len(labels) <= 4
            or not all(isinstance(label, str) for label in labels) or len(set(labels)) != len(labels)):
        raise ship.Stop("Set verification_parallel to [] or 2 to 4 distinct job IDs.")
    start = next((i for i, job in enumerate(jobs) if job[0] == labels[0]), len(jobs))
    group = jobs[start:start + len(labels)]
    if [label for label, _, expected in group if expected == 0] != labels:
        raise ship.Stop("verification_parallel needs consecutive jobs in plan order. Keep negative controls serial.")


def _inputs(repo, project=None):
    """Cover each case explicitly. A generic e2e success cannot satisfy a missing case."""
    eng = Path(repo) / ".engine"
    root = eng / "golden"
    count = ship.contract_size(repo)
    contract = gwstack.read_yaml(root / "golden.yaml")
    if project is None:
        project = gwstack.load_config(repo)
    commands = project.get("commands") or {}
    jobs = []
    inputs = [eng / "config.yaml", root / "golden.yaml"]

    def add(label, command, expected=0):
        jobs.append((label, _command(command, label), expected))

    for key in ("static", "lint", "build", "test", "e2e", "e2e_full"):
        if commands.get(key) not in ("", None):
            add(key, commands[key])
    if not (commands.get("e2e") or commands.get("e2e_full")):
        raise ship.Stop("Set commands.e2e or commands.e2e_full before final verification.")

    def sample(name):
        path = (root / name).resolve()
        if not path.is_relative_to(root.resolve()) or not path.is_file():
            raise ship.Stop("Missing or out-of-scope acceptance input.")
        inputs.append(path)

    for group in ("files", "checks"):
        for index, case in enumerate(contract.get(group) or [], 1):
            label = f"{group}.{index}"
            if group == "files" and case.get("file"):
                sample(case["file"])
            command = case.get("run")
            if "run" not in case:
                shared = commands.get("golden")
                if isinstance(shared, str) and "{case}" in shared:
                    command = shared.replace("{case}", label)
            if "broken_run" in case:
                # Distinct from normal test, launch and sandbox failures.
                add(label + ".broken", case["broken_run"], 42)
            add(label, command)
    pipeline = eng / "evals/pipeline.yaml"
    if pipeline.is_file():
        data = gwstack.read_yaml(pipeline)
        inputs.append(pipeline)
        if not data.get("cases"):
            raise ship.Stop("Pipeline needs scored cases before QA.")
        for case in data["cases"]:
            if not isinstance(case.get("expect"), dict) or ship.blank(case["expect"]):
                raise ship.Stop("Confirm the blank pipeline expectations.")
            sample(case["input"])
        globs = data.get("smoke_glob") or []
        for pattern in [globs] if isinstance(globs, str) else globs:
            for path in sorted(root.glob(pattern)):
                sample(path.relative_to(root))
        baseline = pipeline.parent / data.get("baseline", "baseline.json")
        if baseline.is_file():
            inputs.append(baseline)
        pipeline_argv = _command(PIPELINE, "pipeline")
        if not any(argv == pipeline_argv and expected == 0 for _, argv, expected in jobs):
            add("pipeline", PIPELINE)

    hashes = [(str(p.relative_to(eng.resolve())), _digest(p)) for p in
              sorted({path.resolve() for path in inputs})]
    binding = context.fingerprint(repo)
    if binding:
        hashes.append(("context.json", binding))
    return project, jobs, count, hashes


def _portable_contract(cfg):
    """Cross-machine identity of the approved declarations. Never hash or send private samples here."""
    repo = Path(cfg["repo"]).resolve()
    eng = repo / ".engine"
    names = ["config.yaml", "golden/golden.yaml"]
    names.extend(n for n in ("evals/pipeline.yaml", "portable.json", "departments.yaml") if (eng/n).exists())
    fingerprints = []
    for name in names:
        path = eng/name
        if path.resolve() != path or not path.is_file() or path.is_symlink():
            raise ship.Stop("Use regular tracked acceptance manifests.")
        fingerprints.append((name, hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()))
    opts = cfg["codex"]
    rows = gwstack.plan_tickets((eng/"plan.md").read_text(encoding="utf-8-sig"), strict=True, include_tracker=True)
    for row in rows:
        row.pop("state")  # Only the integrating host advances ticket state.
    data = ["ticket-only-v1", fingerprints, context.fingerprint(repo), rows,
            opts["ticket_checks"], sorted(opts["portable_ticket_checks"])]
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def prepare_portable(cfg):
    """Original host only. Confirm the complete inventory before authorizing any portable checks."""
    if cfg["codex"].get("rolling_queue") is not True or cfg["codex"].get("portable_build_only"):
        raise ship.Stop("Prepare portable work on the full rolling project.")
    jobs, _, _ = plan(cfg["repo"])
    ticket_policy(cfg, jobs)
    return _portable_contract(cfg)


def portable_only(cfg):
    opts = cfg.get("codex") or {}
    flag = opts.get("portable_build_only", False)
    if flag is False and "portable_contract" not in opts:
        return False
    delivery = cfg.get("delivery") or {}
    if (flag is not True or opts.get("rolling_queue") is not True or not opts.get("ticket_checks")
            or not opts.get("portable_ticket_checks") or opts.get("focused_repairs") is not True
            or cfg.get("provider") != "codex" or not cfg.get("desk")
            or cfg["loop"].get("verification") != "feature" or opts.get("verification_lanes")
            or delivery.get("enabled") is not False or delivery.get("autonomous") is not False
            or delivery.get("publish_tickets") or delivery.get("allow")
            or not opts.get("portable_contract")):
        raise ship.Stop("Portable work needs a pinned ticket-only worker without delivery.")
    return True


def _portable_inputs(cfg):
    """Build just the explicitly pinned ticket commands. This is never a feature plan."""
    if not portable_only(cfg) or _portable_contract(cfg) != cfg["codex"]["portable_contract"]:
        raise ship.Stop("Portable contract changed. Recheck the original host.")
    repo = Path(cfg["repo"])
    eng = repo / ".engine"
    files = eng / "golden/files"
    if os.path.lexists(files) and (files.is_symlink() or not files.is_dir() or any(files.iterdir())):
        raise ship.Stop("Private acceptance files must stay on the original host.")
    checks = gwstack.read_yaml(eng/"golden/golden.yaml").get("checks") or []
    labels = cfg["codex"]["portable_ticket_checks"]
    jobs = []
    for n, case in enumerate(checks, 1):
        label = f"checks.{n}"
        if label in labels:
            if "broken_run" in case:
                jobs.append((label+".broken", _command(case["broken_run"], label), 42))
            jobs.append((label, _command(case.get("run"), label), 0))
    ticket_policy(cfg, jobs)
    portable_checks(cfg, labels, jobs)
    hashes = [(name, _digest(eng/name)) for name in ("config.yaml", "golden/golden.yaml", "evals/pipeline.yaml",
                                                     "portable.json", "departments.yaml")
              if (eng/name).is_file()]
    binding = context.fingerprint(repo)
    if binding:
        hashes.append(("context.json", binding))
    return gwstack.load_config(repo), jobs, 0, hashes


def ticket_schedule(cfg):
    if not portable_only(cfg):
        return plan(cfg["repo"])
    return _schedule(cfg["repo"], *_portable_inputs(cfg))


def worker_inputs(cfg, repo):
    if not cfg or not portable_only(cfg):
        return recovery_inputs(repo)
    _, jobs, _, hashes = _portable_inputs(dict(cfg, repo=str(repo)))
    return jobs, hashes, correct.inventory(repo)


def recovery_inputs(repo):
    """Bind the contract during repair even when prevention work is still outstanding."""
    _, jobs, _, hashes = _inputs(repo)
    # No executable verification or approval here. A pending rule always blocks plan().
    return jobs, hashes, correct.inventory(repo)


def portable_checks(cfg, labels, jobs):
    """External opt-in. Only independently runnable, approved checks may use a private host contract."""
    allowed = cfg["codex"].get("portable_ticket_checks")
    if allowed is None:
        return False
    known = {name for name, _, _ in jobs if name.startswith("checks.") and name[7:].isdigit()}
    if (not isinstance(allowed, list) or not allowed
            or any(type(name) is not str or name not in known for name in allowed)
            or len(set(allowed)) != len(allowed) or not isinstance(labels, (list, tuple, frozenset))
            or not labels or any(type(k) is not str or k not in allowed for k in labels)
            or len(set(labels)) != len(labels)):
        raise ship.Stop("Map this ticket to approved portable checks before dispatch.")
    for name, argv, _ in jobs:
        if name.removesuffix(".broken") in labels:
            for arg in argv:
                value = arg.replace("\\", "/").lower()
                if ("golden/files" in value or "gwstack_pipeline_eval.py" in value
                        or ".engine/mocks" in value or ".." in value.split("/")
                        or (Path(arg).is_absolute() and Path(arg).resolve().is_relative_to(Path(cfg["repo"]).resolve()))):
                    raise ship.Stop(f"{name} requires private or prototype evidence. Choose a portable product check.")
    return True


def ticket_policy(cfg, jobs):
    """Check the active queue before allocating a builder or claiming a tracker issue."""
    if "offline_nuget" in cfg["codex"]:
        import gwstack_nuget
        gwstack_nuget.preflight(cfg, jobs)
    mapping = cfg["codex"].get("ticket_checks")
    rolling = cfg["codex"].get("rolling_queue") is True
    if cfg["codex"].get("portable_ticket_checks") is None:
        if rolling:
            raise ship.Stop("Rolling work needs an explicit portable ticket check mapping.")
        repo = Path(cfg["repo"])
        if mapping and (repo / ".engine/golden/files").is_dir():
            # Ignored files are absent from fresh clones. Check only inputs actually in the contract.
            tracked = set(gwstack.git(str(repo), "ls-files", "-z", "--", ".engine/golden/files").split("\0"))
            for name, _ in recovery_inputs(repo)[1]:
                rel = Path(name).as_posix()
                if rel.startswith("golden/files/") and ".engine/" + rel not in tracked:
                    raise ship.Stop("Private inputs stay on the host. Approve portable ticket checks before dispatch.")
        return
    if not isinstance(mapping, dict) or not mapping:
        raise ship.Stop("Portable checks require ticket mappings.")
    repo = Path(cfg["repo"])
    if gwstack.git(str(repo), "ls-files", "--", ".engine/golden/files"):
        raise ship.Stop("Keep private inputs untracked before creating portable clones.")
    rows = gwstack.plan_tickets((repo / ".engine/plan.md").read_text(encoding="utf-8-sig"), strict=True)
    if rolling and set(mapping) - {row["id"] for row in rows}:
        raise ship.Stop("Reconcile unknown rolling ticket IDs before dispatch.")
    if rolling:
        contract = gwstack.read_yaml(repo / ".engine/golden/golden.yaml")
        approved = {f"checks.{i}": case.get("accepts_ticket")
                    for i, case in enumerate(contract.get("checks") or [], 1)
                    if case.get("execution") != "host"}
        for ticket, labels in mapping.items():
            portable_checks(cfg, labels, jobs)
            if any(approved.get(label) != ticket for label in labels):
                raise ship.Stop(f"Reconcile the approved check mapping for {ticket}.")
    for row in rows:
        if rolling and row["id"] not in mapping:
            continue  # Still pending in the queue. Cannot reach integrated QA.
        if row["state"] in ("ready", "todo"):
            portable_checks(cfg, mapping.get(row["id"]), jobs)


class TicketInputs:
    """Host-side contract only. The child process receives neither a private path nor fixture bytes."""

    def __init__(self, primary, ticket, labels, fingerprint, *, portable=None):
        self.portable = portable
        self.primary = primary
        self.ticket = ticket
        self.labels = frozenset(labels)
        self.fingerprint = fingerprint

    def inputs(self, repo):
        # Resolve private samples exclusively from the trusted feature. Never follow candidate
        # declarations into the host. All materialized inputs and candidate drivers must agree.
        _, jobs, count, hashes = (_portable_inputs(self.portable) if self.portable else _inputs(self.primary))
        root = Path(repo).resolve()
        eng = root / ".engine"
        for name, expected in hashes:
            path = eng / name
            if name == "context.json":
                continue
            if Path(name).parts[:2] == ("golden", "files"):
                if os.path.lexists(path):
                    raise ship.Stop("Private fixture paths must be absent from portable ticket clones.")
                continue
            if path.resolve() != path or not path.is_file() or _digest(path) != expected:
                raise ship.Stop("Ticket verification inputs differ from the host.")
        for name in ("context.json", "evals/pipeline.yaml"):
            if (eng / name).is_file() != (Path(self.primary) / ".engine" / name).is_file():
                raise ship.Stop("Ticket verification manifest changed.")
        if context.fingerprint(repo) != dict(hashes).get("context.json", ""):
            raise ship.Stop("Ticket intent differs from the host.")
        return jobs, count, hashes


def _ticket_plan(cfg):
    bound = cfg.get("_ticket_inputs")
    if portable_only(cfg) and (not isinstance(bound, TicketInputs) or not bound.portable):
        raise ship.Stop("A portable worker cannot produce integrated verification.")
    if not isinstance(bound, TicketInputs):
        return plan(cfg["repo"])
    if cfg.get("_ticket") != bound.ticket:
        raise ship.Stop("Isolated checks belong to a different ticket.")
    jobs, count, hashes = bound.inputs(cfg["repo"])
    host, root = Path(bound.primary).resolve(), Path(cfg["repo"]).resolve()
    if not portable_checks(dict(cfg, repo=str(host)), bound.labels, jobs):
        raise ship.Stop("Isolated checks require explicit approval.")
    for name, argv, _ in jobs:
        if name.removesuffix(".broken") not in bound.labels:
            continue
        for arg in argv:
            if not arg or Path(arg).is_absolute() or arg.startswith("-"):
                continue
            source, copy = host / arg, root / arg
            if (source.is_file() or copy.is_file() or
                    source.suffix.lower() in (".py", ".cjs", ".js", ".mjs", ".sh", ".ps1", ".cmd")):
                if (source.resolve() != source or copy.resolve() != copy or not source.is_file()
                        or not copy.is_file() or _digest(source) != _digest(copy)):
                    raise ship.Stop(f"Ticket driver changed or missing for {name}.")
    result = _schedule(cfg["repo"], gwstack.load_config(cfg["repo"]), jobs, count, hashes)
    if result[2] != bound.fingerprint:
        raise ship.Stop("Approved ticket inputs changed before verification.")
    return result


def plan(repo, *, project=None):
    project, jobs, count, hashes = _inputs(repo, project)
    return _schedule(repo, project, jobs, count, hashes)


def _schedule(repo, project, jobs, count, hashes):
    prevention, coverage = correct.verification(repo)
    jobs = prevention + jobs
    _validate_parallel(project.get("verification_parallel", []), jobs)
    fingerprint = hashlib.sha256(json.dumps([jobs, hashes, coverage], sort_keys=True).encode()).hexdigest()
    return jobs, count, fingerprint


def _runtime_error(stream, flags):
    """Recognize known missing test tools without logging or retaining command output."""
    signatures = {
        b"Cannot find module '@playwright/test'": "Playwright test package",
        b"Cannot find module 'playwright'": "Playwright package",
        b"Cannot find package '@playwright/test' imported from": "Playwright test package",
        b"Cannot find package 'playwright' imported from": "Playwright package",
        b"ModuleNotFoundError: No module named 'playwright'": "Python Playwright package",
        b"browserType.launch: Executable doesn't exist": "Playwright browser",
        b"Host system is missing dependencies to run browsers": "Playwright browser dependencies",
    }
    # A launcher can start successfully but fail to spawn its child runtime.
    # Match missing executables only. A missing product file remains a failed check.
    for program, label in (("node", "Node.js runtime"), ("dotnet", ".NET runtime"),
                           ("python", "Python runtime"), ("python3", "Python runtime")):
        for error in ("FileNotFoundError: [Errno 2] No such file or directory: '{}'",
                      "Error: spawn {} ENOENT", "Error: spawnSync {} ENOENT",
                      ": {}: not found", ": {}: command not found"):
            signatures[error.format(program).encode()] = label
    tail = b""
    with stream:
        while chunk := stream.read1(8192):
            if not flags:
                block = tail + chunk
                for key, name in signatures.items():
                    if key in block:
                        flags.append(name)
                        break
                tail = block[-96:]


def _execute(argv, repo, env, timeout, label, output=subprocess.DEVNULL):
    # Command output may contain customer data. Persist only status, duration and opaque IDs.
    try:
        with subprocess.Popen(argv, cwd=repo, env=env, stdin=subprocess.DEVNULL,
                            stdout=output, stderr=subprocess.PIPE,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                              start_new_session=os.name != "nt") as proc:
            flags = []
            reader = threading.Thread(target=_runtime_error, args=(proc.stderr, flags), daemon=True)
            reader.start()
            try:
                code = proc.wait(timeout=timeout)
                reader.join(timeout=2)
                if code and flags:
                    raise ship.Stop(f"Verification {label} needs the {flags[0]}. "
                                    "Check the verification runtime before requesting a product repair.")
                return code
            except (subprocess.TimeoutExpired, KeyboardInterrupt):
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                else:
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.kill()
                proc.wait()
                raise ship.Stop(f"Verification {label} timed out or was interrupted.")
    except OSError as exc:
        raise ship.Stop(f"Cannot launch verification {label}. Check its executable and environment.") from exc


def playwright_count(report, label):
    """Playwright exits zero for fixme, expected failures and suites with only skips."""
    def tests(suites):
        for suite in suites:
            for spec in suite.get("specs", []):
                yield from spec["tests"]
            yield from tests(suite.get("suites", []))

    stats = report["stats"]
    rows = list(tests(report["suites"]))
    if (not rows or report["errors"] or stats["expected"] != len(rows)
            or any(stats[k] != 0 for k in ("skipped", "unexpected", "flaky"))
            or any(t["expectedStatus"] != "passed" or t["status"] != "expected"
                   or [r["status"] for r in t["results"]] != ["passed"] for t in rows)):
        raise ship.Stop(f"Verification {label} needs actual Playwright passes. "
                        "Check for skipped, empty, flaky, failed or expected-failure tests.")
    return len(rows)


def _job(argv, repo, env, timeout, label, prefix):
    # Use the project's installed CLI. Never fetch packages at verification time.
    if (len(argv) >= 3 and Path(argv[0]).stem == "node" and argv[2] == "test"
            and argv[1].replace("\\", "/").endswith(("playwright/test/cli.js", "playwright/cli.js"))):
        with tempfile.TemporaryFile() as output:
            code = _execute([*prefix, *argv, "--reporter=json", "--forbid-only", "--retries=0"],
                            repo, env, timeout, label, output)
            if not code:
                try:
                    output.seek(0)
                    return code, playwright_count(json.load(output), label)
                except (KeyError, ValueError, TypeError, AttributeError) as exc:
                    raise ship.Stop(f"Verification {label} needs a fresh Playwright JSON report.") from exc
            return code, None
    return _execute([*prefix, *argv], repo, env, timeout, label), None


def confirm(cfg, branch, head, fingerprint):
    ship.pin(cfg, branch, head)
    if _ticket_plan(cfg)[2] != fingerprint:
        raise ship.Stop("Verification inputs changed. Repeat the sweep at a stable revision.")


def lane_policy(cfg):
    """Only a trusted runner may opt independent commands into isolated execution."""
    policy = cfg.get("verification_lanes")
    if policy is None:
        return None
    if (not isinstance(policy, dict) or set(policy) - {"priority"} != {"workers", "jobs", "prevention"}
            or (policy["workers"] != "auto" and (type(policy["workers"]) is not int or policy["workers"] < 2))
            or type(policy["prevention"]) is not bool or not isinstance(policy["jobs"], list)
            or not all(isinstance(x, str) and x and not x.startswith("prevent.") for x in policy["jobs"])
            or len(set(policy["jobs"])) != len(policy["jobs"])):
        raise ship.Stop("Set auto or at least two verification workers, distinct independent job IDs and a prevention flag.")
    priority = policy.get("priority", [])
    if (not isinstance(priority, list) or not all(isinstance(k, str) and k and
            (k in policy["jobs"] or (policy["prevention"] and k.startswith("prevent."))) for k in priority)
            or len(priority) != len(set(priority))):
        raise ship.Stop("Use distinct isolated check IDs for verification_lanes.priority.")
    if policy["workers"] == "auto":
        cpus = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)
        return dict(policy, workers=max(1, cpus))
    return policy


def verification_batches(jobs, policy, priority, first_failure=None):
    """Keep each rule's historical controls before its current test. Join at each barrier."""
    selected = set(policy["jobs"])
    pinned = set(policy.get("priority", []))
    priority = set(priority) | pinned
    if not (selected | pinned) <= {label for label, _, expected in jobs if expected == 0}:
        raise ship.Stop("Reconcile the independent verification job IDs with this contract.")
    groups = []
    for job in jobs:
        label = job[0]
        if label.startswith("prevent."):
            rule = label.rsplit(".", 2)[0] if label.endswith(".broken") else label
            if groups and groups[-1][0] == rule:
                groups[-1][1].append(job)
            else:
                groups.append((rule, [job], policy["prevention"]))
        else:
            key = label.removesuffix(".broken")
            if groups and groups[-1][0] == key:
                groups[-1][1].append(job)
            else:
                groups.append((key, [job], key in selected))
    # The configured commands may rely on earlier serial setup. Only reorder within
    # a contiguous independent group. Never start unrelated work before the targets.
    index = 0
    while index < len(groups):
        start = index
        if not groups[start][2]:
            yield [groups[start][1]]
            index += 1
            continue
        while index < len(groups) and groups[index][2]:
            index += 1
        block = groups[start:index]
        def rank(key, group):
            labels = {key, *(j[0] for j in group)}
            return 0 if first_failure in labels else 1 if labels.intersection(priority) else 2
        for level in (0, 1, 2):
            queue = [group for key, group, _ in block if rank(key, group) == level]
            for offset in range(0, len(queue), policy["workers"]):
                yield queue[offset:offset + policy["workers"]]


def _isolated(cfg, branch, head, jobs, policy, priority, check, guard, first_failure):
    """Use disposable checkouts only for self-contained projects with external runtimes."""
    repo = cfg["repo"]
    results = []
    inputs = _inputs(repo)[1:]
    with tempfile.TemporaryDirectory(prefix="gwstack-checks-") as tmp:
        paths = [str(Path(tmp) / str(i)) for i in range(min(len(jobs), policy["workers"]))]

        def lane(item):
            index, group = item
            path = paths[index]
            if not Path(path).exists():
                subprocess.run(["git", "clone", "--quiet", *gwstack.clone_conversion(repo), "--no-local", "--single-branch",
                                "--branch", branch, "--", str(Path(repo).resolve()), path],
                               check=True, capture_output=True, timeout=90)
                gwstack.git(path, "remote", "remove", "origin")
                if _inputs(path)[1:] != inputs:
                    raise ship.Stop("Isolated verification requires matching committed inputs.")
            local = dict(cfg, repo=path)
            ship.pin(local, branch, head)
            rows = []
            for job in group:
                row = check(job, path)
                ship.pin(local, branch, head)
                if job[0] in policy.get("priority", []):
                    # Require two successes. A failing first observation is never retried to green.
                    repeat = check(job, path)
                    ship.pin(local, branch, head)
                    row["repeat_seconds"] = repeat["seconds"]
                    row["repeat_exit"] = repeat["exit"]
                rows.append(row)
            return rows

        with ThreadPoolExecutor(max_workers=len(paths)) as pool:
            for batch in verification_batches(jobs, policy, priority, first_failure):
                for group in batch:
                    for label, argv, _ in group:
                        if guard and guard(" ".join(argv)):
                            raise ship.Stop(f"Verification {label} is outside the runner's allowed operations.")
                first = batch[0][0][0]
                isolated = policy["prevention"] if first.startswith("prevent.") else (
                    first.removesuffix(".broken") in policy["jobs"])
                if isolated:
                    for rows in pool.map(lane, enumerate(batch)):
                        results.extend(rows)
                else:
                    for job in batch[0]:
                        results.append(check(job))
                        ship.pin(cfg, branch, head)
                ship.pin(cfg, branch, head)
    return results


def run(cfg, branch, head, fingerprint, *, prefix=(), env=None, guard=None, priority=(), first_failure=None, subset=None):
    if portable_only(cfg) and (not subset or not isinstance(cfg.get("_ticket_inputs"), TicketInputs)):
        raise ship.Stop("Full verification belongs on the original host.")
    repo = cfg["repo"]
    ship.pin(cfg, branch, head)
    project = gwstack.load_config(repo)
    bound = cfg.get("_ticket_inputs")
    if isinstance(bound, TicketInputs):
        if not subset or frozenset(subset) != bound.labels or not cfg.get("_ticket"):
            raise ship.Stop("Isolated ticket evidence cannot satisfy a feature or another ticket.")
        jobs, count, actual = _ticket_plan(cfg)
    else:
        jobs, count, actual = plan(repo, project=project)
    parallel = project.get("verification_parallel", [])
    if actual != fingerprint:
        raise ship.Stop("Verification inputs changed during the sweep.")
    limit = cfg.get("verification_timeout_seconds", 900)
    if type(limit) is not int or limit < 1:
        raise ship.Stop("Set a positive verification_timeout_seconds.")
    offline = "offline_nuget" in (cfg.get("codex") or {})
    if offline:
        import gwstack_nuget
        gwstack_nuget.preflight(cfg, jobs, check_files=False)
    # Focus on the affected prevention suites first. No result can cross a commit,
    # and the remaining jobs must run before this function can return evidence.
    policy = lane_policy(cfg)
    if policy and parallel:
        raise ship.Stop("Choose either project verification_parallel or isolated verification_lanes.")
    if subset is not None:
        # Already isolated in a ticket clone. Never return a full-feature receipt here.
        jobs = [job for job in jobs if job[0] in subset or
                (job[0].endswith(".broken") and job[0][:-7] in subset)]
        if not jobs or not set(subset) <= {job[0] for job in jobs} or not any(j[2] == 0 for j in jobs):
            raise ship.Stop("Missing a positive acceptance check for the ticket.")
        policy, parallel = None, []
    if priority and not policy:
        labels = {k for k in priority if k.startswith("prevent.")}
        def targeted(job):
            return job[0] in labels or (job[0].endswith(".broken") and job[0].rsplit(".", 2)[0] in labels)
        if not any(targeted(job) and job[0] in parallel for job in jobs):
            jobs = sorted(jobs, key=lambda job: not targeted(job))
    results = []
    if env is None:
        env = environment()

    def check(job, checkout=repo):
        label, argv, expected = job
        started = time.monotonic()
        runtime = nullcontext(env)
        if offline:
            runtime = gwstack_nuget.isolated(cfg, checkout, label, env, prefix)
        with runtime as job_env:
            code, passed = _job(argv, checkout, job_env, limit, label, prefix)
            if code != expected:
                failure = CheckFailed(f"Verification {label} returned exit {code}, expected {expected}. "
                                      "Reproduce the failure before retrying.")
                failure.label = label
                failure.actual = code
                failure.expected = expected
                raise failure
        result = {"id": label, "exit": code, "seconds": round(time.monotonic() - started, 2)}
        if passed:
            result["tests_passed"] = passed
        return result

    if policy:
        results = _isolated(cfg, branch, head, jobs, policy, set(priority), check, guard, first_failure)
        jobs = []
    index = 0
    while index < len(jobs):
        width = len(parallel) if parallel and jobs[index][0] == parallel[0] else 1
        batch = jobs[index:index + width]
        for label, argv, _ in batch:
            if guard and guard(" ".join(argv)):
                raise ship.Stop(f"Verification {label} is outside the runner's allowed operations.")
        archive = cfg.get("_trial_diagnostics")
        if callable(archive) and os.path.lexists(Path(repo) / "debug.log"):
            archive = None
        try:
            if width == 1:
                results.append(check(batch[0]))
            else:
                results.extend(_parallel_checks(check, batch))
        finally:
            if callable(archive):
                archive(repo)
        ship.pin(cfg, branch, head)
        index += width
    confirm(cfg, branch, head, actual)
    if subset is not None:
        return dict(scope="ticket", branch=branch, head=head, inputs=actual, checks=results)
    return {"branch": branch, "head": head, "inputs": actual, "cases": count,
            "checks": results, "finished_at": gwstack.now()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--expect", help="Check the prior input fingerprint again")
    parser.add_argument("--run", action="store_true", help="Execute reviewed commands in this environment")
    args = parser.parse_args(argv)
    try:
        repo = str(Path(args.repo).resolve())
        branches = gwstack.load_config(repo).get("branch") or {}
        if branches.get("feature") != args.branch:
            raise ship.Stop("Confirm the configured feature branch first.")
        cfg = dict(repo=repo, base_branch=branches.get("base") or "main",
                   protected_branches=["main", "master", "production", "release/*"])
        ship.pin(cfg, args.branch, args.head)
        jobs, count, digest = plan(repo)
        if args.expect is not None and args.expect != digest:
            raise ship.Stop("Verification inputs changed. Repeat verification.")
        result = {"head": args.head, "branch": args.branch, "inputs": digest, "cases": count,
                  "planned": [job[0] for job in jobs]}
        if args.run:
            result = run(cfg, args.branch, args.head, digest)
        print(json.dumps(result))
        return 0
    except ship.Stop as exc:
        print(str(exc), file=sys.stderr)
    except (ValueError, TypeError, KeyError, AttributeError, OSError, subprocess.SubprocessError,
            getattr(gwstack.yaml, "YAMLError", ValueError)):
        print("Cannot verify this checkout. Check Git, the contract and local test inputs.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
