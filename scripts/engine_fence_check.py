#!/usr/bin/env python3
"""List every file a ticket's diff changes outside what the ticket allows.

  engine-fence-check.sh <issue.json | issue.md> --base <ref> [--head <sha>] [--repo DIR] [--ticket ID] [--json]
  engine-fence-check.sh <issue.json | issue.md> --files <list.txt> [--ticket ID] [--json]

The ticket allows a path when its `## Loop` section's `Scope fence:` names it, or its
`Outside fence allowed:` line does. Write each path in backticks. A code span's path is its first
word after an optional `hook:`, `change:`, `fix:` or `new:` (so `fix: src/pay/rate.py, the rounding`
names src/pay/rate.py). A fence line with no backticks at all counts each bare word that holds a
`/` or is a file name with an extension; once it has one code span, and always on the allow line,
only code spans count, so words like "not web/" never widen it.
A path that ends in `/`, or names a folder, allows everything under it. In a glob `*` and `?` stay
inside one folder name and `**` spans any number of folders. Three engine paths are always allowed: the ticket's own
`.engine/runs/<run>/shared-changes/<ticket>.md`, `.engine/feature-map/` and `.engine/verify/properties.ts`
(every V2 ticket adds its properties there).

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
line, a fence that names no path, a fence entry that allows the whole repo (`*`, `**`, `.`,
`*/**` and the like), or a .md ticket file not named <id>.md and no --ticket. Read-only.
"""
from __future__ import annotations

import argparse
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
PREFIXES = re.compile(r"^(?:hook|change|fix|new)\s*:\s*", re.I)
# An entry that allows every path of any set is the whole repo: all files, every folder, or every
# file with an extension.
PROBES = (("a", "a.x", ".x", "a/b", "a/b/c.x"), ("a/b", "a/b/c.x", "z/.y/c"),
          ("a.x", "a/b.y", ".g/w/c.yml", "d/e/f/g.md"))


def paths_in(value: str | None, code_only: bool = False) -> list[str]:
    """The paths a fence-like value names.

    In a code span the path is the first word after an optional `hook:`, `change:`, `fix:` or `new:`
    (so `fix: src/pay/rate.py, the rounding` names src/pay/rate.py). Outside code spans a word counts
    only when it holds a `/` or is a file name with an extension, and only when code_only is false.
    """
    if not value or re.fullmatch(r"\s*(?:no|none|n/a)\b.*", value.replace(TICK, ""), re.I | re.S) and not CODE.search(value):
        return []
    found = []
    for span in CODE.findall(value):
        word = re.split(r"[\s,;]+", PREFIXES.sub("", span.strip()), maxsplit=1)[0]
        if word:
            found.append(word)
    if not code_only:
        for line in CODE.sub(" ", value).splitlines():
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


def glob_regex(pattern: str) -> re.Pattern:
    """`**` is any number of folders (zero included), `*` and `?` stay inside one folder name.

    A glob that ends in `/` names folders and allows everything under them; any other glob names
    files (`*.md` is the top-level markdown files, never a folder that happens to match).
    """
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + (".*" if pattern.endswith("/") else ""))


def allows(entry: str, path: str) -> bool:
    entry = entry.lstrip("/")
    if any(c in entry for c in "*?"):
        return bool(glob_regex(entry).fullmatch(path))
    if entry.endswith("/"):
        return path.startswith(entry)
    return path == entry or path.startswith(entry + "/")


def whole_repo(entry: str) -> bool:
    bare = entry.strip("/")
    return (bare in ("", ".") or set(bare) <= set("*?/")      # `*`, `?*`, `*/**`: meant as everything
            or any(all(allows(entry, p) for p in probes) for probes in PROBES))


ID = re.compile(r"^[A-Za-z][A-Za-z0-9]*-\d+$")


def ticket_parts(path: str, ticket: str | None = None) -> tuple[str, str]:
    """(ticket id, description) from a Linear issue JSON or a description file."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if path.lower().endswith(".json"):
        data = json.loads(text)
        if isinstance(data, dict) and isinstance(data.get("issue"), dict):
            data = data["issue"]
        if not isinstance(data, dict):
            raise ValueError(f"{path}: expected one issue object")
        return str(ticket or data.get("identifier") or data.get("id") or "issue"), str(data.get("description") or "")
    name = os.path.splitext(os.path.basename(path))[0]
    if not ticket and not ID.match(name):
        raise ValueError(f"{path}: pass --ticket <id>, or name the file <id>.md, so the ticket's own "
                         "shared-changes file is recognised")
    return ticket or name, text


# Engine files any ticket may change: V2 tickets add their properties here (skills/verify-ticket).
ALWAYS = {".engine/verify/properties.ts"}


def changed_files(repo: str, base: str, head: str) -> list[str]:
    out = subprocess.run(["git", "-C", repo, "diff", "--name-only", "--no-renames", "-z", f"{base}...{head}"],
                         capture_output=True, check=False)
    if out.returncode != 0:
        raise ValueError(f"git diff {base}...{head} failed: {out.stderr.decode(errors='replace').strip()}")
    return [p for p in out.stdout.decode("utf-8", errors="replace").split("\0") if p]


def coded(description: str) -> str:
    """The description with inline backticks coded, so field() keeps them; code fences stay."""
    return "\n".join(l if l.lstrip().startswith("```") else l.replace("`", TICK) for l in description.splitlines())


def fence_problem(description: str) -> tuple[str, list[str], str]:
    """(problem or '', fence paths, the Loop text with backticks coded) for a description."""
    description = coded(description)
    loop = sections(description).get("loop", description)
    fence_value = field(loop, "Scope fence")
    if fence_value is None:
        return "no `Scope fence:` line in its Loop section", [], loop
    # With any code span on the fence line, only code spans count: words like "not web/" never widen it.
    fence = paths_in(fence_value, code_only=bool(CODE.search(fence_value)))
    if not fence:
        return (f"the scope fence names no file or folder ({fence_value.replace(TICK, '`')!r}); "
                "write each path in backticks"), [], loop
    whole = [p for p in fence if whole_repo(p)]
    if whole:
        return f"a scope fence of {whole[0]!r} is the whole repo; name the files or folders the ticket may touch", fence, loop
    wide = [p for p in paths_in(field(loop, "Outside fence allowed"), code_only=True) if whole_repo(p)]
    if wide:
        return f"`Outside fence allowed:` {wide[0]!r} is the whole repo; name the files the ticket may also touch", fence, loop
    return "", fence, loop


def check(ticket: str, description: str, files: list[str]) -> dict:
    problem, fence, loop = fence_problem(description)
    if problem:
        raise ValueError(f"{ticket}: {problem} (the planner fixes the ticket)")
    # The allow line is prose with paths in it: only its code spans count, so its "why" never widens it.
    allowed = fence + paths_in(field(loop, "Outside fence allowed"), code_only=True)
    own = re.compile(rf"^\.engine/runs/[^/]+/shared-changes/{re.escape(ticket)}\.md$", re.I)
    outside = [f for f in files
               if not own.match(f) and not f.startswith(".engine/feature-map/") and f not in ALWAYS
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
    ap.add_argument("--ticket", default=None, help="the ticket id, when the file name is not <id>.md")
    ap.add_argument("--json", action="store_true")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    try:
        ticket, description = ticket_parts(a.issue, a.ticket)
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
