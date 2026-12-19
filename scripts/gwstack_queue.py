"""Read-only /ship routing. A decision covers one batch, never verification or completion of /ship."""
from __future__ import annotations

from collections import Counter
import fnmatch
import json
import os
from pathlib import Path, PurePosixPath
import re

import gwstack


def _paths(touches: list[str]) -> list[str]:
    """Compare folders as well as files. Widen a glob to its fixed directory, unknown paths to all."""
    paths = []
    for raw in touches:
        path = raw.strip().strip("`").replace("\\", "/").casefold()
        if path in ("", "-", "none", "unknown", "tbd", "n/a") or path.startswith("/") or ":" in path:
            return []
        prefix = []
        for part in PurePosixPath(path).parts:
            if part == "..":
                return []
            if any(c in part for c in "*?[{"):
                break
            prefix.append(part)
        if not prefix:
            return []
        paths.append("/".join(prefix))
    return paths


def _overlap(a: list[str], b: list[str]) -> bool:
    return not a or not b or any((x + "/").startswith(y + "/") or (y + "/").startswith(x + "/")
                                 for x in a for y in b)


def _department(ticket: dict, deps: dict) -> str:
    if ticket.get("department"):
        return ticket["department"]
    labels = set(ticket["labels"])
    matches = [name for name, d in deps.items() if labels.intersection(label.casefold() for label in d["labels"])]
    if matches:
        return matches[0] if len(matches) == 1 else ""
    scores = {name: sum(any(fnmatch.fnmatchcase(path, glob.casefold()) for glob in d.get("owns", []))
                        for path in ticket["touches"]) for name, d in deps.items()}
    best = max(scores.values())
    return max(scores, key=scores.get) if best and list(scores.values()).count(best) == 1 else ""


def _index(rows: list[dict]) -> dict[str, dict]:
    if not isinstance(rows, list):
        raise ValueError("Expected an ordered ticket list")
    tickets = {}
    for row in rows:
        key = row.get("id")
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9][\w-]{0,63}", key) or key in tickets:
            raise ValueError("Missing, invalid or duplicate ticket id")
        if row.get("state") not in gwstack.TICKET_STATES:
            raise ValueError(f"{key} needs a valid ticket state")
        tickets[key] = row
    return tickets


def _same(key: str) -> str:
    """Linear and local ids name one ticket with or without the dash (MAR-1124 and MAR1124)."""
    return key.replace("-", "").casefold()


# An owner hold outranks a builder's check-in; only a finished ticket outranks the hold.
_RANK = {"todo": 0, "ready": 1, "in_progress": 2, "in_review": 3, "parked": 4, "done": 5, "cancelled": 5}


def _tickets(rows: list[dict], status: dict, deps: dict, snapshot: bool) -> dict[str, dict]:
    tickets, live = _index(rows), _index(status["tickets"])
    known = {_same(k): k for k in tickets}
    for key in list(live):
        twin = known.get(_same(key))
        if not twin or twin == key:
            continue
        row = live.pop(key)   # the status row speaks for the snapshot's ticket
        # The gate and a builder can each have written a row (MAR1104 and MAR-1104). Keep the one
        # that ranks highest, so one ticket is never both active and parked.
        if twin not in live or _RANK.get(row["state"], 0) > _RANK.get(live[twin]["state"], 0):
            live[twin] = row
    for key, t in tickets.items():
        if type(t.get("milestone")) is not int or t["milestone"] < 0:
            raise ValueError(f"{key} needs a milestone number")
        t.setdefault("touches", [])
        t.setdefault("labels", [])
        for field in ("blocked_by", "touches", "labels"):
            values = t.get(field)
            if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
                raise ValueError(f"{key} needs a list for {field}")
        t["labels"] = [label.strip().casefold() for label in t["labels"]]
        # Local check-ins advance the queue between Linear syncs. Never erase an owner hold.
        if t["state"] == "parked" or "needs owner" in t["labels"] or t.get("needs_owner"):
            t["state"] = "parked"
        elif (key in live and t["state"] != "cancelled"
              and (not snapshot or live[key]["state"] not in ("done", "cancelled")
                   # The gate merged it; a Linear snapshot still showing it open is just behind.
                   or (live[key]["state"] == "done" and live[key].get("merged_pr")))):
            # A previously completed ticket can be reopened in Linear.
            t["state"] = live[key]["state"]
        t["touches"] = _paths(t["touches"])
        t["department"] = _department(t, deps) or live.get(key, {}).get("department")
    if not any(t["milestone"] == 0 and t["state"] != "cancelled" for t in tickets.values()):
        raise ValueError("Include milestone 0 in the plan or snapshot")
    # Feedback can already be in progress before it reaches the plan.
    for key, t in live.items():
        if key not in tickets and t["state"] not in ("cancelled", "done"):
            if t["state"] in ("ready", "todo"):
                raise ValueError(f"Add {key} to the plan or snapshot with its blockers")
            tickets[key] = {"labels": [], "blocked_by": [], **t, "touches": _paths(t.get("touches") or []),
                            "milestone": None}
    return tickets


def _select(tickets: dict, status: dict, deps: dict, cap: int, since: str | None = None) -> dict:
    qa = next(d for d in deps if deps[d]["room"] == "qa")
    # Builders die with the pass that started them. Since this pass began, only agents that checked in
    # are alive; a ticket left in progress by a dead builder goes back to the front of the queue.
    since = since or (status.get("run") or {}).get("pass_started_at") or os.environ.get("GWSTACK_PASS_STARTED", "")
    agents = [a for a in status["agents"] if not since or str(a.get("updated_at") or "") >= since]
    alive = {a.get("ticket") for a in agents if a["state"] in ("working", "waiting")}
    alive |= {k for k in tickets if _same(k) in {_same(str(x)) for x in alive if x}}
    stale = {k for k, t in tickets.items()
             if since and t["state"] in ("in_progress", "in_review") and k not in alive}
    for key in stale:
        tickets[key] = dict(tickets[key], state="ready")
    # A ticket outside the configured departments still keeps the files it recorded; only a ticket with no
    # known files is treated as touching everything.
    active = {k: t["touches"] for k, t in tickets.items() if t["state"] in ("in_progress", "in_review")}
    used, claimed = Counter(), set()
    names = {_same(k): k for k in tickets}
    # A lead that adopts an open PR may key its agent "PR3682": that names the ticket whose row has the PR.
    for k, t in tickets.items():
        found = re.search(r"(\d+)/?$", str(t.get("pr") or "").strip())
        if found:
            names.setdefault(f"pr{found.group(1)}", k)
    for a in agents:
        if a["role"] not in ("owner", "qa") or a["state"] not in ("working", "waiting"):
            continue
        key = a.get("ticket")
        key = names.get(_same(key), key) if key else key
        if a["state"] == "waiting" and not key:
            continue  # idle department agent can take its next ticket
        if key and tickets.get(key, {}).get("state") in ("done", "cancelled"):
            continue  # its ticket is finished (often merged by the gate): the agent holds no slot
        dept = qa if a["role"] == "qa" else a.get("department") or tickets.get(key, {}).get("department")
        used[dept] += 1
        if key or a["role"] == "owner":
            active.setdefault(key or a["id"], tickets.get(key, {}).get("touches", []))
            claimed.add((key, dept))
    # A rescue builder working a ticket the gate parked makes it active again, never both.
    parked = [k for k, t in tickets.items() if t["state"] == "parked" and k not in active]
    for key in active:
        dept = tickets.get(key, {}).get("department")
        if dept and (key, dept) not in claimed:
            used[dept] += 1  # an active ticket holds its slot even between check-ins

    result = {"dispatch": [], "active": list(active)[:12], "parked": parked[:12]}
    for label, items in (("active", active), ("parked", parked)):
        if len(items) > 12:
            result[f"{label}_count"] = len(items)
    done = {k for k, t in tickets.items() if t["state"] == "done"} - active.keys()
    skeleton = any(t["milestone"] == 0 and k not in done and t["state"] != "cancelled"
                   for k, t in tickets.items())
    pending = [k for k, t in tickets.items() if t["state"] in ("todo", "ready") and k not in active]
    if not pending and not active and not parked:
        return dict(result, action="done", reason="No queued tickets left. Continue verification.")
    if status["run"]["state"] == "done":
        return dict(result, action="blocked", reason="Run marked done with outstanding tickets")

    # Keep plan order within priority groups. A selection cannot release its own dependants.
    def ordinary(key: str) -> bool:
        return not (re.fullmatch(r"F\d+", key) or "feedback" in tickets[key]["labels"])

    reason, waiting_for_slot, held = "", False, []

    def hold(current, key, why):
        held.append({"id": key, "reason": why})   # every held ticket, not only the first
        return current or why

    for key in sorted(pending, key=lambda k: (k not in stale, ordinary(k))):
        t = tickets[key]
        dept = t["department"]
        if skeleton and t["milestone"] != 0:
            continue
        blocker = next((b for b in t["blocked_by"] if b not in done), None)
        if blocker:
            reason = hold(reason, key, f"{key} blocked by {blocker} ({tickets.get(blocker, {}).get('state', 'missing')})")
            continue
        if dept not in deps:
            reason = hold(reason, key, f"Assign {key} to one configured department")
            continue
        # Reserve one QA slot unless QA is already counted or a one-agent run must alternate.
        reserve = int(cap > 1 and dept != qa and not used[qa])
        if used.total() + reserve >= cap or used[dept] >= deps[dept].get("parallel", 1):
            reason = hold(reason, key, f"{key} waiting for an agent slot")
            waiting_for_slot = True
            continue
        collision = next((k for k, paths in active.items() if _overlap(t["touches"], paths)), None)
        if collision:
            reason = hold(reason, key, f"{key} has overlapping or unknown touches with {collision}")
            continue
        result["dispatch"].append({"id": key, "department": dept, "role": "qa" if dept == qa else "owner",
                                   "milestone": t["milestone"], **({"resume": True} if key in stale else {})})
        used[dept] += 1
        active[key] = t["touches"]

    if held:
        result["held"] = held[:12]
    if result["dispatch"]:
        return dict(result, action="dispatch", reason="Ready in plan order")
    if active or waiting_for_slot:
        return dict(result, action="wait", reason=reason or "Work in progress")
    if parked:
        reason = f"{parked[0]} parked for owner decision"
    return dict(result, action="blocked", reason=reason or "Resolve milestone 0")


def operator_cap(cap: int) -> int:
    """North Star's concurrency control writes a whole number to GWSTACK_MAX_AGENTS_FILE.

    It takes effect at the next dispatch without editing the product checkout. Anything else in the
    file keeps the project's own swarm.max_agents."""
    path = os.getenv("GWSTACK_MAX_AGENTS_FILE")
    if not path:
        return cap
    try:
        value = int(Path(path).read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return cap
    return value if 1 <= value <= 12 else cap


def decide(repo: str, snapshot: str | None = None, *, local_plan: bool = False, since: str | None = None) -> dict:
    """Read the plan or explicit repo-relative Linear snapshot and choose a single safe batch."""
    eng = Path(repo) / ".engine"
    stopped = {"action": "blocked", "dispatch": [], "active": [], "parked": []}
    try:
        for name in ("config.yaml", "status.json", "departments.yaml"):
            if not (eng / name).is_file():
                raise ValueError(f"Missing .engine/{name}")
        cfg, status, deps = gwstack.load_config(repo), gwstack.load_status(repo), gwstack.load_departments(repo)
        errors = gwstack.check_status(status) + gwstack.check_departments(deps, cfg)
        if errors:
            raise ValueError(errors[0])
        state = status["run"]["state"]
        if state in ("paused", "stopped"):
            return dict(stopped, reason=f"Run {state}")
        cap = (cfg.get("swarm") or {}).get("max_agents", 6)
        if type(cap) is not int or not 1 <= cap <= 12:
            raise ValueError("swarm.max_agents must be 1 to 12")
        cap = operator_cap(cap)
        if gwstack.agent_hours_today(status) >= cfg["limits"]["daily_agent_hours"]:
            return dict(stopped, reason="Daily agent hours exhausted")
        if snapshot is not None:
            rows = json.loads((Path(repo) / snapshot).read_text(encoding="utf-8-sig"))
        elif not local_plan and (cfg.get("linear") or {}).get("project") and os.getenv("GWSTACK_LINEAR") != "off":
            raise ValueError("Supply a fresh Linear ticket list with --snapshot .engine/queue.json")
        else:
            rows = gwstack.plan_tickets((eng / "plan.md").read_text(encoding="utf-8-sig"), strict=True)
        departments = {d["name"]: d for d in deps}
        return _select(_tickets(rows, status, departments, snapshot is not None), status, departments, cap, since)
    except (OSError, ValueError) as exc:
        return dict(stopped, reason=str(exc)[:200], error=True)
    except (AttributeError, TypeError, KeyError, getattr(gwstack.yaml, "YAMLError", ValueError)):
        return dict(stopped, reason="Invalid queue, config, departments or status data", error=True)
