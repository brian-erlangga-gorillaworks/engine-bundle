"""Read-only ticket proposals. Input is work evidence, never a dispatch or a tracker grant."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import shlex
import sys

import gwstack
import gwstack_queue as queue
import gwstack_ticket as ticket
import gwstack_ship as ship


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def number(n, name, minimum=0):
    require(type(n) is int and n >= minimum, f"Invalid estimate or capacity for {name}")
    return n


def command_key(raw):
    """Mirror the verifier's argument parsing. Recognize serialized job vectors too."""
    if raw.lstrip().startswith("["):
        args = json.loads(raw)
        if isinstance(args, list) and len(args) == 2 and isinstance(args[0], list) and type(args[1]) is int:
            args = args[0]
    else:
        args = shlex.split(raw)
    require(isinstance(args, list) and args and all(isinstance(a, str) for a in args)
            and args[0].strip(), "Invalid executable check")
    return tuple(args)


def validate(data):
    parts = data["parts"]
    jobs = data["jobs"]
    require(isinstance(parts, list) and parts and isinstance(jobs, dict) and jobs, "Supply outcomes and frozen jobs")
    require(all(ticket.text(k) and ticket.text(v) for k, v in jobs.items()), "Name every check and command")
    for raw in jobs.values():
        command_key(raw)
    ids = set()
    for p in parts:
        key = p["id"]
        require(isinstance(key, str) and re.fullmatch(r"[A-Za-z]+-?\d+", key) and key.casefold() not in ids,
                "Invalid or duplicate work ID")
        ids.add(key.casefold())
        require(re.fullmatch(r"[\w.-]*", p.get("route", "")), f"{key} needs a valid local route")
        require(ticket.text(p["goal"]) and ticket.text(p["outcome"])
                and not any(c in p["goal"] for c in "|\r\n"), f"{key} needs an observable outcome")
        number(p["milestone"], key)
        number(p["effort"], key, 1)
        for name in ("writes", "reads", "resources", "checks"):
            require(ticket.strings(p[name]), f"{key} needs known {name}")
        require(p["checks"] and set(p["checks"]) <= jobs.keys()
                and any(not check.endswith(".broken") for check in p["checks"]),
                f"{key} needs known executable checks including a positive check")
        require(p["writes"] and all(queue._paths([v]) and not re.search(r"[*?\[\]{}:,|]", v)
                and not v.strip().startswith((".", "/", "\\", chr(96))) and v == v.strip()
                and not any(c in v for c in "\r\n" + chr(96))
                and all(piece and not piece.endswith((" ", ".")) for piece in v.replace("\\", "/").split("/"))
                for v in p["writes"] + p["reads"]), f"{key} needs exact repository paths")
        require(isinstance(p["needs"], dict) and isinstance(p["merge_after"], dict)
                and all(ticket.text(x) for x in [*p["needs"].values(), *p["merge_after"].values()]),
                f"{key} needs a reason per prerequisite")
        require(ticket.strings(p.get("labels", [])), f"{key} needs explicit labels")
        labels = {s.strip().casefold() for s in p.get("labels", [])}
        require(not p.get("hold") and not p.get("needs_owner") and not p.get("decisions")
                and p.get("state", "todo") in ("todo", "ready")
                and not (ticket.held(labels) or "agent-ready" in labels),
                f"{key} is active, complete or held. Reconcile first.")
    require(any(p["milestone"] == 0 for p in parts), "Include a walking skeleton")
    declared = {p["id"] for p in parts}
    for p in parts:
        require((p["needs"].keys() | p["merge_after"].keys()) <= declared - {p["id"]},
                f"Unknown or self dependency for {p['id']}")
    costs = data["costs"]
    for k in ("review", "integration", "coordination", "final"):
        number(costs[k], k)
    number(data["slots"], "slots", 1)


def conflicts(a, b, jobs):
    def paths(row, field):
        return queue._paths(row[field])
    if queue._overlap(paths(a, "writes"), paths(b, "writes")):
        yield "shared write path"
    for x, y in ((a, b), (b, a)):
        if y["reads"] and queue._overlap(paths(x, "writes"), paths(y, "reads")):
            yield "mutable read/write boundary"
            break
    if {v.strip().casefold() for v in a["resources"]} & {v.strip().casefold() for v in b["resources"]}:
        yield "shared fixture or exclusive resource"
    def commands(row):
        keys = set(row["checks"])
        keys.update(v + ".broken" for v in row["checks"] if v + ".broken" in jobs)
        return {command_key(jobs[v]) for v in keys}
    if commands(a) & commands(b):
        yield "shared executable check"


def units(parts, combine):
    groups = defaultdict(list)
    for p in parts:
        # Only the planner can identify atoms that are safe for one review.
        bundle = p.get("bundle")
        key = (p["milestone"], p["outcome"], bundle) if combine and ticket.text(bundle) else p["id"]
        groups[key].append(p)
    owner = {p["id"]: rows[0]["id"] for rows in groups.values() for p in rows}
    result = {}
    for rows in groups.values():
        first = rows[0]
        require(len({p.get("route", "") for p in rows}) == 1,
                "Cannot combine work across different local routes")
        key = first["id"]
        deps = {}
        for p in rows:
            for kind in ("needs", "merge_after"):
                for dep, why in p[kind].items():
                    require(owner[dep] != key, "Cannot fold a required handoff")
                    deps.setdefault(owner[dep], []).append([p["id"], kind, dep, why])
        result[key] = dict(id=key, outcome=first["outcome"], milestone=first["milestone"],
                           route=first.get("route", ""),
                           goals=[p["goal"] for p in rows], sources=[p["id"] for p in rows],
                           requires=deps, effort=sum(p["effort"] for p in rows),
                           **{k: sorted({v for p in rows for v in p[k]})
                              for k in ("writes", "reads", "resources", "checks")})
    return result


def schedule(rows, hazards, slots, costs, prioritize):
    # No separate integration queue in the runner. Merge-only order must also gate pickup.
    prereq = {k: set(p["requires"]) for k, p in rows.items()}
    skeleton = {k for k, p in rows.items() if not p["milestone"]}
    for k in rows.keys() - skeleton:
        prereq[k].update(skeleton)
    remaining, successors = set(rows), defaultdict(list)
    for key, deps in prereq.items():
        for dep in deps:
            successors[dep].append(key)
    tail, path = {}, {}
    while remaining:
        leaves = {k for k in remaining if not remaining.intersection(successors[k])}
        require(leaves, "Dependency cycle or prerequisite crosses the skeleton gate")
        for k in leaves:
            child = max(successors[k], key=tail.get, default=None)
            tail[k] = rows[k]["effort"] + costs["review"] + costs["integration"] + tail.get(child, 0)
            path[k] = [k] + path.get(child, [])
        remaining -= leaves
    order = sorted(rows, key=lambda k: -tail[k] if prioritize else 0)
    starts, ends, running, locks = {}, {}, {}, {}
    clock = peak = work = 0
    ancestors = {}
    while len(ends) < len(rows):
        for k in order:
            if k in starts or not prereq[k] <= ends.keys() or len(running) >= slots:
                continue
            if any(j in hazards[k] for j in running):
                continue
            # Record constraints even when estimates would happen to avoid a collision.
            ancestors[k] = set(prereq[k])
            for j in prereq[k]:
                ancestors[k].update(ancestors[j])
            for j in reversed(ends):
                if j not in ancestors[k] and j in hazards[k]:
                    locks.setdefault(k, {})[j] = hazards[k][j]
                    ancestors[k].update({j}, ancestors[j])
            duration = rows[k]["effort"] + costs["review"] + (costs["coordination"] if running else 0)
            starts[k] = clock
            work += duration + costs["integration"]
            running[k] = clock + duration
            peak = max(peak, len(running))
        require(running, "No eligible work")
        k = min(running, key=running.get)
        clock = max(clock, running.pop(k)) + costs["integration"]
        ends[k] = clock
    return dict(peak=peak, critical_path=path[max(rows, key=tail.get)],
                dependency_floor=max(tail.values()) + costs["final"], work=work + costs["final"],
                elapsed=clock + costs["final"], slots=slots, tickets=[
                    dict(rows[k], start=start, integrated=ends[k], serialize_after=locks.get(k, {}))
                    for k, start in starts.items()])


def render(candidate):
    """A draft for inspection and queue replay. Never write a project file."""
    lines = ["# Proposed work (requires review)"]
    previous = None
    for row in candidate["tickets"]:
        if row["milestone"] != previous:
            previous = row["milestone"]
            lines += [f"## Milestone {previous}", "| Id | Title | Department | Blocked by | State | PR | Touches |",
                      "|---|---|---|---|---|---|---|"]
        blocked = sorted(row["requires"].keys() | row["serialize_after"].keys())
        lines.append(f"| {row['id']} | {' + '.join(row['goals'])} | {row['route']} | {', '.join(blocked)} | todo | | "
                     f"{', '.join(row['writes'])} |")
    return "\n".join(lines) + "\n"


def propose(data):
    validate(data)
    candidates, rejected, collisions = [], [], []
    for combine in (False, True):
        try:
            rows = units(data["parts"], combine)
            if combine and len(rows) == len(data["parts"]):
                continue
            hazards = defaultdict(dict)
            for i, a in enumerate(rows):
                for b in list(rows)[:i]:
                    reasons = list(conflicts(rows[a], rows[b], data["jobs"]))
                    if reasons:
                        hazards[a][b] = hazards[b][a] = reasons
                        if not combine:
                            collisions.append(dict(pair=[b, a], reasons=reasons,
                                checks=sorted(set(rows[a]["checks"]) & set(rows[b]["checks"]))))
            limit = min(len(rows), data["slots"])
            for slots in sorted({1, limit, *range(2, min(8, limit))}):
                for prioritize in (False, True):
                    result = schedule(rows, hazards, slots, data["costs"], prioritize)
                    if not any(x["tickets"] == result["tickets"] and x["slots"] == slots for x in candidates):
                        candidates.append(dict(result, combined=combine,
                                               order="longest downstream first" if prioritize else "source"))
        except ValueError as exc:
            if not combine:
                raise
            rejected.append(str(exc))
    best = min(range(len(candidates)), key=lambda i: (
        candidates[i]["elapsed"], candidates[i]["work"], candidates[i]["peak"], len(candidates[i]["tickets"])))
    selected = candidates[best]
    draft = render(selected)
    parsed = gwstack.plan_tickets(draft, strict=True)
    require(len(parsed) == len(selected["tickets"]), "Draft lost tickets")
    for row, planned in zip(parsed, selected["tickets"]):
        require(row["id"] == planned["id"] and row["milestone"] == planned["milestone"]
                and row["department"] == planned["route"] and row["state"] == "todo"
                and set(row["blocked_by"]) == planned["requires"].keys() | planned["serialize_after"].keys()
                and [s.strip() for s in row["touches"]] == planned["writes"], "Draft did not round-trip")
    return dict(action="proposal_only", input_digest=ticket.digest(data), estimates=data["costs"], draft=draft,
                parallel_builders="auto" if data.get("automatic_capacity") and any(
                    x["slots"] == min(len(selected["tickets"]), data["slots"])
                    and x["tickets"] == selected["tickets"] for x in candidates) else selected["slots"],
                ticket_checks={t["id"]: t["checks"] for t in selected["tickets"]},
                assumptions=data.get("assumptions", []), collisions=collisions,
                final_jobs=sorted(data["jobs"]), selected=best, candidates=candidates, rejected=rejected)


def from_plan(repo, profile, *, verified=()):
    """Preserve every existing dependency. Read only the local plan and verification contract."""
    import gwstack_proof as proof
    plan = Path(repo, ".engine/plan.md").read_text(encoding="utf-8-sig")
    rows = gwstack.plan_tickets(plan, strict=True)
    require(set(verified) == {p["id"] for p in rows if p["state"] == "done"},
            "Reconcile completed issues with independent evidence before planning the remaining work")
    rows = [p for p in rows if p["id"] not in verified]
    # A verified existing skeleton has already cleared the start barrier.
    if verified and not any(p["milestone"] == 0 for p in rows):
        rows = [dict(p, milestone=0) for p in rows]
    names = {m[1]: line.split("|")[2].strip() for line in plan.splitlines()
             if (m := gwstack.TICKET_ROW.match(line))}
    jobs, _, _ = proof.plan(repo)
    binding = profile["codex"]["ticket_checks"]
    require(set(binding) == {p["id"] for p in rows}, "Reconcile ticket IDs with the check map")
    width = profile["codex"]["parallel_builders"]
    project = gwstack.load_config(repo)["swarm"]["max_agents"]
    return dict(slots=min(len(rows) if c == "auto" else number(c, "capacity", 1) for c in (width, project)),
                assumptions=["Existing plan replay only. Unit estimates. Mutable reads and resources unknown.",
                             "Verify routes, human holds, live dependencies and actual worker capacity separately."],
                costs=dict(review=1, integration=1, coordination=1, final=1),
                jobs={k: json.dumps(argv) for k, argv, expected in jobs},
                parts=[dict(id=p["id"], goal=names[p["id"]], outcome=names[p["id"]], milestone=p["milestone"],
                            state=p["state"], route=p["department"], writes=[s.strip() for s in p["touches"]],
                            reads=[], resources=[],
                            effort=1, checks=binding[p["id"]], merge_after={},
                            needs={b: "Existing plan blocker, retain until reviewed" for b in p["blocked_by"]
                                   if b not in verified})
                       for p in rows])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path)
    parser.add_argument("--profile", type=Path)
    args = parser.parse_args()
    try:
        if args.repo or args.profile:
            require(args.repo and args.profile, "Supply both --repo and --profile")
            data = from_plan(args.repo, json.loads(args.profile.read_text(encoding="utf-8-sig")))
        else:
            data = json.load(sys.stdin)
        print(json.dumps(propose(data), sort_keys=True))
        return 0
    except (KeyError, ValueError, TypeError, OSError, AttributeError, RuntimeError, ship.Stop) as exc:
        print(json.dumps(dict(action="hold", reason=str(exc))))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
