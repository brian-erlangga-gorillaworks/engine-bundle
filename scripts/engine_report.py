#!/usr/bin/env python3
"""Read every engine summary on a feature branch and print the run's numbers.

  engine-report.sh <owner/repo> <feature branch> [--milestone NAME] [--json] [--trust login,login]
  engine-report.sh --from-dir DIR [--milestone NAME] [--json]

Reads the merged PRs whose base is the feature branch (REST, through `gh api`), takes the last
engine-summary block in each, from the PR body or a comment by the PR's author or a --trust
login (the same rule as the merge check), and prints:
  - per ticket: rounds, reds, fresh builder, lane, escapes, tokens, wall time, owner interventions
  - per milestone and for the whole run: the same, as rates and averages
  - what could not be counted: PRs with no summary, unreadable blocks, fields left `unknown`

--from-dir reads saved PRs instead: one JSON file each, {"number", "merged_at", "body",
"comments": [<text>, ...]}, or a .md file holding the PR body alone. The tests use it, and so
can a run on a platform without gh.

Metrics (the machine block fields in templates/briefs/REVIEW-SUMMARY.md):
  rounds per ticket          rounds
  reds per ticket            findings.red
  fresh-builder rate         fresh_start: true
  human-lane rate            triage starts with "human"
  escaped defects            merged fix PRs whose escaped_from names a ticket (or `unknown`)
  tokens per ticket          cost.tokens, where the threads could read it
  wall time per ticket       dispatched_at to the PR's merge time
  owner interventions        owner_interventions, summed per milestone

A number is never estimated: a field that is missing or `unknown` is left out of its average,
and the report says how many tickets it covers.

Exit: 0 printed, 2 bad input or the API could not be read. Reads only.
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import os
import re
import statistics
import subprocess
import sys
from datetime import datetime
from typing import Any, Callable
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine_config import load_yaml  # noqa: E402

Fetch = Callable[[str], Any]
BLOCK = re.compile(r"<!--\s*engine-summary(.*?)-->", re.S)


def gh_fetch(path: str) -> Any:
    res = subprocess.run(["gh", "api", path], capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"gh api {path}: {res.stderr.strip()[:300]}")
    return json.loads(res.stdout or "null")


def pages(fetch: Fetch, path: str) -> list:
    items, page = [], 1
    sep = "&" if "?" in path else "?"
    while True:
        batch = fetch(f"{path}{sep}per_page=100&page={page}") or []
        items.extend(batch)
        if len(batch) < 100:
            return items
        page += 1


def last_block(texts: list[str]) -> str | None:
    found = None
    for text in texts:
        for block in BLOCK.findall(text or ""):
            found = block
    return found


def parse_block(block: str) -> tuple[dict, list[str]]:
    """Read the block one top-level key per line, so one bad value never loses the ticket.

    Plain values are taken as written (agents write `triage: human: high-risk`, which strict
    YAML rejects); inline maps and lists are parsed, and a key whose map or list will not parse
    is listed as unreadable instead.
    """
    data: dict[str, Any] = {}
    bad: list[str] = []
    for line in block.splitlines():
        m = re.match(r"^([A-Za-z_][\w-]*):[ \t]*(.*?)\s*$", line)
        if not m:
            continue
        key, raw = m.group(1), m.group(2)
        if raw.startswith(("{", "[")):
            try:
                data[key] = load_yaml(f"v: {raw}")["v"]
            except Exception:  # PyYAML's own error types, or the subset loader's ValueError
                bad.append(key)
            continue
        if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
            raw = raw[1:-1]
        low = raw.lower()
        data[key] = True if low == "true" else False if low == "false" else raw
    if not data:
        raise ValueError("the engine-summary block has no readable keys")
    return data, bad


# ---------------------------------------------------------------- reading PRs

def prs_from_github(repo: str, branch: str, fetch: Fetch, trusted: frozenset[str]) -> list[dict]:
    """Merged PRs into the feature branch, each with the texts the summary may come from."""
    out = []
    for pr in pages(fetch, f"repos/{repo}/pulls?state=closed&base={quote(branch, safe='')}"):
        if not pr.get("merged_at"):
            continue
        author = (pr.get("user") or {}).get("login")
        allowed = set(trusted) | ({author} if author else set())
        comments = [c.get("body") or "" for c in pages(fetch, f"repos/{repo}/issues/{pr['number']}/comments")
                    if (c.get("user") or {}).get("login") in allowed]
        out.append({"number": pr["number"], "merged_at": pr.get("merged_at"),
                    "texts": [pr.get("body") or ""] + comments})
    return out


def prs_from_dir(folder: str) -> list[dict]:
    if not os.path.isdir(folder):
        raise RuntimeError(f"no such folder: {folder}")
    out = []
    for path in sorted(glob.glob(os.path.join(folder, "*.json")) + glob.glob(os.path.join(folder, "*.md"))):
        name = os.path.basename(path)
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        if path.endswith(".md"):
            out.append({"number": name, "merged_at": None, "texts": [text]})
            continue
        try:
            pr = json.loads(text)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"{name}: not JSON ({exc.msg} at line {exc.lineno})") from exc
        if not isinstance(pr, dict):
            raise RuntimeError(f"{name}: expected a JSON object with number, merged_at, body, comments")
        comments = pr.get("comments") or []
        out.append({"number": pr.get("number", name), "merged_at": pr.get("merged_at"),
                    "texts": [pr.get("body") or ""] + [c if isinstance(c, str) else (c.get("body") or "")
                                                       for c in comments]})
    return out


# ---------------------------------------------------------------- one ticket

def _num(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return value
    try:
        number = float(str(value).replace(",", "").replace("_", ""))
    except ValueError:
        return None
    if not math.isfinite(number) or number < 0:
        return None
    return int(number) if number.is_integer() else number


def _time(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if not value or str(value).strip().lower() == "unknown":
        return None
    try:
        return datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def _ids(value: Any) -> list[str]:
    if value in (None, "", "none", "n/a", False):
        return []
    items = value if isinstance(value, list) else [value]
    return [str(i).strip() for i in items if str(i).strip() and str(i).strip().lower() not in ("none", "n/a")]


def ticket_row(pr: dict, block: dict) -> dict:
    findings = block.get("findings") if isinstance(block.get("findings"), dict) else {}
    cost = block.get("cost") if isinstance(block.get("cost"), dict) else {}
    dispatched, merged = _time(block.get("dispatched_at")), _time(pr.get("merged_at"))
    wall = None
    if dispatched and merged:
        if (dispatched.tzinfo is None) == (merged.tzinfo is None):
            wall = round((merged - dispatched).total_seconds() / 60)
            wall = wall if wall >= 0 else None
    interventions = _num(block.get("owner_interventions"))
    return {
        "pr": pr["number"],
        "ticket": str(block.get("ticket") or "?"),
        "milestone": str(block.get("milestone") or "unknown"),
        "engine_version": str(block.get("engine_version") or "unknown"),
        "rounds": _num(block.get("rounds")),
        "reds": _num(findings.get("red")),
        "fresh_start": block.get("fresh_start") is True,
        "human_lane": str(block.get("triage") or "").strip().lower().startswith("human"),
        "escaped_from": _ids(block.get("escaped_from")),
        "tokens": _num(cost.get("tokens")),
        "wall_minutes": wall,
        "owner_interventions": int(interventions) if interventions is not None else None,
    }


# ---------------------------------------------------------------- the numbers

def _mean(values: list[float]) -> float | None:
    return round(statistics.mean(values), 2) if values else None


def _median(values: list[float]) -> float | None:
    return round(statistics.median(values), 1) if values else None


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def summarise(rows: list[dict]) -> dict:
    """The run's numbers for one set of ticket rows."""
    n = len(rows)
    known = lambda key: [r[key] for r in rows if r[key] is not None]  # noqa: E731
    fixes = [r for r in rows if r["escaped_from"]]
    return {
        "tickets": n,
        "rounds": {"mean": _mean(known("rounds")), "median": _median(known("rounds")), "max": max(known("rounds"), default=None),
                   "covered": len(known("rounds"))},
        "reds": {"mean": _mean(known("reds")), "total": sum(known("reds")), "covered": len(known("reds"))},
        "fresh_builder_rate": _rate(sum(r["fresh_start"] for r in rows), n),
        "human_lane_rate": _rate(sum(r["human_lane"] for r in rows), n),
        "escaped_defects": len(fixes),
        "escaped_traced_here": sum(len(r.get("escapes", [])) for r in rows),
        "escaped_unattributed": sum(1 for r in fixes if any(t.lower() == "unknown" for t in r["escaped_from"])),
        "tokens": {"mean": _mean(known("tokens")), "total": sum(known("tokens")), "covered": len(known("tokens"))},
        "wall_minutes": {"median": _median(known("wall_minutes")), "covered": len(known("wall_minutes"))},
        "owner_interventions": {"total": sum(known("owner_interventions")), "covered": len(known("owner_interventions"))},
    }


def build_report(prs: list[dict], milestone: str | None = None) -> dict:
    rows, missing, unreadable = [], [], []
    for pr in prs:
        block = last_block(pr["texts"])
        if block is None:
            missing.append(pr["number"])
            continue
        try:
            data, bad = parse_block(block)
        except ValueError as exc:
            unreadable.append({"pr": pr["number"], "reason": str(exc)[:200]})
            continue
        row = ticket_row(pr, data)
        row["unreadable_fields"] = bad
        rows.append(row)

    escapes: dict[str, list] = {}
    for r in rows:
        for t in r["escaped_from"]:
            if t.lower() != "unknown":
                escapes.setdefault(t, []).append(r["ticket"])
    for r in rows:
        r["escapes"] = escapes.get(r["ticket"], [])

    # An escape is counted twice on purpose, from both ends: `escaped_defects` where the fix PR
    # merged (found here), `escaped_traced_here` against the ticket it slipped past. Both are
    # worked out before any milestone filter, so a later milestone's fix still marks this one.
    if milestone is not None:
        rows = [r for r in rows if r["milestone"] == milestone]
    milestones = sorted({r["milestone"] for r in rows})
    return {
        "milestone_filter": milestone,
        "run": summarise(rows),
        "milestones": {m: summarise([r for r in rows if r["milestone"] == m]) for m in milestones},
        "engine_versions": sorted({r["engine_version"] for r in rows}),
        "tickets": rows,
        "not_counted": {"no_summary": missing, "unreadable": unreadable},
    }


# ---------------------------------------------------------------- printing

def _fmt(value: Any, pct: bool = False) -> str:
    if value is None:
        return "–"
    if pct:
        return f"{value * 100:.0f}%"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _cov(part: dict, n: int) -> str:
    return "" if part["covered"] == n else f" ({part['covered']} of {n})"


def render(report: dict) -> str:
    run = report["run"]
    n = run["tickets"]
    lines = ["# Engine run report", ""]
    if report["milestone_filter"]:
        lines.append(f"Milestone: {report['milestone_filter']}")
    lines.append(f"Engine versions: {', '.join(report['engine_versions']) or '–'}")
    lines += ["", "| Metric | Value |", "|---|---|",
              f"| Merged tickets with a summary | {n} |",
              f"| Rounds per ticket (mean, median, max) | {_fmt(run['rounds']['mean'])}, {_fmt(run['rounds']['median'])}, {_fmt(run['rounds']['max'])}{_cov(run['rounds'], n)} |",
              f"| Reds per ticket | {_fmt(run['reds']['mean'])}{_cov(run['reds'], n)} |",
              f"| Fresh-builder rate | {_fmt(run['fresh_builder_rate'], True)} |",
              f"| Human-lane rate | {_fmt(run['human_lane_rate'], True)} |",
              f"| Escaped defects | {run['escaped_defects']}" + (f" ({run['escaped_unattributed']} not traced to a ticket)" if run["escaped_unattributed"] else "") + " |",
              f"| Tokens per ticket | {_fmt(run['tokens']['mean'])}{_cov(run['tokens'], n)} |",
              f"| Wall minutes per ticket (median) | {_fmt(run['wall_minutes']['median'])}{_cov(run['wall_minutes'], n)} |",
              f"| Owner interventions | {run['owner_interventions']['total']}{_cov(run['owner_interventions'], n)} |"]
    if len(report["milestones"]) > 1 or (report["milestones"] and not report["milestone_filter"]):
        lines += ["", "## By milestone", "",
                  "| Milestone | Tickets | Rounds | Reds | Fresh | Human lane | Escapes found here | Escapes from its tickets | Owner interventions |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for name, m in report["milestones"].items():
            lines.append(f"| {name} | {m['tickets']} | {_fmt(m['rounds']['mean'])} | {_fmt(m['reds']['mean'])} | "
                         f"{_fmt(m['fresh_builder_rate'], True)} | {_fmt(m['human_lane_rate'], True)} | "
                         f"{m['escaped_defects']} | {m['escaped_traced_here']} | {m['owner_interventions']['total']} |")
    if report["tickets"]:
        lines += ["", "## Tickets", "",
                  "| Ticket | PR | Rounds | Reds | Fresh | Lane | Escaped later | Fixes | Tokens | Wall min | Owner |",
                  "|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in report["tickets"]:
            lines.append(f"| {r['ticket']} | {r['pr']} | {_fmt(r['rounds'])} | {_fmt(r['reds'])} | "
                         f"{'yes' if r['fresh_start'] else 'no'} | {'human' if r['human_lane'] else 'auto'} | "
                         f"{', '.join(r['escapes']) or '–'} | {', '.join(r['escaped_from']) or '–'} | "
                         f"{_fmt(r['tokens'])} | {_fmt(r['wall_minutes'])} | {_fmt(r['owner_interventions'])} |")
    nc = report["not_counted"]
    if nc["no_summary"] or nc["unreadable"]:
        lines += ["", "## Not counted", ""]
        if nc["no_summary"]:
            lines.append(f"- No engine summary: PR {', '.join(str(p) for p in nc['no_summary'])}")
        for u in nc["unreadable"]:
            lines.append(f"- PR {u['pr']}: unreadable summary ({u['reason']})")
    partial = [r for r in report["tickets"] if r["unreadable_fields"]]
    if partial:
        lines += ["", "## Fields that could not be read", ""]
        lines += [f"- {r['ticket']} (PR {r['pr']}): {', '.join(r['unreadable_fields'])}" for r in partial]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None, fetch: Fetch = gh_fetch) -> int:
    ap = argparse.ArgumentParser(prog="engine-report.sh", description="Print a run's numbers from its PR summaries.")
    ap.add_argument("repo", nargs="?", help="owner/repo")
    ap.add_argument("branch", nargs="?", help="the feature branch the ticket PRs merged into")
    ap.add_argument("--from-dir", help="read saved PRs from this folder instead of GitHub")
    ap.add_argument("--milestone", help="only tickets whose summary names this milestone")
    ap.add_argument("--json", action="store_true", help="print JSON instead of the table")
    ap.add_argument("--trust", default="", help="comma-separated logins whose comments may carry the summary")
    args = ap.parse_args(argv)
    try:
        if args.from_dir:
            if args.repo or args.branch:
                ap.error("give either --from-dir or <owner/repo> <feature branch>, not both")
            prs = prs_from_dir(args.from_dir)
        else:
            if not (args.repo and args.branch) or not re.fullmatch(r"[\w.-]+/[\w.-]+", args.repo):
                ap.error("give <owner/repo> <feature branch>, or --from-dir DIR")
            trusted = frozenset(t.strip() for t in args.trust.split(",") if t.strip())
            prs = prs_from_github(args.repo, args.branch, fetch, trusted)
    except RuntimeError as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    report = build_report(prs, args.milestone)
    sys.stdout.write(json.dumps(report, indent=2, default=str) + "\n" if args.json else render(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
