#!/usr/bin/env python3
"""The run's ledger: are the slots full, is the plan growing, are drafts going stale.

  engine-ledger.sh --issues <issues.json> [--state <state.md>] [--prs <prs.json> [--branch NAME]]
                   [--branches <heads.json>] [--plan-gate ISO] [--slots-only]
                   [--accept-growth MILESTONE ...] [--now ISO] [--json] [--explain-pickup]
                   [--run <run.yaml>] [--config FILE]

Read-only. The coordinator runs it with --slots-only on every heartbeat wake, saving only the
unclaimed `agent-ready` issues (a few lines); and in full, with every issue's status fields and
the open PRs, once a day for the batched message and at each checkpoint
(skills/coordinator-playbook section 3). It acts on every finding before anything else.

<issues.json> is every issue of the run's Linear project as the Linear connector returns it
(all pages joined into one list, or one object holding `issues` or `nodes`, and no `hasNextPage: true`), saved to a scratch
file outside the repo. Save only the fields below, never the descriptions, where the connector
lets you choose: a whole project's ticket text costs more than everything this script saves.
With --plan-gate (the UTC time of the owner's plan-gate yes, from DECISIONS.md; a date alone is refused) a ticket created
after it counts as added, so no description is needed; without it only an `Origin:` line in a
saved description says so. Canceled and duplicate issues are left out of every count. Read per issue: `identifier` (or `id`), `status` (or `state` with `name`
and `type`, or `statusType`), `labels`, `assignee`, `projectMilestone` (or `milestone`),
`createdAt`, `parentId` (or `parent`), `priority`, `blockedBy` (ids or issues, where the connector gives it), and `description` when saved. Nothing else, and nothing from it is printed but ids and counts.
<state.md> is the Linear state document (`templates/briefs/STATE.md`): its `In flight` table
says which tickets are moving: a row with a builder or verifier, no `waiting:` in its next-step
cell, and no ready PR on its branch (a draft into another branch, such as an intake draft, counts as
ready; a ready PR whose next step names a CI-fix, merge-in or Continue builder still moves); its
`Free slots:` line explains an empty slot, and its `**Phase:**` line says what may start:
in `build` (or with no Phase line) every ready ticket; in `checkpoint <milestone>` only that
milestone's (QA fixes); in a plan or adoption gate nothing, so a free slot is no finding there.
The working count is one thread per moving ticket, the one its next-step cell names first
(`builder fixes verifier F-1` is the builder's step), and two only when the cell opens with both
(`builder and verifier pair on F-2`). Slots are not checked while the coordinator is rolling over (`**Active coordinator:**` says so)
or while `## Paused for handoff` lists tickets. A draft whose branch is in `In flight` (an
adopted PR under review) is never stale.
<prs.json> is the open PRs as `gh api --paginate 'repos/<owner>/<repo>/pulls?state=open&per_page=100'`
writes them, pages back to back or as one list of pages (`--slurp`) (`number`, `draft`, `created_at`,
`head.ref`, `base.ref`). A run over several repos joins each repo's open PRs into the one file. Only PRs into the run's
feature branch are checked: --branch, else the primary `repos[].feature_branch` in --run. PRs into
any other branch (main, another person's work, `intake.target_branch`) are never the run's to judge.
Each open PR's `updated_at` is also a sign of life for its ticket (stale-claim, below).
<heads.json> (optional) is ticket branch head commit times, one object per branch back to back as
`gh api repos/<owner>/<repo>/branches/<branch>` writes them (`name`, `commit.commit.committer.date`),
or one object `{"<branch>": "<ISO time>"}`: a push is then a sign of life too. An error body (a
branch not pushed yet), an object with no name or commit, and a time with no timezone are skipped and named.

Findings (each one line, `<kind>: <detail>. Fix: <what to do>`):
  idle-slots     a slot is free while tickets can start (claimed ones marked `waiting: slot` and
                 adopted rows no thread has picked up, then unclaimed `agent-ready` ones), and no
                 current `Free slots:` line explains it: its count must be today's free count,
                 and its reason shared files, a contract ticket, or `nothing dispatchable:`
                 naming every ticket that could start and why
                 Each ticket the Free slots line or an open `blockedBy` gives a reason for is
                 named with it (`shares files with T-1`, `blocker T-9 open`)
  over-slots     more tickets moving than `flow.max_parallel_tickets`
  override-below-team  run.yaml's overrides set `flow.max_parallel_tickets` below the team
                 config's, and no line of the DECISIONS.md beside it names the key and is the
                 owner's own entry (starts `- <date>, owner:` or says `by owner`; a line that
                 puts it to the owner is not one): the owner's reason
  thin-queue     fewer dispatchable tickets (`agent-ready`, unclaimed, no reason against them
                 from the Free slots line or a blocker) than the free slots, or than
                 `flow.ready_queue_min` (unset: `flow.max_parallel_tickets`), while open tickets
                 in scope that could be made ready (no open blocker, not `agent-blocked`) lack
                 `agent-ready` (full run only: a heartbeat saves none)
  growth-over    a milestone's tickets added after the plan gate (an `Origin:` line) pass
                 `cut.growth_ask` of its planned ones, or a milestone holds only added tickets;
                 --accept-growth <milestone>=<count> once the owner has accepted that many
                 (DECISIONS.md), and it is flagged again when more are added
  stale-draft    a draft PR into the feature branch open longer than `flow.stale_draft_hours`
                 (0: not checked). An engine draft is marked ready the wake its review is
                 clean, and in-flight branches are skipped, so a draft there is a
                 leftover: it goes to the owner, who decides; the coordinator never marks it
                 ready or closes it on the ledger's word
  stale-claim    a moving `In flight` ticket that no live thread holds: its `Workers` rows all
                 ended (State `ended`, or a number in Tokens) or it has none, or its builder rows
                 all ended while only a verifier is live (Role column): a verifier parked between
                 rounds does no work, so the builder is dead; it ends with the claim. A ticket with
                 no builder row (a reproduce-only verifier) is judged by its verifier. It holds no slot:
                 it is counted neither as moving nor against `idle-slots`, and is named first
                 among the tickets waiting (a CI-fix, merge-in or Continue builder restarts on its
                 open PR, so a `waiting: slot` row naming one with an open PR is queued; any other
                 `waiting: slot` row with an open PR is not). A builder row ended with Tokens `unknown` (no end
                 line) adds one to the ticket's stall count (skills/review-loop-runner 4c)
  silent-claim   a moving ticket with a live thread but no sign of life for over
                 `flow.stall_minutes` (0: off): no Workers report, dispatch (`Dispatch lines` At),
                 open PR update or branch push since. Only a report: a builder sends the
                 coordinator nothing between dispatch and its PR line, so silence is not death.
                 It still holds its slot; the stall check asks the thread once and ends it only
                 if it stays silent. Silence is per live thread (the builders, not a parked
                 verifier; ended rows never count), and the finding names the silent one. Times are ISO-8601 with `Z` or an offset; one without is
                 ignored and named. Both run in --slots-only; with no `## Workers` table neither does
Skipped checks are named (`slots: not checked, no --state`). A note is not a finding: a team
config still at the old default of 4 slots, with no owner's reason in DECISIONS.md, gets one; the
coordinator relays a note like an owner finding: one row, once, in the next batched message.

--explain-pickup reports the existing ranked queue, recorded holds and planner fold candidates.
File fences, contract serialization and independent verifier availability still need preflight.
A later wake can change the queue. The capture time is when the ledger evaluates the
saved inputs. Include --run to bind the trace to its declared feature, repo and branch.

Last line, always:
  engine-ledger: <done>/<total> done (<pct>%), moving <m>/<max>, working <t>, ready <r>, waiting <w>; planned <p>, added <a> (+<pct>%); <n> finding(s)

Exit 0 with no finding, 1 with any, 2 on bad input. Team config: --config, else the one beside
--run, else .engine/config.yaml in the current folder (as scripts/engine-ready-check.sh).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine_config import load_merged, read  # noqa: E402

DONE_TYPES = {"completed", "canceled", "cancelled"}
DONE_NAMES = {"done", "canceled", "cancelled", "duplicate", "merged", "closed"}
CANCELED_TYPES = {"canceled", "cancelled"}
CANCELED_NAMES = {"canceled", "cancelled", "duplicate"}             # cut from the plan: in no count
OPEN_TYPES = {"backlog", "unstarted", "triage"}
STARTED_NAMES = {"in progress", "in review", "started", "review", "blocked"}   # read only when Linear gives no status type
ACCEPTED_FREE = ("shares files", "draining for", "changes a contract", "runs alone")
# The forms of the one `Free slots:` line under `In flight` (the idle-slots Fix prints them).
FREE_FORMS = ("`Free slots: <n>, every ready ticket shares files with <ticket ids>`",
              "`Free slots: <n>, nothing dispatchable: <ticket> <why>, ...` (every ready ticket named)",
              "`Free slots: <n>, draining for <ticket>, which changes a contract`",
              "`Free slots: <n>, <ticket> changes a contract and runs alone`",
              "`Free slots: none` (every slot full)")
ISO = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?")
ENDED = re.compile(r"^\W*(ended|done|stopped|stalled|closed|dead)\b", re.I)
COUNT = re.compile(r"^\d[\d,._]*\s*[km]?$", re.I)
REWORK = re.compile(r"\b(ci[- ]fix|merge[- ]in|continue)\b")       # next-step words for a builder back on an open PR
ORIGIN = re.compile(r"^\s*(?:\*\*)?Origin:(?:\*\*)?\s*(\S.*)$", re.M)
INTAKE = re.compile(r"^\s*Intake:", re.M)
ROOT = re.compile(r"^\s*(?:\*\*)?Type:(?:\*\*)?\s*root\b", re.M | re.I)
ID = re.compile(r"\b[A-Za-z][A-Za-z0-9]*-\d+\b")
BOTH = re.compile(r"\W*(?:[\w-]+\s+)?(builder|verifier)s?\s*(?:and|&|\+)\s*(?:the\s+)?(?:[\w-]+\s+)?(?!\1)(builder|verifier)")
ACTOR = re.compile(r"\b(builder|verifier)")
# The owner's own entry in DECISIONS.md (templates/engine/run/DECISIONS.md): `- <date>, owner: "..."` or
# `..., by owner, because ...`; a line that puts something to the owner is not their entry.
OWNER = re.compile(r"^\s*[-*]?\s*\d{4}-\d{2}-\d{2}(?:[T ]\d{1,2}:\d{2}(?::\d{2})?Z?)?\s*,\s*owner\s*:|\bby (?:the )?owner\b", re.I)
OWNER_LINE = "a line naming flow.max_parallel_tickets that starts `- <date>, owner:` or says `by owner`"
OLD_DEFAULT = 4                                                      # flow.max_parallel_tickets before 10


def _name(v) -> str:
    if isinstance(v, dict):
        return str(v.get("name") or v.get("displayName") or v.get("title") or "")
    return "" if v is None else str(v)


def _labels(v) -> list[str]:
    if isinstance(v, dict):
        v = v.get("nodes") or []
    if not isinstance(v, list):
        return []
    return [_name(x).strip().lower() for x in v if _name(x).strip()]


def _priority(v) -> int:
    """Linear priority as a sort key: 1 urgent .. 4 low first, 0 (none) last."""
    if isinstance(v, dict):
        v = v.get("value", v.get("priority"))
    try:
        n = int(v)
    except (TypeError, ValueError):
        return 9
    return n if n > 0 else 9


def normalise(raw: dict) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("each issue must be an object")
    ident = str(raw.get("identifier") or raw.get("id") or "").strip()
    if not ident:
        raise ValueError("an issue has no identifier")
    state = raw.get("state")
    status = _name(raw.get("status") if raw.get("status") is not None else state).strip().lower()
    stype = str(raw.get("statusType") or (state.get("type") if isinstance(state, dict) else "") or "").strip().lower()
    milestone = _name(raw.get("projectMilestone") if raw.get("projectMilestone") is not None else raw.get("milestone")).strip()
    desc = str(raw.get("description") or "")
    origin = ORIGIN.search(desc)
    done = stype in DONE_TYPES or status in DONE_NAMES
    canceled = stype in CANCELED_TYPES or status in CANCELED_NAMES
    return {
        "id": ident,
        "status": status,
        "type": stype,
        "done": done,
        "canceled": canceled,
        "open": not done and (stype in OPEN_TYPES if stype else status not in STARTED_NAMES),
        "labels": _labels(raw.get("labels")),
        "assigned": bool(_name(raw.get("assignee")) or raw.get("assigneeId")),
        "milestone": milestone,
        "origin": origin.group(1).strip() if origin else "",
        "intake": bool(INTAKE.search(desc)),
        "has_description": "description" in raw,
        "created": str(raw.get("createdAt") or raw.get("created_at") or ""),
        "parent": (str(raw["parent"].get("identifier") or raw["parent"].get("id") or "") if isinstance(raw.get("parent"), dict)
                   else str(raw.get("parentId") or raw.get("parent") or "")),
        "uuid": str(raw.get("id") or ""),
        "priority": _priority(raw.get("priority")),
        "root": bool(ROOT.search(desc)),
        "blocked_by": [str(b.get("identifier") or b.get("id") or "") if isinstance(b, dict) else str(b)
                       for b in (raw.get("blockedBy") or [])],
    }


def json_pages(text: str, path: str) -> list:
    """One JSON list, or several back to back as `gh api --paginate` writes them, joined."""
    out, dec, i = [], json.JSONDecoder(), 0
    while True:
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text):
            break
        page, i = dec.raw_decode(text, i)
        if not isinstance(page, list):
            raise ValueError(f"{path}: expected a list of PRs")
        for item in page:                                # --slurp writes a list of pages
            if isinstance(item, list):
                out.extend(item)
            elif isinstance(item, dict):
                out.append(item)
            else:
                raise ValueError(f"{path}: expected PR objects")
    return out


def load_issues(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, dict):
        info = data.get("pageInfo") if isinstance(data.get("pageInfo"), dict) else data
        if info.get("hasNextPage"):
            raise ValueError(f"{path}: only one page of issues; fetch every page (pass the cursor) and join them")
        data = data.get("issues", data.get("nodes"))
        if isinstance(data, dict):
            if isinstance(data.get("pageInfo"), dict) and data["pageInfo"].get("hasNextPage"):
                raise ValueError(f"{path}: only one page of issues; fetch every page (pass the cursor) and join them")
            data = data.get("nodes")
    if not isinstance(data, list):
        raise ValueError(f"{path}: expected a list of issues, or an object with `issues` or `nodes`")
    return [normalise(x) for x in data]


def in_flight(text: str) -> tuple[list[dict], str | None]:
    """The In flight rows and the Free slots line's reason."""
    rows, free, inside, header = [], None, False, None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("#"):
            inside = s.lstrip("#").strip().lower().startswith("in flight")
            header = None
            continue
        if not inside:
            continue
        if s.lower().startswith("free slots:"):
            if "<" not in s:                             # the template's guidance line is no reason
                free = s.split(":", 1)[1].strip()
            continue
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if header is None:
            header = cells
            continue
        if all(set(c) <= set("-: ") for c in cells):
            continue
        found = ID.search(cells[0])                      # plain, `code`, or a [T-1](link) mention
        if not found or "<" in cells[0]:
            continue
        def cell(name: str) -> str:
            col = next((k for k, h in enumerate(header) if h.strip().lower() == name), None)
            return cells[col] if col is not None and col < len(cells) else ""
        rows.append({
            "ticket": found.group(0),
            "next": cells[-1].lower(),
            "threads": bool(cell("builder").strip("` -") or cell("verifier").strip("` -")),
            "branches": branch_names(cell("branch")),
        })
    return rows, free


def reasons(line: str, queue: list[str], by_id: dict) -> dict[str, str]:
    """Why each queued ticket can't start, where the Free slots line or an open blocker says."""
    out, low = {}, line.lower()
    for i in queue:
        open_b = [b for b in (by_id.get(i) or {}).get("blocked_by", []) if b in by_id and not by_id[b]["done"]]
        if open_b:
            out[i] = f"blocker {', '.join(open_b)} open"
    body = re.sub(r"^\s*\d+\s*,\s*", "", line)                  # the free count
    if "every ready ticket shares files" in low or "draining for" in low:
        return {i: out.get(i, body.strip().replace("every ready ticket ", "")) for i in queue}
    body = re.sub(r"(?i)^nothing dispatchable\s*:\s*", "", body)
    # A clause (split on `,` or `;`) that starts with a queued id and says something opens its reason;
    # every other clause, prose or a trailing id list, carries on the reason before it
    # (`DEMO-2 waits on the PO, who has the spec, and DEMO-3`).
    upper, last, parts = {q.upper(): q for q in queue}, None, re.split(r"([,;])", body)
    for k in range(0, len(parts), 2):
        clause = parts[k]
        m = re.match(r"\s*([A-Za-z][A-Za-z0-9]*-\d+)\b\s*(\S.*)$", clause)
        if m and m.group(1).upper() in upper:
            last = upper[m.group(1).upper()] if upper[m.group(1).upper()] not in out else None
            if last:
                out[last] = m.group(2)
        elif last:
            out[last] += parts[k - 1] + clause
    return {i: r.strip(" .") for i, r in out.items()}


def branch_names(cell: str) -> set[str]:
    """Branch names in a cell: plain, `code`, or a [name](url) link (also the ref after /tree/)."""
    names = set()
    for text, url in re.findall(r"\[([^\]]*)\]\(([^)]*)\)", cell):
        names.add(text.strip("` "))
        if "/tree/" in url:
            names.add(url.split("/tree/", 1)[1].strip("/"))
    rest = re.sub(r"\[[^\]]*\]\([^)]*\)", " ", cell)
    names.update(b.strip("` ") for b in re.split(r"[\s,]+", rest) if b.strip("` "))
    names.discard("")
    return names


def table(text: str, section: str) -> list[dict] | None:
    """A section's table rows as {lower-cased header: cell}, or None with no such section."""
    rows, inside, header, seen = [], False, None, False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("#"):
            inside = s.lstrip("#").strip().lower().startswith(section)
            seen = seen or inside
            header = None
            continue
        if not inside or not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if header is None:
            header = [h.lower() for h in cells]
        elif not all(set(c) <= set("-: ") for c in cells):
            rows.append(dict(zip(header, cells)))
    return rows if seen else None


def times_in(*cells: str, naive: list | None = None) -> list[datetime]:
    """Every time with a timezone in the cells; one without is skipped and added to `naive`."""
    out = []
    for cell in cells:
        for t in ISO.findall(cell or ""):
            if not re.search(r"(Z|[+-]\d{2}:?\d{2})$", t):
                if naive is not None:
                    naive.append(t)
                continue
            try:
                out.append(parse_time(t.replace(" ", "T")))
            except ValueError:
                pass
    return out


def branch_heads(text: str, path: str, skipped: list | None = None) -> dict[str, datetime]:
    """Branch head commit times: `gh api .../branches/<name>` objects back to back, or {name: time}.
    An error body (a branch not pushed yet: `{"message": "Branch not found", ...}`), an object with
    no name or commit, and a time with no timezone are skipped and named in `skipped`."""
    out, dec, i, items, skip = {}, json.JSONDecoder(), 0, [], []
    while True:
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text):
            break
        value, i = dec.raw_decode(text, i)
        items.extend(value if isinstance(value, list) else [value])
    for item in items:
        if not isinstance(item, dict):
            raise ValueError(f"{path}: expected branch objects")
        if "message" in item or "name" in item or "commit" in item:
            if "message" in item or not item.get("name") or not isinstance(item.get("commit"), dict):
                skip.append(f"{item.get('name') or 'an entry'} ({item.get('message') or 'no name or commit'})")
                continue
            c = item["commit"].get("commit") or {}
            when = (c.get("committer") or {}).get("date") or (c.get("author") or {}).get("date")
            pairs = [(item["name"], when)] if when else []
        else:
            pairs = list(item.items())
        for name, when in pairs:
            if not re.search(r"(Z|[+-]\d{2}:?\d{2})$", str(when)):
                skip.append(f"{name} (no timezone in {when})")
                continue
            try:
                out[str(name)] = parse_time(str(when))
            except ValueError:
                skip.append(f"{name} (bad time {when})")
    if skip and skipped is not None:
        skipped.append(f"branch heads: skipped {', '.join(skip)} in {path}")
    return out


def explained(reason: str, free: int, queue: list[str]) -> bool:
    """A Free slots line explains the empty slots only if it is current: its count is today's
    free count, and a `nothing dispatchable` line names every ticket that could start."""
    m = re.match(r"\s*(\d+)\b", reason)
    if not m or int(m.group(1)) != free:
        return False
    if "nothing dispatchable" in reason:
        return set(ID.findall(reason.upper())) >= {q.upper() for q in queue}
    return any(k in reason for k in ACCEPTED_FREE)


def paused(text: str) -> str:
    """Why this coordinator must not dispatch: a rollover or a pause in progress, else ''."""
    m = re.search(r"^\*\*Active coordinator:\*\*\s*(.+?)\s*$", text, re.M)
    if m and "rolling over" in m.group(1).lower():
        return "the coordinator is rolling over"
    sec = re.search(r"^##\s+Paused for handoff\s*$(.*?)(?=^##\s|\Z)", text, re.M | re.S | re.I)
    if sec and re.search(r"^\s*[-*]\s+\S+-\d+", sec.group(1), re.M):
        return "the run is paused for handoff"
    return ""


def phase_of(text: str) -> str:
    m = re.search(r"^\*\*Phase:\*\*\s*(.+?)\s*$", text, re.M)
    if not m or m.group(1).startswith("<"):
        return ""
    return m.group(1).strip().lower()


def parse_time(s: str) -> datetime:
    t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


PICKUP_PREFLIGHT = [
    "Confirm the plan/adoption gate, current readiness, and complete dependency evidence in Linear.",
    "Verify current path fences against all claimed work and proposed peers; serialize contract changes.",
    "Keep a separate independent verifier for each dispatched ticket.",
]


def pickup_candidate(ident: str, rank: int, claimed: set[str],
                     why_not: dict[str, str], by_id: dict[str, dict]) -> dict:
    ticket = by_id.get(ident)
    dependencies = ticket["blocked_by"] if ticket else []
    open_blockers = [key for key in dependencies if key in by_id and not by_id[key]["done"]]
    unknown_blockers = [key for key in dependencies if key not in by_id]
    reason = why_not.get(ident)
    return {
        "id": ident, "rank": rank,
        "basis": "claimed" if ident in claimed else "ready-label",
        "status": "recorded-hold" if reason else "needs-preflight",
        "recordedReason": reason,
        "openBlockers": open_blockers, "unverifiedBlockers": unknown_blockers,
    }


def ledger(issues: list[dict], cfg: dict, state: str | None, prs: list | None,
           accepted: dict[str, int], now: datetime, branch: str | None = None,
           plan_gate: datetime | None = None, slots_only: bool = False,
           team_slots: int | None = None, recorded: bool = False,
           heads: dict[str, datetime] | None = None, team_profile: str = "full",
           via_profile: bool = False, explain_pickup: bool = False) -> dict:
    flow = cfg.get("flow") or {}
    cut = cfg.get("cut") or {}
    labels = (cfg.get("issues") or {}).get("labels") or {}
    ready_label = str(labels.get("ready") or "agent-ready").lower()
    follow_label = str(labels.get("follow_up") or "follow-up").lower()
    blocked_label = str(labels.get("blocked") or "agent-blocked").lower()
    slots = int(flow.get("max_parallel_tickets") or 10)
    qmin = flow.get("ready_queue_min")
    qmin = slots if qmin in (None, "") else int(qmin)
    growth_ask = float(cut.get("growth_ask") if cut.get("growth_ask") is not None else 0.25)
    stall = float(flow.get("stall_minutes") if flow.get("stall_minutes") is not None else 45)
    stale_hours = float(flow.get("stale_draft_hours") if flow.get("stale_draft_hours") is not None else 24)

    # A run's tickets all sit in a milestone (no milestone, no dispatch); the root issue, intake
    # tickets and the follow-up lists do not, so they stay out of every count without descriptions.
    work = [i for i in issues if i["milestone"] and not i["root"] and not i["intake"]
            and follow_label not in i["labels"] and not i["canceled"]]
    findings, skipped, notes = [], [], []
    done = sum(1 for i in work if i["done"])

    # Slots
    moving = waiting = working = 0
    by_role = {"builder": 0, "verifier": 0}                            # who works, from each next-step cell
    rows: list[dict] = []
    branches: set[str] = set()
    # A ready PR ends a ticket's slot. A draft into the feature branch is an engine draft opened
    # while building: it keeps the slot until it is ready or waiting. A draft into another branch
    # (an intake draft, into intake.target_branch) ends it, as does any draft when no feature branch is known.
    # Only the primary repo's feature branch is known here: in a multi-repo run, a draft into another
    # repo's differently named feature branch frees its slot early.
    ready_heads = {str(pr["head"].get("ref") or "") for pr in (prs or [])
                   if isinstance(pr, dict) and isinstance(pr.get("head"), dict)
                   and not (pr.get("draft") and branch
                            and str((pr.get("base") if isinstance(pr.get("base"), dict) else {}).get("ref") or "") == branch)}
    life: dict[str, list[datetime]] = {}                 # branch -> open PR update and head push times
    for pr in prs or []:
        if isinstance(pr, dict) and isinstance(pr.get("head"), dict):
            life.setdefault(str(pr["head"].get("ref") or ""), []).extend(times_in(str(pr.get("updated_at") or "")))
    for name, when in (heads or {}).items():
        life.setdefault(name, []).append(when)
    stale: list[str] = []
    pickup = {"status": "state-unavailable", "phase": None, "freeSlots": None,
              "scope": None, "capturedAt": now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
              "runHold": None,
              "ranked": [], "waiting": [], "foldCandidates": [], "preflight": PICKUP_PREFLIGHT.copy()}
    if state is None:
        skipped.append("slots: not checked, no --state")
    else:
        rows, free_line = in_flight(state)
        phase = phase_of(state)
        stop = paused(state)
        claimed = {r["ticket"] for r in rows}
        by_id = {i["id"]: i for i in issues}
        for r in rows:
            branches |= r["branches"]
            # A slot is held from dispatch until the PR is ready (a draft opened while building keeps it), and again while a CI-fix, merge-in or
            # Continue builder works on it (skills/coordinator-playbook section 3). A row with no
            # thread yet (an adopted row at round 0) holds none.
            pr_open = bool(r["branches"] & ready_heads) and not REWORK.search(r["next"])
            merged = bool((by_id.get(r["ticket"]) or {}).get("done"))
            r["moving"] = "waiting:" not in r["next"] and r["threads"] and not pr_open and not merged
        workers = table(state, "workers")
        dispatched = table(state, "dispatch lines") or []
        untimed, naive_for = [], []
        for r in rows if workers is not None else []:
            if not r["moving"]:
                continue
            mine = [w for w in workers if (m := ID.search(w.get("ticket", ""))) and m.group(0) == r["ticket"]]
            live = [w for w in mine if not ENDED.match(w.get("state", "")) and not COUNT.match(w.get("tokens", ""))]
            # Before the PR opens, the builder does the work and its verifier parks beside it between rounds:
            # a ticket with builder rows is judged by them alone, so a parked verifier keeps no dead builder's
            # slot. On an open PR a short CI-fix, merge-in or Continue builder pushes and ends, then the
            # verifier re-verifies: that is live work, judged by its silence (skills/review-loop-runner).
            # A reproduce-only verifier (no builder row) is judged by itself.
            built = [w for w in mine if "builder" in w.get("role", "").lower()]
            rework_on_pr = bool(r["branches"] & ready_heads) and bool(REWORK.search(r["next"]))
            judged = [w for w in live if w in built] if built and not rework_on_pr else live
            parked = [w for w in live if w not in judged]
            if not judged:
                r["moving"] = False
                stale.append(r["ticket"])
                rework = REWORK.search(r["next"]) if r["branches"] & ready_heads else None   # an engine draft in its rounds restarts as a pair
                # The rework builder ended with a count (its push is done) and the verifier died: only the re-verify
                # is left. Rows stay until triage, so the PR's first builder is still there. Re-verify only when the
                # evidence is unambiguous: one timed builder dispatch line per builder row, oldest first, the last
                # one sent after the PR opened, and every builder row ended with a count. Unsure: a new builder.
                opened = [t for pr in prs or [] if isinstance(pr, dict) and isinstance(pr.get("head"), dict)
                          and pr["head"].get("ref") in r["branches"] and pr["head"].get("ref") in ready_heads for t in times_in(str(pr.get("created_at") or ""))]
                sent = [times_in(" ".join(d.values())) for d in dispatched
                        if (m := ID.search(next(iter(d.values()), ""))) and m.group(0) == r["ticket"]
                        and "builder" in d.get("role", "").lower()]
                after = [i for i, ts in enumerate(sent) if opened and ts and max(ts) > min(opened)]
                reverify = bool(rework and all(sent) and len(sent) == len(built) < len(mine)
                                and after and after[-1] == len(sent) - 1
                                and all(max(a) <= min(b) for a, b in zip(sent, sent[1:]))
                                and all(COUNT.match(w.get("tokens", "")) for w in built))
                again = ("restarts later as a re-verify on its open PR, not a new pair, " if reverify
                         else f"restarts later as a new {rework.group(0)} builder on its open PR, not a new pair, "
                         if rework else "restarts later as a new pair ")
                why = ("(every builder row ended; a parked verifier holds no slot)" if parked
                       else "(every row ended)" if mine else "(no row)")
                findings.append(f"stale-claim: {r['ticket']} is marked moving but holds no slot: no live thread in Workers "
                                + why + ". Fix: mark its row `waiting: slot, "
                                + (f"re-verify after {rework.group(0)}, " if reverify
                                   else f"{rework.group(0)} builder, " if rework else "")
                                + "stale claim since <time>` with a one-line comment on the ticket, "
                                + ("end its parked verifier, " if parked else "") + "and fill the slot now; it "
                                + again + "with every count carried over: never reset them or close its PR. "
                                "A builder row ended with Tokens `unknown` adds one to its stall count (skills/review-loop-runner 4c). "
                                "A thread that stopped on usage or credits: tell the owner in your next batched message, since credits are theirs to fix")
                continue
            # Silence per live thread: its own Workers times, its role's dispatch times, and the branch's
            # PR updates and pushes. Ended rows and a parked verifier's reports are no sign of its life.
            silent, bare = [], []
            for w in judged:
                role = w.get("role", "").lower().strip()
                naive: list[str] = []
                seen = times_in(" ".join(w.values()),
                                *(" ".join(d.values()) for d in dispatched
                                  if (m := ID.search(next(iter(d.values()), ""))) and m.group(0) == r["ticket"]
                                  and (not role or not d.get("role") or d["role"].lower().strip() == role)),
                                naive=naive)
                if naive and r["ticket"] not in naive_for:
                    naive_for.append(r["ticket"])
                for b in r["branches"]:
                    seen += life.get(b, [])
                if not seen:
                    bare.append(w)
                if seen and stall > 0 and (now - max(seen)).total_seconds() > stall * 60:
                    silent.append((w, max(seen)))
            if bare and len(bare) == len(judged):
                untimed.append(r["ticket"])
            else:                       # one live row with no time beside a timed one is named on its own
                untimed += [f"{r['ticket']} ({w.get('role', '').strip() or 'thread'} "
                            f"{w.get('title', '').strip() or '(untitled)'})" for w in bare]
            for w, last in silent:
                who = f"its {w.get('role', '').strip() or 'thread'} {w.get('title', '').strip() or '(untitled)'}"
                findings.append(f"silent-claim: {r['ticket']} has had no sign of life for "
                                f"{int((now - last).total_seconds() // 60)} min, over flow.stall_minutes {int(stall)} "
                                "(no Workers report, dispatch, open PR update or push since). Fix: it still holds its slot; "
                                f"run the stall check on {who}, silent since {last.strftime('%Y-%m-%dT%H:%MZ')}: ask it once"
                                + (" (a parked verifier is not asked)" if parked else "")
                                + ", and end it only if it stays silent")
        if workers is None and any(r["moving"] for r in rows):
            skipped.append("stale claims: not checked, no Workers table")
        if untimed:
            skipped.append(f"stale claims: silence not checked for {', '.join(untimed)}, no time in their Workers or Dispatch lines rows")
        if naive_for:
            skipped.append(f"stale claims: times with no timezone ignored for {', '.join(naive_for)} (write them in UTC with Z)")
        moving = sum(1 for r in rows if r["moving"])
        # One thread works per moving ticket: the role its next-step cell names first (none named: the
        # builder, as before a PR); two only when the cell opens with both (`builder and verifier ...`).
        for r in (r for r in rows if r["moving"]):
            both, lead = BOTH.match(r["next"]), ACTOR.search(r["next"])
            for role in both.group(1, 2) if both else [lead.group(1) if lead else "builder"]:
                by_role[role] += 1
        working = sum(by_role.values())
        waiting = sum(1 for r in rows if "waiting:" in r["next"])
        if prs is None:
            skipped.append("slots: rows with an open PR counted as moving, no --prs")
        checkpoint = phase[len("checkpoint"):].strip() if phase.startswith("checkpoint") else None

        def in_scope(ident: str) -> bool:
            if checkpoint is None or (slots_only and ident not in by_id):    # a heartbeat saves only unclaimed issues
                return True
            return (by_id.get(ident) or {}).get("milestone", "").lower() == checkpoint
        # Claimed tickets waiting for a slot start before any unclaimed ticket (skills/engine-handoff
        # D5), and so does an adopted row no thread has picked up yet (outside the adoption phase).
        first = stale + [r["ticket"] for r in rows if in_scope(r["ticket"]) and not (by_id.get(r["ticket"]) or {}).get("done")
                 and (not (r["branches"] & ready_heads)             # one ticket, one PR: never a second pair (an engine draft in its rounds gets one that reuses it), but
                      or ("waiting: slot" in r["next"] and REWORK.search(r["next"])))  # a stale CI-fix, merge-in or Continue builder restarts on it
                 and ("waiting: slot" in r["next"] or ("waiting:" not in r["next"] and not r["threads"]
                                                       and phase not in ("adopt", "adoption gate")))]
        rest = [i for i in work if ready_label in i["labels"] and i["open"]
                and not i["assigned"] and i["id"] not in claimed and in_scope(i["id"])]
        queue = first + [i["id"] for i in sorted(rest, key=lambda i: i["priority"])]
        free = max(0, slots - moving)
        if moving > slots and prs is None:
            skipped.append(f"over-slots: not checked, {moving} rows look moving but open PRs are unknown (no --prs)")
        elif moving > slots:
            findings.append(f"over-slots: {moving} tickets moving, flow.max_parallel_tickets is {slots}. "
                            "Fix: start nothing new until one finishes")
        reason = (free_line or "").lower()
        why_not = reasons(free_line or "", queue, by_id)
        if stop:
            skipped.append(f"idle slots: not checked, {stop}")
        elif phase and phase != "build" and checkpoint is None:
            skipped.append(f"idle slots: not checked, phase is {phase}")
        elif free and queue and not explained(reason, free, queue):
            shown = ", ".join(q + (f" ({why_not[q]})" if q in why_not else "") for q in queue[:6]) + (f" and {len(queue) - 6} more" if len(queue) > 6 else "")
            why = f" (the Free slots line says: {free_line})" if free_line else " (no Free slots line)"
            findings.append(f"idle-slots: {free} of {slots} slots free while {len(queue)} dispatchable tickets wait: "
                            f"{shown}{why}. Fix: start them now, claimed ones waiting for a slot first, then by Linear priority, "
                            "skipping any that share files with a claimed ticket; or write the one Free slots line under In flight "
                            "that names them, in one of these forms: " + ", ".join(FREE_FORMS))
        # Tickets held back on purpose (an open blocker, agent-blocked; follow-up lists are never in
        # `work`) are not waiting for a fold.
        backlog = [i["id"] for i in sorted(work, key=lambda i: i["priority"]) if i["open"] and not i["assigned"]
                   and ready_label not in i["labels"] and blocked_label not in i["labels"]
                   and not any(b in by_id and not by_id[b]["done"] for b in i["blocked_by"])
                   and i["id"] not in claimed and in_scope(i["id"])]
        ready_now = [q for q in queue if q not in why_not]
        if explain_pickup and table(state, "in flight") is not None:
            if stop:
                pickup_status = "paused"
            elif phase and phase != "build" and checkpoint is None:
                pickup_status = "phase-held"
            elif prs is None:
                pickup_status = "pull-requests-unavailable"
            elif not free:
                pickup_status = "slots-full"
            else:
                pickup_status = "needs-preflight"
            pickup.update(
                status=pickup_status, phase=phase or None, freeSlots=free,
                runHold=stop or None,
                ranked=[pickup_candidate(q, rank, claimed, why_not, by_id) for rank, q in enumerate(queue, 1)],
                waiting=[{"id": r["ticket"], "recordedReason": r["next"]} for r in rows if "waiting:" in r["next"]],
                foldCandidates=backlog,
            )
        if backlog and not stop and (not phase or phase == "build" or checkpoint is not None) \
                and (len(ready_now) < free or len(ready_now) < qmin):
            findings.append(f"thin-queue: {len(ready_now)} dispatchable tickets for {free} free slots, want {max(free, qmin)} "
                            f"(the free slots, at least flow.ready_queue_min {qmin}); {len(backlog)} open tickets lack agent-ready: "
                            f"{', '.join(backlog[:6])}{f' and {len(backlog) - 6} more' if len(backlog) > 6 else ''}. "
                            "Fix: have the planner fold and ready-check the next ones now, files disjoint from the claimed "
                            "tickets where the plan allows; list the parts only the owner or a PO can give in the next batched message")
    if team_slots is not None and slots < team_slots and not recorded:
        findings.append(f"override-below-team: run.yaml sets flow.max_parallel_tickets to {slots}, below the team config's "
                        f"{team_slots}{' (profile ' + str(cfg.get('profile')) + ' in run.yaml; an owner line naming that profile also counts)' if via_profile else ''}. Fix: raise it in run.yaml, or record the owner's reason in DECISIONS.md: {OWNER_LINE}")
    if team_slots == OLD_DEFAULT and not recorded and team_profile == "full":
        notes.append(f"note: the team config sets flow.max_parallel_tickets to {OLD_DEFAULT}, the old default "
                     f"(now 10). Fix: put it to the owner once, in the next batched message: raise it by PR to .engine/config.yaml "
                     f"(CHANGELOG, v1.12.0), or record their reason in DECISIONS.md: {OWNER_LINE}")
    ready_count = sum(1 for i in work if ready_label in i["labels"] and i["open"] and not i["assigned"])

    # Plan growth per milestone
    per: dict[str, dict] = {}
    if slots_only:
        skipped.append("growth and drafts: not checked, --slots-only")
    # A split closes its parent (Canceled) and its parts take the parent's place in the plan, so a
    # part of a Canceled parent counts as planned, not added (skills/ticket-fold step 4).
    canceled_ids = {k for i in issues if i["canceled"] for k in (i["id"], i["uuid"]) if k}
    for i in ([] if slots_only else work):
        if not i["milestone"]:
            continue
        m = per.setdefault(i["milestone"], {"planned": 0, "added": 0, "origins": {}})
        late = False
        if plan_gate and i["created"]:
            try:
                late = parse_time(i["created"]) > plan_gate
            except ValueError:
                late = False
        words = i["origin"].split()
        split_of = words[1] if len(words) > 1 and words[0].lower() == "split" else i["parent"]
        split_part = bool(split_of) and split_of in canceled_ids
        if (i["origin"] or late) and not split_part:
            m["added"] += 1
            kind = i["origin"].split()[0].lower() if i["origin"] else "unknown"
            m["origins"][kind] = m["origins"].get(kind, 0) + 1
        else:
            m["planned"] += 1
    for name, m in sorted(per.items()):
        if not m["added"] or (name in accepted and m["added"] <= accepted[name]):
            continue
        if name in accepted:
            findings.append(f"growth-over: milestone {name} has {m['added']} added tickets, past the {accepted[name]} the owner "
                            "accepted. Fix: add nothing more to it but what its checkpoint needs (QA findings, audit gaps), Gate 10 correct "
                            "tickets and a harness fix that blocks merges, and put the new ones to the owner")
            continue
        if not m["planned"]:
            findings.append(f"growth-over: milestone {name} holds only tickets added after the plan gate ({m['added']}). "
                            "Fix: put it to the owner (accept, cut or move); once they decide, pass --accept-growth <milestone>=<count> for it")
            continue
        if m["added"] > growth_ask * m["planned"]:
            by = ", ".join(f"{k} {v}" for k, v in sorted(m["origins"].items(), key=lambda kv: -kv[1]))
            findings.append(f"growth-over: milestone {name} planned {m['planned']}, added {m['added']} "
                            f"(+{round(100 * m['added'] / m['planned'])}%, ask at {round(100 * growth_ask)}%), by origin: {by}. "
                            "Fix: add nothing more to it but what its checkpoint needs (QA findings, audit gaps), Gate 10 correct tickets "
                            "and a harness fix that blocks merges, and put it to the owner "
                            "(cut, accept or move); once they decide, pass --accept-growth <milestone>=<count> for it")
    if issues and not slots_only and not plan_gate and not any(i["has_description"] for i in issues):
        skipped.append("growth: not checked, no --plan-gate and no issue has a description")
        findings = [f for f in findings if not f.startswith("growth-over")]
    planned = sum(m["planned"] for m in per.values())
    added = sum(m["added"] for m in per.values())

    # Stale drafts
    if slots_only:
        pass
    elif prs is None:
        skipped.append("drafts: not checked, no --prs")
    elif stale_hours <= 0:
        skipped.append("drafts: not checked, flow.stale_draft_hours is 0")
    elif not branch:
        skipped.append("drafts: not checked, no feature branch (--branch, or repos[].feature_branch in --run)")
    elif state is not None and phase_of(state) in ("adopt", "adoption gate"):
        skipped.append("drafts: not checked during adoption (adopted drafts are marked ready when their review starts)")
    else:
        for pr in prs:
            if not isinstance(pr, dict) or not pr.get("draft") or not pr.get("created_at"):
                continue
            base = pr.get("base") if isinstance(pr.get("base"), dict) else {}
            if str(base.get("ref") or "") != branch:
                continue
            head = pr.get("head") if isinstance(pr.get("head"), dict) else {}
            if str(head.get("ref") or "") in branches:          # an adopted draft under review (skills/adopt-project 4)
                continue
            try:
                age = (now - parse_time(pr["created_at"])).total_seconds() / 3600
            except ValueError:
                continue
            if age > stale_hours:
                ref = str(head.get("ref") or "")
                findings.append(f"stale-draft: PR #{pr.get('number')} ({ref or 'no branch'}) into {branch} has been a draft "
                                f"for {int(age)} h, over {int(stale_hours)}. Fix: put it in the next batched message with your "
                                "pick; the owner decides, never mark it ready or close it yourself")

    total = len(work)
    summary = (f"engine-ledger: {done}/{total} done ({round(100 * done / total) if total else 0}%), "
               f"moving {moving}/{slots}, working {working}, ready {ready_count}, waiting {waiting}; "
               f"planned {planned}, added {added} (+{round(100 * added / planned) if planned else 0}%); "
               f"{len(findings)} finding{'s' if len(findings) != 1 else ''}")
    result = {"findings": findings, "skipped": skipped, "notes": notes, "summary": summary, "done": done, "total": total,
              "moving": moving, "working": working, "working_by_role": by_role, "slots": slots, "ready": ready_count, "waiting": waiting,
              "planned": planned, "added": added, "milestones": per}
    if explain_pickup:
        result["pickup"] = pickup
    return result


def primary_repository(data: dict) -> dict | None:
    repos = data.get("repos") if isinstance(data, dict) else None
    if not isinstance(repos, list):
        return None
    rows = [r for r in repos if isinstance(r, dict) and r.get("feature_branch")]
    return next((r for r in rows if r.get("primary")), rows[0] if len(rows) == 1 else None)


def run_branch(run: str | None) -> str | None:
    """The primary repo's feature branch from run.yaml, if there is one."""
    primary = primary_repository(read(run) or {}) if run else None
    return str(primary["feature_branch"]) if primary else None


def pickup_scope(run: str, branch: str | None, state: str | None, pickup: dict) -> None:
    """Bind published pickup evidence to the declared run and its saved state heading."""
    data = read(run) or {}
    feature = data.get("feature") if isinstance(data, dict) else None
    slug = feature.get("slug") if isinstance(feature, dict) else None
    primary = primary_repository(data)
    url = (primary or {}).get("url") or ""
    repo = re.fullmatch(r"https://[A-Za-z0-9.-]+/([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+)/?", str(url))
    if not isinstance(slug, str) or not re.fullmatch(r"[A-Za-z0-9][0-9A-Za-z_-]*", slug) or not repo or not primary:
        return
    declared_branch = str(primary["feature_branch"])
    heading = re.search(r"(?m)^# Engine state:[ \t]*([^\r\n]+)", state or "")
    if (branch and branch != declared_branch) or (heading and heading[1].strip() != slug):
        pickup.update(status="scope-mismatch", freeSlots=None, ranked=[], waiting=[], foldCandidates=[],
                      runHold="Saved state or branch does not match the run manifest.")
    elif state is not None and not heading:
        pickup.update(status="scope-unverified", freeSlots=None,
                      runHold="Saved state has no Engine run heading.")
    else:
        pickup["scope"] = {"feature": slug, "repo": repo[1].removesuffix(".git"), "branch": declared_branch}


def resolve_config(args) -> str:
    if args.run and not os.path.isfile(args.run):
        raise OSError(f"--run {args.run}: no such file")
    config = args.config
    if config is None and args.run:
        config = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(args.run)))), "config.yaml")
        if not os.path.isfile(config):
            raise OSError(f"no team config at {config}; pass --config")
    if config is None:
        config = ".engine/config.yaml"
        if not os.path.isfile(config):
            raise OSError("no .engine/config.yaml here: run from the product repo root, or pass --run or --config")
    elif not os.path.isfile(config):
        raise OSError(f"--config {config}: no such file")
    return config


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="engine-ledger.sh", description=__doc__.splitlines()[0])
    ap.add_argument("--issues", required=True)
    ap.add_argument("--state")
    ap.add_argument("--prs")
    ap.add_argument("--branch")
    ap.add_argument("--branches")
    ap.add_argument("--plan-gate")
    ap.add_argument("--slots-only", action="store_true")
    ap.add_argument("--accept-growth", action="append", default=[])
    ap.add_argument("--now")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--explain-pickup", action="store_true",
                    help="include the ledger's ranked queue and its evidence limits")
    ap.add_argument("--run")
    ap.add_argument("--config")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code == 0 else 2
    try:
        config = resolve_config(args)
        cfg = load_merged(config, args.run)
        issues = load_issues(args.issues)
        state = None
        if args.state:
            with open(args.state, encoding="utf-8") as fh:
                state = fh.read()
        prs = None
        if args.prs:
            with open(args.prs, encoding="utf-8") as fh:
                prs = json_pages(fh.read(), args.prs)
        heads, heads_skipped = None, []
        if args.branches:
            with open(args.branches, encoding="utf-8") as fh:
                heads = branch_heads(fh.read(), args.branches, heads_skipped)
        now = parse_time(args.now) if args.now else datetime.now(timezone.utc)
        accepted = {}
        for item in args.accept_growth:
            name, sep, count = item.rpartition("=")
            if not sep or not name or not count.isdigit():
                raise ValueError(f"--accept-growth {item}: expected <milestone>=<added count the owner accepted>")
            accepted[name] = int(count)
        if args.plan_gate and not re.search(r"\d[T ]\d{1,2}:\d{2}", args.plan_gate):
            raise ValueError(f"--plan-gate {args.plan_gate}: give the time too (ISO-8601, UTC), not only the date: "
                             "a date alone would count the tickets cut that day as growth")
        gate = parse_time(args.plan_gate) if args.plan_gate else None
        team_cfg = load_merged(config, None)              # the team config under its own profile
        team = int((team_cfg.get("flow") or {}).get("max_parallel_tickets") or 10)
        # A run.yaml profile that differs from the team's may lower the slots to that profile's
        # own count, excused by an owner line naming it; a cap below that is the run's own.
        prof = str(cfg.get("profile", "full"))
        via_profile = prof != team_cfg.get("profile", "full") and int(
            (load_merged(config, None, prof).get("flow") or {}).get("max_parallel_tickets") or 10) == int(
            (cfg.get("flow") or {}).get("max_parallel_tickets") or 10)
        reasons = [re.compile(r"max_parallel_tickets")]
        if via_profile:
            reasons.append(re.compile(r"\bprofile:?\s+" + re.escape(prof) + r"\b"))
        recorded = False
        if args.run:
            decisions = os.path.join(os.path.dirname(os.path.abspath(args.run)), "DECISIONS.md")
            if os.path.isfile(decisions):
                with open(decisions, encoding="utf-8") as fh:      # only the owner's own line counts
                    recorded = any(any(r.search(ln) for r in reasons) and OWNER.search(ln) for ln in fh)
        branch = args.branch or run_branch(args.run)
        out = ledger(issues, cfg, state, prs, accepted, now, branch, gate, args.slots_only,
                     team, recorded, heads, team_cfg.get("profile", "full"), via_profile,
                     explain_pickup=args.explain_pickup)
        if args.explain_pickup and args.run:
            pickup_scope(args.run, branch, state, out["pickup"])
        out["skipped"] += heads_skipped
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        print(f"engine-ledger: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(out, indent=2))
    else:
        for line in out["findings"] + out["skipped"] + out["notes"]:
            print(line)
        if args.explain_pickup:
            pickup = out["pickup"]
            free = pickup["freeSlots"] if pickup["freeSlots"] is not None else "unknown"
            print(f"pickup: {pickup['status']}, free slots {free}")
            if pickup["runHold"]:
                print(f"  {pickup['runHold']}")
            for candidate in pickup["ranked"]:
                reason = candidate["recordedReason"] or candidate["status"]
                print(f"  {candidate['rank']}. {candidate['id']} ({candidate['basis']}): {reason}")
            for row in pickup["waiting"]:
                print(f"  {row['id']}: {row['recordedReason']}")
            if pickup["foldCandidates"]:
                print(f"  planner folds: {', '.join(pickup['foldCandidates'])}")
            for line in pickup["preflight"]:
                print(f"  preflight: {line}")
        print(out["summary"])
    return 1 if out["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
