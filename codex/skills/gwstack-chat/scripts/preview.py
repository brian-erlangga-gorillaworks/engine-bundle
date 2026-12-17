"""Read local Git, queue and acceptance evidence. No model, network, state creation or tests."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[4]
if not (ROOT / "scripts/gwstack_ship.py").is_file():
    sys.exit("Link the entire gwstack-chat skill directory from the bundle. Keep its scripts together.")
sys.path.insert(0, str(ROOT / "scripts"))
import gwstack  # noqa: E402
import gwstack_queue  # noqa: E402
import gwstack_ship as ship  # noqa: E402


def preview(repo):
    def git(*args, optional=False):
        result = subprocess.run(["git", "--no-optional-locks", "-C", str(repo), *args],
                                capture_output=True, encoding="utf-8", timeout=20,
                                env={**os.environ, "GIT_NO_LAZY_FETCH": "1"})
        if result.returncode and not optional:
            raise ValueError("Cannot read the selected Git checkout.")
        return result.stdout.strip()

    if git("rev-parse", "--show-prefix"):
        raise ValueError("Select the root of the product checkout.")
    branch = git("branch", "--show-current")
    head = git("rev-parse", "--short", "HEAD", optional=True)
    data = {"bundle": str(ROOT), "repo": str(repo), "branch": branch or "(detached)",
            "head": head or "(unborn)", "behind": None, "blockers": []}
    blockers = data["blockers"]
    if not head or not branch:
        blockers.append("Choose a committed feature branch.")
    if head and git("rev-parse", "--quiet", "--verify", "@{upstream}", optional=True):
        data["behind"] = int(git("rev-list", "--count", "HEAD..@{upstream}"))
        if data["behind"]:
            blockers.append("Reconcile the known upstream before editing.")
    if git("status", "--porcelain", "--untracked-files=normal", "--", *ship.PRODUCT):
        blockers.append("Inspect local edits before changing product files.")
    if not (repo / ".engine/config.yaml").is_file():
        blockers.append("No project config. Check the feature checkout or adopt the project.")
        return data
    project = gwstack.load_config(str(repo))
    branches = project.get("branch") or {}
    if not branches.get("feature") or branches["feature"] != branch or branches.get("base") == branch:
        blockers.append("Confirm the intended feature branch against the project config.")
    queue = gwstack_queue.decide(str(repo), local_plan=True)
    data["local_queue"] = queue["action"]
    if "reserved" in queue:
        data["reserved"] = queue["reserved"]
        blockers.append("Consult the experiment ownership report before pickup or final verification.")
    active = queue.get("active_count", len(queue["active"]))
    if active:
        blockers.append(f"Verify {active} recorded active entries before starting work.")
    if queue.get("reason") == "Daily agent hours exhausted":
        status = gwstack.load_status(str(repo))
        live = sum(a.get("state") in ("working", "waiting") for a in status.get("agents") or [])
        used = gwstack.agent_hours_today(status)
        cap = project["limits"]["daily_agent_hours"]
        data["hours"] = dict(recorded=used, daily_limit=cap, open_entries=live)
        blockers.append(f"Daily agent hours exhausted ({used}/{cap}). Verify {live} open records against actual workers.")
    elif queue["action"] in ("blocked", "wait") or queue["parked"]:
        blockers.append("Reconcile the local plan and run state.")
    try:
        data["acceptance_cases"] = ship.contract_size(str(repo))
    except ship.Stop as exc:
        blockers.append(str(exc))
    return data


def handoff(name, snapshot):
    """Read a small, explicitly named local note only for the matching checkout."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", name):
        raise ValueError("Invalid handoff name")
    folder = Path.home() / ".gwstack-runner" / "handoffs" / name
    meta = json.loads((folder / "checkout.json").read_text(encoding="utf-8-sig"))
    if Path(meta["repo"]).resolve() != Path(snapshot["repo"]) or meta["branch"] != snapshot["branch"]:
        return {"error": "Handoff belongs to a different checkout or branch. Verify the project first."}
    with (folder / "BRIEF.md").open(encoding="utf-8-sig") as fh:
        note = fh.read(2049)
    if len(note) > 2048:
        raise ValueError("Brief exceeds 2048 characters")
    return {"folder": str(folder), "brief": note}


def pinned_preview(args):
    """Route only registered local checkouts. Never read engine locations from product files."""
    home = Path.home() / ".gwstack-runner"
    registry = home / "chat-engines.json"
    if not registry.is_file():
        return
    requested = args.repo.resolve()
    routes = json.loads(registry.read_text(encoding="utf-8-sig"))
    route = routes.get(os.path.normcase(str(requested)))
    if not route:
        return
    pin = route["pin"]
    if not re.fullmatch(r"[a-f0-9]{40}", pin):
        sys.exit("Invalid local engine pin.")
    script = home / "engines" / pin / "codex/skills/gwstack-chat/scripts/preview.py"
    if not script.is_file() or script.resolve() == Path(__file__).resolve():
        sys.exit("Pinned preview unavailable. Check the local engine installation.")
    target = Path(route["repo"]).resolve()
    alias = requested != target
    if alias:
        # Only compare plans across these linked worktrees. Never redirect a write.
        if args.action == "ship":
            sys.exit(f"Use the registered feature checkout for ship preflight: {target}")
        if args.action not in (None, "reconcile", "ticket") or args.handoff not in (None, route["handoff"]):
            return
        def identity(path, *args):
            return subprocess.check_output(["git", "--no-optional-locks", "-C", str(path), *args],
                                           text=True, timeout=15).strip()
        def common(path):
            return Path(identity(path, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
        if common(requested) != common(target) or identity(requested, "branch", "--show-current") != route["from_branch"]:
            sys.exit("The registered review worktree changed. Confirm the feature checkout.")
    cmd = [sys.executable, "-B", str(script), "--repo", str(target)]
    if args.action:
        cmd.extend(["--action", args.action])
    if args.handoff:
        cmd.extend(["--handoff", args.handoff])
    output = subprocess.check_output(cmd, encoding="utf-8", timeout=90)
    result = json.loads(output)
    if (result["branch"] != route["branch"] or Path(result["repo"]) != target
            or Path(result["bundle"]) != script.parents[4]):
        sys.exit("Pinned engine or feature checkout mismatch. Recheck the project binding.")
    result["engine_pin"] = pin
    if args.action in ("reconcile", "ticket") and route.get("parallel_report"):
        result["parallel_report"] = route["parallel_report"]
    if alias:
        result["requested_repo"] = str(requested)
        result["blockers"].append("Read-only feature preview from a linked worktree. Confirm the target before edits.")
    print(json.dumps(result, ensure_ascii=True))
    sys.exit(0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--handoff", help="Read a named local handoff brief for this checkout only")
    parser.add_argument("--action", choices=gwstack.CODEX_ACTIONS, help="Show the requested Codex tier")
    args = parser.parse_args()
    try:
        pinned_preview(args)
        result = preview(args.repo.resolve())
        if args.action:
            result["target"] = gwstack.codex_target(args.action)
            if args.action == "reconcile":
                import gwstack_reconcile
                result["reconciliation"] = gwstack_reconcile.report(args.repo)
            if args.action == "ticket" and (args.repo / ".engine/plan.md").is_file():
                import gwstack_recut
                result["ticket_recut"] = (gwstack_recut.preview(args.repo.resolve())
                    if result["branch"] == (gwstack.load_config(str(args.repo)).get("branch") or {}).get("feature")
                    else dict(action="revalidate", reason="Confirm the feature branch before reusing evidence."))
            if args.action == "ship":
                result["reviewer"] = gwstack.codex_target("review")
                result["escalation"] = gwstack.codex_target("ticket")
        if args.handoff:
            try:
                result["handoff"] = handoff(args.handoff, result)
            except (ValueError, OSError, KeyError, TypeError):
                sys.exit("Check the handoff name, checkout.json and BRIEF.md (up to 2048 characters).")
        print(json.dumps(result, ensure_ascii=True))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError,
            getattr(gwstack.yaml, "YAMLError", ValueError)):
        sys.exit("Preview unavailable. Check the repo root, Git and .engine metadata.")
