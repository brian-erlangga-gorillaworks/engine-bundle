#!/usr/bin/env python3
"""Check ROUTER.md: every leaf resolves, and no role lost a rule it loaded before the router.

  engine-router-check.sh [--root PATH] [--json]

ROUTER.md has one `## <role>` section per role with leaves, each a table whose rows are
`| <trigger> | <load spec> |`. A load spec uses the same code spans as a brief's `Load:` line.
For each role in ROUTER.md the check:

  1. resolves every leaf (the file exists, every section selector matches a heading);
  2. checks the role's `Load:` line names `ROUTER.md#<role>`, so the thread sees its leaves;
  3. checks coverage: every section the role loaded in v1.10.0 is still in its file and is in the
     core or in a leaf. scripts/router-baseline.json freezes those sections as `file::heading`
     units resolved at v1.10.0, so a heading that is deleted or renamed is reported, not forgotten.
     `moved` adds the sections v1.11.0 moved text into under a new heading, and the triggered
     reads roles/coordinator.md used to list, now ROUTER.md rows.
     A unit is a markdown heading with everything under it, or a file's opening lines
     (`(opening)`); a whole-file spec covers every heading;
  4. prints the core's words and the words of core plus every leaf.

`.engine/` paths are product files: they count as covered when the core or a leaf names the
same path. Output: one line per role, `<role> core <n> words, with all leaves <m>, <k> leaves`,
then one line per problem. Exit 1 on any problem, 2 on bad input. Read-only.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import engine_brief_weight as bw  # noqa: E402

ROOT = os.path.dirname(HERE)
OPENING = "(opening)"


def heads(text: str) -> list[tuple[int, int, str]]:
    out, fenced = [], False
    for i, line in enumerate(text.splitlines()):
        if bw.FENCE.match(line):
            fenced = not fenced
            continue
        m = None if fenced else bw.HEADING.match(line)
        if m:
            out.append((i, len(m.group(1)), m.group(2).strip()))
    return out


def covered(text: str, selectors: list[str]) -> set[str]:
    """Heading titles (and the opening) that a spec with these selectors loads from text."""
    hs = heads(text)
    if not selectors:
        return {OPENING} | {t for _, lvl, t in hs if lvl >= 2}
    got = {OPENING}
    titles = [t.lower().replace("`", "") for _, _, t in hs]
    for sel in selectors:
        s = sel.strip().lower()
        if not s:
            continue
        n = next((k for k, t in enumerate(titles) if t.startswith(s + ".") or t.startswith("gate " + s + ".")), None)
        if n is None and not re.fullmatch(r"\d+[a-z]?", s):
            n = next((k for k, t in enumerate(titles) if t.startswith(s)), None)
        if n is None:
            raise LookupError(f"no section '{sel}'")
        _, lvl, _ = hs[n]
        got.add(hs[n][2])
        for _, l2, t in hs[n + 1:]:
            if l2 <= lvl:
                break
            got.add(t)
    return got


def spec_units(spec: str, root: str) -> set[str]:
    """`file::heading` units one load spec covers. Raises FileNotFoundError or LookupError."""
    path = spec.split("#", 1)[0]
    if path.startswith(".engine/"):
        return {path.rstrip("/") + "::*"}
    files, selectors = bw.resolve(spec, root, None)
    units = set()
    for f in files:
        with open(f, encoding="utf-8") as fh:
            text = fh.read()
        rel = os.path.relpath(f, root)
        units |= {f"{rel}::{h}" for h in covered(text, selectors)}
    return units


def exists(root: str, rel: str, heading: str) -> bool:
    """Whether a baseline unit's file (and heading) is still there. `.engine/` units always are."""
    if rel.startswith(".engine/"):
        return True
    path = os.path.join(root, rel)
    if not os.path.isfile(path):
        return False
    if heading == OPENING:
        return True
    with open(path, encoding="utf-8") as fh:
        return any(t == heading for _, _, t in heads(fh.read()))


def router_leaves(text: str) -> dict[str, list[tuple[str, list[str]]]]:
    """role -> [(trigger, [spec, ...])] from ROUTER.md's tables."""
    out: dict[str, list[tuple[str, list[str]]]] = {}
    role = None
    for line in text.splitlines():
        m = re.match(r"^##\s+(.*?)\s*$", line)
        if m:
            # Any other `##` heading (such as "Leaf format") ends the role's section.
            role = m.group(1) if m.group(1) in bw.SOURCES else None
            if role:
                out[role] = []
            continue
        if role is None or not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 2 or cells[0] in ("When", "") or set(cells[0]) <= {"-"}:
            continue
        load = cells[-1]
        trigger = " | ".join(cells[:-1])
        out[role].append((trigger, bw.specs(load)))
    return out


def check(root: str) -> dict:
    with open(os.path.join(root, "ROUTER.md"), encoding="utf-8") as fh:
        leaves = router_leaves(fh.read())
    with open(os.path.join(root, "scripts", "router-baseline.json"), encoding="utf-8") as fh:
        data = json.load(fh)
    baseline, moved = data["units"], data.get("moved") or {}
    rows, problems = [], []
    for role in sorted(set(leaves) | set(baseline) | set(moved)):
        if role not in leaves:
            problems.append(f"{role}: in router-baseline.json but has no section in ROUTER.md")
            continue
        with open(os.path.join(root, bw.SOURCES[role]), encoding="utf-8") as fh:
            line = bw.load_line(fh.read()) or ""
        core_specs = bw.specs(line)
        if f"ROUTER.md#{role}" not in core_specs:
            problems.append(f"{role}: its Load line does not name `ROUTER.md#{role}`")
        have: set[str] = set()
        for spec in core_specs:
            try:
                have |= spec_units(spec, root)
            except (FileNotFoundError, LookupError) as e:
                problems.append(f"{role}: core `{spec}`: {e}")
        n_specs = 0
        for trigger, specs in leaves[role]:
            if not specs:
                problems.append(f"{role}: leaf '{trigger}' loads nothing")
            for spec in specs:
                n_specs += 1
                try:
                    have |= spec_units(spec, root)
                except (FileNotFoundError, LookupError) as e:
                    problems.append(f"{role}: leaf `{spec}`: {e}")
        for unit, when in [(u, "loaded in v1.10.0") for u in baseline.get(role, [])] + \
                [(u, "holds text moved out of a v1.10.0 section or a role page's triggered reads") for u in moved.get(role, [])]:
            if unit in have:
                continue
            f, _, h = unit.partition("::")
            if not exists(root, f, h):
                problems.append(f"{role}: {f} section '{h}' ({when}) is gone from its file; if that was on purpose, update scripts/router-baseline.json with the reason in CHANGELOG.md")
            else:
                problems.append(f"{role}: lost {f} section '{h}' ({when}; add it to the core or a leaf)")
        core = bw.weigh(role, root, None)["words"]
        extra = 0
        for _, specs in leaves[role]:
            for spec in specs:
                try:
                    files, selectors = bw.resolve(spec, root, None)
                except FileNotFoundError:
                    continue
                for f in files:
                    with open(f, encoding="utf-8") as fh:
                        text = fh.read()
                    try:
                        extra += bw.words(bw.sections(text, selectors) if selectors else text)
                    except LookupError:
                        pass
        rows.append({"role": role, "core": core, "with_leaves": core + extra, "leaves": len(leaves[role]), "specs": n_specs})
    return {"roles": rows, "problems": problems}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default=ROOT, help="engine repo root (default: this repo)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        res = check(a.root)
    except (OSError, ValueError, KeyError) as e:
        print(f"engine-router-check: {e}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        for r in res["roles"]:
            print(f"{r['role']} core {r['core']} words, with all leaves {r['with_leaves']}, {r['leaves']} leaves")
        for p in res["problems"]:
            print(f"problem: {p}")
        if not res["problems"]:
            print("ok: every leaf resolves and no role lost a section")
    return 1 if res["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
