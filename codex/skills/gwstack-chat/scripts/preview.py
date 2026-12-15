"""Read local Git, queue and acceptance evidence. No model, network, state creation or tests."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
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
    active = queue.get("active_count", len(queue["active"]))
    if active:
        blockers.append(f"Verify {active} recorded active entries before starting work.")
    if queue["action"] in ("blocked", "wait") or queue["parked"]:
        blockers.append("Reconcile the local plan and run state.")
    try:
        data["acceptance_cases"] = ship.contract_size(str(repo))
    except ship.Stop as exc:
        blockers.append(str(exc))
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args()
    try:
        print(json.dumps(preview(args.repo.resolve()), ensure_ascii=True))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError,
            getattr(gwstack.yaml, "YAMLError", ValueError)):
        sys.exit("Preview unavailable. Check the repo root, Git and .engine metadata.")
