"""Read-only /ship routing. A decision covers one batch, never verification or completion of /ship."""
from __future__ import annotations

from collections import Counter
import fnmatch
import json
import os
from pathlib import Path, PurePosixPath
import re

import gwstack
import gwstack_ticket as ticket_gate
import gwstack_ownership as owners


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
    labels = set(ticket["labels"])
    routes = {v.partition(":")[2] for v in labels if v.startswith("department:")}
    routes.update(name for name, d in deps.items()
                  if labels.intersection(label.casefold() for label in d.get("labels", [])))
    if ticket.get("department"):
        routes.add(ticket["department"])
    if routes:
        return routes.pop() if len(routes) == 1 else ""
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


def _tickets(rows: list[dict], status: dict, deps: dict, snapshot: bool, *, rolling=False) -> dict[str, dict]:
    tickets, live = _index(rows), _index(status["tickets"])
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
        labels = set(t["labels"])
        local_state = live.get(key, {}).get("state")
        if rolling and local_state and local_state != t["state"] and (
                local_state in ("done", "cancelled") or t["state"] in ("in_progress", "in_review")):
            raise ValueError(f"Reconcile conflicting local and plan states for {key}")
        if t["state"] == "parked" or ticket_gate.held(labels) or t.get("needs_owner") or (
                "agent-ready" in labels and t["state"] not in ("done", "cancelled")):
            # An outside claim still occupies paths even when local pickup is forbidden.
            active = ("in_progress", "in_review")
            if t["state"] not in active:
                t["state"] = local_state if local_state in active else "parked"
        elif (key in live and t["state"] != "cancelled"
              and (not snapshot or live[key]["state"] not in ("done", "cancelled"))):
            # A previously completed ticket can be reopened in Linear.
            t["state"] = live[key]["state"]
        t["touches"] = _paths(t["touches"])
        # Never let a previous local assignment override ambiguous or unknown tracker aliases.
        if not snapshot and not t.get("department"):
            t["department"] = live.get(key, {}).get("department")
        t["department"] = _department(t, deps)
    if not any(t["milestone"] == 0 and t["state"] != "cancelled" for t in tickets.values()):
        raise ValueError("Include milestone 0 in the plan or snapshot")
    # Feedback can already be in progress before it reaches the plan.
    for key, t in live.items():
        if key not in tickets and t["state"] not in ("cancelled", "done"):
            if t["state"] in ("ready", "todo"):
                raise ValueError(f"Add {key} to the plan or snapshot with its blockers")
            tickets[key] = {**t, "touches": [], "milestone": None}
    return tickets


def _select(tickets: dict, status: dict, deps: dict, cap: int | str, skip=(), *,
            rolling=False, running=(), checks=None) -> dict:
    qa = next(d for d in deps if deps[d]["room"] == "qa")
    active = {k: t["touches"] if t.get("department") in deps else []
              for k, t in tickets.items() if t["state"] in ("in_progress", "in_review")}
    parked = [k for k, t in tickets.items() if t["state"] == "parked"]
    used, claimed = Counter(), set()
    for a in status["agents"]:
        if a["role"] not in ("owner", "qa") or a["state"] not in ("working", "waiting"):
            continue
        key = a.get("ticket")
        if a["state"] == "waiting" and (not key or tickets.get(key, {}).get("state") in ("done", "cancelled")):
            continue  # idle department agent can take its next ticket
        dept = qa if a["role"] == "qa" else a.get("department") or tickets.get(key, {}).get("department")
        used[dept] += 1
        if key or a["role"] == "owner":
            active.setdefault(key or a["id"], tickets.get(key, {}).get("touches", []))
            claimed.add((key, dept))
    # Tracker owners reserve paths and prerequisites. Only workers scheduled
    # here consume local capacity, including lanes between agent check-ins.
    if rolling:
        for key in running:
            active[key] = tickets[key]["touches"]
    local = {t["id"] for t in status["tickets"] if t["state"] in ("in_progress", "in_review")}
    for key in active:
        if rolling and key not in running and key not in local:
            continue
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

    reason, waiting_for_slot = "", False
    in_use = {label for k in running for label in (checks or {}).get(k, ())}
    for key in sorted(pending, key=ordinary):
        if key in skip:
            continue  # Still unresolved for every dependent and the milestone gate.
        t = tickets[key]
        dept = t["department"]
        if skeleton and t["milestone"] != 0:
            continue
        blocker = next((b for b in t["blocked_by"] if b not in done), None)
        if blocker:
            reason = reason or f"{key} blocked by {blocker} ({tickets.get(blocker, {}).get('state', 'missing')})"
            continue
        if dept not in deps:
            reason = reason or f"Resolve local ownership for {key} with paths or a configured slot"
            continue
        # Reserve one QA slot unless QA is already counted or a one-agent run must alternate.
        reserve = int(cap != "auto" and cap > 1 and dept != qa and not used[qa])
        if cap != "auto" and (used.total() + reserve >= cap or used[dept] >= deps[dept].get("parallel", 1)):
            reason = reason or f"{key} waiting for an agent slot"
            waiting_for_slot = True
            continue
        if rolling and in_use.intersection(checks[key]):
            reason = reason or f"{key} waiting for a shared check"
            continue
        collision = next((k for k, paths in active.items() if _overlap(t["touches"], paths)), None)
        if collision:
            reason = reason or f"{key} has overlapping or unknown touches with {collision}"
            continue
        result["dispatch"].append({"id": key, "department": dept, "role": "qa" if dept == qa else "owner",
                                   "milestone": t["milestone"]})
        used[dept] += 1
        active[key] = t["touches"]
        if rolling:
            in_use.update(checks[key])

    if result["dispatch"]:
        return dict(result, action="dispatch", reason="Ready in plan order")
    if active or waiting_for_slot:
        return dict(result, action="wait", reason=reason or "Work in progress")
    if parked:
        reason = f"{parked[0]} parked for owner decision"
    return dict(result, action="blocked", reason=reason or "Resolve milestone 0")


def decide(repo: str, snapshot: str | None = None, *, local_plan: bool = False, forecast: bool = False,
           skip=(), ticket_checks=None, rolling=False, running=(), preview=False, preview_done=()) -> dict:
    """Read the plan or explicit repo-relative Linear snapshot and choose a single safe batch."""
    eng = Path(repo) / ".engine"
    stopped = {"action": "blocked", "dispatch": [], "active": [], "parked": []}
    try:
        if preview_done and not (preview and rolling and local_plan and snapshot is None and not forecast):
            raise ValueError("Completion projections are restricted to local rolling previews")
        for name in ("config.yaml", "status.json", "departments.yaml"):
            if not (eng / name).is_file():
                raise ValueError(f"Missing .engine/{name}")
        cfg, status, deps = gwstack.load_config(repo), gwstack.load_status(repo), gwstack.load_departments(repo)
        errors = gwstack.check_status(status) + gwstack.check_departments(deps, cfg)
        if errors:
            raise ValueError(errors[0])
        state = status["run"]["state"]
        if state == "stopped" or (state == "paused" and not preview):
            return dict(stopped, reason=f"Run {state}")
        cap = (cfg.get("swarm") or {}).get("max_agents", 6)
        if cap != "auto" and (type(cap) is not int or cap < 1):
            raise ValueError("swarm.max_agents must be auto or a positive integer")
        if gwstack.agent_hours_today(status) >= cfg["limits"]["daily_agent_hours"]:
            return dict(stopped, reason="Daily agent hours exhausted")
        if snapshot is not None:
            rows = json.loads((Path(repo) / snapshot).read_text(encoding="utf-8-sig"))
        elif not local_plan and (cfg.get("linear") or {}).get("project") and os.getenv("GWSTACK_LINEAR") != "off":
            raise ValueError("Supply a fresh Linear ticket list with --snapshot .engine/queue.json")
        else:
            rows = gwstack.plan_tickets((eng / "plan.md").read_text(encoding="utf-8-sig"), strict=True)
        departments = {d["name"]: d for d in deps}
        tickets = _tickets(rows, status, departments, snapshot is not None, rolling=rolling)
        # The committed plan may predate confirmed tracker closeouts. Project
        # those states in memory only after evaluating local holds and check-ins.
        for key in preview_done:
            if key not in tickets or tickets[key]["state"] not in ("todo", "ready", "done"):
                raise ValueError("Reconcile local state before projecting a delivery")
            tickets[key]["state"] = "done"
        claims = owners.load(repo)
        deferred = {k for k, t in tickets.items() if (not rolling or t["state"] in ("ready", "todo")) and any(
            owners.conflicts(c, k, t["touches"], (ticket_checks or {}).get(k, ())) for c in claims)}
        unmapped = set()
        if rolling:
            if not local_plan or snapshot or not isinstance(ticket_checks, dict) or not ticket_checks:
                raise ValueError("Rolling work requires an explicit local ticket check map")
            if set(ticket_checks) - tickets.keys() or set(running) - ticket_checks.keys():
                raise ValueError("Rolling ticket map no longer matches the plan")
            if any(not isinstance(labels, list) or not labels or
                   any(not isinstance(label, str) or not label for label in labels)
                   for labels in ticket_checks.values()):
                raise ValueError("Invalid rolling ticket check map")
            unmapped = {key for key, row in tickets.items()
                        if row["state"] in ("ready", "todo") and key not in ticket_checks}

        def choose():
            batch = _select(tickets, status, departments, cap, set(skip) | deferred | unmapped,
                            rolling=rolling, running=running, checks=ticket_checks)
            if rolling:
                batch["unmapped"] = sorted(unmapped)
                if not batch["dispatch"] and batch["action"] != "done":
                    batch["reason"] = (f"No eligible rolling work. {len(unmapped)} without approved checks, "
                                       f"{len(deferred)} reserved. " + batch["reason"])
            if claims:
                batch["reserved"] = sorted(deferred)
                if any(c["state"] == "running" for c in claims):
                    batch["experiment_running"] = True
                if not batch["dispatch"] and not batch["active"] and not batch["parked"] and not unmapped:
                    batch.update(action="blocked", reason="Waiting for hill-climb handoff or release: " +
                                 ", ".join(c["name"] for c in claims))
            return batch
        result = choose()
        if forecast and local_plan and snapshot is None:
            # Replay only in memory. Forecasted batches are never authorization to start later work.
            step = result
            batches = 0
            while step["action"] == "dispatch":
                batches += 1
                for item in step["dispatch"]:
                    tickets[item["id"]]["state"] = "done"
                step = choose()
            result.update(batches=batches, forecast_stop="" if step["action"] == "done" else step["reason"])
        if preview:
            return dict(result, action="preview", dispatch=[], candidates=result["dispatch"], state=state)
        return result
    except (OSError, ValueError) as exc:
        return dict(stopped, reason=str(exc)[:200], error=True)
    except (AttributeError, TypeError, KeyError, getattr(gwstack.yaml, "YAMLError", ValueError)):
        return dict(stopped, reason="Invalid queue, config, departments or status data", error=True)
