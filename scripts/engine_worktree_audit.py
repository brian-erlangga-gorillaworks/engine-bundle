#!/usr/bin/env python3
"""Read-only audit of a repo's git worktrees, for runs that use a developer machine.

  engine-worktree-audit.sh [--repo PATH] [--days N]

Run `git fetch --prune` first so the remote branches are current; this script does not fetch.
Prints one line per worktree:

  path=<path> branch=<name|detached> dirty=<n> ignored=<n> unpushed=<n> age_days=<n> verdict=<verdict>

dirty counts uncommitted and untracked files; ignored counts git-ignored files and folders
(a local .env, build output), which are deleted with the worktree; unpushed counts commits
that are on no remote branch; age is days since the last commit or the last checkout
activity, whichever is newer.

Verdicts, first match wins: keep:main (the repo's own checkout), missing (the folder is gone;
`git worktree prune` clears the entry), keep:unreadable (git could not read the worktree, so
nothing is known about it), keep:locked, keep:dirty, keep:ignored-files,
keep:unpushed, keep:recent (newer than --days, default 2), candidate (nothing in it that a
remote does not have, and not recent).
It never removes anything: a candidate is only a suggestion for the owner, who decides.
Exit 0 on a readable repo; 2 when the path is not a git repo.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time


def git(path: str, *args: str) -> tuple[int, str]:
    proc = subprocess.run(["git", "--no-optional-locks", "-C", path, *args], capture_output=True, text=True, check=False)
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


def last_activity(path: str) -> float:
    _, stamp = git(path, "log", "-1", "--format=%ct")
    newest = float(stamp.strip() or 0)
    code, git_dir = git(path, "rev-parse", "--absolute-git-dir")
    if code == 0:
        for name in ("HEAD", "index"):
            try:
                newest = max(newest, os.path.getmtime(os.path.join(git_dir.strip(), name)))
            except OSError:
                pass
    return newest


def verdict(tree: dict[str, str], first: bool, days: int) -> str:
    path = tree["worktree"]
    branch = tree.get("branch", "").replace("refs/heads/", "") or "detached"
    if "prunable" in tree or not os.path.isdir(path):
        return f"path={path} branch={branch} dirty=0 ignored=0 unpushed=0 age_days=0 verdict=missing"
    status_code, status = git(path, "status", "--porcelain", "--ignored", "--untracked-files=normal")
    count_code, count = git(path, "rev-list", "--count", "HEAD", "--not", "--remotes")
    if status_code != 0 or count_code != 0:  # fail closed: an unreadable worktree is never a candidate
        why = "keep:main" if first else "keep:unreadable"
        return f"path={path} branch={branch} dirty=? ignored=? unpushed=? age_days=? verdict={why}"
    lines = [ln for ln in status.splitlines() if ln.strip()]
    ignored = len([ln for ln in lines if ln.startswith("!!")])
    dirty = len(lines) - ignored
    unpushed = int(count.strip())
    age = int((time.time() - last_activity(path)) // 86400)
    if first:
        why = "keep:main"
    elif "locked" in tree:
        why = "keep:locked"
    elif dirty:
        why = "keep:dirty"
    elif ignored:
        why = "keep:ignored-files"
    elif unpushed:
        why = "keep:unpushed"
    elif age < days:
        why = "keep:recent"
    else:
        why = "candidate"
    return f"path={path} branch={branch} dirty={dirty} ignored={ignored} unpushed={unpushed} age_days={age} verdict={why}"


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
    try:
        code = main(sys.argv[1:])
        sys.stdout.flush()
    except BrokenPipeError:  # piped into head: the reader left, nothing went wrong
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        code = 0
    sys.exit(code)
