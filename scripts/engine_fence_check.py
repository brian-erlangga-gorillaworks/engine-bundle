#!/usr/bin/env python3
"""List every file a ticket's diff changes outside what the ticket allows.

  engine-fence-check.sh <issue.json | issue.md> --base <ref> [--head <sha>] [--repo DIR] [--json]
  engine-fence-check.sh <issue.json | issue.md> --files <list.txt> [--json]

The ticket allows a path when its `## Loop` section's `Scope fence:` names it, or its
`Outside fence allowed:` line does, or its `Shared contract:` line names that file. Write each path
in backticks; outside backticks a word counts only when it holds a `/` or is a file name with an
extension. A path that ends in `/`, or names a folder, allows everything under it; `*` and `?` are
globs. Two engine files are always allowed: the ticket's own
`.engine/runs/<run>/shared-changes/<ticket>.md` and `.engine/feature-map/`.

The changed files are `git diff --name-only --no-renames <base>...<head>` (head defaults to
HEAD): the three dots leave out what a merge-in of the base brought, and a rename counts as
both its old and its new path. Pass the feature branch as it is on the remote
(`origin/<feature branch>` after a fetch). --files reads the list from a file instead, one path a
line.

A row in the ticket's shared-changes file records an allowed change; it never allows one. A
clean-up, lint or format ticket gets no exception: its fence names what it may touch.

Output: one `outside fence: <path>` line per file, then
`engine-fence-check: <ticket> <n> files changed, <k> outside the fence`.
Exit 0 none outside, 1 some outside (red, kind `outside-fence`), 2 bad input: no `Scope fence`
line, a fence that names no path, or a fence that is the whole repo. Read-only.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from engine_ready_check import field, sections  # noqa: E402

TICK = "\u0001"   # backticks, kept through engine_ready_check.field, which strips them at the ends
CODE = re.compile(TICK + r"([^" + TICK + r"\n]+)" + TICK)
BARE = re.compile(r"(?<![\w./-])((?:[\w.*?-]+/)+[\w.*?-]*|[\w-][\w.-]*\.[A-Za-z0-9]{1,8})(?![\w/])")
WHOLE_REPO = {"*", "**", "**/*", ".", "/", "./", "*/", "**/"}
PREFIXES = re.compile(r"^(?:hook|change|fix|new)\s*:\s*", re.I)


def paths_in(value: str | None) -> list[str]:
    """The paths a fence-like value names."""
    if not value:
        return []
    found = []
    spans = CODE.findall(value)
    rest = CODE.sub(" ", value)
    for span in spans:
        span = PREFIXES.sub("", span.strip())
        if span and " " not in span:
            found.append(span)
    for line in rest.splitlines():
        line = PREFIXES.sub("", re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", line))
        for m in BARE.finditer(line):
            tok = m.group(1).rstrip(".,;:)")
            stem = tok.rsplit("/", 1)[-1]
            if "/" in tok or len(stem.split(".")[0]) >= 2:
                found.append(tok)
    out = []
    for p in found:
        p = p.strip()
        while p.startswith("./"):
            p = p[2:]
        if p not in out:
            out.append(p)
    return out


def allows(entry: str, path: str) -> bool:
    entry = entry.lstrip("/")
    if any(c in entry for c in "*?["):
        return fnmatch.fnmatchcase(path, entry) or fnmatch.fnmatchcase(path, entry.rstrip("/") + "/*")
    if entry.endswith("/"):
        return path.startswith(entry)
    return path == entry or path.startswith(entry + "/")


def ticket_parts(path: str) -> tuple[str, str]:
    """(ticket id, description) from a Linear issue JSON or a description file."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if path.lower().endswith(".json"):
        data = json.loads(text)
        if isinstance(data, dict) and isinstance(data.get("issue"), dict):
            data = data["issue"]
        if not isinstance(data, dict):
            raise ValueError(f"{path}: expected one issue object")
        return str(data.get("identifier") or data.get("id") or "issue"), str(data.get("description") or "")
    return os.path.splitext(os.path.basename(path))[0], text


def changed_files(repo: str, base: str, head: str) -> list[str]:
    out = subprocess.run(["git", "-C", repo, "diff", "--name-only", "--no-renames", "-z", f"{base}...{head}"],
                         capture_output=True, check=False)
    if out.returncode != 0:
        raise ValueError(f"git diff {base}...{head} failed: {out.stderr.decode(errors='replace').strip()}")
    return [p for p in out.stdout.decode("utf-8", errors="replace").split("\0") if p]


def fence_problem(description: str) -> tuple[str, list[str], str]:
    """(problem or '', fence paths, the Loop text with backticks coded) for a description."""
    description = description.replace("`", TICK)
    loop = sections(description).get("loop", description)
    fence_value = field(loop, "Scope fence")
    if fence_value is None:
        return "no `Scope fence:` line in its Loop section", [], loop
    fence = paths_in(fence_value)
    if not fence:
        return (f"the scope fence names no file or folder ({fence_value.replace(TICK, '`')!r}); "
                "write each path in backticks"), [], loop
    whole = [p for p in fence if p in WHOLE_REPO]
    if whole:
        return f"a scope fence of {whole[0]!r} is the whole repo; name the files or folders the ticket may touch", fence, loop
    return "", fence, loop


def check(ticket: str, description: str, files: list[str]) -> dict:
    problem, fence, loop = fence_problem(description)
    if problem:
        raise ValueError(f"{ticket}: {problem} (the planner fixes the ticket)")
    description = description.replace("`", TICK)
    allowed = fence + paths_in(field(loop, "Outside fence allowed")) + paths_in(field(description, "Shared contract"))
    own = re.compile(rf"^\.engine/runs/[^/]+/shared-changes/{re.escape(ticket)}\.md$", re.I)
    outside = [f for f in files
               if not own.match(f) and not f.startswith(".engine/feature-map/")
               and not any(allows(e, f) for e in allowed)]
    return {"ticket": ticket, "fence": fence, "allowed": allowed, "changed": len(files), "outside": outside}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="engine-fence-check.sh", description=__doc__.splitlines()[0])
    ap.add_argument("issue")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--base")
    src.add_argument("--files")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--json", action="store_true")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    try:
        ticket, description = ticket_parts(a.issue)
        if a.files:
            with open(a.files, encoding="utf-8") as fh:
                files = [l.strip() for l in fh if l.strip()]
        else:
            files = changed_files(a.repo, a.base, a.head)
        res = check(ticket, description, files)
    except (OSError, ValueError) as exc:
        print(f"engine-fence-check: {exc}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        for f in res["outside"]:
            print(f"outside fence: {f}")
        print(f"engine-fence-check: {ticket} {res['changed']} files changed, {len(res['outside'])} outside the fence")
    return 1 if res["outside"] else 0


if __name__ == "__main__":
    sys.exit(main())
