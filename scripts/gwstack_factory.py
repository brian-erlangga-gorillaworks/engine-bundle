"""Factory regression trial in disposable Git repositories. No publishing or tracker writes."""
from __future__ import annotations

import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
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


def setup(folder, width, live):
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
    if width > 1:
        config += "\nverification_parallel: [checks.1, checks.2]\n"
    path.write_text(config, encoding="utf-8")
    (eng / "plan.md").write_text(PLAN, encoding="utf-8")
    (eng / "golden/golden.yaml").write_text(CONTRACT, encoding="utf-8")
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
    (repo / "README.md").write_text(BRIEF + sys.executable + "\n", encoding="utf-8")
    for name in ("index.html", "service.py", "verify.py"):
        shutil.copyfile(FIXTURE / name, repo / name)
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "Synthetic import with two regressions")
    git(repo, "checkout", "-qb", "feature/import")
    cfg = r.load_config(os.devnull)
    cfg.update(provider="codex", repo=str(repo), state_dir=str(folder / "state"))
    cfg["codex"].update(parallel_builders=width, run_sessions=4, daily_sessions=4, timeout_seconds=300)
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
        report.update(verdict="clean", risk="low", patterns=[])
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


async def trial_session(cfg, phase, text, budget):
    if phase == "sweep":
        text += """ Synthetic one-screen trial. Read README.md. Sweep the actual demo and its
reachable states. Use the exact Python path from README with -B verify.py service, visual and journey.
Inspect form, keyboard, error and retry paths. No deployment, localization, multi-user persistence
or PDF ingestion is in scope. Include actual defects. No external services. Keep the report concise.
Allow three minutes for this one-page app. Return done with real counts if completed, even on red."""
    return await r.run_spell(cfg, phase, text, budget)


def run_once(width, live=False):
    with tempfile.TemporaryDirectory(prefix="gwstack-trial-", ignore_cleanup_errors=True) as tmp, contextlib.ExitStack() as stack:
        cfg = setup(Path(tmp), width, live)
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
        steps = asyncio.run(r.loop(cfg, notify=notes.append, runner=trial_session))
        seconds = round(time.monotonic() - start, 2)
        summary = r.ship_summary(steps)
        ready = r.completed(steps)
        unchanged = (Path(repo) / "verify.py").read_bytes() == (FIXTURE / "verify.py").read_bytes()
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
        result["context_usage"] = usage.summarize(s for s in steps if s.get("sessions"))
        if ready:
            result["delivery"] = simulate_delivery(cfg)
        if live:
            result["usage_complete"] = all(s.get("tokens_in") and not s.get("partial_usage")
                                           for s in steps if s.get("sessions"))
            result["tokens"] = {k: summary[k] for k in ("tokens_in", "tokens_out", "tokens_cache_read")} if any(
                s.get("tokens_in") for s in steps) else None
            result["usage"] = [{k: s[k] for k in ("spell", "subtype", "seconds", "tokens_in", "tokens_out", "partial_usage",
                                "tokens_cache_read", "requested") if k in s} for s in steps if s.get("sessions")]
        return result


def discovery_pass(plan):
    return (plan["saved_rows_after_retry"] == 1 and plan["saved_rows_after_two_ids"] == 2
            and plan["max_label_offset_px"] == 2 and sorted(plan["widths"]) == [390, 1440]
            and plan["existing_id_changed_hours"] == "ask"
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
        prompt = ((ROOT / "skills/spec/SKILL.md").read_text(encoding="utf-8").split("## 1.")[0] +
                  "\nRead-only discovery exercise. Read notes.md and both source files with local shell only. "
                  "Use the meeting decisions over current bugs. Return structured acceptance criteria, "
                  "the filenames of independently implementable repairs, whether the integrated test runs "
                  "last, and the most important unanswered question. No changes, network or extra agents.")
        start = time.monotonic()
        plan, usage = r.codex.invoke(cfg, "spec", prompt, response_schema=schema)
        return dict(mode="live discovery", passed=discovery_pass(plan), proposal=plan, usage=usage,
                    elapsed_seconds=round(time.monotonic() - start, 2), sessions=1, cost_usd=None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Use real Codex sessions, up to four")
    parser.add_argument("--builders", type=int, choices=[1, 2], default=2)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--discovery-only", action="store_true", help="With --live use one read-only planning session")
    args = parser.parse_args()
    if args.discovery_only and not args.live:
        parser.error("--discovery-only requires --live")
    try:
        result = discovery() if args.discovery_only else run_once(args.builders, args.live)
    except (r.ship.Stop, OSError, subprocess.SubprocessError) as exc:
        result = dict(passed=False, error=str(exc)[:400])
    if args.out:
        r.atomic_json(args.out, result)
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
