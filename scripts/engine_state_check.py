#!/usr/bin/env python3
"""Check the run's Linear state document before a merge: size, shape and nothing private.

  engine-state-check.sh <state.md> [--max-chars N] [--deny FILE]
                        [--config .engine/config.yaml] [--run .engine/runs/<slug>/run.yaml]

<state.md> is the document's markdown, saved by the coordinator to a scratch file outside
the repo (never committed). Everything from a `## Closed run` heading on is skipped: the
run is over by then.

Checks, one line each, every line naming its fix:

  too-big          over --max-chars, else flow.state_max_chars, else 12000 characters, not
                   counting the template's own guidance lines
  missing          a header line or section of templates/briefs/STATE.md is gone
  narrative        prose outside the template: a section the template does not have, or a
                   line in a section that is not a table row, a heading or the template's own
                   guidance (only `Paused for handoff` and `Adopted` hold free lines)
  long-cell        a table cell over 200 characters (a dispatch line, copied verbatim, may run
                   to 400): a story told inside a table
  private          an email address, a local machine path, a money amount, an id-number
                   shape, a person mention (`@Name`, a Linear profile link), or a term from
                   --deny (one per line, case-insensitive; write it fresh from the Linear
                   project's members and keep it outside every repo)

The last line is always a summary:

  engine-state-check: <n> findings, <chars> of <max> characters

Exit 0 clean, 1 findings, 2 bad input. Read-only.
"""
from __future__ import annotations

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine_config import engine_root, load_merged  # noqa: E402

DEFAULT_MAX = 12000
MAX_CELL = 200
MAX_DISPATCH_CELL = 400                               # engine-dispatch.sh lines are copied verbatim
HEADER = ("Active coordinator", "Run", "Phase", "Standing yes")
OPTIONAL_HEADER = ("Ledger", "Preview")               # Ledger from v1.10, Preview from v1.12 (written once the live preview is announced)
FREE = {"paused for handoff": None, "adopted": 6}     # section -> most free lines (None: no limit)
PAUSED_LINE = re.compile(r"^[-*]\s+\S+-\d+\b")          # paused: one bullet per ticket, led by its id
FREE_SLOTS = re.compile(r"^Free slots: \S")             # one line under In flight explains an empty slot
EXTRA = {"adopted"}                                   # sections the template does not carry but the engine writes
PRIVATE = (
    ("an email address", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    ("a local machine path", re.compile(r"(?<![\w/])[A-Za-z]:[\\/]|(?<![\w.])/(?:Users|home|root|mnt)/[\w.-]+"
                                        r"|\\\\[\w.-]+\\|(?<![\w/])~/[\w.-]")),
    ("a money amount", re.compile(r"[$€£]\s?\d|\d\s?[€£]|\b\d[\d,.]*\s?(?:USD|CAD|EUR|GBP|dollars?|euros?)\b", re.I)),
    ("an id-number or phone shape", re.compile(r"\b\d{3}[- ]\d{3}[- ]\d{3}\b|\b\d{3}-\d{2}-\d{4}\b"
                                              r"|\(?\b\d{3}\)?[- .]?\d{3}[-.]\d{4}\b")),
    ("a person mention", re.compile(r"(?<![\w/@.])@[A-Za-z][\w.-]*(?![\w.-]*/)|linear\.app/[^/\s]+/profiles/|<user\s+id=", re.I)),
)


def norm(line: str) -> str:
    return re.sub(r"\s+", " ", line.replace("\\", "")).strip().lower()


def template_lines() -> tuple[list[str], set[str]]:
    with open(os.path.join(engine_root(), "templates", "briefs", "STATE.md"), encoding="utf-8") as fh:
        text = fh.read()
    sections = [m.group(1).strip() for m in re.finditer(r"^## (.+)$", text, re.M)]
    guidance = {norm(line) for line in text.splitlines()
                if line.strip() and not line.startswith(("|", "#", "**", "<"))}
    return sections, guidance


def check(text: str, max_chars: int, deny: list[str]) -> tuple[list[str], int]:
    text = re.split(r"^##\s+Closed run\b", text, maxsplit=1, flags=re.M | re.I)[0]
    sections, guidance = template_lines()
    out: list[str] = []
    size = sum(len(line) + 1 for line in text.splitlines() if not (line.strip() and norm(line) in guidance))
    if size > max_chars:
        out.append(f"too-big: {size} characters, limit {max_chars}. Fix: delete the rows of merged tickets "
                   "(their numbers are in the PR summaries) and move history to Linear comments")
    for key in HEADER:
        if not re.search(rf"^\*\*{re.escape(key)}:\*\*", text, re.M):
            out.append(f"missing: header line **{key}:**. Fix: copy it back from templates/briefs/STATE.md")
    found = {norm(h) for h in re.findall(r"^## (.+)$", text, re.M)}
    for name in sections:
        if norm(name) not in found:
            out.append(f"missing: section `## {name}`. Fix: copy it back from templates/briefs/STATE.md, empty if nothing is in it")

    known = {norm(s) for s in sections} | EXTRA
    current, free_used = "", 0
    for no, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        head = re.match(r"^(#{1,6})\s+(.+)$", stripped)
        if head:
            if len(head.group(1)) != 2:
                if not (len(head.group(1)) == 1 and no == 1):
                    out.append(f"narrative: line {no}: a heading the template does not have. "
                               "Fix: rulings go to DECISIONS.md, history to Linear comments, then delete it")
                continue
            if len(head.group(1)) == 2:
                current, free_used = norm(head.group(2)), 0
                if current not in known:
                    out.append(f"narrative: line {no}: section `{head.group(2).strip()}` is not in the template. "
                               "Fix: rulings go to DECISIONS.md, history to Linear comments, then delete the section")
            continue
        if not stripped:
            continue
        if stripped.startswith("|"):
            limit = MAX_DISPATCH_CELL if current == "dispatch lines" else MAX_CELL
            for cell in stripped.strip("|").split("|"):
                if len(cell.strip()) > (limit if " tier=" in cell else MAX_CELL):
                    out.append(f"long-cell: line {no}: a {len(cell.strip())}-character cell. "
                               "Fix: one short fact per cell; put the story in a Linear comment and link it")
                    break
            continue
        if norm(stripped) in guidance:
            continue
        if current == "paused for handoff" and not PAUSED_LINE.match(stripped):
            out.append(f"narrative: line {no}: a paused line must be one bullet per ticket, led by its id. "
                       "Fix: `- <ticket>: branch, sha, round, finding ids, link to its Paused comment, next step`; clear it after Resume")
            continue
        if current == "in flight" and FREE_SLOTS.match(stripped):
            free_used += 1
            if free_used > 1:
                out.append(f"narrative: line {no}: more than one `Free slots:` line. Fix: keep one, rewritten in place")
            continue
        if current in FREE:
            free_used += 1
            limit = FREE[current]
            if limit is not None and free_used > limit:
                out.append(f"narrative: line {no}: more than {limit} lines under `{current}`. Fix: lane counts and the date only")
            continue
        if stripped.startswith("**") and any(stripped.startswith(f"**{k}:**") for k in HEADER + OPTIONAL_HEADER) and not current:
            continue
        if norm(stripped) in guidance:
            continue
        out.append(f"narrative: line {no}: prose under `{current or 'the header'}`. "
                   "Fix: make it a table row, move a ruling to DECISIONS.md, or move history to a Linear comment; "
                   "if it is guidance from an older template, replace it with templates/briefs/STATE.md's")

    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.replace("\\", "")                 # Linear escapes `_`, `<`, `[`: match what a reader sees
        for label, pattern in PRIVATE:
            if pattern.search(line) or pattern.search(raw):
                out.append(f"private: line {no}: {label}. Fix: remove it; refer to items by ticket id or a role, never a person, path or figure")
        low = line.lower()
        for term in deny:
            if re.search(rf"(?<!\w){re.escape(term)}(?!\w)", low):
                out.append(f"private: line {no}: a term from the denylist. Fix: replace it with a role or a ticket id")
                break
    return out, size


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="engine-state-check.sh", description=__doc__.splitlines()[0])
    ap.add_argument("state")
    ap.add_argument("--max-chars", type=int, default=None)
    ap.add_argument("--deny", default=os.environ.get("SCRUB_DENYLIST") or None)
    ap.add_argument("--config", default=".engine/config.yaml")
    ap.add_argument("--run", default=None)
    try:
        args = ap.parse_args(argv)
    except SystemExit:
        return 2
    try:
        with open(args.state, encoding="utf-8") as fh:
            text = fh.read()
        deny: list[str] = []
        if args.deny:
            with open(args.deny, encoding="utf-8") as fh:
                deny = [t.strip().lower() for t in fh if t.strip() and not t.startswith("#")]
        if args.run and not os.path.isfile(args.run):
            raise OSError(f"--run {args.run}: no such file")
        cfg = load_merged(args.config, args.run)
    except (OSError, ValueError) as exc:
        print(f"engine-state-check: {exc}", file=sys.stderr)
        return 2
    limit = args.max_chars if args.max_chars is not None else int((cfg.get("flow") or {}).get("state_max_chars") or DEFAULT_MAX)
    findings, size = check(text, limit, deny)
    for line in findings:
        print(line)
    print(f"engine-state-check: {len(findings)} findings, {size} of {limit} characters")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
