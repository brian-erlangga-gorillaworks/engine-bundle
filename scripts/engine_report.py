#!/usr/bin/env python3
"""Read every engine summary on a feature branch and print the run's numbers.

  engine-report.sh <owner/repo> <feature branch> [--milestone NAME] [--json] [--trust login,login]
  engine-report.sh --from-dir DIR [--milestone NAME] [--json]

Reads the merged PRs whose base is the feature branch (REST, through `gh api`), takes the last
engine-summary block in each, from the PR body or a comment by the PR's author or a --trust
login (the same rule as the merge check), and prints:
  - per ticket: rounds, reds, fresh builder, lane, escapes, tokens, wall time, owner interventions
  - per milestone and for the whole run: the same, as rates and averages
  - what could not be counted: PRs with no summary or an unreadable one (with their merge time),
    keys missing from a summary, values that will not parse, and values left `unknown`
  - cost per PR, for every merged PR, summary or not: tokens (`cost.tokens`), wall time worked
    out from GitHub (below), their median and p90, the slowest 5 PRs and the phase that took the
    most of each, and one `Cost coverage:` line (says `below 90%` when tokens or wall time cover
    fewer than 90% of the merged PRs; the coordinator sends that to the owner as a note). Under
    --milestone, PRs with no milestone (no summary, or none named) stay in it, counted as
    `with no milestone`, so coverage is never overstated

Wall time per PR runs from the first dispatch (the summary's `dispatched_at`, when it is
earlier than the PR) or else the PR's opening, to its merge, in phases: before the PR (from the
coordinator's `dispatched_at`, the one phase an agent writes), draft (from GitHub's events: each `convert_to_draft`, or the opening of a
PR opened as draft, to the next `ready_for_review`, leaving out time it was closed), closed (each
`closed` to the next `reopened`) and ready to merge (the rest of its open time). A PR never in
draft has no draft phase; on a repo whose builders open drafts while building, the draft phase
holds their review rounds too. `cost.tokens` written `"unknown: <reason>"`, or a bare `unknown` from an
older engine version, counts as `unknown`; the merge check takes only the first.

When a PR has several blocks (the summary, then re-verify copies), later blocks win key by key,
but a `<placeholder>` copied from the template never replaces a value an earlier block filled.

--from-dir reads saved PRs instead: one JSON file each, {"number", "merged_at", "body",
"comments": [<text>, ...], optional "created_at" and "events" [{"event", "created_at"}] or "ready_at"}, or a .md file holding the PR body alone. The tests use it, and so
can a run on a platform without gh.

Metrics (the machine block fields in templates/briefs/REVIEW-SUMMARY.md):
  rounds per ticket          rounds
  reds per ticket            findings.red
  fresh-builder rate         fresh_start: true
  human-lane rate            triage starts with "human"
  escaped defects            merged fix PRs whose escaped_from names a ticket (or `unknown`), one
                             per fix PR; each ticket named is marked as having let it through
  tokens per ticket          cost.tokens, where the threads could read it
  wall time per ticket       dispatched_at to the PR's merge time, and the PR's own open-to-merge
                             time from GitHub (which no agent writes), split by lane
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
from engine_config import _strip_comment, load_yaml  # noqa: E402

Fetch = Callable[[str], Any]
BLOCK = re.compile(r"<!--\s*engine-summary(.*?)-->", re.S)


def gh_fetch(path: str) -> Any:
    res = subprocess.run(["gh", "api", path], capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"gh api {path}: {res.stderr.strip()[:300]}")
    try:
        return json.loads(res.stdout or "null")
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"gh api {path}: the answer is not JSON ({exc.msg})") from exc


def pages(fetch: Fetch, path: str) -> list:
    items, page = [], 1
    sep = "&" if "?" in path else "?"
    while True:
        batch = fetch(f"{path}{sep}per_page=100&page={page}") or []
        items.extend(batch)
        if len(batch) < 100:
            return items
        page += 1


RUN_KEYS = ("ticket", "engine_version", "milestone", "dispatched_at", "trust", "escaped_from", "owner_interventions",
            "rounds", "findings", "fresh_start", "cost", "triage")


def blocks(texts: list[str]) -> list[str]:
    return [b for text in texts for b in BLOCK.findall(text or "")]


def _placeholder(value: Any) -> bool:
    """A value still holding template text: `<Linear milestone name>`, or a list such as
    `[<merged ticket id, or unknown; empty when none>]`, which a comma splits in two. A lone
    comparison inside a real value, `human: rounds_over (6 > 4)`, is not one."""
    if isinstance(value, str):
        text = value.strip()
        return text.startswith("<") or text.endswith(">") or re.search(r"<[^<>]+>", text) is not None
    if isinstance(value, list):
        return any(_placeholder(v) for v in value)
    return False


def tokens_unknown(value: Any, reason: bool = False) -> bool:
    """`cost.tokens` stated unknown by the coordinator, `"unknown: <reason>"`, or (unless reason is
    set) a bare `unknown`, which engine versions before the reason rule wrote. The report counts both
    as `unknown`; the merge check takes only the reason form (a bare one may be a copy not yet summed)."""
    pattern = r"unknown:\s*\S.*" if reason else r"unknown(:\s*\S.*)?"
    return re.fullmatch(pattern, str(value).strip(), re.I | re.S) is not None and not _placeholder(value)


def _keys_ok(value: Any) -> bool:
    """False for a map that read wrongly: a key with no value, such as `{ red: 1, amber }`, or a
    number key, such as `{ tokens: 1,234 }` read as {tokens: 1, 234: None}."""
    if isinstance(value, dict):
        return all(isinstance(k, str) for k in value) and all(v not in (None, "") and _keys_ok(v) for v in value.values())
    if isinstance(value, list):
        return all(_keys_ok(v) for v in value)
    return True


def parse_block(block: str) -> tuple[dict, list[str]]:
    """Read the block one top-level key per line, so one bad value never loses the ticket.

    Plain values are taken as written, after a trailing ` # comment` (agents write
    `triage: human: high-risk`, which strict YAML rejects); inline maps and lists are parsed,
    and a key whose map or list will not parse cleanly is listed as unreadable instead.
    """
    data: dict[str, Any] = {}
    bad: list[str] = []
    for line in block.splitlines():
        m = re.match(r"^([A-Za-z_][\w-]*):[ \t]*(.*?)\s*$", _strip_comment(line))
        if not m:
            continue
        key, raw = m.group(1), m.group(2)
        if raw.startswith(("{", "[")):
            unquoted = re.sub(r"\"[^\"]*\"|'[^']*'", "", raw)
            balanced = all(unquoted.count(a) == unquoted.count(b) for a, b in ("{}", "[]"))
            if not balanced or not unquoted.rstrip().endswith(("}", "]")) or re.search(r"\d,\d{3}(?!\d)", unquoted) \
                    or re.search(r"[{,][^,{}\[\]]*:\s[^,{}\[\]]*:\s", unquoted):
                # unclosed, an unquoted thousands separator that would split the map, or an unquoted
                # `unknown: <reason>` that PyYAML rejects and the fallback loader would not: never guess
                bad.append(key)
                continue
            try:
                value = load_yaml(f"v: {raw}")["v"]
            except Exception:  # PyYAML's own error types, or the subset loader's ValueError
                value = None
            if value is None or not _keys_ok(value):
                bad.append(key)
            else:
                data[key] = value
            continue
        if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
            raw = raw[1:-1]
        low = raw.lower()
        data[key] = True if low == "true" else False if low == "false" else raw
    if not data:
        raise ValueError("the engine-summary block has no readable keys")
    return data, bad


def merge_blocks(parsed: list[tuple[dict, list[str]]]) -> tuple[dict, list[str]]:
    """Later blocks win key by key (and inside maps), except where a later value is a
    `<placeholder>` left from the template: a re-verify copy never erases the triage."""
    def over(base: Any, new: Any) -> Any:
        if _placeholder(new):
            return base if base is not None else new
        if isinstance(base, dict) and isinstance(new, dict):
            out = dict(base)
            for k, v in new.items():
                out[k] = over(base.get(k), v)
            return out
        return new
    data: dict[str, Any] = {}
    bad: set[str] = set()
    for block, unreadable in parsed:
        for k, v in block.items():
            data[k] = over(data.get(k), v)
            bad.discard(k)
        for k in unreadable:              # a later value that will not read makes the earlier one stale
            data.pop(k, None)
            bad.add(k)
    return data, sorted(bad)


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
        events = [{"event": e.get("event"), "created_at": e.get("created_at")}
                  for e in pages(fetch, f"repos/{repo}/issues/{pr['number']}/events") if e.get("event") in DRAFT_EVENTS]
        out.append({"number": pr["number"], "merged_at": pr.get("merged_at"), "created_at": pr.get("created_at"),
                    "events": events, "texts": [pr.get("body") or ""] + comments})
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
        out.append({"number": pr.get("number", name), "merged_at": pr.get("merged_at"), "created_at": pr.get("created_at"),
                    "events": pr.get("events") or ([{"event": "ready_for_review", "created_at": pr["ready_at"]}]
                                                   if pr.get("ready_at") else []), "texts": [pr.get("body") or ""] + [c if isinstance(c, str) else (c.get("body") or "")
                                                       for c in comments]})
    return out


# ---------------------------------------------------------------- one ticket

def _num(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return value if math.isfinite(value) and value >= 0 else None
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
    """Ticket ids from `escaped_from`: `[DEMO-2]`, or `[unknown]` for an escape QA could not
    trace. A bare id copied from the QA ticket's line (`DEMO-2`, `DEMO-2, DEMO-3`) reads the same.
    A plain `unknown` means nobody filled the field, so no escape; so do `[]`, `none`, a quoted
    "[]" and any `<placeholder>`."""
    if _placeholder(value) or value is None or isinstance(value, (bool, dict)):
        return []
    if not isinstance(value, list):
        text = str(value).strip()
        if text.lower() in ("unknown", "none", "n/a", "[]", ""):
            return []
        value = text.split(",")
    ids = [str(i).strip() for i in value]
    return [i for i in ids if i and i.lower() not in ("none", "n/a", "[]") and not _placeholder(i)]


def _minutes(start: datetime | None, end: datetime | None) -> int | None:
    if not start or not end or (start.tzinfo is None) != (end.tzinfo is None):
        return None
    minutes = round((end - start).total_seconds() / 60)
    return minutes if minutes >= 0 else None


def _label(value: Any) -> str:
    return "unknown" if value in (None, "") or _placeholder(value) else str(value)


def ticket_row(pr: dict, block: dict) -> dict:
    findings = block.get("findings") if isinstance(block.get("findings"), dict) else {}
    cost = block.get("cost") if isinstance(block.get("cost"), dict) else {}
    dispatched, merged = _time(block.get("dispatched_at")), _time(pr.get("merged_at"))
    wall = _minutes(dispatched, merged)
    interventions = _num(block.get("owner_interventions"))
    # A value that is there, is not `unknown` or a placeholder, and still did not read as a
    # number or time is listed, so a dropped figure is never silent.
    checks = {"rounds": (block.get("rounds"), _num), "owner_interventions": (block.get("owner_interventions"), _num),
              "findings.red": (findings.get("red"), _num), "cost.tokens": (cost.get("tokens"), _num),
              "dispatched_at": (block.get("dispatched_at"), _time)}
    garbled = [k for k, (v, read) in checks.items()
               if v not in (None, "") and not _placeholder(v) and str(v).strip().lower() != "unknown" and read(v) is None
               and not (k == "cost.tokens" and tokens_unknown(v))]
    if dispatched is not None and dispatched.tzinfo is None:
        garbled.append("dispatched_at")     # no time zone: wall time would be a guess
    for key in ("findings", "cost"):         # written in another shape, such as a block map
        if key in block and not isinstance(block[key], dict) and not _placeholder(block[key]) \
                and str(block[key]).strip().lower() != "unknown":
            garbled.append(key)
    fresh = block.get("fresh_start")
    if "fresh_start" in block and not isinstance(fresh, bool) and not _placeholder(fresh) \
            and str(fresh).strip().lower() != "unknown":
        garbled.append("fresh_start")      # `yes`, `no`: only true or false is read
    triage = str(block.get("triage") or "").strip().lower()
    lane = True if triage.startswith("human") else False if triage.startswith("auto") else None
    return {
        "garbled": garbled,
        "pr": pr["number"],
        "ticket": str(block.get("ticket") or "?"),
        "milestone": _label(block.get("milestone")),
        "engine_version": _label(block.get("engine_version")),
        "rounds": _num(block.get("rounds")),
        "reds": _num(findings.get("red")),
        "fresh_start": fresh if isinstance(fresh, bool) else None,
        "human_lane": lane,
        "escaped_from": _ids(block.get("escaped_from")),
        "trust": _label(block.get("trust")),
        "tokens": _num(cost.get("tokens")),
        "wall_minutes": wall,
        "pr_open_minutes": _minutes(_time(pr.get("created_at")), merged),
        "owner_interventions": int(interventions) if interventions is not None else None,
    }


DRAFT_EVENTS = ("convert_to_draft", "ready_for_review", "closed", "reopened")


def draft_minutes(opened: datetime | None, merged: datetime | None, events: list[dict]) -> int:
    """Minutes the PR sat open as a draft: each convert_to_draft (or an open as draft, seen as a
    ready_for_review with no convert_to_draft before it) to the next ready_for_review, leaving out
    time it was closed."""
    return open_minutes_by_state(opened, merged, events)[0]


def open_minutes_by_state(opened: datetime | None, merged: datetime | None, events: list[dict]) -> tuple[int, int]:
    """Draft minutes (as draft_minutes says) and closed minutes, from `closed` to the next `reopened`."""
    timed = sorted((t, e.get("event")) for e in events if (t := _time(e.get("created_at"))) and opened
                   and (t.tzinfo is None) == (opened.tzinfo is None))
    kinds = [k for _, k in timed if k in ("convert_to_draft", "ready_for_review")]
    draft, closed, since, total, shut = bool(kinds) and kinds[0] == "ready_for_review", False, opened, 0, 0
    for when, kind in timed + [(merged, "merged")] if merged else timed:
        if since and (closed or draft):
            if closed:
                shut += _minutes(since, when) or 0
            else:
                total += _minutes(since, when) or 0
        since = when
        if kind == "convert_to_draft":
            draft = True
        elif kind == "ready_for_review":
            draft = False
        elif kind in ("closed", "reopened"):
            closed = kind == "closed"
    return total, shut


def cost_row(pr: dict, block: dict) -> dict:
    """One merged PR's tokens and its wall time from GitHub's own times, split into phases."""
    raw = block["cost"].get("tokens") if isinstance(block.get("cost"), dict) else None
    tokens = _num(raw)
    if tokens is None and tokens_unknown(raw):
        tokens = "unknown"
    opened, merged = _time(pr.get("created_at")), _time(pr.get("merged_at"))
    draft, closed = open_minutes_by_state(opened, merged, pr.get("events") or [])
    dispatched = _time(block.get("dispatched_at"))
    early = dispatched is not None and opened is not None and (_minutes(dispatched, opened) or 0) > 0
    start = dispatched if early else opened
    open_minutes = _minutes(opened, merged)
    phases = {"before_pr": _minutes(start, opened) if early else None, "draft": draft or None,
              "ready_to_merge": None if open_minutes is None else max(open_minutes - draft - closed, 0),
              "closed": closed or None}
    phases = {k: v for k, v in phases.items() if v is not None}
    return {"pr": pr["number"], "ticket": str(block.get("ticket") or "–"), "milestone": _label(block.get("milestone")),
            "tokens": tokens, "wall_minutes": _minutes(start, merged), "phases": phases,
            "slowest_phase": max(phases, key=lambda k: phases[k]) if phases else None}


PHASES = {"before_pr": "before the PR", "draft": "draft", "ready_to_merge": "ready to merge", "closed": "closed"}


def _p90(values: list[float]) -> float | None:
    """Nearest rank: the value 90% of the PRs are at or under."""
    return sorted(values)[math.ceil(0.9 * len(values)) - 1] if values else None


def cost_summary(rows: list[dict], milestone: str | None = None) -> dict:
    n = len(rows)
    unplaced = sum(1 for r in rows if r["milestone"] == "unknown") if milestone not in (None, "unknown") else 0
    tokens = [r["tokens"] for r in rows if r["tokens"] not in (None, "unknown")]
    walls = [r["wall_minutes"] for r in rows if r["wall_minutes"] is not None]
    unknown = sum(1 for r in rows if r["tokens"] == "unknown")
    low = n and min(len(tokens), len(walls)) < 0.9 * n
    line = (f"Cost coverage: tokens on {len(tokens)} of {n} merged PRs ({unknown} unknown), "
            f"wall time on {len(walls)} of {n}" + (f", {unplaced} of them with no milestone" if unplaced else "")
            + (", below 90%" if low else ""))
    slowest = sorted((r for r in rows if r["wall_minutes"] is not None), key=lambda r: -r["wall_minutes"])[:5]
    return {"prs": n, "no_milestone": unplaced, "tokens_covered": len(tokens), "tokens_unknown": unknown, "wall_covered": len(walls),
            "below_90": bool(low), "line": line,
            "tokens": {"median": _median(tokens), "p90": _p90(tokens)},
            "wall_minutes": {"median": _median(walls), "p90": _p90(walls)},
            "slowest": [{"pr": r["pr"], "ticket": r["ticket"], "wall_minutes": r["wall_minutes"],
                         "phase": r["slowest_phase"], "phase_minutes": r["phases"].get(r["slowest_phase"])} for r in slowest],
            "per_pr": rows}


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
        "fresh_builder_rate": _rate(sum(r["fresh_start"] for r in rows if r["fresh_start"] is not None), len(known("fresh_start"))),
        "fresh_builder_covered": len(known("fresh_start")),
        "human_lane_rate": _rate(sum(r["human_lane"] for r in rows if r["human_lane"] is not None), len(known("human_lane"))),
        "human_lane_covered": len(known("human_lane")),
        "escaped_defects": len(fixes),     # one per fix PR, which is one QA ticket, however many tickets it names
        "escaped_traced_here": sum(len(r.get("escapes", [])) for r in rows),
        "escaped_unattributed": sum(1 for r in fixes if any(t.lower() == "unknown" for t in r["escaped_from"])),
        "tokens": {"mean": _mean(known("tokens")), "total": sum(known("tokens")), "covered": len(known("tokens"))},
        "wall_minutes": {"median": _median(known("wall_minutes")), "covered": len(known("wall_minutes"))},
        "pr_open_minutes": {
            "median": _median(known("pr_open_minutes")), "covered": len(known("pr_open_minutes")),
            "auto_median": _median([r["pr_open_minutes"] for r in rows if r["human_lane"] is False and r["pr_open_minutes"] is not None]),
            "human_median": _median([r["pr_open_minutes"] for r in rows if r["human_lane"] is True and r["pr_open_minutes"] is not None]),
        },
        "owner_interventions": {"total": sum(known("owner_interventions")), "covered": len(known("owner_interventions"))},
    }


def build_report(prs: list[dict], milestone: str | None = None) -> dict:
    rows, missing, unreadable, costs = [], [], [], []
    for pr in prs:
        found = blocks(pr["texts"])
        if not found:
            missing.append({"pr": pr["number"], "merged_at": pr.get("merged_at")})
            costs.append(cost_row(pr, {}))
            continue
        parsed, reasons = [], []
        for block in found:
            try:
                parsed.append(parse_block(block))
            except ValueError as exc:
                reasons.append(str(exc)[:200])
        if not parsed:
            unreadable.append({"pr": pr["number"], "merged_at": pr.get("merged_at"), "reason": reasons[-1]})
            costs.append(cost_row(pr, {}))
            continue
        data, bad = merge_blocks(parsed)
        costs.append(cost_row(pr, data))
        row = ticket_row(pr, data)
        row["merged_at"] = pr.get("merged_at")
        row["unreadable_fields"] = bad + row.pop("garbled")
        row["missing_keys"] = [k for k in RUN_KEYS if k not in bad and (k not in data or _placeholder(data[k]))]
        for parent, child in (("findings", "red"), ("cost", "tokens")):
            if isinstance(data.get(parent), dict) and (child not in data[parent] or _placeholder(data[parent][child])):
                row["missing_keys"].append(f"{parent}.{child}")
        row["unknown_fields"] = [k for k in RUN_KEYS if str(data.get(k, "")).strip().lower() == "unknown"]
        if isinstance(data.get("cost"), dict) and tokens_unknown(data["cost"].get("tokens", "")):
            row["unknown_fields"].append("cost.tokens")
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
    # Under --milestone, tickets that name no milestone cannot be placed: list them, so the
    # auditor sees what the filtered figures leave out.
    unplaced = []
    if milestone is not None:
        unplaced = [{"ticket": r["ticket"], "pr": r["pr"], "merged_at": r["merged_at"]}
                    for r in rows if r["milestone"] == "unknown" and milestone != "unknown"]
        rows = [r for r in rows if r["milestone"] == milestone]
        costs = [c for c in costs if c["milestone"] in (milestone, "unknown")]   # kept: may belong here

    def by(key: str) -> dict:
        return {v: summarise([r for r in rows if r[key] == v]) for v in sorted({r[key] for r in rows})}
    return {
        "milestone_filter": milestone,
        "run": summarise(rows),
        "milestones": by("milestone"),
        "engine_versions": sorted({r["engine_version"] for r in rows}),
        # Numbers from different engine versions, or from a `new` and a `proven` trust level
        # (which moves the human lane on its own), are shown apart as well as together.
        "by_engine_version": by("engine_version"),
        "by_trust": by("trust"),
        "tickets": rows,
        "cost": cost_summary(costs, milestone),
        "not_counted": {"no_summary": missing, "unreadable": unreadable, "no_milestone": unplaced},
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


def _yes(value: bool | None, yes: str, no: str) -> str:
    return "–" if value is None else yes if value else no


def _total(part: dict) -> str:
    return str(part["total"]) if part["covered"] else "–"


def _cov(part: dict, n: int) -> str:
    return "" if part["covered"] == n else f" ({part['covered']} of {n})"


def render(report: dict) -> str:
    run = report["run"]
    n = run["tickets"]
    lines = ["# Engine run report", ""]
    if report["milestone_filter"]:
        lines.append(f"Milestone: {report['milestone_filter']}")
    lines.append(f"Engine versions: {', '.join(report['engine_versions']) or '–'}")
    cost = report["cost"]
    lines.append(cost["line"])
    lines += ["", "| Metric | Value |", "|---|---|",
              f"| Merged tickets with a summary | {n} |",
              f"| Rounds per ticket (mean, median, max) | {_fmt(run['rounds']['mean'])}, {_fmt(run['rounds']['median'])}, {_fmt(run['rounds']['max'])}{_cov(run['rounds'], n)} |",
              f"| Reds per ticket | {_fmt(run['reds']['mean'])}{_cov(run['reds'], n)} |",
              f"| Fresh-builder rate | {_fmt(run['fresh_builder_rate'], True)}{_cov({'covered': run['fresh_builder_covered']}, n)} |",
              f"| Human-lane rate | {_fmt(run['human_lane_rate'], True)}{_cov({'covered': run['human_lane_covered']}, n)} |",
              f"| Escaped defects | {run['escaped_defects']}" + (f" ({run['escaped_unattributed']} not traced to a ticket)" if run["escaped_unattributed"] else "") + " |",
              f"| Tokens per ticket | {_fmt(run['tokens']['mean'])}{_cov(run['tokens'], n)} |",
              f"| Wall minutes per ticket, dispatch to merge (median) | {_fmt(run['wall_minutes']['median'])}{_cov(run['wall_minutes'], n)} |",
              f"| PR open to merge, minutes (median: all, auto lane, human lane) | {_fmt(run['pr_open_minutes']['median'])}, "
              f"{_fmt(run['pr_open_minutes']['auto_median'])}, {_fmt(run['pr_open_minutes']['human_median'])}{_cov(run['pr_open_minutes'], n)} |",
              f"| Owner interventions | {_total(run['owner_interventions'])}{_cov(run['owner_interventions'], n)} |"]
    if len(report["milestones"]) > 1 or (report["milestones"] and not report["milestone_filter"]):
        lines += ["", "## By milestone", "",
                  "| Milestone | Tickets | Rounds | Reds | Fresh | Human lane | Escapes found here | Escapes from its tickets | Owner interventions |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for name, m in report["milestones"].items():
            lines.append(f"| {name} | {m['tickets']} | {_fmt(m['rounds']['mean'])} | {_fmt(m['reds']['mean'])} | "
                         f"{_fmt(m['fresh_builder_rate'], True)} | {_fmt(m['human_lane_rate'], True)} | "
                         f"{m['escaped_defects']} | {m['escaped_traced_here']} | "
                         f"{_total(m['owner_interventions'])}{_cov(m['owner_interventions'], m['tickets'])} |")
    for title, key in (("By engine version", "by_engine_version"), ("By trust level", "by_trust")):
        if len(report[key]) > 1:
            lines += ["", f"## {title}", "", "| Value | Tickets | Rounds | Reds | Fresh | Human lane | Escapes found here |",
                      "|---|---|---|---|---|---|---|"]
            for name, m in report[key].items():
                lines.append(f"| {name} | {m['tickets']} | {_fmt(m['rounds']['mean'])} | {_fmt(m['reds']['mean'])} | "
                             f"{_fmt(m['fresh_builder_rate'], True)} | {_fmt(m['human_lane_rate'], True)} | {m['escaped_defects']} |")
    if report["tickets"]:
        lines += ["", "## Tickets", "",
                  "| Ticket | PR | Rounds | Reds | Fresh | Lane | Escaped later | Fixes | Tokens | Wall min | Owner |",
                  "|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in report["tickets"]:
            lines.append(f"| {r['ticket']} | {r['pr']} | {_fmt(r['rounds'])} | {_fmt(r['reds'])} | "
                         f"{_yes(r['fresh_start'], 'yes', 'no')} | {_yes(r['human_lane'], 'human', 'auto')} | "
                         f"{', '.join(r['escapes']) or '–'} | {', '.join(r['escaped_from']) or '–'} | "
                         f"{_fmt(r['tokens'])} | {_fmt(r['wall_minutes'])} | {_fmt(r['owner_interventions'])} |")
    if cost["per_pr"]:
        lines += ["", "## Cost per PR", "", "| | Median | p90 |", "|---|---|---|",
                  f"| Tokens | {_fmt(cost['tokens']['median'])} | {_fmt(cost['tokens']['p90'])} |",
                  f"| Wall minutes | {_fmt(cost['wall_minutes']['median'])} | {_fmt(cost['wall_minutes']['p90'])} |",
                  "", "Slowest PRs: " + "; ".join(f"PR {s['pr']} ({s['ticket']}) {s['wall_minutes']} min, most in "
                                                  f"{PHASES.get(s['phase'], '–')} ({_fmt(s['phase_minutes'])})"
                                                  for s in cost["slowest"]) if cost["slowest"] else "Slowest PRs: –",
                  "", "| PR | Ticket | Tokens | Wall min | Before PR | Draft | Ready to merge | Closed |", "|---|---|---|---|---|---|---|---|"]
        lines += [f"| {c['pr']} | {c['ticket']} | {_fmt(c['tokens'])} | {_fmt(c['wall_minutes'])} | "
                  + " | ".join(_fmt(c["phases"].get(k)) for k in PHASES) + " |"
                  for c in cost["per_pr"]]
    nc = report["not_counted"]
    if nc["no_milestone"]:
        lines += ["", "## Not in this milestone's figures (no milestone named)", ""]
        lines += [f"- {u['ticket']} (PR {u['pr']}, merged {u['merged_at'] or 'at an unknown time'})" for u in nc["no_milestone"]]
    if nc["no_summary"] or nc["unreadable"]:
        lines += ["", "## Not counted", ""]
        for p in nc["no_summary"]:
            lines.append(f"- PR {p['pr']} (merged {p['merged_at'] or 'at an unknown time'}): no engine summary")
        for u in nc["unreadable"]:
            lines.append(f"- PR {u['pr']} (merged {u['merged_at'] or 'at an unknown time'}): unreadable summary ({u['reason']})")
    missing_keys = [r for r in report["tickets"] if r["missing_keys"]]
    if missing_keys:
        lines += ["", "## Missing keys", ""]
        lines += [f"- {r['ticket']} (PR {r['pr']}, engine {r['engine_version']}, merged {r['merged_at'] or 'at an unknown time'}): "
                  f"{', '.join(r['missing_keys'])}" for r in missing_keys]
    unknown = [r for r in report["tickets"] if r["unknown_fields"]]
    if unknown:
        lines += ["", "## Left unknown", ""]
        lines += [f"- {r['ticket']} (PR {r['pr']}): {', '.join(r['unknown_fields'])}" for r in unknown]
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
