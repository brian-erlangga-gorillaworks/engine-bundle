"""Local, bounded Codex CLI sessions for a dedicated sprint checkout."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import time

import gwstack
import gwstack_review
import gwstack_reviewer as qa
import gwstack_ship as ship


def cli(cfg):
    name = str(cfg["codex"].get("cli") or ("codex.exe" if os.name == "nt" else "codex"))
    return shutil.which(os.path.expanduser(name))


def environment(cfg, phase):
    # Never attach a nested CLI to the desktop's app runtime or the parent thread.
    exclude = {"ANTHROPIC_API_KEY", "LINEAR_API_KEY", cfg["linear"]["api_key_env"], "GITHUB_TOKEN", "GH_TOKEN"}
    env = {k: v for k, v in os.environ.items() if k not in exclude
           and (not k.startswith("CODEX_") or k in ("CODEX_HOME", "CODEX_API_KEY"))}
    return dict(env, GWSTACK_LINEAR="off", GWSTACK_HEADLESS="1", GWSTACK_PHASE=phase)


def check(cfg):
    errors = []
    opts = cfg["codex"]
    for key in ("effort", "reviewer_effort"):
        if opts.get(key) and opts[key] not in ("low", "medium", "high", "xhigh", "max"):
            errors.append(f"Invalid codex.{key}. Choose low, medium, high, xhigh or max.")
    if cfg.get("_usd_configured") or cfg.get("model") or cfg.get("effort"):
        errors.append("Use codex.model, codex.reviewer_model and session limits. SDK settings do not apply.")
    limits = [opts.get(k) for k in ("run_sessions", "daily_sessions", "timeout_seconds")]
    if any(type(n) is not int or n < 1 for n in limits + [cfg["loop"]["max_cycles"]]) or limits[0] > limits[1]:
        errors.append("Set positive integer limits and run_sessions <= daily_sessions.")
    if cfg["linear"].get("team") or any(cfg["notify"].values()):
        errors.append("Use a local plan and local output only with provider: codex.")
    exe = cli(cfg)
    if not exe or Path(exe).suffix.lower() in (".cmd", ".bat", ".ps1"):
        return errors + ["Install the Codex CLI or set codex.cli to the native executable."]
    if not Path(cfg["repo"], ".git").exists():
        return errors
    try:
        _, head = ship.feature(cfg)
        preflight(cfg, "sweep")
        kwargs = dict(cwd=cfg["repo"], env=environment(cfg, "check"), capture_output=True,
                      stdin=subprocess.DEVNULL, timeout=30)
        if subprocess.run([exe, "login", "status"], **kwargs).returncode:
            errors.append("Sign in with codex login under the runner account.")
        if os.name == "nt":
            probe = subprocess.run([exe, "sandbox", "-c", "windows.sandbox=elevated",
                                    "-c", "sandbox_mode=read-only", "--", "git", "rev-parse", "HEAD"], **kwargs)
            if probe.returncode or probe.stdout.strip() != head.encode():
                errors.append("Windows Codex sandbox could not read HEAD. Check CLI setup and checkout access.")
    except ship.Stop as exc:
        errors.append(str(exc))
    except (OSError, subprocess.SubprocessError):
        errors.append("Could not check Git and the Codex CLI in this checkout.")
    return errors


def preflight(cfg, spell):
    """Block stale feature branches and unsupported operations before reserving a session."""
    words = spell.split()
    if words not in (["ship"], ["ship", "once"], ["sweep"], ["sweep", "--report-only"], ["review"]):
        raise ship.Stop("Local Codex supports ship, ship once and sweep --report-only.")
    repo = cfg["repo"]
    branch, head = ship.feature(cfg)
    ship.pin(cfg, branch, head)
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
        ship.contract_size(repo)


def schema(phase):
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
        fields.update(golden=obj(**{"pass": count, "total": count}), e2e_passed=flag,
                      sweep_clean=flag, open_bugs=count,
                      pipeline_eval={"anyOf": [obj(passed=flag, summary=string), {"type": "null"}]})
    return obj(**fields)


def metrics(stream):
    result = dict(turns=0, tokens_in=0, tokens_out=0, tokens_cache_read=0, tokens_cache_creation=0)
    commands = 0
    for raw in stream:
        try:
            event = json.loads(raw)
        except (ValueError, UnicodeError):
            continue
        if event.get("type") == "turn.completed":
            usage = event.get("usage") or {}
            result["turns"] += 1
            for dest, src in (("tokens_in", "input_tokens"), ("tokens_out", "output_tokens"),
                              ("tokens_cache_read", "cached_input_tokens"),
                              ("tokens_cache_creation", "cache_write_input_tokens")):
                result[dest] += int(usage.get(src) or 0)
        item = event.get("item") or {}
        if (event.get("type") == "item.completed" and item.get("type") == "command_execution"
                and item.get("exit_code") == 0):
            commands += 1
    if not result["turns"] or not commands:
        raise ship.Stop("Codex did not complete a turn with a working shell. Check the sandbox and login.")
    return result


def target(cfg, phase):
    preset = gwstack.codex_target(phase, cfg["engine"])
    opts = cfg["codex"]
    prefix = "reviewer_" if phase == "review" else ""
    return {key: opts.get(prefix + key) or preset[key] for key in ("model", "effort")}


def invoke(cfg, phase, prompt):
    opts = cfg["codex"]
    reviewing = phase == "review"
    with tempfile.TemporaryDirectory(prefix="gwstack-") as folder:
        spec, result = Path(folder, "schema.json"), Path(folder, "result.json")
        spec.write_text(json.dumps(schema(phase)), encoding="utf-8")
        args = [cli(cfg), "exec", "--ephemeral", "--ignore-user-config", "-c", "approval_policy=never",
                "--sandbox", "read-only" if reviewing else "workspace-write", "--cd", cfg["repo"],
                "--json", "--color", "never", "--output-schema", str(spec), "--output-last-message", str(result)]
        if os.name == "nt":
            args.extend(["-c", "windows.sandbox=elevated"])
        if reviewing:
            args.extend(["-c", "project_doc_max_bytes=0"])
        requested = target(cfg, phase)
        args.extend(["--model", requested["model"], "-c", "model_reasoning_effort=" + requested["effort"]])
        # CLI events can include private file contents. Retain aggregates only.
        with tempfile.TemporaryFile() as events:
            with subprocess.Popen([*args, "-"], cwd=cfg["repo"], env=environment(cfg, phase),
                                  stdin=subprocess.PIPE, stdout=events, stderr=subprocess.DEVNULL,
                                  start_new_session=os.name != "nt") as proc:
                try:
                    proc.communicate(prompt.encode("utf-8"), timeout=opts["timeout_seconds"])
                except (subprocess.TimeoutExpired, KeyboardInterrupt):
                    if os.name == "nt":
                        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
                    else:
                        os.killpg(proc.pid, signal.SIGKILL)
                    proc.kill()
                    proc.wait()
                    raise ship.Stop("Codex timed out or was interrupted. Inspect the checkout before retrying.")
            if proc.returncode or not result.is_file() or result.stat().st_size > 32768:
                raise ship.Stop(f"Codex exited {proc.returncode} without a usable report. Check CLI login and limits.")
            events.seek(0)
            return json.loads(result.read_text(encoding="utf-8")), {**metrics(events), "requested": requested}


def commit(cfg, branch, head, report, rules):
    """The workspace sandbox protects .git. Commit exactly the builder's declared product files."""
    repo = cfg["repo"]
    if ship.feature(cfg, branch)[1] != head:
        raise ship.Stop("The builder's starting commit changed.")
    changed = gwstack.git(repo, "diff", "--no-renames", "--name-only", "-z", "HEAD", "--", *ship.PRODUCT)
    new = gwstack.git(repo, "ls-files", "-z", "--others", "--exclude-standard", "--", *ship.PRODUCT)
    paths = sorted(set((changed + new).split("\0")) - {""})
    if not isinstance(report.get("changed_files"), list) or sorted(report["changed_files"]) != paths:
        raise ship.Stop("Changed files differ from the builder report. Inspect the checkout.")
    if not paths:
        return head
    if any(p.startswith(".engine/") and p != ".engine/plan.md" for p in paths):
        raise ship.Stop("Changes to engine settings or acceptance criteria require manual review.")

    def git(*args):
        return gwstack.git(repo, "--literal-pathspecs", *args)

    if git("diff", "--cached", "--name-only"):
        raise ship.Stop("Index already contains staged changes. Inspect the checkout.")
    # Keep generated files out of the real index until their paths and size are checked.
    numstat = git("diff", "--numstat", "--no-renames", "HEAD", "--", *paths)
    lines = gwstack.counted_lines(numstat)[0]
    for path in new.split("\0"):
        if path and not gwstack.NOT_COUNTED.search(path):
            target = Path(repo, path)
            if target.is_symlink() or not target.is_file():
                raise ship.Stop("Review new links or special files manually.")
            with target.open("rb") as stream:
                lines += sum(1 for _ in stream)
    reasons = gwstack_review.risk_reasons(paths, lines, rules, eval_watch=gwstack_review.eval_watch_globs(repo))
    if reasons:
        raise ship.Stop("Requires the strict review path. " + reasons[0])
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


def prompt(cfg, phase, branch, head, text):
    repo = cfg["repo"]
    common = f"""Local headless {phase} in {repo}. Run git rev-parse HEAD and git branch --show-current.
Expected {branch} at {head}. Block on mismatch, missing evidence or an unavailable shell.
Use local shell and files only. No external integrations, MCP, subagents, other model CLI calls,
git writes, remote operations, deployments or permission changes. Omit personal data and raw logs."""
    if phase == "review":
        with tempfile.TemporaryDirectory() as scratch:
            try:
                diff = qa._diff(repo, cfg["base_branch"], head, Path(scratch))
            except qa._Unavailable as exc:
                raise ship.Stop(str(exc)) from exc
            if isinstance(diff, Path):
                base = cfg["base_branch"]
                diff = (f"Inspect the full diff locally in pages with git diff --no-ext-diff --no-textconv "
                        f"origin/{base}...{head} (use local {base} only if origin/{base} is absent). "
                        f"Exclude from .engine/ these paths: {', '.join(qa.EXCLUDED)}.")
            return f"{common}\n{qa.PROMPT}\n{diff}"
    engine = Path(cfg["engine"])
    skill = (engine / "skills" / phase / "SKILL.md").read_text(encoding="utf-8")
    if phase == "ship":
        task = """Build and test the requested local batch in this checkout yourself. Use .engine/plan.md,
mark proven tickets done there. No PRs or worktrees. Do not change contracts, protected or strict paths.
List every edited product file including plan.md in changed_files using repo-relative slash paths,
excluding live .engine reports. Python commits that exact list. Return the starting SHA, no sweep or review."""
    else:
        task = """One complete report-only sweep including polish, golden checks, e2e and configured pipeline eval.
No product changes or fixes. Save reproducible findings under .engine/sweep/ and summarize the top failures.
Use done for a completed sweep even on red. Use blocked for missing prerequisites, skipped tests or
unknown expected outcomes. pipeline_eval is null only when no pipeline applies."""
    return f"""{common}
Owner request for this phase: {text}
Use the following playbook. Read relevant sections of {engine}/ENGINE.md and supporting skills as needed.
--- playbook ---
{skill}
--- local execution rules override the playbook ---
{task}
The runner owns scheduling, Git and reporting. Use only the local plan. No polling, Linear or owner pings.
Return structured output only. Leave needs_owner empty unless blocked. Report concise proof and failures.
Keep summary below 1000 characters. No transcript. Do not write .engine/report.json."""


def session(cfg, phase, text="", branch="", head=""):
    started = time.monotonic()
    usage = {"turns": 0}
    try:
        if phase not in ("ship", "sweep", "review"):
            raise ship.Stop("Local Codex supports ship and report-only sweep. Use an interactive chat for discovery.")
        if not head:
            branch, head = ship.feature(cfg)
        ship.pin(cfg, branch, head)
        rules = gwstack_review.review_config(cfg["repo"])
        report, usage = invoke(cfg, phase, prompt(cfg, phase, branch, head, text))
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
            if phase == "ship" and not report.get("needs_owner") and report["outcome"] != "blocked":
                report["head"] = head = commit(cfg, branch, head, report, rules)
            if phase == "sweep" and report["outcome"] == "done":
                ship.sweep_problem(cfg["repo"], report)
        ship.pin(cfg, branch, head)
        subtype = "success"
    except ship.Stop as exc:
        report = dict(spell=phase, outcome="blocked", summary=str(exc), branch=branch, head=head)
        subtype = "blocked"
    return dict(spell=phase, ok=subtype == "success", subtype=subtype, report=report,
                seconds=round(time.monotonic() - started, 1), **usage)


async def run_spell(cfg, spell, text):
    words = spell.split()
    return await asyncio.to_thread(session, cfg, words[0], text)


async def review(cfg, branch, head, budget):
    return await asyncio.to_thread(session, cfg, "review", "", branch, head)
