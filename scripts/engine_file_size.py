#!/usr/bin/env python3
"""List files a branch made too large, so one file never grows past what an agent can hold.

  engine-file-size.sh <base> [--head HEAD] [--max N] [--config .engine/config.yaml]
                      [--run .engine/runs/<slug>/run.yaml]

Compares <base>...<head> (from their merge base). Prints one line per file the diff added
lines to and that is over the limit at <head>:

  <path> lines=<n> was=<n|new> added=<n> kind=<kind> fix: <what to do instead>

Kinds: new-over (a new file over the limit), grew-past (was at or under the limit, now over),
already-over (was over before; listed for the reader, does not fail the check). A renamed or
moved file is compared with its old path. The last line is always a summary, so a clean run
still leaves something to paste:

  engine-file-size: <n> new over <limit>, <n> already over, base <sha>, head <sha>

Run it from anywhere inside the product repo: --config and --run are read relative to the
repo root. Symlinks and submodules are skipped.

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
    proc = subprocess.run(["git", "--literal-pathspecs", *args], capture_output=True, text=True, check=False,
                          errors="surrogateescape")
    if proc.returncode != 0:
        raise OSError(proc.stderr.strip() or f"git {' '.join(args)} failed")
    return proc.stdout


def is_regular_file(rev: str, path: str) -> bool:
    """False for a symlink (mode 120000) or a submodule (160000): neither is a file an agent edits."""
    entry = git("ls-tree", "-z", "--full-tree", rev, "--", path)
    return entry.startswith("100")


def line_count(rev: str, path: str) -> int | None:
    spec = os.fsencode(f"{rev}:{path}")  # bytes: a name need not be UTF-8
    if subprocess.run([b"git", b"cat-file", b"-e", spec], capture_output=True, check=False).returncode != 0:
        return None  # git show would exit 0 with no output for a missing name that looks like a glob
    proc = subprocess.run([b"git", b"show", spec], capture_output=True, check=False)
    if proc.returncode != 0:
        return None
    data = proc.stdout
    return data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)


def ignored(path: str, patterns: list[str]) -> bool:
    """A pattern with a slash matches the whole path; one without matches the file name only, never a folder."""
    name = os.path.basename(path)
    return any(fnmatch.fnmatch(path if "/" in pat else name, pat) for pat in patterns)


def changed(merge_base: str, head: str) -> list[tuple[str, str, str]]:
    """(added, old path, path) per changed file. -z keeps odd names whole: git would quote them otherwise."""
    fields = git("diff", "--numstat", "-z", "-M", merge_base, head).split("\0")
    out, i = [], 0
    while i < len(fields) and fields[i]:
        added, _, path = fields[i].split("\t", 2)
        if path:  # an ordinary change
            out.append((added, path, path))
            i += 1
        else:  # a rename: the old and new paths follow as their own fields
            out.append((added, fields[i + 1], fields[i + 2]))
            i += 3
    return out


def scan(merge_base: str, head: str, limit: int, patterns: list[str]) -> list[tuple[str, int, int | None, int, str]]:
    rows = []
    for added, old_path, path in changed(merge_base, head):
        if added == "-" or int(added) == 0 or ignored(path, patterns):
            continue  # binary, nothing added (a deletion or a pure move), or skipped by pattern
        if not is_regular_file(head, path):
            continue
        now = line_count(head, path)
        if now is None:
            raise OSError(f"cannot read {path!r} at {head}")
        if now <= limit:
            continue
        was = line_count(merge_base, old_path)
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
        top = git("rev-parse", "--show-toplevel").strip()
        if args.run and not os.path.isfile(os.path.join(top, args.run)):
            raise ValueError(f"no such run file: {args.run} (give its path from the repo root, .engine/runs/<slug>/run.yaml)")
        cfg = load_merged(os.path.join(top, args.config), os.path.join(top, args.run) if args.run else None)
        codebase = cfg.get("codebase") or {}
        limit = args.max if args.max is not None else codebase.get("max_file_lines", DEFAULT_MAX)
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
            raise ValueError("codebase.max_file_lines must be a whole number, 0 (off) or more")
        patterns = codebase.get("file_lines_ignore", DEFAULT_IGNORE)
        if not isinstance(patterns, list) or not all(isinstance(p, str) for p in patterns):
            raise ValueError("codebase.file_lines_ignore must be a list of glob patterns")
        if limit == 0:
            print("engine-file-size: off (limit 0)")
            return 0
        try:
            merge_base = git("merge-base", args.base, args.head).strip()
        except OSError as exc:
            raise OSError(f"{exc}; fetch the feature branch and pass it as origin/<branch>") from exc
        head = git("rev-parse", "--short", args.head).strip()
        rows = scan(merge_base, args.head, limit, patterns)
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
    already = sum(1 for row in rows if row[4] == "already-over")
    print(f"engine-file-size: {len(rows) - already} new over {limit}, {already} already over, base {merge_base[:7]}, head {head}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="surrogateescape")  # a file name need not be UTF-8
    sys.exit(main(sys.argv[1:]))
