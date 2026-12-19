"""Structured review history. Only independent reviewer output can authorize publication."""
from __future__ import annotations

import hashlib
from pathlib import Path

MARKER = "<!-- gwstack-verification-summary -->"
COLORS = {"red": "🔴", "yellow": "🟡", "blue": "🔵"}
# Owner's rule (18 Dec): red and yellow hold a change; blue findings are reported and become follow-ups.
BLOCKING = ("red", "yellow")
FIELDS = (*COLORS, "resolved")
ARRAY = {"type": "array", "items": {"type": "string"}}
PROMPT = """
Review the full diff. List every open finding once in red (blockers), yellow (required fixes),
or blue (nitpicks and follow-ups, including pre-existing ones). Use short actionable phrases.
For each prior finding you independently confirmed fixed or disproved, put its exact ID and a
short reason in resolved, e.g. 'B1: duplicate column removed'. Carry anything still open into
the corresponding color. No deferrals or unexamined findings count as resolved. Use changes
when red or yellow has any finding. Blue findings do not hold the change: list them (carry open
ones forward) and they become follow-ups. Clean requires red and yellow empty, every prior red or
yellow finding resolved (earlier blue findings may be resolved, repeated or left out; open
ones are carried forward for you), and adequate test
evidence for this exact change. If proof is missing, return blocked.
Keep each item under 220 characters. Summarize the decisive check in one short sentence.
"""


def schema(base):
    return {**base, "properties": {**base["properties"], **dict.fromkeys(FIELDS, ARRAY)},
            "required": [*base["required"], *FIELDS]}


def key(branch):
    return hashlib.sha256(branch.encode()).hexdigest()


def inbox(repo):
    import subprocess
    root = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "--path-format=absolute",
                                    "--git-common-dir"], text=True).strip()
    return Path(root) / "gwstack-requests"


def issues(row):
    return {f"{name[0].upper()}{i}": item for name in COLORS
            for i, item in enumerate(row.get(name, []), 1)}


def blocking(row):
    return {k: v for k, v in issues(row).items() if k[0] in {c[0].upper() for c in BLOCKING}}


def previous(history):
    return next((issues(row) for row in reversed(history) if row.get("verdict") != "blocked"), {})


def valid(row, prior):
    if not isinstance(row, dict) or any(
        not isinstance(row.get(k), list) or any(not isinstance(s, str) or not s.strip()
                                               or len(s) > 220 for s in row[k]) for k in FIELDS
    ):
        return False
    resolved = [s.partition(":")[0] for s in row["resolved"]]
    if (len(set(resolved)) != len(resolved) or not set(resolved) <= prior.keys()
            or any(not s.partition(":")[2].strip() for s in row["resolved"])):
        return False
    # A reviewer cannot silently drop an earlier red or yellow finding: each is resolved or still listed.
    # Earlier blue findings need no wording match; the gate carries open ones forward (carry_blue).
    held = {k: v for k, v in prior.items() if k[0] in {c[0].upper() for c in BLOCKING}}
    accounted = all(k in resolved or v in issues(row).values() for k, v in held.items())
    if row.get("verdict") == "clean":
        return (not blocking(row) and set(held) <= set(resolved) and accounted and row.get("risk") in ("low", "risky")
                and isinstance(row.get("summary"), str) and bool(row["summary"].strip()))
    if row.get("verdict") == "changes":
        return bool(blocking(row)) and accounted
    return False


def carry_blue(row, prior):
    """Keep earlier follow-ups the reviewer neither resolved nor repeated, so none silently vanish."""
    resolved = {s.partition(":")[0] for s in row.get("resolved", [])}
    listed = set(issues(row).values())
    row["blue"] = [*row.get("blue", []), *(v for k, v in prior.items()
                                            if k.startswith("B") and k not in resolved and v not in listed)]
    return row


def approved(history, branch, head, stage):
    if not history:
        return False
    last = history[-1]
    if not (last.get("stage") == stage and last.get("branch") == branch and last.get("head") == head
            and valid(last, previous(history[:-1]))):
        return False
    return last.get("verdict") == "clean" or accepted(last)


def accepted(row):
    """Owner's rule (19 Dec): after the rescue rounds, a change with no red finding left publishes and its
    yellow findings become follow-ups. Only the gate sets followups_ok, never a reviewer."""
    return (row.get("verdict") == "changes" and row.get("followups_ok") is True and not row.get("red")
            and bool(row.get("yellow")))


def one_line(value):
    return " ".join(value.split()).replace("|", "&#124;").replace("<", "&lt;").replace("@", "@\u200b")


def render(history, head, ci, status):
    lines = [MARKER, "## Verification", "", f"**{status}** · `{head[:9]}` · CI {ci}"]
    completed = [r for r in history if r.get("verdict") != "blocked"]
    if completed:
        lines += ["", "| Round | Commit | 🔴 | 🟡 | 🔵 | Findings and fixes |",
                  "|:--|:--|--:|--:|--:|:--|"]
        for i, row in enumerate(completed, 1):
            counts = " | ".join(str(len(row[k])) for k in COLORS)
            notes = []
            if row.get("resolved"):
                notes.append("Resolved " + " · ".join(map(one_line, row["resolved"])))
            for k, symbol in COLORS.items():
                if row[k]:
                    notes.append(symbol + " " + " · ".join(one_line(x) for x in row[k]))
            if not notes or row.get("note"):
                notes.append(one_line(row.get("note") or row["summary"])[:240])
            desc = "<br>".join(notes)
            label = f"{i} · {row['stage']}"
            if row.get("source"):
                label = f"[{label}]({row['source']})"
            lines.append(f"| {label} | `{row['head'][:9]}` | {counts} | {desc} |")
    if history and history[-1].get("verdict") == "blocked":
        lines += ["", "Review incomplete · " + one_line(history[-1]["summary"])[:200]]
    if completed:
        lines += ["", "🔴 Blockers · 🟡 Required fixes · 🔵 Follow-ups"]
    return "\n".join(lines)


def sync(api, remote, number, body):
    """Only edit our own marked summary, never a builder's or a third party's comment."""
    comments = api(remote, f"issues/{number}/comments?per_page=100")
    if len(comments) >= 100:
        raise ValueError("Incomplete comment list")
    matches = [c for c in comments if (c.get("body") or "").startswith(MARKER)]
    if matches and matches[0].get("author_association") in ("NONE", "FIRST_TIMER", "FIRST_TIME_CONTRIBUTOR"):
        raise ValueError("Unexpected summary author")
    if len(matches) > 1:
        raise ValueError("Multiple verification summaries")
    if not matches:
        api(remote, f"issues/{number}/comments", "POST", {"body": body})
    elif matches[0]["body"].strip() != body.strip():
        api(remote, f"issues/comments/{int(matches[0]['id'])}", "PATCH", {"body": body})
