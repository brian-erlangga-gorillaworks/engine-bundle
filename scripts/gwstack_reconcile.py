"""Read-only evidence for /reconcile. No model, network, approval or tracker writes."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

import gwstack
import gwstack_context as context
import gwstack_ship as ship
import gwstack_ownership as owners


def alternatives(root, bound):
    """Consider sibling versions of this feature only. Newer does not imply approved."""
    candidates = set()
    for name in bound:
        path = Path(name)
        match = re.fullmatch(r"v(\d+)", path.parent.name, re.I)
        folder = root / path.parent.parent
        if not match or not folder.is_dir() or folder.resolve() != folder:
            continue
        for entry in folder.iterdir():
            other = re.fullmatch(r"v(\d+)", entry.name, re.I)
            if other and int(other[1]) > int(match[1]):
                new = entry / path.name
                if new.resolve() == new and new.is_file():
                    candidates.add(new.relative_to(root).as_posix())
    return sorted(candidates.difference(bound))


def inspect(repo, *, mock=None, tracker=None):
    root = Path(repo).resolve()
    if not root.is_dir():
        raise ValueError("Missing repository")
    result = dict(action="report_only", dispatch=False, approved=False,
                  semantic_review="required", tracker="unverified", holds=[])
    holds = result["holds"]
    if owners.load(root):
        rows = gwstack.plan_tickets(context.source(root, context.PLAN), strict=True) if (root / context.PLAN).exists() else []
        result["ownership"] = owners.summary(root, rows)
        holds.append("Keep hill-climb scope separate. Require reviewed integration or release before final QA.")
    index = root / context.INDEX
    if index.exists() or index.is_symlink():
        record = json.loads(context.source(root, context.INDEX))
        sources = record["sources"]
        data = context.catalog(root, sources)
        result["changed_sources"] = sorted(k for k in set(data["hashes"]) | set(record["hashes"])
                                           if data["hashes"].get(k) != record["hashes"].get(k))
        try:
            current = context.load(root)
        except ship.Stop as exc:
            holds.append(str(exc))
            current = None
        result["baseline"] = "current" if current else "stale_or_pending"
        links = record["links"]
        result["tracker_ids_bound"] = "tracker_hash" in record
    else:
        result["baseline"] = "missing"
        holds.append("No approved map. Recover sources and propose links first.")
        data = context.catalog(root)
        links = {}
    bound = data["paths"]["mock"] if result["baseline"] != "missing" else []
    result["sources"] = data["paths"]
    result["unbound_versions"] = alternatives(root, bound)
    if mock:
        mock = str(mock)
        if Path(mock).suffix.lower() not in (".html", ".json", ".md"):
            raise ValueError("Unsupported mock type")
        result["candidate"] = dict(path=mock, digest=context.digest(context.source(root, mock)),
                                   in_map=mock in bound)
        if mock not in bound:
            holds.append("Compare the selected mock with the map before adoption.")
    if result["unbound_versions"]:
        holds.append("Check the approval status of newer mock versions. Do not infer approval from filenames.")

    requirements = set(data["requirements"])
    cases, tickets = data["checks"], data["tickets"]
    result["requirements"] = len(requirements)
    result["unlinked"] = sorted(requirements - links.keys())
    result["retired_or_changed"] = sorted(links.keys() - requirements)
    prototype, missing = set(), set()
    mock_dirs = {str(Path(path).parent).replace("\\", "/") + "/" for path in bound
                 if Path(path).name == "index.html" and Path(path).parent != Path(".")}
    by_ticket = {}
    for link in links.values():
        ids = link["tickets"]
        checks = link["checks"]
        for ticket in ids:
            by_ticket.setdefault(ticket, set()).update(checks)
        for check in checks:
            run = cases.get(check, {}).get("run")
            if not run:
                missing.add(check)
            elif any(folder in run.replace("\\", "/") for folder in mock_dirs | {".engine/mocks/"}):
                prototype.add(check)
    result["unmapped_tickets"] = sorted(tickets.keys() - by_ticket.keys())
    result["missing_checks"] = sorted(missing)
    result["prototype_only_requirements"] = sorted(
        k for k, v in links.items() if v["checks"] and set(v["checks"]) <= prototype)
    result["prototype_only_tickets"] = sorted(k for k, v in by_ticket.items() if v and v <= prototype)
    result["tickets_with_prototype_checks"] = sum(bool(v & prototype) for v in by_ticket.values())
    if result["prototype_only_requirements"] or result["prototype_only_tickets"]:
        holds.append("Prototype-only links need separate product evidence before acceptance.")
    config = root / ".engine/config.yaml"
    project = None
    if config.is_file():
        context.source(root, ".engine/config.yaml")
        project = (gwstack.load_config(str(root)).get("linear") or {}).get("project")
    if not requirements:
        holds.append("No acceptance criteria found. Recover the approved outcomes.")
    if project and result.get("tracker_ids_bound") is False:
        holds.append("Legacy map. Verify issue links and bind IDs in the next reviewed map.")
    if project and tracker is None:
        holds.append("Tracker not compared. Read the configured project before proposing changes.")
    if tracker is not None:
        import gwstack_recut
        if not project or tracker["project"] != project:
            raise ValueError("Tracker source does not match configured project")
        rows = gwstack.plan_tickets(context.source(root, context.PLAN), strict=True, include_tracker=True)
        joined = gwstack_recut.reconcile(rows, tracker)
        matches = joined.pop("matches")
        joined["observations"] = [dict(ticket=m["id"], issue=m["tracker_id"], local=m["state"],
                                       observed=m["tracker_state"]) for m in matches]
        result["tracker"] = joined
        done = {"done", "completed", "closed"}
        joined["completion_mismatches"] = [m["id"] for m in matches
            if (m["state"].lower() in done) != (m["tracker_state"].lower() in done)]
        if any(joined[k] for k in ("unmatched_local", "outside_plan", "shared_links", "completion_mismatches")):
            holds.append("Resolve tracker identity or completion differences.")
    return result


def report(repo, **options):
    try:
        return inspect(repo, **options)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError, ship.Stop,
            getattr(gwstack.yaml, "YAMLError", ValueError)):
        return dict(action="report_only", dispatch=False, approved=False, baseline="unavailable",
                    holds=["Cannot compare these inputs. Check the map, paths, IDs and tracker project."])


def emit(repo, **options):
    result = report(repo, **options)
    print(json.dumps(result, indent=2))
    return 2 if result["baseline"] == "unavailable" else int(bool(result["holds"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".")
    parser.add_argument("--mock", help="Specific repository-relative candidate, never auto-approved")
    parser.add_argument("--report-only", action="store_true", help="Always read-only")
    parser.add_argument("--tracker", action="store_true", help="Compare a scoped tracker snapshot on stdin")
    args = parser.parse_args()
    try:
        snapshot = json.load(sys.stdin) if args.tracker else None
        if args.tracker and not isinstance(snapshot, dict):
            parser.error("Expected a tracker snapshot object.")
    except ValueError:
        parser.error("Invalid tracker JSON.")
    sys.exit(emit(args.repo, mock=args.mock, tracker=snapshot))
