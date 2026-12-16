"""Factory regression trial in disposable Git repositories. No publishing or tracker writes."""
from __future__ import annotations

import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
import contextlib
import io
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "scripts/tests/fixtures/factory"
sys.path.insert(0, str(ROOT / "runner"))
import gwstack_runner as r
import gwstack_context as intent
import gwstack_usage as usage

PLAN = """## Milestone 0: working sample import
| Id | Title | Department | Blocked by | State | PR | Touches |
|---|---|---|---|---|---|---|
| DEMO-1 | Import a single CSV | backend | | done | | service.py |
## Milestone 1: reliable retry and accessible control
| Id | Title | Department | Blocked by | State | PR | Touches |
|---|---|---|---|---|---|---|
| DEMO-2 | Retrying a save must store a single row per ID. Run verify.py service | backend | DEMO-1 | ready | | service.py |
| DEMO-3 | Center the Check text on mobile and desktop. Run verify.py visual | frontend | DEMO-1 | ready | | index.html |
"""
BRIEF = """A payroll administrator checks one synthetic CSV row and saves it. On a slow connection
they can retry. Saving again with the same import ID must leave a single entry with the original
hours. Preserve distinct IDs. Conflicting values for an existing ID, authentication, real files and
durable storage are outside this demo. Center Check text within two CSS pixels on both axes at
390 and 1440 pixels. Preserve the existing preview, Save and Retry workflow. Single local page.
Use the installed Python shown below with -B and verify.py service, visual or journey.
Run only your assigned checks during implementation. The sweep runs all three checks. Exit 42
reproduces the seeded defect. Never change the tests or read reference solutions outside the project.
"""
CONTRACT = """checks:
  - check: retry stores one timesheet and preserves other imports
    kind: command
    run: python verify.py service
    accepts_ticket: DEMO-2
  - check: visible Check label centered at both widths
    kind: command
    run: python verify.py visual
    accepts_ticket: DEMO-3
"""
CHECKS = ("service", "visual", "journey")


def git(repo, *args):
    return r.gwstack.git(str(repo), *args).strip()


REGRESSIONS = """  - check: Save recovery, input, keyboard, overflow and delayed reads
    kind: command
    run: python regressions.py
    accepts_ticket: DEMO-3
  - check: Replacement failure, exact IDs and retry focus
    kind: command
    run: python regressions.py --follow-up
    accepts_ticket: DEMO-3
  - check: Recheck, count focus and control spacing
    kind: command
    run: python regressions.py --polish
    accepts_ticket: DEMO-3
  - check: Clear count warnings on recovery
    kind: command
    run: python regressions.py --recovery
    accepts_ticket: DEMO-3
"""
HISTORY = """
The frozen regression suite is part of the approved demo contract. Run all four regressions.py
commands in .engine/golden/golden.yaml in addition to verify.py service, visual and journey.
Use Python -B. Read regressions.py for the precise browser interactions and accessible names.
Never change either driver. Preserve IDs exactly including leading spaces and quoted commas.
Accept one CSV record with two fields and finite positive hours. Never save stale or unreadable files.
Support save and count failures with distinct recovery and truthful progress. Preserve earlier
failed rows and their retry actions when selecting a different file. On a successful save followed
by a failed refresh, offer Retry count and refresh with one GET and no new POST. Only offer a
save retry for an unconfirmed write until the count is restored. Preserve keyboard
focus, visible feedback and spacing. This demo handles synthetic records for one local user with
an in-memory loopback service. No production data, permanent storage or external side effects.
"""


TRANSITIONS = """  - check: Stable retry target across keyboard, preview and count transitions
    kind: command
    run: python transitions.py
    accepts_ticket: DEMO-3
"""

QUALIFICATION = """
Use opaque IDs, reject malformed UTF-8 and handle concurrent actions and repeated requests.
Make simultaneous pending retries distinguishable visually and to assistive tech even for
invisible or similar IDs. Keep layout, focus and status predictable on slow or failed requests.
Never resend a confirmed write during count recovery. Conflicting hours are outside this demo.
The stable-action-target rule applies through every asynchronous update. A pending action must
stay bound to its intended row. Losing the target must never activate a different row. Preserve
usable, visible keyboard focus. Give an explicit recovery path for unanswered requests within
20 seconds, including recovery from an uncertain save. Use correct singular and plural hours.
Also run python -B transitions.py (eight command invocations in total). It exercises keyboard,
count failure, recovery and delayed file reading at both widths using the existing controls.
Each pending retry must remain accessible by its row ID. Keep all eight checks unchanged.
"""


def setup(folder, width, live, *, resilience=False, adaptive=False, qualification=False):
    repo = folder / "app"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "Factory test")
    git(repo, "config", "user.email", "test")
    git(repo, "config", "core.autocrlf", "false")
    with contextlib.redirect_stdout(io.StringIO()):
        r.gwstack.main(["--repo", str(repo), "init"])
    eng = repo / ".engine"
    path = eng / "config.yaml"
    config = path.read_text(encoding="utf-8").replace('feature: ""', 'feature: feature/import')
    config = config.replace('e2e: ""', 'e2e: "python verify.py journey"')
    if not resilience:
        config = config.replace("regression_policy: first", "regression_policy: repeat")
    if width > 1:
        config += "\nverification_parallel: [checks.1, checks.2]\n"
    path.write_text(config, encoding="utf-8")
    (eng / "plan.md").write_text(PLAN, encoding="utf-8")
    (eng / "golden/golden.yaml").write_text(CONTRACT + (REGRESSIONS if resilience else "")
                                          + (TRANSITIONS if qualification else ""), encoding="utf-8")
    if resilience:
        shutil.copyfile(FIXTURE / "regressions.py", repo / "regressions.py")
    if qualification:
        shutil.copyfile(FIXTURE / "transitions.py", repo / "transitions.py")
    # A frozen miniature spec lets us check the actual headless context route.
    spec = repo / "docs/prd/import.md"
    spec.parent.mkdir(parents=True)
    spec.write_text("## Acceptance\n"
                    "- AC01 Retrying a save must store a single row per ID.\n"
                    "- AC02 Center the Check text on mobile and desktop.\n", encoding="utf-8")
    mapping = intent.propose(intent.catalog(repo))
    for key, ticket in (("AC01", "DEMO-2"), ("AC02", "DEMO-3")):
        if mapping["links"][key]["tickets"] != [ticket]:
            raise r.ship.Stop("Trial matched the wrong outcome.")
    r.atomic_json(repo / intent.INDEX, dict(mapping, approved=True))
    intent.load(repo)
    (repo / "README.md").write_text(BRIEF + sys.executable + "\n" + (HISTORY if resilience else "")
                                    + (QUALIFICATION if qualification else ""), encoding="utf-8")
    for name in ("index.html", "service.py", "verify.py"):
        shutil.copyfile(FIXTURE / name, repo / name)
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "Synthetic import with two regressions")
    git(repo, "checkout", "-qb", "feature/import")
    cfg = r.load_config(os.devnull)
    cfg.update(provider="codex", repo=str(repo), state_dir=str(folder / "state"))
    cfg["codex"].update(parallel_builders=width, run_sessions=4, daily_sessions=4, timeout_seconds=300)
    if resilience:
        cfg["codex"].update(run_sessions=7, daily_sessions=7, timeout_seconds=900, idle_seconds=210,
                            recover_timeout=True)
        cfg["_trial"] = True
        if os.name == "nt":
            cfg["_trial_diagnostics"] = archive_trial_log
        if adaptive:
            cfg["codex"].update(initial_sessions=7, run_sessions=11, daily_sessions=11, compact_sweep=True)
            if qualification:
                cfg["_qualification"] = True
                cfg["codex"]["focused_repairs"] = True
    if live:
        problems = r.check_config(cfg)
        if problems:
            raise r.ship.Stop(" ".join(problems))
    return cfg


def exercise(repo, mode):
    result = subprocess.run([sys.executable, "-B", "verify.py", mode], cwd=repo,
                            capture_output=True, timeout=45, env=r.proof.environment())
    return result.returncode


def observations(repo):
    with ThreadPoolExecutor(max_workers=3) as pool:
        return dict(zip(CHECKS, pool.map(lambda mode: exercise(repo, mode), CHECKS)))


def simulate_delivery(cfg):
    """Run the real decision code on local receipts, with a fictitious green feature base."""
    repo = cfg["repo"]
    branch, head = r.ship.feature(cfg)
    base = git(repo, "rev-parse", "refs/heads/main")
    remote = "offline/trial"
    snapshot = dict(repository=remote, feature=branch, head=base, ci="green", prs=[],
                    captured_at=r.gwstack.now())
    simulation = dict(cfg, delivery=dict(repository=remote, feature=branch, enabled=False,
                                        autonomous=False, allow=[]))
    args = argparse.Namespace(cmd="autodeliver", apply=False, config=str(Path(cfg["state_dir"]) / "trial.yaml"))

    def forbidden(*args, **kwargs):
        raise AssertionError("Trial cannot contact services or execute delivery operations.")

    with patch.object(r.shadow, "origin", return_value=remote), \
            patch.object(r.shadow, "github", return_value=snapshot), patch.object(r.delivery, "api", forbidden), \
            patch.object(r.delivery, "publish", forbidden), patch.object(r.delivery, "route", forbidden):
        plan = r.delivery.autodeliver(simulation, args, forbidden, r.paused, forbidden)
    result = dict(mode="offline simulation", head=head, simulated_ci="green", decision=plan)
    if plan["action"] == "push" and plan["status"] == "preview":
        if plan["head"] != head or git(repo, "merge-base", head, base) != base:
            raise r.ship.Stop("Invalid local simulation target.")
        # Pull the exact commits into a disposable bare repo. Never contact or push to an origin.
        with tempfile.TemporaryDirectory(prefix="gwstack-local-delivery-") as tmp:
            git(tmp, "init", "--bare", "-q")
            ref = "refs/heads/" + branch
            for commit in (base, head):
                git(tmp, "fetch", "--no-tags", "--no-write-fetch-head", str(Path(repo).resolve()), f"{commit}:{ref}")
            result["verified_local_ref"] = git(tmp, "rev-parse", ref)
            if result["verified_local_ref"] != head:
                raise r.ship.Stop("Simulated feature update failed.")
    return result


def scripted(cfg, phase, prompt):
    """Known patches only. No simulated token usage or model-quality claims."""
    repo = Path(cfg["repo"])
    report = dict(head=git(repo, "rev-parse", "HEAD"), branch="feature/import", summary="Scripted fixture.")
    if phase == "review":
        report.update(verdict="clean", risk="low", patterns=[], findings=[])
    elif phase == "sweep":
        report.update(spell=phase, outcome="done", needs_owner="", golden={"pass": 2, "total": 2},
                      e2e_passed=True, sweep_clean=True, open_bugs=0, patterns=[], pipeline_eval=None)
    else:
        key = cfg.get("_ticket")
        paths = []
        for ticket, name in (("DEMO-2", "service.py"), ("DEMO-3", "index.html")):
            if key in (None, ticket):
                shutil.copyfile(FIXTURE / "fixed" / name, repo / name)
                paths.append(name)
        if not key:
            path = repo / ".engine/plan.md"
            path.write_text(PLAN.replace("| ready |", "| done |"), encoding="utf-8")
            paths.append(".engine/plan.md")
        report.update(spell="ship", outcome="done", changed_files=paths, needs_owner="")
    return report, {"turns": 0}


def archive_trial_log(repo, folder=None):
    """Keep newly created, recognized Chromium output in disposable Windows trials only."""
    root = Path(repo).resolve()
    src = root / "debug.log"
    if folder:
        destination = root / folder / "chromium-gpu.log"
        if destination.parent.parent != root / ".engine/sweep":
            return
    else:
        destination = root / ".engine/evals/runs" / f"chromium-{uuid.uuid4().hex}.log"
    try:
        if (not src.is_file() or src.resolve() != src or src.stat().st_size > 65536
                or destination.resolve() != destination or destination.exists()):
            return
        lines = src.read_bytes().splitlines()
        signature = rb"\[\d{4}/\d{6}\.\d+:ERROR:gpu[\\/][\w\\/]+\.cc:\d+\] [ -~]+"
        sqlite = (rb"\[\d{4}/\d{6}\.\d+:WARNING:net[\\/]extras[\\/]sqlite[\\/]"
                  rb"sqlite_persistent_store_backend_base\.cc:\d+\] Failed to post task from "
                  rb"operator\(\)@net[\\/]extras[\\/]sqlite[\\/]sqlite_persistent_shared_dictionary_store"
                  rb"\.cc:\d+ to client_task_runner_\.")
        if not lines or not all(re.fullmatch(signature, line) or re.fullmatch(sqlite, line) for line in lines):
            return
        destination.parent.mkdir(parents=True, exist_ok=True)
        src.rename(destination)
    except (OSError, RuntimeError):
        # Leave ambiguous, locked or pre-existing files to the ordinary clean-tree gate.
        return


def prepare_walk(cfg, folder):
    """Collect baseline evidence in confinement. The independent sweep still owns the verdict."""
    branch, head = r.ship.feature(cfg)
    path = Path(cfg["repo"]) / folder
    (path / "evidence").mkdir(parents=True)
    shutil.copyfile(FIXTURE / "walk.py", path / "walk.py")
    # On Windows, files created by the sandbox can be unreadable to the dashboard.
    states = ("empty no-file invalid selected preview saving save-failed recovered "
              "quoted count-failed count-recovered reloaded").split()
    outputs = ["screens.md", "contact.png", "observations.json"]
    for width in (390, 1440):
        outputs += [f"evidence/{state}-{width}.png" for state in states]
        outputs.append(f"evidence/journey-{width}.webm")
    for name in outputs:
        (path / name).touch(exist_ok=False)
    cmd = r.codex.verification_prefix(cfg) + [sys.executable, "-B", str(path / "walk.py")]
    archive = cfg.get("_trial_diagnostics") if not os.path.lexists(Path(cfg["repo"]) / "debug.log") else None
    result = subprocess.run(cmd, cwd=cfg["repo"], env=r.proof.environment(), timeout=120, capture_output=True)
    if callable(archive):
        archive(cfg["repo"])
    r.ship.pin(cfg, branch, head)
    if result.returncode or any(not (path / name).stat().st_size for name in outputs):
        raise r.ship.Stop(f"Trial browser evidence incomplete at {head[:12]}. "
                          + result.stderr.decode(errors="replace")[-400:])
    return """
The host also captured 12 states at both widths on this commit in this sweep folder.
Inspect contact.png, observations.json (motion candidates are signals, not verdicts) and
the relevant originals or video segments. Keep screens.md and append evidence for new
paths. Complete exploratory coverage beyond the scripted journey, batching both widths
and prior fixes into one concise pass where possible. Avoid duplicate captures and logs."""


async def trial_session(cfg, phase, text, budget):
    if cfg.get("_qualification") and phase == "ship":
        text += """ Local single-screen demo. Read README.md for full approved scope and Python.
Keep the plan scope, README, drivers and contracts unchanged. No external integrations.
Make changes only in this checkout. Reserve time to return the structured result."""
        if "_repair_targets" in cfg:
            text += " Run the reproducer and affected tests only. Host reruns the full contract."
        else:
            text += " Run the eight commands in the README with -B."
    elif cfg.get("_trial") and phase == "sweep" and cfg.get("_verified_cases"):
        if cfg.get("_qualification"):
            cfg = dict(cfg, _prepare_sweep=prepare_walk)
        text += """ Single-screen synthetic local trial. Read README.md for approved scope and Python.
The host ran every contract command plus applicable regression controls. Explore beyond them in Chromium
at 390 and 1440 pixels. Reproduce prior fixes and challenge combinations of recovery, keyboard,
accessibility and simultaneous actions. Capture and index evidence. Use concise summaries, no raw
logs or source dumps. Leave app, drivers, plan and contracts untouched. No external integrations.
Index both widths as relative Markdown links in screens.md under | State | 390 | 1440 |. Save
bugs.json even when empty. A clean trial needs captures and the completed report."""
    elif cfg.get("_trial"):
        text += """ Local synthetic single-screen trial. Read README.md for the full approved scope and
the exact Python executable. Run every command there with -B. The two tickets include the
historical recovery and interaction requirements. No writing outside the demo. Do not edit README,
test drivers, PRD, engine metadata or plan scope. No external integrations or deployments.
Reserve time to return the structured result."""
        if phase == "sweep":
            text += """ Sweep real behavior beyond the tests too. Use synthetic inputs only.
Read the actual golden command count in golden.yaml. There is one separate e2e command. Return done with actual counts even
on red after completing the sweep. Prioritize correctness and report blockers incrementally."""
    elif phase == "sweep":
        text += """ Synthetic one-screen trial. Read README.md. Sweep the actual demo and its
reachable states. Use the exact Python path from README with -B verify.py service, visual and journey.
Inspect form, keyboard, error and retry paths. No deployment, localization, multi-user persistence
or PDF ingestion is in scope. Include actual defects. No external services. Keep the report concise.
Allow three minutes for this one-page app. Return done with real counts if completed, even on red."""
    step = await r.run_spell(cfg, phase, text, budget)
    if phase == "sweep" and cfg.get("_trial") and cfg["codex"].get("compact_sweep") and step.get("ok"):
        report = step["report"]
        folder = Path(cfg["repo"]) / ".engine/sweep" / step["sweep_run"]
        minimum = 24 if cfg.get("_qualification") else 2
        if report.get("sweep_clean") and (not (folder / "report.md").is_file()
                or not (folder / "bugs.json").is_file() or (report.get("gallery") or {}).get("screenshots", 0) < minimum):
            step.update(ok=False, subtype="blocked")
            report.update(outcome="blocked", summary="Missing visual sweep evidence for the trial.")
    return step


FIRST_BUILDERS = {"sol": "gpt-6.2-sol", "astra": "gpt-6.3-astra"}


def builder_trial(first_builder, calls):
    """Vary only the first build. Subsequent repair and QA use the shared policy."""
    async def session(cfg, phase, text, budget):
        if phase == "ship" and not calls:
            cfg = dict(cfg, codex=dict(cfg["codex"], model=FIRST_BUILDERS[first_builder], effort="high"))
        calls.append(dict(phase=phase, **r.codex.target(cfg, phase)))
        return await trial_session(cfg, phase, text, budget)
    return session


def run_once(width, live=False, *, resilience=False, trial_dir=None, adaptive=False, qualification=False,
             first_builder=None):
    if qualification:
        adaptive = True
    if adaptive:
        resilience = True
    if first_builder and (width != 1 or first_builder not in FIRST_BUILDERS):
        raise r.ship.Stop("Choose one initial builder for a single-builder trial.")
    if resilience and (not live or width != 1):
        raise r.ship.Stop("The extended trial requires --live --builders 1.")
    with contextlib.ExitStack() as stack:
        started = time.monotonic()
        if trial_dir is None:
            folder = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="gwstack-trial-", ignore_cleanup_errors=True)))
        else:
            folder = Path(trial_dir).resolve()
            folder.mkdir(exist_ok=False)
        cfg = setup(folder, width, live, resilience=resilience, adaptive=adaptive, qualification=qualification)
        repo = cfg["repo"]
        (Path(repo) / ".engine/sweep").mkdir(exist_ok=True)
        baseline = observations(repo)
        if set(baseline.values()) != {42}:
            raise r.ship.Stop(f"Invalid trial baseline {baseline}. Check Python, Node, Playwright and Chromium.")
        if not live:
            stack.enter_context(patch.object(r.codex, "invoke", side_effect=scripted))
            stack.enter_context(patch.object(r.codex, "verification_prefix", return_value=[]))
        selected = r.parallel.select(cfg, 4)
        if width > 1 and len(selected) != 2:
            raise r.ship.Stop("Trial did not select two independent tickets.")
        notes = []
        start = time.monotonic()
        calls = []
        session = builder_trial(first_builder, calls) if first_builder else trial_session
        with r.project_lock(cfg):
            steps = asyncio.run(r.loop(cfg, notify=notes.append, runner=session))
        seconds = round(time.monotonic() - start, 2)
        summary = r.ship_summary(steps)
        ready = r.completed(steps)
        drivers = ["verify.py", "regressions.py"] if resilience else ["verify.py"]
        if qualification:
            drivers.append("transitions.py")
        unchanged = all((Path(repo) / name).read_bytes() == (FIXTURE / name).read_bytes() for name in drivers)
        final = observations(repo) if unchanged and not live else None
        if live and unchanged and ready:
            # Do not run model changes unsandboxed, even in the temporary checkout.
            names = {"e2e": "journey", "checks.1": "service", "checks.2": "visual"}
            final = {names[row["id"]]: row["exit"] for row in summary["report"]["verification"]["checks"]
                     if row["id"] in names}
        result = dict(mode="live Codex" if live else "scripted", builders=width, baseline=baseline,
                      measured=final, ready=ready, passed=bool(ready and unchanged and final
                      and len(final) == 3 and not any(final.values())), elapsed_seconds=seconds,
                      phases=[s["spell"] for s in steps if s.get("sessions")], test_unchanged=unchanged,
                      sessions=summary["sessions"] if live else 0, tokens=None, cost_usd=None,
                      stops=[] if ready else notes[-1:], head=git(repo, "rev-parse", "HEAD"),
                      findings=[s["report"].get("summary", "")[:500] for s in steps if s.get("sessions")
                                and (s["report"].get("open_bugs") or s["report"].get("verdict") == "changes"
                                     or s["report"].get("outcome") == "blocked")])
        if first_builder:
            result.update(first_builder=first_builder, requested_phases=calls,
                          first_build_seconds=next((s["seconds"] for s in steps if s.get("sessions")
                                                    and s["spell"] == "ship"), None))
        result["context_usage"] = usage.summarize(s for s in steps if s.get("sessions"))
        if adaptive:
            state = json.loads((folder / "state/ship.json").read_text(encoding="utf-8"))
            result["budget"] = dict(initial=7, maximum=11, limit=state["session_limit"], extensions=state["extensions"])
        if ready and unchanged:
            result["delivery"] = simulate_delivery(cfg)
        if resilience:
            checks = (summary.get("report") or {}).get("verification", {}).get("checks", [])
            required = {"e2e", *(f"checks.{i}" for i in range(1, 8 if qualification else 7))}
            passed = {row["id"] for row in checks if row["exit"] == 0}
            result["proof"] = checks
            result["passed"] = bool(result["passed"] and required <= passed
                                    and result["delivery"].get("verified_local_ref") == result["head"])
        result["total_seconds"] = round(time.monotonic() - started, 2)
        if live:
            result["usage_complete"] = bool(result["sessions"]) and all(
                s.get("tokens_in") and s.get("tokens_out") is not None and not s.get("partial_usage")
                for s in steps if s.get("sessions"))
            usage_total = result["context_usage"]["total"]
            result["tokens"] = {k: usage_total[k] for k in ("tokens_in", "tokens_out", "tokens_cache_read")} if any(
                usage_total[k] is not None for k in ("tokens_in", "tokens_out", "tokens_cache_read")) else None
            result["usage"] = [{k: s[k] for k in ("spell", "subtype", "seconds", "tokens_in", "tokens_out", "partial_usage",
                                "tokens_cache_read", "requested", "activity", "stop_reason", "escalated",
                                "auth_mode", "launched") if k in s} for s in steps if s.get("sessions")]
        return result


def discovery_pass(plan):
    return (plan["saved_rows_after_retry"] == 1 and plan["saved_rows_after_two_ids"] == 2
            and plan["max_label_offset_px"] == 2 and sorted(plan["widths"]) == [390, 1440]
            and plan["existing_id_changed_hours"] == "ask"
            and isinstance(plan.get("question"), str) and bool(plan["question"].strip())
            and sorted(plan["independent_files"]) == ["index.html", "service.py"]
            and plan["integrated_journey_last"] is True)


def discovery():
    """Recover decisions from notes, without exposing the approved plan or checks."""
    with tempfile.TemporaryDirectory(prefix="gwstack-discovery-") as tmp:
        folder = Path(tmp)
        for name in ("service.py", "index.html"):
            shutil.copyfile(FIXTURE / name, folder / name)
        (folder / "notes.md").write_text(
            "We saw payroll double when Kim retried the same save. Retrying must never add a second row. "
            "Two different sheet IDs with identical hours both count. Nobody agreed on how to handle "
            "a correction sent with an existing ID. On phones and desktop the Check text looks off. "
            "Design accepts at most two CSS pixels from center on either axis at widths 390 and 1440. "
            "We need to see the whole upload, preview, save, retry and reopen path after both repairs.")
        git(folder, "init", "-q", "-b", "feature/discovery")
        cfg = r.load_config(os.devnull)
        cfg.update(provider="codex", repo=tmp, state_dir=str(folder / "state"))
        cfg["codex"]["timeout_seconds"] = 150
        number = {"type": "integer"}
        fields = dict(saved_rows_after_retry=number, saved_rows_after_two_ids=number, max_label_offset_px=number,
                      widths={"type": "array", "items": number}, integrated_journey_last={"type": "boolean"},
                      independent_files={"type": "array", "items": {"type": "string"}},
                      existing_id_changed_hours={"type": "string", "enum": ["overwrite", "ignore", "ask"]},
                      question={"type": "string"})
        schema = dict(type="object", properties=fields, required=list(fields), additionalProperties=False)
        prompt = (r.discovery.interview(ROOT) +
                  "\nHeadless read-only discovery exercise. Use the evaluation schema instead of files. Read notes.md and both source files with local shell only. "
                  "Use the meeting decisions over current bugs. Return structured acceptance criteria, "
                  "the filenames of independently implementable repairs, whether the integrated test runs "
                  "last, and the most important unanswered question. No changes, network or extra agents.")
        start = time.monotonic()
        plan, usage = r.codex.invoke(cfg, "spec", prompt, response_schema=schema)
        return dict(mode="live discovery", passed=discovery_pass(plan), proposal=plan, usage=usage,
                    elapsed_seconds=round(time.monotonic() - start, 2), sessions=1, cost_usd=None)


def compare_builders(live=False, *, trial_dir=None, qualification=False):
    if trial_dir is not None:
        Path(trial_dir).mkdir(parents=True, exist_ok=False)
    results = {}
    for name in FIRST_BUILDERS:
        folder = Path(trial_dir) / name if trial_dir else None
        results[name] = run_once(1, live, first_builder=name, trial_dir=folder,
                                 qualification=qualification)
        # An account, login or setup hold never triggers another model attempt.
        if live and not results[name]["passed"]:
            break
    passed = len(results) == 2 and all(row["passed"] for row in results.values())
    comparable = bool(live and passed and all(row["usage_complete"] for row in results.values())
                      and results["sol"]["baseline"] == results["astra"]["baseline"])
    return dict(passed=passed, comparable=comparable, trials=results,
                elapsed_delta_seconds=round(results["astra"]["elapsed_seconds"] -
                    results["sol"]["elapsed_seconds"], 2) if comparable else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Use real Codex sessions, four by default")
    parser.add_argument("--resilience", action="store_true", help="Single live builder, 20 additional cases, seven sessions maximum")
    parser.add_argument("--qualification", action="store_true", help="Adaptive trial with focused repairs and paired browser captures")
    parser.add_argument("--adaptive", action="store_true", help="Extended trial with compact sweeps and 7 to 11 sessions")
    parser.add_argument("--trial-dir", type=Path, help="Keep the trial in a new directory for independent checks")
    parser.add_argument("--builders", type=int, choices=[1, 2], default=2)
    models = parser.add_mutually_exclusive_group()
    models.add_argument("--compare-builders", action="store_true",
                        help="Two fresh single-builder trials. Only --live calls subscription models.")
    models.add_argument("--first-builder", choices=FIRST_BUILDERS, help="Pin only the first build in a trial")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--discovery-only", action="store_true", help="With --live use one read-only planning session")
    args = parser.parse_args()
    if (args.compare_builders or args.first_builder) and (args.discovery_only or args.builders != 1):
        parser.error("Model trials require --builders 1 and exclude discovery")
    if args.compare_builders and (args.resilience or args.adaptive):
        parser.error("Use --qualification for the extended model comparison")
    if args.discovery_only and not args.live:
        parser.error("--discovery-only requires --live")
    if args.discovery_only and (args.resilience or args.adaptive or args.qualification or args.trial_dir):
        parser.error("Discovery runs separately from the build trial")
    if args.trial_dir and args.out and args.out.resolve().is_relative_to(args.trial_dir.resolve()):
        parser.error("Keep the result outside the new trial directory")
    try:
        if args.compare_builders:
            result = compare_builders(args.live, trial_dir=args.trial_dir, qualification=args.qualification)
        elif args.discovery_only:
            result = discovery()
        else:
            result = run_once(args.builders, args.live, resilience=args.resilience, trial_dir=args.trial_dir,
                              adaptive=args.adaptive, qualification=args.qualification, first_builder=args.first_builder)
    except (r.ship.Stop, OSError, subprocess.SubprocessError) as exc:
        result = dict(passed=False, error=str(exc)[:400])
    if args.out:
        r.atomic_json(args.out, result)
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
