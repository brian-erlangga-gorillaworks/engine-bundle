"""Compare owning a journey together vs working across a stable contract. Read-only."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

import gwstack
import gwstack_cut as cut
import gwstack_proof as proof
from gwstack_cut import require, ticket

CACHE = Path.home() / ".gwstack-runner/handoffs/ticket-evidence"
AC = re.compile(r"\bAC[-_]?\d+\b", re.I)


def read(root, name):
    path = (root / name).resolve()
    require(path.is_relative_to(root) and path.is_file(), f"Missing or invalid local input {name}")
    return path.read_text(encoding="utf-8-sig")


def fingerprint(root, names):
    return {n: hashlib.sha256(read(root, n).encode()).hexdigest() for n in names}


def trace(plan, rows):
    """Use explicit headings only. Links suggest coverage, never completion."""
    result = {r["id"]: set() for r in rows}
    current = None
    for line in plan.splitlines():
        if line.startswith("#"):
            m = re.match(r"^###\s+\[?([A-Za-z]+-?\d+)\b", line)
            current = m[1] if m and m[1] in result else None
        if current:
            result[current].update(AC.findall(line))
            for start, end in re.findall(r"\bAC(\d+)[–-](?:AC)?(\d+)\b", line):
                if int(start) <= int(end) < int(start) + 100:
                    result[current].update(f"AC{i:0{len(start)}d}" for i in range(int(start), int(end)+1))
    return [dict(id=r["id"], local_state=r["state"], blockers=r["blocked_by"],
                 criteria=sorted(result[r["id"]])) for r in rows]


def job_map(root):
    frozen, _, _ = proof.plan(str(root))
    return {k: json.dumps([[arg.replace(str(gwstack.ROOT) + "/", "<engine>/") for arg in argv], expected])
            for k, argv, expected in frozen}


def compare(repo, record, project=None):
    root = Path(repo).resolve()
    project = project or gwstack.load_config(str(root))
    plan = read(root, ".engine/plan.md")
    rows = gwstack.plan_tickets(plan, strict=True)
    pins = record["inputs"]
    require(record["project"] and record["project"] == project["linear"]["project"]
            and record["branch"] == project["branch"]["feature"], "Project or feature changed")
    spec = project["spec"]
    contract = record["contract"]
    require({spec, contract, ".engine/golden/golden.yaml", *record["references"]} <= pins.keys()
            and contract != spec, "Pin the spec, separate interface decision, references and checks")
    require(pins == fingerprint(root, pins), "Planning inputs changed. Revalidate the contract and checks.")
    criteria = set(AC.findall(read(root, spec)))
    require(criteria and criteria == set(AC.findall(read(root, ".engine/golden/golden.yaml"))),
            "Match the acceptance criteria and golden coverage before splitting")
    jobs = job_map(root)
    require(record["jobs"] == jobs, "The executable verification contract changed")
    for command in jobs.values():
        args, _ = json.loads(command)
        for arg in args:
            if not arg.startswith(("<engine>/", "-")) and (root / arg).is_file():
                require(arg in pins, "Pin existing local verification drivers")
    original = list(jobs)
    index = len(gwstack.read_yaml(root / ".engine/golden/golden.yaml")["checks"])
    surfaces = record["surfaces"]
    require(len(surfaces) >= 2, "Need independent outputs for a split")
    require(len({s["suite"].casefold() for s in surfaces}) == len(surfaces),
            "Do not alias a shared test suite")
    supplemental, parts, coverage = [], [], {}
    for i, s in enumerate(surfaces, 1):
        key = f"P{i}"
        suite = s["suite"]
        require(re.fullmatch(r"test/(?:[\w-]+/)*[\w.-]+\.test\.[cm]?js", suite)
                and suite not in s["writes"], "Supply an independent Node test path")
        require(s["writes"] and ticket.text(s["control"]) and ticket.text(s["oracle"]) and s["criteria"]
                and set(s["criteria"]) <= criteria, "Missing isolated proof or unknown acceptance criteria")
        require(set(s["checks"]) <= set(original), "Unknown frozen check")
        coverage[key] = sorted(set(s["criteria"]))
        label = f"checks.{index + i}"
        command = "node <engine>/evals/checks/node-suite.mjs --file=" + suite
        supplemental.append(dict(check=s["goal"], run=command))
        jobs[label] = json.dumps([command.split(), 0])
        parts.append(dict(id=key, goal=s["goal"], milestone=0, outcome=project["goal"],
                          route=s["route"], writes=[*s["writes"], suite], reads=s["reads"],
                          resources=s["resources"], effort=s["effort"], checks=[*s["checks"], label],
                          needs={}, merge_after={}))
    require(set().union(*coverage.values()) == criteria, "Incomplete outcome coverage")
    join = record["integration"]
    parts.append(dict(id=f"P{len(parts)+1}", goal=join["goal"], milestone=0, outcome=project["goal"],
                      route=join["route"], writes=join["writes"], reads=join["reads"],
                      resources=join["resources"], effort=join["effort"], checks=list(jobs),
                      needs={p["id"]: p["goal"] for p in parts}, merge_after={}))
    coverage[parts[-1]["id"]] = sorted(criteria)
    for p in parts:
        for path in p["writes"] + p["reads"]:
            require(path in pins or not (root / path).exists(), "Recheck changed or newly occupied paths")
    require(ticket.text(record["basis"]), "Describe the source and limits of this experiment")
    data = dict(slots=len(surfaces), automatic_capacity=True, costs=record["costs"], jobs=jobs, parts=parts)
    split = cut.propose(data)
    choice = split["candidates"][split["selected"]]
    # A single owner can avoid both intermediate reviews and the handoff.
    single = dict(parts[-1], id="P1", goal=project["goal"], needs={},
                  effort=cut.number(record["single_effort"], "single owner", 1),
                  **{k: sorted({v for p in parts for v in p[k]}) for k in ("reads", "writes", "resources")})
    baseline = cut.propose(dict(data, parts=[single], slots=1, automatic_capacity=False))
    one = baseline["candidates"][0]
    select_split = choice["peak"] > 1 and choice["elapsed"] < one["elapsed"]
    require(len({p["route"] for p in parts}) == 1, "Reconcile ownership before proposing a common owner")
    result = split if select_split else baseline
    selected = result["candidates"][result["selected"]]
    existing = trace(plan, rows)
    if not select_split:
        coverage = {"P1": sorted(criteria)}
    for old in existing:
        old["outside_scope"] = sorted(set(old["criteria"]) - criteria)
        old["compare_with"] = [k for k, ids in coverage.items() if set(ids).intersection(old["criteria"])]
    questions = list(record.get("approval_questions", []))
    if select_split and project["swarm"]["max_agents"] != "auto":
        questions.append("Check actual capacity, reserved QA slots and local routes before approving overlap.")
    return dict(action="proposal_only", approved=False, dispatch=False, source_digest=ticket.digest([record, plan]),
                contract=contract, references=record["references"], existing=existing, basis=record["basis"],
                source_plan_digest=ticket.digest(plan), approval_questions=questions,
                critical_path=selected["critical_path"], live_eligibility="unverified",
                old_roots=[r["id"] for r in existing if not r["blockers"]],
                criteria=coverage, draft=result["draft"], first=[t["id"] for t in selected["tickets"] if not t["start"]],
                projected_peak=selected["peak"], current_project_cap=project["swarm"]["max_agents"],
                proposed_profile=dict(parallel_builders=result["parallel_builders"], ticket_checks=result["ticket_checks"]),
                supplemental=supplemental, frozen_jobs=original, collisions=split["collisions"],
                evidence=[dict(goal=s["goal"], oracle=s["oracle"], control=s["control"]) for s in surfaces],
                estimates=dict(units="relative, not measured time", single=one["elapsed"], split=choice["elapsed"],
                               single_work=one["work"], split_work=choice["work"], costs=data["costs"],
                               split_efforts=[p["effort"] for p in parts], single_effort=single["effort"]),
                gates=["Reconcile every old row, external prerequisite, partial write and human hold live.",
                       "Verify the source approval, path ownership, scoped tests, capacity and runner profile.",
                       "Approve changes before remapping IDs or publishing. Keep every integrated check."])


def preview(repo, record=None):
    try:
        project = gwstack.load_config(str(repo))
        if record is None:
            name = (project.get("linear") or {}).get("project", "")
            if not isinstance(name, str) or not re.fullmatch(r"[\w-]{1,100}", name) or not (CACHE / (name + ".json")).is_file():
                return dict(action="derive", reason="Compare cuts from approved journeys and current code in memory.")
            records = json.loads(read(CACHE.resolve(), name + ".json"))
            for record in records:
                try:
                    return compare(repo, record, project)
                except (ValueError, OSError, cut.ship.Stop):
                    continue
            raise ValueError("No matching evidence. Re-derive from the current approved inputs.")
        return compare(repo, record, project)
    except (TypeError, ValueError, KeyError, AttributeError, OSError, RuntimeError, cut.ship.Stop) as exc:
        return dict(action="revalidate", reason=str(exc))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--stdin", action="store_true", help="Compare an in-memory evidence record")
    args = parser.parse_args()
    result = preview(args.repo.resolve(), json.load(sys.stdin) if args.stdin else None)
    print(json.dumps(result))
    sys.exit(0 if result["action"] == "proposal_only" else 1)
