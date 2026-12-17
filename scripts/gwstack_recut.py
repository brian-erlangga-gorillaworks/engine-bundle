"""Compare fresh outcome graphs against the same project inputs. No cached plans or writes."""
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
import gwstack_ownership as owners
from gwstack_cut import require, ticket


def read(root, name):
    path = (root / name).resolve()
    require(path.is_relative_to(root) and path.is_file(), f"Missing or invalid local input {name}")
    return path.read_text(encoding="utf-8-sig")


def fingerprint(root, names):
    pins = {}
    for name in names:
        path = (root / name).resolve()
        require(path.is_relative_to(root) and path.is_file(), f"Missing or invalid local input {name}")
        digest = hashlib.sha256()
        with path.open("rb") as file:
            for block in iter(lambda: file.read(65536), b""):
                digest.update(block)
        pins[name] = digest.hexdigest()
    return pins


def job_map(root):
    frozen, _, _ = proof.plan(str(root))
    return {k: json.dumps([[arg.replace(str(gwstack.ROOT) + "/", "<engine>/") for arg in argv], expected])
            for k, argv, expected in frozen}


def declared(root, cfg):
    """Inventory check identities even when proof.plan cannot validate the inputs."""
    folder = root / ".engine/golden"
    catalog, missing = {}, 0
    if not (folder / "golden.yaml").is_file():
        return catalog, missing
    spec = gwstack.read_yaml(folder / "golden.yaml")
    for name in ("static", "lint", "build", "test", "e2e", "e2e_full"):
        if (cfg.get("commands") or {}).get(name):
            catalog[name] = name
    for kind in ("files", "checks"):
        for i, case in enumerate(spec.get(kind) or [], 1):
            key = f"{kind}.{i}"
            catalog[key] = str(case.get("id") or key)
            if "broken_run" in case:
                catalog[key + ".broken"] = catalog[key] + ".broken"
            if kind == "files" and case.get("file"):
                path = (folder / case["file"]).resolve()
                missing += int(not path.is_relative_to(folder.resolve()) or not path.is_file())
    if (root / ".engine/evals/pipeline.yaml").is_file():
        catalog["pipeline"] = "pipeline"
    return catalog, missing


def reconcile(rows, snapshot):
    """Join an authorized read-only observation by identity. Never infer eligibility."""
    require(ticket.text(snapshot["project"]), "Identify the tracker project")
    by_id = {}
    for issue in snapshot["issues"]:
        key = issue["id"]
        require(ticket.text(key) and key not in by_id and issue["project"] == snapshot["project"]
                and isinstance(issue["state"], str) and issue["state"].strip(),
                "Duplicate, malformed or foreign tracker row")
        by_id[key] = issue["state"]
    seen, matches, unmatched = set(), [], []
    for row in rows:
        key = row["tracker_id"]
        if not key or key not in by_id:
            unmatched.append(row["id"])
            continue
        matches.append(dict(row, tracker_state=by_id[key]))
        seen.add(key)
    return dict(project=snapshot["project"], snapshot_digest=ticket.digest(snapshot), matches=matches,
                unmatched_local=unmatched, outside_plan=sorted(by_id.keys() - seen),
                shared_links=sorted(k for k in seen if sum(r["tracker_id"] == k for r in matches) > 1),
                eligibility="unverified", dispatch=False)


def inventory(repo, sources=()):
    """Return a current input binding. Never consult a project-specific solution or assume a stack."""
    root = Path(repo).resolve()
    names = set(sources)
    cfg, rows, jobs, holds = {}, [], {}, []
    for name in (".engine/config.yaml", ".engine/plan.md", ".engine/golden/golden.yaml",
                 ".engine/departments.yaml", ".engine/project.md", ".engine/evals/pipeline.yaml"):
        if (root / name).is_file():
            names.add(name)
    if ".engine/config.yaml" in names:
        cfg = gwstack.load_config(str(root))
        spec = cfg.get("spec")
        if spec and not re.match(r"^\w+://", spec) and (root / spec).is_file():
            names.add(spec)
    if ".engine/plan.md" in names:
        rows = gwstack.plan_tickets(read(root, ".engine/plan.md"), strict=True, include_tracker=True)
    catalog, missing = declared(root, cfg)
    if ".engine/golden/golden.yaml" in names and cfg:
        try:
            jobs = job_map(root)
        except cut.ship.Stop as exc:
            holds.append(f"{missing} missing or out-of-scope acceptance files." if missing else str(exc))
    if not jobs:
        holds.append("Verify the complete acceptance contract before pickup.")
    for command in jobs.values():
        argv, _ = json.loads(command)
        for arg in argv:
            if (arg and len(arg) < 240 and not arg.startswith(("<engine>/", "-")) and not Path(arg).anchor
                    and (root / arg).resolve().is_relative_to(root) and (root / arg).is_file()):
                names.add(arg)
    inputs = fingerprint(root, sorted(names))
    claims = owners.summary(root, rows)
    if claims:
        holds.append("Respect external ownership and include an integration ticket. Recheck before dispatch.")
    binding = [inputs, jobs, missing] + ([claims] if claims else [])
    return dict(action="derive", source_digest=ticket.digest(binding), sources=sorted(names), ownership=claims,
                declared_jobs=catalog, missing_files=missing, verification_bound=bool(jobs),
                existing=[dict(id=r["id"], tracker_id=r["tracker_id"], local_state=r["state"],
                               blockers=r["blocked_by"]) for r in rows],
                current_project_cap=(cfg.get("swarm") or {}).get("max_agents"), frozen_jobs=jobs, gates=holds,
                instruction="Read the approved outcomes and current code. Derive candidate graphs before scoring.")


def interfaces(parts, evidence, jobs, selected):
    """Bind shared artifacts to recovery behavior before comparing schedules."""
    def canonical(path):
        return path.replace("\\", "/").removeprefix("./").casefold()

    owner = {s: t["id"] for t in selected["tickets"] for s in t["sources"]}
    deps = {t["id"]: set(t["requires"]) for t in selected["tickets"]}
    shared = {}
    for name in evidence["available"]:
        users = [p for p in parts if name in p["requires"]]
        # A dependent combining both implementations can consume the same reference.
        ids = {owner[p["id"]] for p in users}
        users = [p for p in users if not (ids & deps[owner[p["id"]]])]
        if len({owner[p['id']] for p in users}) > 1:
            shared[name] = users
    declarations = evidence.get("interfaces", {})
    require(isinstance(declarations, dict) and declarations.keys() <= evidence["available"].keys(),
            "Unknown shared interface. Cite an available artifact.")
    for name, rule in declarations.items():
        if rule == "reference":
            continue
        require(ticket.text(name) and not re.search(r"[\r\n|]", name) and isinstance(rule, dict)
                and ticket.strings(rule["criteria"]) and rule["criteria"]
                and set(rule["criteria"]) <= set(evidence["criteria"])
                and all(not re.search(r"[\r\n|]", c) for c in rule["criteria"])
                and all(ticket.text(rule[f]) and not re.search(r"[\r\n|]", rule[f])
                        for f in ("success", "recovery")), f"Missing behavior for {name}")
    frozen = {canonical(arg) for raw in jobs.values() for arg in cut.command_key(raw)[1:]}
    holds, details = [], []
    for name, users in shared.items():
        rule = declarations.get(name)
        if rule == "reference":
            continue
        if not rule:
            holds.append(f"Classify shared input {name} as immutable reference or tested interface.")
            continue
        required = set(rule["criteria"])
        regressions = {}
        for p in users:
            path = p.get("regression")
            require(required <= set(p["criteria"]), f"{p['id']} lacks acceptance coverage for {name}")
            require(ticket.text(path) and path in p["writes"], f"{p['id']} needs writable regression for {name}")
            require(canonical(path) not in frozen, f"{p['id']} cannot edit a frozen check for {name}")
            assigned = owner[p["id"]]
            require(regressions.setdefault(canonical(path), assigned) == assigned,
                    f"Separate the regression paths for {name}")
        ids = {owner[p["id"]] for p in users}
        paths = {w for p in users for w in p["writes"]}
        joins = [p for p in selected["tickets"] if ids <= p["requires"].keys()
                 and required <= set(p["criteria"]) and paths <= set(p["writes"])]
        require(len(joins) == 1, f"Name one dependent integration owner with repair paths for {name}")
        owners = ", ".join(f"{owner[p['id']]} ({p['regression']})" for p in users)
        details.append(f"Shared interface {name} · {owners} · combined repair {joins[0]['id']}\n"
                       f"{', '.join(rule['criteria'])} · {rule['success']}\nRecovery · {rule['recovery']}")
    return holds, details


def graph(option, evidence, jobs):
    """Infer all start dependencies from missing artifacts, independent of the supplied row order."""
    units = option["work"]
    producers, parts, covered = {}, [], set()
    require(ticket.text(option["name"]) and units, "Provide a named alternative with work")
    for i, unit in enumerate(units, 1):
        key = f"P{i}"
        for name in ("provides", "requires", "criteria"):
            require(ticket.strings(unit[name]), f"Declare {name} for {key}")
        require(unit["provides"] and unit["criteria"] and ticket.text(unit["oracle"])
                and ticket.text(unit["control"]), "Missing outcome, observable proof or defect example")
        covered.update(unit["criteria"])
        for output in unit["provides"]:
            require(output not in producers and output not in evidence["available"],
                    f"Ambiguous producer for {output}")
            producers[output] = key
        require(not set(unit).intersection({"needs", "merge_after", "id"}), "Use artifact names for dependencies")
        parts.append(dict(unit, id=key, milestone=unit.get("milestone", 0), needs={}, merge_after={}))
    require(covered == set(evidence["criteria"]), "Every alternative must cover the same approved outcomes")
    for p in parts:
        for kind, refs in (("needs", p["requires"]), ("merge_after", p.get("integrate_after", []))):
            require(ticket.strings(refs), "Invalid dependencies")
            for ref in refs:
                if ref in evidence["available"]:
                    continue
                require(ref in producers, f"Missing prerequisite {ref}")
                dep = producers[ref]
                p[kind][dep] = ", ".join(filter(None, (p[kind].get(dep), ref)))
    result = cut.propose(dict(parts=parts, jobs=jobs, costs=evidence["costs"],
                              slots=evidence["slots"], automatic_capacity=evidence.get("auto") is True))
    selected = result["candidates"][result["selected"]]
    by_id = {p["id"]: p for p in parts}
    for t in selected["tickets"]:
        sources = [by_id[k] for k in t["sources"]]
        for key, field in (("criteria","criteria"), ("requires","inputs"), ("provides","provides"),
                           ("oracle","oracles"), ("control","controls")):
            t[field] = sorted({v for p in sources for v in ([p[key]] if isinstance(p[key], str) else p[key])})
    try:
        holds, agreements = interfaces(parts, evidence, jobs, selected)
    except ValueError as exc:
        holds, agreements = [str(exc)], []
    draft = result["draft"] + "".join("\n" + item + "\n" for item in agreements)
    return dict(name=option["name"], serial_elapsed=result["candidates"][0]["elapsed"],
                draft=draft, interface_gates=holds, collisions=result["collisions"], **selected,
                profile=dict(ticket_checks=result["ticket_checks"], parallel_builders=result["parallel_builders"]))


def compare(repo, evidence):
    snapshot = inventory(repo, evidence["sources"])
    require(evidence["sources"] and snapshot["source_digest"] == evidence["source_digest"],
            "Source changed. Derive the work again.")
    require(ticket.strings(evidence["criteria"]) and evidence["criteria"], "Supply the approved outcome references")
    require(isinstance(evidence["available"], dict) and all(ticket.text(k) and ticket.text(v)
            for k, v in evidence["available"].items()), "Cite evidence for each available artifact")
    jobs = dict(snapshot["frozen_jobs"])
    extra = evidence["proposed_checks"]
    reserved = jobs.keys() | snapshot["declared_jobs"].keys() | set(snapshot["declared_jobs"].values())
    require(isinstance(extra, dict) and not reserved.intersection(extra), "Cannot replace frozen checks")
    for key, argv in extra.items():
        require(ticket.text(key) and isinstance(argv, list) and argv and all(ticket.text(x) for x in argv),
                "Proposed checks require a name and argument vector")
        jobs[key] = json.dumps([argv, 0])
    options = [graph(item, evidence, jobs) for item in evidence["alternatives"]]
    require(options, "Compare at least one valid graph to its serial schedule")
    require(len({item["name"].casefold() for item in options}) == len(options), "Use distinct alternative names")
    selected = min(options, key=lambda x: (bool(x["interface_gates"]), x["elapsed"], x["work"], x["peak"], len(x["tickets"])))
    require(not selected["interface_gates"], " ".join(selected["interface_gates"]))
    used = {k for t in selected["tickets"] for k in t["checks"]}
    additions = {k: v for k,v in extra.items() if k in used or k.removesuffix(".broken") in used}
    deferred = [t["id"] for t in selected["tickets"] if any(
        owners.conflicts(c, t["id"], t["writes"], t["checks"]) for c in snapshot["ownership"])]
    return dict(snapshot, reserved=deferred, action="proposal_only", approved=False, dispatch=False, live_eligibility="unverified",
                input_digest=ticket.digest(evidence), alternatives=options, recommendation=selected["name"],
                proposed_checks=additions, final_jobs=sorted((snapshot["frozen_jobs"] or snapshot["declared_jobs"]).keys() | additions.keys()),
                costs=evidence["costs"], units="relative effort",
                first=[t["id"] for t in selected["tickets"] if not t["start"] and t["id"] not in deferred],
                projected_peak=selected["peak"], proposed_profile=selected["profile"], draft=selected["draft"])


def preview(repo, record=None, sources=()):
    try:
        return compare(repo, record) if record is not None else inventory(repo, sources)
    except (TypeError, ValueError, KeyError, AttributeError, OSError, RuntimeError, cut.ship.Stop) as exc:
        return dict(action="revalidate", reason=str(exc))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--source", action="append", default=[])
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--stdin", action="store_true", help="Score freshly derived alternatives")
    modes.add_argument("--tracker", action="store_true", help="Compare tracker snapshot from stdin without writes")
    args = parser.parse_args()
    result = preview(args.repo, json.load(sys.stdin) if args.stdin else None, args.source)
    if args.tracker and result["action"] == "derive":
        try:
            result["tracker"] = reconcile(result["existing"], json.load(sys.stdin))
        except (KeyError, ValueError, TypeError, RuntimeError, cut.ship.Stop) as exc:
            result = dict(action="revalidate", reason=str(exc))
    print(json.dumps(result))
    sys.exit(int(result["action"] == "revalidate"))
