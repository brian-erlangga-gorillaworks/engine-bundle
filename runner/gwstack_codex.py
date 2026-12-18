"""Local, bounded Codex CLI sessions for a dedicated sprint checkout."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time

import gwstack
import gwstack_context as intent
import gwstack_correct as correct
from gwstack_monitor import Monitor
import gwstack_review
import gwstack_reviewer as qa
import gwstack_subscription as subscription
import gwstack_ship as ship
import gwstack_spec as discovery


def cli(cfg):
    name = str(cfg["codex"].get("cli") or ("codex.exe" if os.name == "nt" else "codex"))
    return shutil.which(os.path.expanduser(name))


def backend(cfg):
    """The model CLI behind the local orchestration. Scheduling, proof and commits stay with the host."""
    value = cfg["codex"].get("backend", "codex")
    if value not in ("codex", "claude"):
        raise ship.Stop("Set codex.backend to codex or claude.")
    return value


# Claude Code has no workspace sandbox that protects .git here. The host still owns every commit,
# and ship.pin stops the run when a session moves HEAD or leaves the checkout dirty.
# Read-only forms the prompt asks for, such as git branch --show-current, stay allowed; the host
# pins branch and commit after every session.
CLAUDE_GIT_WRITES = tuple(f"Bash(git {verb}:*)" for verb in (
    "add", "commit", "push", "reset", "checkout", "switch", "restore", "rebase", "merge", "cherry-pick",
    "revert", "stash", "tag", "update-ref", "worktree", "config", "clean", "rm", "mv", "am", "apply"))
CLAUDE_SYSTEM = """You are a headless local worker for a host runner. No human reads this session live.
The host owns Git, scheduling, verification receipts and commits. Never stage, commit, switch branches,
rewrite history or edit .git. Never call other model CLIs or reach external services.
Finish by returning only the structured result the host requested."""


def _claude_worker(cfg):
    opts = cfg.get("claude") or {}
    return dict(cfg, provider="claude", claude=dict(opts, timeout_seconds=cfg["codex"]["timeout_seconds"]))


def _claude_schema(phase):
    """Claude Code retries until its output satisfies the schema, so reviews get the validator's limits."""
    return qa.CLAUDE_SCHEMA if phase == "review" else schema(phase)


def _keep_claude_report(cfg, phase, report, text):
    """Keep the raw returned report beside the ledger so a rejected report can be diagnosed later."""
    try:
        folder = Path(cfg["state_dir"]) / "claude-reports"
        folder.mkdir(parents=True, exist_ok=True)
        index = len(list(folder.glob("*.json"))) + 1
        data = {"phase": phase, "structured_output": report, "result": str(text or "")[:4000]}
        (folder / f"{index:03d}-{phase}.json").write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
    except (OSError, TypeError, ValueError, KeyError):
        pass


def _claude_invoke(cfg, phase, prompt, *, response_schema=None):
    import gwstack_claude as claude
    from gwstack_reviewer import cli_metrics
    worker = _claude_worker(cfg)
    opts = worker["claude"]
    requested = target(cfg, phase)
    reviewing = phase in ("review", "spec")
    tools = ["Read", "Glob", "Grep"] if phase == "spec" else (
        ["Read", "Glob", "Grep", "Bash"] if reviewing else ["Read", "Glob", "Grep", "Write", "Edit", "Bash"])
    usage = {"turns": 0, "requested": requested, "auth_mode": "claude.ai", "launched": True, "backend": "claude"}
    turns, session_usd = opts.get("max_turns", 200), opts.get("session_usd", 20)
    if type(turns) is not int or turns < 1 or type(session_usd) not in (int, float) or not 0 < session_usd <= 1000:
        raise ship.Stop("Set claude.max_turns and claude.session_usd to positive limits.")
    started = time.monotonic()
    activity = cfg.get("_cli_activity")
    try:
        if activity:
            activity(requested)
        try:
            # The prompt points at the staged playbook, which Codex's sandbox could read. Claude needs
            # the engine directory added explicitly; it stays read-only by the Git-write denials and host pins.
            result = claude.invoke(worker, prompt, model=requested["model"], effort=requested["effort"],
                                   system_prompt=CLAUDE_SYSTEM, tools=tools, max_turns=turns,
                                   max_budget_usd=float(session_usd), phase=phase, add_dirs=(cfg["engine"],),
                                   disallowed_tools=CLAUDE_GIT_WRITES,
                                   schema=response_schema or _claude_schema(phase))
        finally:
            if activity:
                activity(None)
        # Print mode puts the schema-validated object in structured_output. Its absence means no
        # valid report, for example after a refusal. The free text in result is never parsed instead.
        report = getattr(result, "structured_output", None)
        _keep_claude_report(cfg, phase, report, getattr(result, "result", None))
        if not isinstance(report, dict) or len(json.dumps(report)) > 32768:
            raise ValueError
    except ship.Stop as error:
        error.usage = {**usage, "partial_usage": True, "stop_reason": "error",
                       "seconds_in_cli": round(time.monotonic() - started, 1)}
        error.timed_out = False
        raise
    except (ValueError, TypeError):
        stop = ship.Stop("Claude returned an unreadable structured report.")
        stop.usage = {**usage, "partial_usage": True, "stop_reason": "error"}
        stop.timed_out = False
        raise stop from None
    metrics = cli_metrics(result, started)
    metrics.pop("seconds", None)
    metrics["claude_estimate_usd"] = metrics.pop("cost_usd")
    return report, {**usage, **metrics}


def loopback_permissions(cfg, *, reviewing=False):
    """Opt-in Linux profile for browser tests in a private loopback namespace."""
    roots = cfg["codex"].get("loopback_read_roots")
    if roots is None:
        return []
    if (sys.platform != "linux" or not isinstance(roots, list)
            or any(not isinstance(s, str) for s in roots)):
        raise ship.Stop("Local browser tests require Linux and a list of runtime directories.")
    access = '"read"' if reviewing else '{ "."="write", ".git"="read", ".codex"="read", ".agents"="read" }'
    rules = ['":minimal"="read"', '":workspace_roots"=' + access]
    if not reviewing:
        rules.extend(['":tmpdir"="write"', '":slash_tmp"="write"'])
    home = subscription.profile("codex")
    state = Path(cfg["state_dir"]).resolve()
    paths = set()
    for folder in [cfg["engine"], *roots]:
        path = Path(folder).resolve()
        if (not Path(folder).is_absolute() or not path.is_dir()
                or any(path.is_relative_to(private) or private.is_relative_to(path)
                       for private in (home, state, subscription.location("codex").parent.resolve()))):
            raise ship.Stop("Use dedicated, absolute runtime directories outside the worker profile.")
        paths.add(str(path))
    rules.extend(json.dumps(s) + '="read"' for s in sorted(paths))
    rules.append(json.dumps(str(home)) + '="deny"')
    flags = ["-c", 'default_permissions="local_checks"',
             "-c", "permissions.local_checks.filesystem={" + ",".join(rules) + "}"]
    if reviewing:
        flags += ["-c", "permissions.local_checks.network.enabled=false"]
    else:
        flags += ["-c", "features.network_proxy=true", "-c",
                  "permissions.local_checks.network={enabled=true,allow_local_binding=true,domains={}}"]
    return flags


def verification_prefix(cfg):
    """Keep repository commands inside the Codex sandbox, including on Windows."""
    if backend(cfg) == "claude":
        # Same rule as the Claude provider: host checks run only after the owner inspected them.
        if cfg.get("trusted_verification") is not True:
            raise ship.Stop("Inspect the project checks on an isolated worker, then set trusted_verification: true.")
        return []
    exe = cli(cfg)
    if not exe:
        raise ship.Stop("Codex sandbox unavailable for verification.")
    permissions = loopback_permissions(cfg)
    if permissions:
        return [exe, "sandbox", *permissions, "--"]
    flags = ["-c", "windows.sandbox=elevated"] if os.name == "nt" else []
    return [exe, "sandbox", *flags, "-c", "sandbox_mode=workspace-write", "--"]


def environment(cfg, phase):
    # Never attach a nested CLI to the desktop's app runtime or the parent thread.
    exclude = {"ANTHROPIC_API_KEY", "LINEAR_API_KEY", cfg["linear"]["api_key_env"], "GITHUB_TOKEN", "GH_TOKEN"}
    exclude = {k.upper() for k in exclude}
    env = {k: v for k, v in os.environ.items() if k.upper() not in exclude
           and (not k.upper().startswith(("CODEX_", "OPENAI_", "ANTHROPIC_", "AZURE_OPENAI_"))
                or k.upper() == "CODEX_HOME") and not k.upper().startswith("CLAUDE_")}
    return dict(env, GWSTACK_LINEAR="off", GWSTACK_HEADLESS="1", GWSTACK_PHASE=phase)


def require_chatgpt(exe, repo, env):
    """Check the exact worker environment. Never log raw status or accept an unknown login."""
    if not exe or Path(exe).suffix.lower() in (".cmd", ".bat", ".ps1"):
        raise ship.Stop("Codex CLI unavailable for ChatGPT sign-in.")
    try:
        status = subprocess.run([exe, "login", "status"], cwd=repo, env=env, timeout=30,
                                stdin=subprocess.DEVNULL, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        raise ship.Stop("Could not verify Codex ChatGPT sign-in on this worker.") from None
    lines = (status.stdout + b"\n" + status.stderr).strip().splitlines()
    if status.returncode or lines != [b"Logged in using ChatGPT"]:
        raise ship.Stop("ChatGPT login required on this worker. API keys and unknown logins are refused.")


def valid_session_limit(value):
    return value == "continuous" or (type(value) is int and value > 0)


def check(cfg, *, discovery_only=False):
    errors = []
    opts = cfg["codex"]
    width = opts.get("parallel_builders", 1)
    if width != "auto" and (type(width) is not int or width < 1):
        errors.append("Set codex.parallel_builders to auto or a positive integer.")
    run, daily = opts.get("run_sessions"), opts.get("daily_sessions")
    if not all(map(valid_session_limit, (run, daily))):
        errors.append("Set each Codex session limit to a positive integer or continuous.")
    elif type(run) is int and type(daily) is int and run > daily:
        errors.append("Set run_sessions <= daily_sessions.")
    if "initial_sessions" in opts:
        initial = opts["initial_sessions"]
        if type(initial) is not int or type(run) is not int or not 1 <= initial <= run:
            errors.append("Adaptive initial_sessions requires a finite run_sessions limit at least as large.")
    adaptive = cfg["loop"].get("progress_repairs", False)
    if type(adaptive) is not bool or (adaptive and not opts.get("focused_repairs")):
        errors.append("Use loop.progress_repairs only with codex.focused_repairs enabled.")
    if cfg["loop"].get("verification", "legacy") not in ("legacy", "feature"):
        errors.append("Unknown verification policy.")
    if type(opts.get("focused_repairs", False)) is not bool:
        errors.append("Set codex.focused_repairs to true or false.")
    if "defer_copy_review" in opts:
        import gwstack_repair
        if not gwstack_repair.valid_copy_bindings(opts["defer_copy_review"]):
            errors.append("Map codex.defer_copy_review from exact display .txt paths to checks.N IDs.")
    if type(opts.get("compact_sweep", False)) is not bool:
        errors.append("Set codex.compact_sweep to true or false.")
    if type(opts.get("recover_timeout", False)) is not bool:
        errors.append("Set codex.recover_timeout to true or false.")
    if type(opts.get("escalate", True)) is not bool:
        errors.append("Set codex.escalate to true or false.")
    for key in ("effort", "reviewer_effort", "escalation_effort", "sweep_effort"):
        if opts.get(key) and opts[key] not in ("low", "medium", "high", "xhigh", "max"):
            errors.append(f"Invalid codex.{key}. Choose low, medium, high, xhigh or max.")
    if cfg.get("_usd_configured") or cfg.get("model") or cfg.get("effort"):
        errors.append("Use codex.model, codex.reviewer_model and session limits. Claude settings do not apply.")
    cycles = cfg["loop"]["max_cycles"]
    limits = [opts.get("timeout_seconds")]
    if cycles == "continuous":
        if opts.get("focused_repairs") is not True or adaptive:
            errors.append("Continuous cycles require focused_repairs and no progress_repairs override.")
    else:
        limits.append(cycles)
    if type(opts.get("idle_seconds", 0)) is not int or opts.get("idle_seconds", 0) < 0:
        errors.append("Set codex.idle_seconds to a nonnegative integer (0 disables idle timeout).")
    if any(type(n) is not int or n < 1 for n in limits):
        errors.append("Set positive integer timeout_seconds and max_cycles.")
    if cfg["linear"].get("team") or any(cfg["notify"].values()):
        errors.append("Use a local plan and local output only with provider: codex.")
    try:
        claude_backend = backend(cfg) == "claude"
    except ship.Stop as exc:
        return errors + [str(exc)]
    if claude_backend:
        return errors + _check_claude(cfg, discovery_only=discovery_only)
    exe = cli(cfg)
    if not exe or Path(exe).suffix.lower() in (".cmd", ".bat", ".ps1"):
        return errors + ["Install the Codex CLI or set codex.cli to the native executable."]
    if not Path(cfg["repo"], ".git").exists():
        return errors
    try:
        _, head = ship.feature(cfg)
        preflight(cfg, "spec" if discovery_only else "sweep")
        kwargs = dict(cwd=cfg["repo"], env=environment(cfg, "check"), capture_output=True,
                      stdin=subprocess.DEVNULL, timeout=30)
        require_chatgpt(exe, cfg["repo"], kwargs["env"])
        phases = ["spec"] if discovery_only else ["ship", "review"]
        if not discovery_only and (opts.get("sweep_model") or opts.get("sweep_effort")):
            phases.append("sweep")
        for phase in phases:
            subscription.authorize(cfg, "codex", target(cfg, phase))
        probe_sandbox(cfg, head, discovery_only=discovery_only)
    except ship.Stop as exc:
        errors.append(str(exc))
    except (OSError, subprocess.SubprocessError):
        errors.append("Could not check Git and the Codex CLI in this checkout.")
    return errors


def _check_claude(cfg, *, discovery_only=False):
    import gwstack_claude as claude
    errors = []
    opts = cfg["codex"]
    if opts.get("loopback_read_roots") is not None or opts.get("parallel_builders", 1) != 1:
        errors.append("The Claude backend supports one builder without loopback profiles.")
    if not discovery_only and cfg.get("trusted_verification") is not True:
        errors.append("Inspect the project checks, then set trusted_verification: true for the Claude backend.")
    if not Path(cfg["repo"], ".git").exists():
        return errors
    try:
        ship.feature(cfg)
        preflight(cfg, "spec" if discovery_only else "sweep")
        phases = ["spec"] if discovery_only else ["ship", "review"]
        if not discovery_only and (opts.get("sweep_model") or opts.get("sweep_effort")):
            phases.append("sweep")
        worker = _claude_worker(cfg)
        for phase in phases:
            requested = target(cfg, phase)
            claude.status(worker, requested["model"], requested["effort"])
        if not discovery_only and opts.get("escalate", True) is True:
            requested = target(dict(cfg, _escalated=True), "ship")
            claude.status(worker, requested["model"], requested["effort"])
    except ship.Stop as exc:
        errors.append(str(exc))
    except (OSError, subprocess.SubprocessError):
        errors.append("Could not check Git and the Claude CLI in this checkout.")
    return errors


def probe_sandbox(cfg, head, *, discovery_only=False):
    """Exercise the reviewer and verifier boundaries without opening a model session."""
    prefix = verification_prefix(cfg)
    for mode in (("read-only",) if discovery_only else ("read-only", "workspace-write")):
        argv = [("sandbox_mode=" + mode if arg == "sandbox_mode=workspace-write" else arg) for arg in prefix]
        if mode == "read-only" and cfg["codex"].get("loopback_read_roots") is not None:
            argv = [prefix[0], "sandbox", *loopback_permissions(cfg, reviewing=True), "--"]
        result = subprocess.run([*argv, "git", "rev-parse", "HEAD"], cwd=cfg["repo"],
                                env=environment(cfg, "check"), capture_output=True,
                                stdin=subprocess.DEVNULL, timeout=30)
        if result.returncode or result.stdout.strip() != head.encode():
            detail = " (loopback unavailable)" if b"bwrap: loopback" in result.stderr else ""
            raise ship.Stop(f"Codex {mode} sandbox could not read HEAD{detail}. Check worker setup.")
    # A sandbox can read the product while the separately staged playbook is inaccessible.
    files = [Path(cfg["engine"]) / "ENGINE.md",
             Path(cfg["engine"]) / "skills" / ("spec" if discovery_only else "ship") / "SKILL.md"]
    if not discovery_only:
        files.extend(sorted((Path(cfg["engine"]) / "evals/checks").glob("*.mjs")))
    proof = subprocess.run([*argv, "git", "hash-object", "--no-filters", "--", *map(str, files)],
                           cwd=cfg["repo"], env=environment(cfg, "check"), capture_output=True,
                           stdin=subprocess.DEVNULL, timeout=30)
    if proof.returncode or len(proof.stdout.splitlines()) != len(files):
        raise ship.Stop("Codex sandbox cannot read the installed engine or checks. Verify worker paths.")
    if not discovery_only and cfg["codex"].get("loopback_read_roots") is not None:
        probe = subprocess.run([*prefix, "python3", "-I", "-c", LOCAL_CHECK],
                               cwd=cfg["repo"], env=environment(cfg, "check"), capture_output=True,
                               stdin=subprocess.DEVNULL, timeout=30)
        if probe.returncode or probe.stdout.strip() != b"isolated":
            raise ship.Stop("Cannot verify isolated loopback and the deny-by-default network proxy.")


LOCAL_CHECK = """
import http.client, os, socket, urllib.parse
from pathlib import Path
devices = Path('/proc/net/dev').read_text().splitlines()[2:]
if ({line.split(':')[0].strip() for line in devices} != {'lo'} or os.access('.git', os.W_OK)
        or not os.access('.', os.W_OK) or os.access(os.environ['CODEX_HOME'], os.R_OK)):
    raise SystemExit(1)
with socket.create_server(('127.0.0.1', 0)) as listener:
    with socket.create_connection(listener.getsockname(), timeout=3):
        listener.accept()[0].close()
proxy = urllib.parse.urlsplit(os.environ['HTTP_PROXY'])
conn = http.client.HTTPConnection(proxy.hostname, proxy.port, timeout=3)
conn.request('GET', 'http://test.invalid/')
response = conn.getresponse()
if response.status == 403 and response.getheader('x-proxy-error') == 'blocked-by-allowlist':
    print('isolated')
"""


def preflight(cfg, spell):
    """Block stale feature branches and unsupported operations before reserving a session."""
    words = spell.split()
    if words not in (["spec"], ["ship"], ["ship", "once"], ["sweep"], ["sweep", "--report-only"], ["review"]):
        raise ship.Stop("Local Codex supports spec, ship, ship once and sweep --report-only.")
    repo = cfg["repo"]
    branch, head = ship.feature(cfg)
    ship.pin(cfg, branch, head)
    if words != ["spec"]:
        intent.fingerprint(repo)
    if gwstack.git(repo, "rev-parse", "--verify", "--quiet", "@{upstream}", check=False).strip():
        behind = int(gwstack.git(repo, "rev-list", "--count", "HEAD..@{upstream}"))
        if behind:
            raise ship.Stop(f"Checkout is {behind} commits behind its known upstream. Reconcile before running.")
    status, project = gwstack.load_status(repo), gwstack.load_config(repo)
    if status.get("run", {}).get("state") == "stopped":
        raise ship.Stop("Run stopped. Check .engine/status.json.")
    if gwstack.agent_hours_today(status) >= project["limits"]["daily_agent_hours"]:
        raise ship.Stop("Daily agent hours exhausted.")
    if words[0] == "ship":
        if cfg.get("_strict") or project.get("flow") == "strict":
            raise ship.Stop("Strict work requires the PR workflow.")
        if not Path(repo, ".engine", "plan.md").is_file():
            raise ship.Stop("Adopt a local .engine/plan.md before running ship.")
        ship.work_left(cfg)  # Also validate the local queue when a request was passed explicitly.
        if "_ticket_inputs" not in cfg:
            ship.contract_size(repo)
    if "_ticket_inputs" in cfg:
        import gwstack_proof as proof
        if not cfg.get("_ticket") or not isinstance(cfg["_ticket_inputs"], proof.TicketInputs):
            raise ship.Stop("Invalid isolated ticket binding.")
        proof._ticket_plan(cfg)


def schema(phase):
    if phase == "spec":
        return discovery.SCHEMA
    if phase == "review":
        return qa.SCHEMA
    string, flag, count = {"type": "string"}, {"type": "boolean"}, {"type": "integer"}

    def obj(**props):
        return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}

    fields = dict(spell={"type": "string", "enum": [phase]}, head=string, branch=string, summary=string,
                  outcome={"type": "string", "enum": ["done", "progress", "blocked"]}, needs_owner=string)
    if phase == "ship":
        fields["changed_files"] = {"type": "array", "items": string}
    if phase == "sweep":
        fields.update(patterns=correct.SCHEMA, golden=obj(**{"pass": count, "total": count}), e2e_passed=flag,
                      sweep_clean=flag, open_bugs=count,
                      pipeline_eval={"anyOf": [obj(passed=flag, summary=string), {"type": "null"}]})
    return obj(**fields)


def metrics(stream):
    monitor = Monitor()
    monitor.consume(stream)
    return _validated(monitor)


def _validated(monitor):
    if not monitor.turns or not monitor.activity["commands_succeeded"]:
        raise ship.Stop("Codex did not complete a turn with a working shell. Check the sandbox and login.")
    return monitor.metrics()


def target(cfg, phase):
    import gwstack_feature
    sweep = phase == "sweep"
    if sweep and gwstack_feature.enabled(cfg):
        phase = "review"
    preset = gwstack.codex_target(phase, cfg["engine"])
    opts = cfg["codex"]
    if backend(cfg) == "claude":
        # Project presets name Codex models. Every Claude role must be pinned in the runner file.
        role = "escalation_" if phase == "ship" and cfg.get("_escalated") else "reviewer_" if phase == "review" else ""
        if not opts.get(role + "model") or not opts.get(role + "effort"):
            raise ship.Stop(f"Set codex.{role}model and codex.{role}effort to a Claude model for the Claude backend.")
        preset = {"model": opts[role + "model"], "effort": opts[role + "effort"]}
    if phase == "ship" and cfg.get("_escalated"):
        if opts.get("escalate", True) is not True:
            raise ship.Stop("The same finding repeated and Codex escalation is disabled.")
        if opts.get("model") and opts["model"] != preset["model"] and not opts.get("escalation_model"):
            raise ship.Stop("Builder model pinned. Configure codex.escalation_model for a stronger repair.")
        planner = gwstack.codex_target("ticket", cfg["engine"])
        stronger = {k: opts.get("escalation_" + k) or v for k, v in planner.items()}
        efforts = ("low", "medium", "high", "xhigh", "max")
        if stronger["model"] == (opts.get("model") or preset["model"]) and (
                efforts.index(stronger["effort"]) <= efforts.index(opts.get("effort") or preset["effort"])):
            raise ship.Stop("No stronger repair tier configured. Inspect the repeated finding.")
        return stronger
    prefix = "reviewer_" if phase == "review" else ""
    resolved = {key: opts.get(prefix + key) or preset[key] for key in ("model", "effort")}
    if sweep:
        for key in ("model", "effort"):
            value = opts.get("sweep_" + key)
            if value is not None and value != "":
                if not isinstance(value, str) or not value.strip():
                    raise ship.Stop(f"Invalid codex.sweep_{key}.")
                resolved[key] = value
    return resolved


def invoke(cfg, phase, prompt, *, response_schema=None):
    if backend(cfg) == "claude":
        return _claude_invoke(cfg, phase, prompt, response_schema=response_schema)
    opts = cfg["codex"]
    reviewing = phase in ("review", "spec")
    permissions = loopback_permissions(cfg, reviewing=reviewing)
    with tempfile.TemporaryDirectory(prefix="gwstack-", ignore_cleanup_errors=True) as folder:
        spec, result = Path(folder, "schema.json"), Path(folder, "result.json")
        spec.write_text(json.dumps(response_schema or schema(phase)), encoding="utf-8")
        exe, env = cli(cfg), environment(cfg, phase)
        require_chatgpt(exe, cfg["repo"], env)
        args = [exe, "exec", "--ephemeral", "--ignore-user-config", "-c", "approval_policy=never",
                "-c", "features.apps=false", "-c", "features.plugins=false",
                "-c", 'forced_login_method="chatgpt"', "-c", 'model_provider="openai"',
                *(permissions or ["--sandbox", "read-only" if reviewing else "workspace-write"]), "--cd", cfg["repo"],
                "--json", "--color", "never", "--output-schema", str(spec), "--output-last-message", str(result)]
        if os.name == "nt":
            args.extend(["-c", "windows.sandbox=elevated"])
        if reviewing:
            args.extend(["-c", "project_doc_max_bytes=0"])
        requested = target(cfg, phase)
        subscription.authorize(cfg, "codex", requested)
        args.extend(["--model", requested["model"], "-c", "model_reasoning_effort=" + requested["effort"]])
        monitor = Monitor()
        reason = "error"
        try:
            with monitor.capture() as events, subprocess.Popen(
                    [*args, "-"], cwd=cfg["repo"], env=env,
                    stdin=subprocess.PIPE, stdout=events, stderr=subprocess.DEVNULL,
                    start_new_session=os.name != "nt") as proc:
                activity = cfg.get("_cli_activity")
                try:
                    if activity:
                        activity(requested)
                    monitor.wait(proc, prompt.encode("utf-8"), opts["timeout_seconds"], opts.get("idle_seconds", 0))
                except (subprocess.TimeoutExpired, KeyboardInterrupt) as cause:
                    reason = ("interrupted" if isinstance(cause, KeyboardInterrupt)
                              else "idle" if getattr(cause, "idle", False) else "timeout")
                    if proc.poll() is None:
                        try:
                            if os.name == "nt":
                                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
                            else:
                                os.killpg(proc.pid, signal.SIGKILL)
                        finally:
                            if proc.poll() is None:
                                proc.kill()
                    proc.wait()
                    message = {"idle": "timed out from inactivity", "timeout": "timed out",
                               "interrupted": "was interrupted"}[reason]
                    raise ship.Stop(f"Codex {message}. Inspect the checkout before retrying.") from None
                finally:
                    if activity:
                        activity(None)
            if proc.returncode or not result.is_file() or result.stat().st_size > 32768:
                raise ship.Stop(f"Codex exited {proc.returncode} without a usable report. Check CLI login and limits.")
            try:
                report = json.loads(result.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raise ship.Stop("Codex returned an unreadable report.") from None
            return report, {**_validated(monitor), "requested": requested, "auth_mode": "chatgpt", "launched": True}
        except ship.Stop as error:
            error.usage = {**monitor.metrics(), "requested": requested, "auth_mode": "chatgpt",
                           "launched": True, "partial_usage": True, "stop_reason": reason}
            error.timed_out = reason in ("timeout", "idle")
            raise


def _keep_line_endings(repo, paths):
    """Claude Code's file tools on Windows can rewrite LF files with CRLF, turning a two-line fix into
    whole-file churn. Restore LF where the file was LF at HEAD, or for a new file in an all-LF repo."""
    lf_repo = None
    for path in paths:
        target = Path(repo, path)
        if target.is_symlink() or not target.is_file():
            continue
        data = target.read_bytes()
        if b"\r\n" not in data or b"\0" in data[:8192]:
            continue
        before = subprocess.run(["git", "-C", repo, "--literal-pathspecs", "cat-file", "-p", f"HEAD:{path}"],
                                capture_output=True)
        if before.returncode == 0:
            # Leave an all-ending change alone: it is a declared edit, and LF would erase it.
            if b"\r" in before.stdout or before.stdout == data.replace(b"\r\n", b"\n"):
                continue
        else:
            if lf_repo is None:
                eol = gwstack.git(repo, "ls-files", "--eol")
                lf_repo = not any(part in ("i/crlf", "i/mixed") for line in eol.splitlines() for part in line.split())
            if not lf_repo:
                continue
        target.write_bytes(data.replace(b"\r\n", b"\n"))


def commit(cfg, branch, head, report, rules):
    """The workspace sandbox protects .git. Commit exactly the builder's declared product files."""
    repo = cfg["repo"]
    intent.fingerprint(repo)
    if ship.feature(cfg, branch)[1] != head:
        raise ship.Stop("The builder's starting commit changed.")
    changed = gwstack.git(repo, "diff", "--no-renames", "--name-only", "-z", "HEAD", "--", *ship.PRODUCT)
    new = gwstack.git(repo, "ls-files", "-z", "--others", "--exclude-standard", "--", *ship.PRODUCT)
    paths = sorted(set((changed + new).split("\0")) - {""})
    if not isinstance(report.get("changed_files"), list) or sorted(report["changed_files"]) != paths:
        raise ship.Stop("Changed files differ from the builder report. Inspect the checkout.")
    if "_allowed_paths" in cfg and (not paths or any(
            not any(p == root or p.startswith(root + "/") for root in cfg["_allowed_paths"]) for p in paths)):
        raise ship.Stop("A claimed ticket requires changes within the approved paths only.")
    if not paths:
        return head
    if any(p.startswith(".engine/") and p != ".engine/plan.md" for p in paths):
        raise ship.Stop("Changes to engine settings or acceptance criteria require manual review.")

    def git(*args):
        return gwstack.git(repo, "--literal-pathspecs", *args)

    if git("diff", "--cached", "--name-only"):
        raise ship.Stop("Index already contains staged changes. Inspect the checkout.")
    if backend(cfg) == "claude":
        _keep_line_endings(repo, paths)
    # Keep generated files out of the real index until their paths and size are checked.
    numstat = git("diff", "--numstat", "--no-renames", "HEAD", "--", *paths)
    project = gwstack.size_config(repo)
    sizes = {row.split("\t", 2)[2]: gwstack.counted_lines(row, project)[0]
             for row in numstat.splitlines() if row.count("\t") >= 2}
    lines = gwstack.counted_lines(numstat, project)[0]
    for path in new.split("\0"):
        if path:
            target = Path(repo, path)
            if target.is_symlink() or not target.is_file():
                raise ship.Stop("Review new links or special files manually.")
            if gwstack.counts_for_size(path, project):
                with target.open("rb") as stream:
                    sizes[path] = sum(1 for _ in stream)
                    lines += sizes[path]
            else:
                sizes[path] = 0
    reasons = gwstack_review.risk_reasons(paths, lines, rules, eval_watch=gwstack_review.eval_watch_globs(repo))
    if reasons:
        stop = ship.Stop("Requires the strict review path. " + reasons[0])
        limit = int(rules.get("max_auto_lines", 600))
        if reasons == [f"{lines} changed lines, over max_auto_lines {limit}"]:
            stop.size_hold = dict(counted=lines, limit=limit, files=sizes)
        raise stop
    git("add", "--", *paths)
    if ship.feature(cfg, branch)[1] != head or sorted(
            git("diff", "--cached", "--no-renames", "--name-only", "-z").split("\0")[:-1]) != paths:
        raise ship.Stop("Branch or staged files changed during the build. Inspect the index.")
    if git("diff", "--name-only", "--", *paths):
        raise ship.Stop("Edits changed after staging. Inspect the index.")
    git("commit", "-qm", "gwstack: " + " ".join(report["summary"].split())[:100])
    new_head = ship.feature(cfg, branch)[1]
    ship.pin(cfg, branch, new_head)
    return new_head


def prompt(cfg, phase, branch, head, text, *, telemetry=None):
    repo = cfg["repo"]
    data = intent.load(repo)
    selected = ""
    if data:
        ticket = cfg.get("_ticket", "")
        selected = intent.select(data, text, ticket if ticket in data["tickets"] else "",
                                 full=phase != "ship" and not ticket)

    def compose(**parts):
        result = "\n".join(section for section in parts.values() if section)
        if telemetry is not None:
            telemetry.update(chars=len(result), sections={
                name: [hashlib.sha256(section.encode("utf-8")).hexdigest(), len(section)]
                for name, section in parts.items() if section})
        return result

    common = f"""Local headless {phase} in {repo}. Run git rev-parse HEAD and git branch --show-current.
Expected {branch} at {head}. Block on mismatch, missing evidence or an unavailable shell.
Use local shell and files only. No external integrations, MCP, subagents, other model CLI calls,
git writes, remote operations, deployments or permission changes. Omit personal data and raw logs."""
    if phase == "review":
        with tempfile.TemporaryDirectory() as scratch:
            try:
                pinned = cfg.get("_pr_base")
                diff = qa._diff(repo, cfg["base_branch"], head, Path(scratch), pinned=pinned)
            except qa._Unavailable as exc:
                raise ship.Stop(str(exc)) from exc
            if isinstance(diff, Path):
                base = pinned or ("origin/" + cfg["base_branch"])
                fallback = "" if pinned else f" (use local {cfg['base_branch']} if {base} is absent)"
                diff = (f"Inspect the full diff locally in pages with git diff --no-ext-diff --no-textconv "
                        f"{base}...{head}{fallback}. "
                        f"Exclude from .engine/ these paths: {', '.join(qa.EXCLUDED)}.")
            playbook = qa.PROMPT
            if (cfg.get("_proof") or {}).get("scope") == "ticket":
                playbook = playbook.replace("each executable check", "each assigned executable check").replace(
                    "entire change or contract", "entire change or assigned contract")
            import gwstack_repair_batch
            playbook += gwstack_repair_batch.hint(cfg, phase)
            return compose(guidance=common, playbook=playbook, requirements=selected,
                           task=qa.evidence(cfg) + cfg.get("_scope_review", ""), review=str(diff))
    engine = Path(cfg["engine"])
    path = engine / "skills" / phase / "SKILL.md"
    skill = path.read_text(encoding="utf-8")
    if phase == "sweep" and cfg.get("_verified_cases"):
        # Omit interactive routing and publication guidance. Keep all exploration requirements.
        skill = """Act as a principal QA engineer. Use the real app with synthetic inputs. Exercise
every in-scope journey and reachable state, including keyboard and assistive access, responsive
layout, error recovery, races, retries, partial failure, record identity and persistence. Inventory
backend and UI branches first. Force each state and check the way forward. Record transitions with
video, sample frames every 50 ms and monitor layout shifts over 0.01, flashes and lost focus. Compare
against approved intent. Inspect visuals and motion across supported widths and languages.
Run up to three independent browser journeys concurrently in isolated contexts with separate state, ports
and evidence folders. Keep dependent steps sequential. Batch browser probes in local scripts.
Sample video in a stream, retaining representative frames and failures. Inspect small summaries instead
of dumping source, logs or DOMs. Inspect a contact sheet of screenshots and zoom in on problems.
Reuse relevant test helpers. Find new defects beyond scripted
coverage. Preserve reproducible steps, expected vs actual and evidence for each distinct cause.
Write report.md with | ID | Finding | Reproduce | Evidence | and screens.md with state rows
and relative PNG links for each viewport. Use only the assigned folder. Record confirmed blocking
and polish issues incrementally. No production inputs. Block if any required coverage is missing."""

    if phase == "ship":
        # Local builders have no tracker or Git authority. Keep pickup safeguards
        # and the implementation contract, but leave dispatch to the host.
        if "## 1. Build" in skill and "## 2b. Review gate" in skill:
            intro, _, build = skill.partition("## 1. Build")
            intro = intro.partition("Handle `/ship status`")[0].split("# /ship\n", 1)[-1]
            intro = intro.partition("Inside an explicitly approved connected feature run")[0]
            build = build.partition("## 2b. Review gate")[0]
            build = "\n".join(line for line in build.splitlines()
                              if not line.startswith("`skills/gwstack-run` in the flow"))
            skill = (intro.strip() + "\nRespect all human holds. Build UI to the approved mockups.\n\n"
                     "## 1. Build" + build)
        task = """Build and test the requested local batch in this checkout yourself. Use .engine/plan.md,
mark proven tickets done there. Edit only status cells, never add repair rows or change plan scope. No PRs or worktrees. Do not change contracts, protected or strict paths.
List every edited product file including plan.md in changed_files using repo-relative slash paths,
excluding live .engine reports. Python commits that exact list. Return the starting SHA, no sweep or review.
Use progress for a safe, tested increment when the task still has work. Use blocked for an actual hold.
On a hold, name the specific failing check or missing decision, what remains uncommitted and why.
Never claim done while an assigned local plan row remains pending."""
        if cfg.get("_ticket"):
            skill = skill.split("## 2. Verification loops", 1)[0]
            task = f"""Build and test only ticket {cfg['_ticket']} within the supplied paths in this isolated
copy. The paths restrict writes only. Inspect relevant project files across the checkout, including
dependencies and sibling tests. Read the local plan for shared contracts and ownership. This is a
snapshot. A concurrent sibling's changes are not visible here. Test your side against the agreed
contract, identify any uncovered obligation and name the owning ticket and path on a scope hold.
Leave plan, engine files and unrelated work untouched. The host
updates the plan. Return the starting SHA and exact repo-relative changed_files with forward slashes.
Use done only after targeted tests pass. Report a blocker if the assigned scope cannot work independently."""
            if "ticket_checks" in cfg["codex"]:
                task += """
Before editing, check if an existing pending ticket must supply a missing artifact. Only when that
is the sole blocker and your checkout is untouched, return blocked with empty needs_owner, no changed
files and summary "WAIT_FOR T123 | concrete missing artifact" using its real plan ID. The host can
defer your ticket and retry after that prerequisite passes review. Never use this for an owner
decision, scope change, policy restriction, failing test, provider issue or unrelated problem."""
        if cfg["codex"].get("focused_repairs"):
            task += """
Before editing, identify the state and identity that must survive each asynchronous change.
Exercise a small matrix across the same target, a different target and a removed target,
including slow success, failure, retry and overlapping actions when applicable. Check real
effects, accessible names, keyboard focus, visible feedback and layout at supported widths.
Use one batched local probe and concise failures. Reuse existing tests where they already
cover these combinations. Keep previous regressions intact. The host verifies the full suite."""
        if cfg.get("_repair_owner"):
            task += "\nRepair only the provided cause group. The plan stays unchanged. No sibling edits."
        if "_repair_targets" in cfg:
            if cfg["_repair_targets"]:
                task += "\nPrioritize these runner checks: " + ", ".join(cfg["_repair_targets"])[:900]
            task += """
Group required findings by proven cause. Before editing, build a single failing probe per cause
covering every reported trigger and a nearby boundary or counterexample. Follow the value through
all affected callers. For identity or formatting, compare similar inputs through validation, storage,
display and computed accessible names. For timing, compare focus and hit targets before, during and
after delayed success, failure and retry. Apply only relevant dimensions within the approved scope.
Fix the common mechanism. Add rather than replace regression assertions. Run the probe on broken
and repaired behavior plus affected end-to-end paths. The host runs the complete contract."""
        if "skills/correct/SKILL.md" in text:
            skill += "\n" + (engine / "skills/correct/SKILL.md").read_text(encoding="utf-8")
        if cfg.get("_escalated") and not cfg.get("_size_retry"):
            task += """
Fresh repair after a product rule failed on distinct revisions. Reproduce it independently and test the assumption
behind the previous approach before editing. Give the new evidence and regression check. Stay within
the original scope. Do not relax acceptance criteria or consult old builder transcripts."""
    else:
        task = """One complete report-only sweep including polish, golden checks, e2e and configured pipeline eval.
No product changes or fixes. Save reproducible findings under .engine/sweep/ and summarize the top failures.
Use done for a completed sweep even on red. Use blocked for missing prerequisites, skipped tests or
unknown expected outcomes. pipeline_eval is null only when no pipeline applies."""
        if cfg.get("_verified_cases"):
            task += f"""
The host already ran the complete independent verification at this HEAD. All {cfg['_verified_cases']}
golden cases, e2e and all required prevention checks passed. Report these actual counts. Do not
rerun those commands. Perform the full exploratory sweep yourself, including the affected flows."""
        if cfg["codex"].get("focused_repairs"):
            task += """
Only report reproducible, in-scope product defects in bugs.json. Include functional, accessibility
and visual defects even when all commands pass. Write [] to bugs.json if clean.
Do not file hypothetical enhancements as defects.
Write triage.json with {"head":"<full SHA>","items":[]} even if empty. Each item has exactly
category ("conflict" or "suggestion"), title and basis (approved source or conflicting clauses),
max 300 characters each. Conflicting requirements need owner resolution. Suggestions are optional,
clearly outside the approved scope and subject to independent review. Missing evidence blocks.
Never use these categories to discard a failed test, a regression or a demonstrated usability defect."""
        if cfg.get("_sweep_folder"):
            priority = ("Prioritize reproducing bugs." if cfg.get("_verified_cases") else
                        "Prioritize running existing checks and reproducing bugs.")
            task += f"""
Use only {cfg['_sweep_folder']}/ for output. Save confirmed findings incrementally as a JSON array in
bugs.json, one object per issue with unique id, title, screen, department, severity (blocking or polish)
and screenshot. Add priority red for blocking core failures, yellow for required fixes including
in-scope polish. Never count optional nitpicks as bugs. Put optional blue suggestions in triage.json
when using focused repairs. Include the full HEAD in report.md. Do not render a gallery or duplicate reports.
Python assembles the gallery. {priority} Return structured
results before the {cfg['codex']['timeout_seconds']} second limit. Reserve time to report incomplete work as blocked."""
        task += """
For each bug add invariant, a stable lower-case hyphenated ID (at most 64 characters) for
the violated behavior, independent of ticket, trigger, screen or symptom. Reuse the same
rule across variants, e.g. stable-action-target when keyboard, pointer or delayed updates
can send an action to another record. Add trigger, a stable lowercase hyphenated case slug
(up to 64 characters), describing the input transition, e.g. recheck-same-row versus
check-new-row. Never change it for a retry, viewport, wording or build. The runner uses
the uppercase trigger for prevention controls. Keep each display id unique. Use that id
as patterns.ticket and the concrete mechanism as patterns.kind. Distinct failures need
their own checks. Keep report contents and filenames free of private data."""
        if cfg.get("_prior_rules"):
            task += "\nEarlier rule IDs for matching only: " + ", ".join(cfg["_prior_rules"])
        task += "\n" + correct.PROMPT
    if phase == "sweep" and cfg.get("_sweep_scope"):
        import gwstack_feature
        if cfg["_sweep_scope"]["kind"] == "targeted":
            skill = """Act as a senior QA engineer verifying the affected paths at the current revision.
Group retests by rule. Collect every trigger's result in one pass, including related boundaries.
Batch probes with separate state and evidence. Inspect concise summaries and failures. Check
computed accessibility, focus and layout during transitions where affected. Use all approved widths
and languages. Preserve captures for each state. Keep dependent steps in sequence."""
            task = "Use the real application with synthetic inputs. No changes. " + task[task.index("Use done for"):]
            task = task.replace("Perform the full exploratory sweep yourself, including the affected flows.",
                                "Exercise only the required retest scope below.")
        task += gwstack_feature.instructions(cfg["_sweep_scope"], head)
    if phase == "sweep" and cfg.get("_verified_cases") and (engine / "evals/checks/browser-batch.mjs").is_file():
        task += """
For Playwright, reuse existing probes or import browserBatch from the engine's evals/checks/browser-batch.mjs.
Pass (browser, [{id, options, isolated, run}], {workers}). run(context) must assert outcomes, clean up
its own fixtures and return true. Default to one worker. Use up to three only for measured gains with
isolated:true, separate origins, data and evidence. Inspect all failures in error.results."""
    if phase == "sweep":
        import gwstack_repair_batch
        task += gwstack_repair_batch.hint(cfg, phase)
    guidance = f"""Read relevant sections of {path} and {engine}/ENGINE.md as needed.
--- playbook ---
"""
    rules = f"""
--- local execution rules override the playbook ---
{task}
The runner owns scheduling, Git and reporting. Use only the local plan. No polling, Linear or owner pings.
Return structured output only. Leave needs_owner empty unless blocked. Report concise proof and failures.
Keep summary below 1000 characters. No transcript. Do not write .engine/report.json."""
    # Keep the independent verifier blind to operator preferences. Never put this in intent.select.
    extra = {}
    if phase == "ship" and cfg.get("_owner_guidance"):
        extra["owner_guidance"] = (
            "Owner preference for this feature (JSON text). Apply only within the selected work. "
            "The approved scope, evidence requirements, saved repairs and execution rules take precedence. "
            "Report conflicting requests as blocked.\n" + json.dumps(cfg["_owner_guidance"]))
    return compose(guidance=f"{common}\nOwner request for this phase: {text}\n{guidance}",
                   requirements=selected, playbook=skill, **extra, task=rules)


def session(cfg, phase, text="", branch="", head=""):
    started = time.monotonic()
    usage = {"turns": 0, "launched": False}
    telemetry = {}
    try:
        if phase == "spec":
            branch, head = ship.feature(cfg)
            ship.pin(cfg, branch, head)
            data, usage = invoke(cfg, phase, discovery.prompt(cfg["engine"], text))
            ship.pin(cfg, branch, head)
            report = dict(discovery.draft_report(data), branch=branch, head=head)
            return dict(spell=phase, ok=True, subtype="success", report=report,
                        seconds=round(time.monotonic() - started, 1), **usage)
        if phase not in ("ship", "sweep", "review"):
            raise ship.Stop("Use an interactive chat for this action.")
        if not head:
            branch, head = ship.feature(cfg)
        ship.pin(cfg, branch, head)
        if "_claimed_revision" in cfg and (branch, head) != cfg["_claimed_revision"]:
            raise ship.Stop("The assigned revision changed before dispatch.")
        rules = gwstack_review.review_config(cfg["repo"])
        if phase == "sweep" and os.name == "nt":
            # Let the runner create the report root so Windows cleanup can traverse it.
            (Path(cfg["repo"]) / cfg.get("_sweep_folder", ".engine/sweep")).mkdir(parents=True, exist_ok=True)
        archive = cfg.get("_trial_diagnostics")
        if callable(archive) and os.path.lexists(Path(cfg["repo"]) / "debug.log"):
            archive = None
        try:
            report, usage = invoke(cfg, phase, prompt(cfg, phase, branch, head, text, telemetry=telemetry))
        finally:
            if callable(archive):
                archive(cfg["repo"], cfg.get("_sweep_folder"))
        held = False
        if phase == "review":
            if not qa._valid(report, branch, head):
                raise ship.Stop("Missing independent verdict or evidence at this head.")
        else:
            if (report.get("head") != head or report.get("branch") != branch or report.get("spell") != phase
                    or not str(report.get("summary") or "").strip()
                    or report.get("outcome") not in ("done", "progress", "blocked")):
                raise ship.Stop("Missing or stale Codex report. Inspect local changes.")
            if report.get("pipeline_eval") is None:
                report.pop("pipeline_eval", None)
            held = phase == "ship" and bool(report.get("needs_owner") or report["outcome"] == "blocked")
            if held:
                report["outcome"] = "blocked"
            elif phase == "ship":
                if callable(cfg.get("_before_commit")):
                    cfg["_before_commit"](branch, head)
                report["head"] = head = commit(cfg, branch, head, report, rules)
            if phase == "sweep" and report["outcome"] == "done":
                ship.sweep_problem(cfg["repo"], report)
        try:
            ship.pin(cfg, branch, head)
        except ship.DirtyCheckout as exc:
            if not held:
                raise
            # Keep the validated explanation alongside the host warning. A changed
            # branch or HEAD still invalidates the entire report.
            report.update(checkout_issue="uncommitted", checkout_warning=str(exc))
        subtype = "blocked" if held else "success"
    except ship.Stop as exc:
        usage = getattr(exc, "usage", usage)
        if hasattr(exc, "size_hold"):
            usage = dict(usage, size_hold=exc.size_hold)
        report = dict(spell=phase, outcome="blocked", summary=str(exc), branch=branch, head=head)
        subtype = "timeout" if getattr(exc, "timed_out", False) else "blocked"
    return dict(spell=phase, ok=subtype == "success", subtype=subtype, report=report, context=telemetry,
                seconds=round(time.monotonic() - started, 1), **usage)


async def run_spell(cfg, spell, text):
    words = spell.split()
    return await asyncio.to_thread(session, cfg, words[0], text)


async def review(cfg, branch, head, budget):
    return await asyncio.to_thread(session, cfg, "review", "", branch, head)
