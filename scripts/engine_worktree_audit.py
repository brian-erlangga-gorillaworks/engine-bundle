#!/usr/bin/env python3
"""Read-only audit of a repo's git worktrees, for runs that use a developer machine.

  engine-worktree-audit.sh [--repo PATH] [--days N]

Prints one line per worktree:

  path=<path> branch=<name|detached> dirty=<n> ahead=<n|no-upstream> age_days=<n> verdict=<verdict>

Verdicts: keep:main (the repo's own checkout), keep:dirty (uncommitted or untracked files),
keep:unpushed (commits the remote does not have, or no upstream), keep:locked, keep:recent
(last commit newer than --days, default 2), candidate (clean, pushed and not recent).
It never removes anything: a candidate is only a suggestion for the owner, who decides.
Exit 0 always on a readable repo; 2 when the path is not a git repo.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time


def git(path: str, *args: str) -> tuple[int, str]:
    proc = subprocess.run(["git", "-C", path, *args], capture_output=True, text=True, check=False)
    return proc.returncode, proc.stdout


def worktrees(repo: str) -> list[dict[str, str]]:
    code, out = git(repo, "worktree", "list", "--porcelain")
    if code != 0:
        raise OSError(f"not a git repo: {repo}")
    items, cur = [], {}
    for line in out.splitlines() + [""]:
        if not line:
            if cur:
                items.append(cur)
            cur = {}
            continue
        key, _, value = line.partition(" ")
        cur[key] = value
    return items


def verdict(tree: dict[str, str], first: bool, days: int) -> str:
    path = tree["worktree"]
    branch = tree.get("branch", "").replace("refs/heads/", "") or "detached"
    _, status = git(path, "status", "--porcelain")
    dirty = len([ln for ln in status.splitlines() if ln.strip()])
    code, ahead_out = git(path, "rev-list", "--count", "@{upstream}..HEAD")
    ahead = ahead_out.strip() if code == 0 else "no-upstream"
    _, stamp = git(path, "log", "-1", "--format=%ct")
    age = int((time.time() - int(stamp.strip() or 0)) // 86400) if stamp.strip() else 0
    if first:
        why = "keep:main"
    elif "locked" in tree:
        why = "keep:locked"
    elif dirty:
        why = "keep:dirty"
    elif ahead == "no-upstream" or int(ahead) > 0:
        why = "keep:unpushed"
    elif age < days:
        why = "keep:recent"
    else:
        why = "candidate"
    return f"path={path} branch={branch} dirty={dirty} ahead={ahead} age_days={age} verdict={why}"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="engine-worktree-audit.sh", description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--days", type=int, default=2)
    args = ap.parse_args(argv)
    try:
        trees = worktrees(args.repo)
    except OSError as exc:
        print(f"engine-worktree-audit: {exc}", file=sys.stderr)
        return 2
    for i, tree in enumerate(trees):
        print(verdict(tree, i == 0, args.days))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
