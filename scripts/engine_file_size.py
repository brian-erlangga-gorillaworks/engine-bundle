#!/usr/bin/env python3
"""List files a branch made too large, so one file never grows past what an agent can hold.

  engine-file-size.sh <base> [--head HEAD] [--max N] [--config .engine/config.yaml]
                      [--run .engine/runs/<slug>/run.yaml]

Compares <base>...<head> (from their merge base). Prints one line per file the diff added
lines to and that is over the limit at <head>:

  <path> lines=<n> was=<n|new> added=<n> kind=<kind> fix: <what to do instead>

Kinds: new-over (a new file over the limit), grew-past (was at or under the limit, now over),
already-over (was over before; listed for the reader, does not fail the check).
The limit is --max, else codebase.max_file_lines, else 600. 0 turns the check off.
Files matching codebase.file_lines_ignore (glob patterns) are skipped, as are binary files.
Exit 0 nothing new over the limit; 1 at least one new-over or grew-past; 2 bad input.
Read-only: it never changes the repo.
"""
from __future__ import annotations

import argparse
import fnmatch
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine_config import load_merged  # noqa: E402

DEFAULT_MAX = 600
DEFAULT_IGNORE = ["*.lock", "*-lock.json", "*-lock.yaml", "*.min.*", "*.snap", "*.svg", "*.generated.*"]


def git(*args: str) -> str:
    proc = subprocess.run(["git", *args], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise OSError(proc.stderr.strip() or f"git {' '.join(args)} failed")
    return proc.stdout


def line_count(rev: str, path: str) -> int | None:
    proc = subprocess.run(["git", "show", f"{rev}:{path}"], capture_output=True, check=False)
    if proc.returncode != 0:
        return None
    data = proc.stdout
    return data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)


def ignored(path: str, patterns: list[str]) -> bool:
    name = os.path.basename(path)
    return any(fnmatch.fnmatch(path, pat) or fnmatch.fnmatch(name, pat) for pat in patterns)


def scan(base: str, head: str, limit: int, patterns: list[str]) -> list[tuple[str, int, int | None, int, str]]:
    merge_base = git("merge-base", base, head).strip()
    rows = []
    for raw in git("diff", "--numstat", "--no-renames", merge_base, head).splitlines():
        added, _, path = raw.split("\t", 2)
        if added == "-" or int(added) == 0 or ignored(path, patterns):
            continue  # binary, nothing added, or skipped by pattern
        now = line_count(head, path)
        if now is None or now <= limit:
            continue  # deleted at head, or within the limit
        was = line_count(merge_base, path)
        kind = "new-over" if was is None else "already-over" if was > limit else "grew-past"
        rows.append((path, now, was, int(added), kind))
    return rows


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="engine-file-size.sh", description=__doc__.splitlines()[0])
    ap.add_argument("base")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--max", type=int, default=None)
    ap.add_argument("--config", default=".engine/config.yaml")
    ap.add_argument("--run", default=None)
    args = ap.parse_args(argv)

    try:
        cfg = load_merged(args.config, args.run)
        codebase = cfg.get("codebase") or {}
        limit = args.max if args.max is not None else codebase.get("max_file_lines")
        limit = DEFAULT_MAX if limit is None else int(limit)
        patterns = codebase.get("file_lines_ignore")
        patterns = DEFAULT_IGNORE if patterns is None else [str(p) for p in patterns]
        if limit < 0:
            raise ValueError("the limit must be 0 (off) or more")
        if limit == 0:
            print("engine-file-size: off (limit 0)")
            return 0
        rows = scan(args.base, args.head, limit, patterns)
    except (OSError, ValueError) as exc:
        print(f"engine-file-size: {exc}", file=sys.stderr)
        return 2

    failed = False
    for path, now, was, added, kind in rows:
        if kind == "already-over":
            fix = "put new logic in a new file beside it; do not split this file unless the ticket says so"
        else:
            failed = True
            fix = f"move the new logic into its own file so this one stays at or under {limit} lines"
        print(f"{path} lines={now} was={'new' if was is None else was} added={added} kind={kind} fix: {fix}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
