#!/usr/bin/env python3
"""Count the words each thread must read before it starts work, from its brief's Load line.

  engine-brief-weight.sh [--role NAME ...] [--repo PATH] [--max N] [--json] [--root PATH]

Every brief in templates/briefs/ (and the coordinator's role page) has one line that starts
its load list with `Load:` (or, in briefs older than v1.10, `Read`). Each code span on that
line is a path in the engine repo, or under `.engine/` in the product repo:

  `ENGINE.md`                       the whole file
  `ENGINE.md#3,6`                   the file's opening lines plus sections 3 and 6 only
  `gates/QUALITY-GATES.md#2,3`      Gate 2 and Gate 3
  `skills/verify-ticket#levels`     a section whose heading starts with "Levels"
  `skills/verify-ticket`            a skill folder means its SKILL.md
  `.engine/lessons/`                a folder means every .md file in it

A selector matches a heading that starts with `<sel>.` or `Gate <sel>.`, else one whose text
starts with <sel> (case ignored). A section runs to the next heading of the same or a higher
level. The opening lines are everything before the first `##` heading.

`.engine/...` paths are read from --repo when given; otherwise from the engine's own
templates/engine/ as a stand-in, and a file that has no stand-in is listed as not counted.
The brief's own words count too (for the coordinator, its role page).

Output: one line per role, `<role> <words> words (~<tokens> tokens): <file> <words>, ...`,
and `not counted: ...` when a file could not be read. --max N: exit 1 when any role
is over N words. --json: the same as JSON. Exit 2 on bad input. Read-only.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# role -> its brief (the coordinator has no brief: its role page carries the Load line)
SOURCES = {
    "coordinator": "roles/coordinator.md",
    "bootstrap": "templates/briefs/BOOTSTRAP.md",
    "planner": "templates/briefs/PLANNER.md",
    "designer": "templates/briefs/DESIGNER.md",
    "builder": "templates/briefs/BUILDER.md",
    "verifier": "templates/briefs/VERIFIER.md",
    "formal-verifier": "templates/briefs/FORMAL-VERIFIER.md",
    "auditor": "templates/briefs/AUDITOR.md",
    "qa-regression": "templates/briefs/QA.md",
}

TOKENS_PER_WORD = 1.35
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")


def words(text: str) -> int:
    return len(text.split())


def load_line(text: str) -> str | None:
    """The brief's load list: the first line with `Load:`, else the first `Read` + code span line."""
    lines = text.splitlines()
    found = None
    for line in lines:
        if "Load:" in line:
            found = line[line.index("Load:") + len("Load:"):]
            break
    if found is None:
        for line in lines:
            m = re.search(r"\bRead\b[^`]*`", line)
            if m:
                found = line[m.start():]
                break
    if found is None:
        return None
    # the list is one sentence: it ends at the first ". " outside a code span
    out, in_code = [], False
    for i, ch in enumerate(found):
        if ch == "`":
            in_code = not in_code
        elif ch == "." and not in_code and found[i + 1:i + 2] in (" ", ""):
            break
        out.append(ch)
    return "".join(out)


def specs(line: str) -> list[str]:
    out = []
    for tok in re.findall(r"`([^`]+)`", line):
        tok = tok.strip()
        path = tok.split("#", 1)[0]
        if " " in path or "<" in path or not re.search(r"[./]", path):
            continue
        out.append(tok)
    return out


def sections(text: str, selectors: list[str]) -> str:
    """The opening lines plus each selected section of a markdown file."""
    lines = text.splitlines()
    heads = []  # (index, level, text)
    fenced = False
    for i, line in enumerate(lines):
        if FENCE.match(line):
            fenced = not fenced
            continue
        m = None if fenced else HEADING.match(line)
        if m:
            heads.append((i, len(m.group(1)), m.group(2)))
    first_h2 = next((i for i, lvl, _ in heads if lvl >= 2), len(lines))
    keep = set(range(0, first_h2))
    for sel in selectors:
        s = sel.strip().lower()
        if not s:
            continue
        titles = [title.strip().lower().replace("`", "") for _, _, title in heads]
        n = next((k for k, t in enumerate(titles) if t.startswith(s + ".") or t.startswith("gate " + s + ".")), None)
        if n is None and not re.fullmatch(r"\d+[a-z]?", s):
            n = next((k for k, t in enumerate(titles) if t.startswith(s)), None)
        if n is None:
            raise LookupError(f"no section '{sel}'")
        i, lvl, _ = heads[n]
        end = next((j for j, l2, _ in heads[n + 1:] if l2 <= lvl), len(lines))
        keep.update(range(i, end))
    return "\n".join(lines[i] for i in sorted(keep))


def resolve(spec: str, root: str, repo: str | None) -> tuple[list[str], list[str]]:
    """Files for one load spec, and the selectors. Raises FileNotFoundError when nothing is there."""
    path, _, sel = spec.partition("#")
    selectors = [s for s in sel.split(",")] if sel else []
    if path.startswith(".engine/"):
        base = os.path.join(repo, path) if repo else os.path.join(root, "templates", "engine", path[len(".engine/"):])
    else:
        base = os.path.join(root, path)
    if os.path.isdir(base):
        skill = os.path.join(base, "SKILL.md")
        if os.path.isfile(skill):
            return [skill], selectors
        files = sorted(os.path.join(base, f) for f in os.listdir(base) if f.endswith(".md"))
        if not files:
            raise FileNotFoundError(path)
        return files, selectors
    if os.path.isfile(base):
        return [base], selectors
    raise FileNotFoundError(path)


def weigh(role: str, root: str, repo: str | None) -> dict:
    src = os.path.join(root, SOURCES[role])
    with open(src, encoding="utf-8") as fh:
        brief = fh.read()
    line = load_line(brief)
    if line is None:
        raise ValueError(f"{SOURCES[role]}: no Load line")
    parts = [{"file": SOURCES[role], "words": words(brief)}]
    missing = []
    seen = {os.path.abspath(src)}
    for spec in specs(line):
        try:
            files, selectors = resolve(spec, root, repo)
        except FileNotFoundError:
            missing.append(spec)
            continue
        for f in files:
            key = os.path.abspath(f) + "#" + ",".join(selectors)
            if os.path.abspath(f) in seen or key in seen:
                continue
            seen.add(key)
            with open(f, encoding="utf-8") as fh:
                text = fh.read()
            try:
                body = sections(text, selectors) if selectors else text
            except LookupError as e:
                raise ValueError(f"{SOURCES[role]}: `{spec}`: {e}") from None
            name = os.path.relpath(f, repo if repo and spec.startswith(".engine/") else root)
            parts.append({"file": name + ("#" + ",".join(selectors) if selectors else ""), "words": words(body)})
    total = sum(p["words"] for p in parts)
    return {"role": role, "words": total, "tokens": round(total * TOKENS_PER_WORD), "parts": parts, "not_counted": missing}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--role", action="append", choices=sorted(SOURCES))
    ap.add_argument("--repo", help="product repo root, for .engine/ files")
    ap.add_argument("--root", default=ROOT, help="engine repo root (default: this repo)")
    ap.add_argument("--max", type=int, default=0, help="exit 1 when a role is over this many words")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.repo and not os.path.isdir(a.repo):
        print(f"engine-brief-weight: no folder {a.repo}", file=sys.stderr)
        return 2
    try:
        rows = [weigh(r, a.root, a.repo) for r in (a.role or SOURCES)]
    except (OSError, ValueError) as e:
        print(f"engine-brief-weight: {e}", file=sys.stderr)
        return 2
    over = [r for r in rows if a.max and r["words"] > a.max]
    if a.json:
        print(json.dumps({"roles": rows, "max": a.max, "over": [r["role"] for r in over]}, indent=2))
    else:
        for r in rows:
            detail = ", ".join(f"{p['file']} {p['words']}" for p in r["parts"])
            print(f"{r['role']} {r['words']} words (~{r['tokens']} tokens): {detail}")
            if r["not_counted"]:
                print(f"  not counted: {', '.join(r['not_counted'])}")
        if over:
            print(f"over {a.max} words: {', '.join(r['role'] for r in over)}")
    return 1 if over else 0


if __name__ == "__main__":
    sys.exit(main())
