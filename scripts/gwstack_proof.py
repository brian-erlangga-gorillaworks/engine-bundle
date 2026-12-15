"""Run the trusted project's acceptance commands independently of agent reports."""
from __future__ import annotations

import argparse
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
import time

import gwstack
import gwstack_correct as correct
import gwstack_context as context
import gwstack_ship as ship

PIPELINE = "python3 <engine>/scripts/gwstack_pipeline_eval.py run --repo ."


class CheckFailed(ship.Stop):
    """A check returned the wrong exit code. Setup errors still stop immediately."""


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


def recovery_inputs(repo):
    """Bind the contract during repair even when prevention work is still outstanding."""
    _, jobs, _, hashes = _inputs(repo)
    # No executable verification or approval here. A pending rule always blocks plan().
    return jobs, hashes, correct.inventory(repo)


def plan(repo, *, project=None):
    project, jobs, count, hashes = _inputs(repo, project)
    prevention, coverage = correct.verification(repo)
    jobs = prevention + jobs
    _validate_parallel(project.get("verification_parallel", []), jobs)
    fingerprint = hashlib.sha256(json.dumps([jobs, hashes, coverage], sort_keys=True).encode()).hexdigest()
    return jobs, count, fingerprint


def _execute(argv, repo, env, timeout, label, output=subprocess.DEVNULL):
    # Command output may contain customer data. Persist only status, duration and opaque IDs.
    try:
        with subprocess.Popen(argv, cwd=repo, env=env, stdin=subprocess.DEVNULL,
                              stdout=output, stderr=subprocess.DEVNULL,
                              start_new_session=os.name != "nt") as proc:
            try:
                return proc.wait(timeout=timeout)
            except (subprocess.TimeoutExpired, KeyboardInterrupt):
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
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
    if plan(cfg["repo"])[2] != fingerprint:
        raise ship.Stop("Verification inputs changed. Repeat the sweep at a stable revision.")


def run(cfg, branch, head, fingerprint, *, prefix=(), env=None, guard=None, priority=()):
    repo = cfg["repo"]
    ship.pin(cfg, branch, head)
    project = gwstack.load_config(repo)
    jobs, count, actual = plan(repo, project=project)
    parallel = project.get("verification_parallel", [])
    if actual != fingerprint:
        raise ship.Stop("Verification inputs changed during the sweep.")
    limit = cfg.get("verification_timeout_seconds", 900)
    if type(limit) is not int or limit < 1:
        raise ship.Stop("Set a positive verification_timeout_seconds.")
    # Focus on the affected prevention suites first. No result can cross a commit,
    # and the remaining jobs must run before this function can return evidence.
    if priority:
        labels = {k for k in priority if k.startswith("prevent.")}
        def targeted(job):
            return job[0] in labels or (job[0].endswith(".broken") and job[0].rsplit(".", 2)[0] in labels)
        if not any(targeted(job) and job[0] in parallel for job in jobs):
            jobs = sorted(jobs, key=lambda job: not targeted(job))
    results = []
    if env is None:
        env = environment()

    def check(job):
        label, argv, expected = job
        started = time.monotonic()
        code, passed = _job(argv, repo, env, limit, label, prefix)
        if code != expected:
            failure = CheckFailed(f"Verification {label} returned exit {code}, expected {expected}. "
                                  "Reproduce the failure before retrying.")
            failure.label = label
            raise failure
        result = {"id": label, "exit": code, "seconds": round(time.monotonic() - started, 2)}
        if passed:
            result["tests_passed"] = passed
        return result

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
                # map reports results and failures in plan order. Join before checking the shared checkout.
                with ThreadPoolExecutor(max_workers=width) as pool:
                    results.extend(pool.map(check, batch))
        finally:
            if callable(archive):
                archive(repo)
        ship.pin(cfg, branch, head)
        index += width
    confirm(cfg, branch, head, actual)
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
