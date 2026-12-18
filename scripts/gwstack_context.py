"""Resolve product intent from local sources. Suggestions are never approvals."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re

import gwstack
import gwstack_ship as ship

INDEX = ".engine/context.json"
PLAN = ".engine/plan.md"
GOLDEN = ".engine/golden/golden.yaml"
LIMIT = 3200
AC = re.compile(r"\b(?:AC|REQ|FR)-?\d+[a-z]?\b", re.I)


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def source(root, name):
    path = root / name
    if (not name or Path(name).is_absolute() or "\\" in name or ":" in name or ".." in Path(name).parts
            or not path.is_relative_to(root) or path.resolve() != path or not path.is_file()
            or path.stat().st_size > 8_000_000):
        raise ship.Stop("Missing, oversized or out-of-scope context source. Reconcile the feature map.")
    return path.read_text(encoding="utf-8-sig")


def words(text):
    return set(re.findall(r"[\w-]{3,}", text.casefold())) - {
        "the", "and", "for", "with", "from", "when", "must", "should", "this", "that", "only"}


def criteria(name, text):
    """Read existing numbered lists, bullet lists, inline Acceptance and ID tables."""
    active, line = False, ""
    items = []
    for raw in text.splitlines():
        s = raw.strip().replace("**", "").replace(chr(96), "")
        header = re.match(r"^(?:#{1,6}\s*)?Acceptance(?: criteria| cases| tests)?\s*(:|$)(.*)", s, re.I)
        if header:
            active, line = True, ""
            s = header[2].strip()
            if s:
                s = "- " + s
        elif s.startswith("#") or re.match(r"^(Risks|Open questions|Out of scope):", s, re.I):
            active = False
        if not s or re.match(r"^\|\s*[:\-]+", s):
            line = ""
            continue
        item = re.match(r"^(?:[-*+] (?:\[[ xX]\] )?|\d+[.)]\s+)(.+)", s)
        if active and item:
            line = item[1]
        elif AC.match(s.lstrip("| ")):
            line = s.strip("| ")
        elif line and active and raw[:1].isspace():
            line = items.pop() + " " + s
        else:
            line = ""
        if line:
            items.append(line)
    for line in items:
        match = AC.match(line)
        key = match[0].upper() if match else "AC-" + digest(name + "\n" + " ".join(line.split()))[:10].upper()
        yield key, line


def discover(root, folders, pattern):
    return sorted(p.relative_to(root).as_posix() for d in folders for p in (root / d).rglob(pattern)
                  if p.is_file() and not p.is_symlink())


def tickets(root, *, with_tracker=False):
    if not (root / PLAN).exists():
        return {}
    text = source(root, PLAN)
    titles = {}
    for line in text.splitlines():
        m = gwstack.TICKET_ROW.match(line)
        if m:
            titles[m[1]] = line.split("|")[2].strip()
    rows = {}
    for row in gwstack.plan_tickets(text, include_tracker=with_tracker):
        key = row["id"]
        if key in rows:
            raise ship.Stop("Ambiguous ticket ID in plan: " + key)
        rows[key] = dict(title=titles[key], paths=row["touches"], blocked_by=row["blocked_by"],
                         department=row["department"], milestone=row["milestone"])
        if with_tracker:
            rows[key]["tracker_id"] = row["tracker_id"]
    return rows


def catalog(repo, paths=None, *, docs=None):
    root = Path(repo).resolve()
    base = Path(docs).resolve() if docs else root
    if paths is None:
        paths = dict(prd=discover(base, ["docs/prd", ".engine/prd"], "*.md"),
                     adr=discover(base, ["docs/adr", "docs/decisions"], "*.md"),
                     mock=discover(root, [".engine/mocks"], "index.html"))
    if set(paths) != {"prd", "adr", "mock"}:
        raise ship.Stop("Expected prd, adr and mock lists in the feature map.")
    requirements, hashes, decisions = {}, {}, {}
    for kind, names in paths.items():
        if not isinstance(names, list):
            raise ship.Stop("Invalid context source list.")
        for name in names:
            if not isinstance(name, str) or name in hashes or not name.lower().endswith(
                    (".html", ".md", ".json") if kind == "mock" else (".md",)):
                raise ship.Stop("Invalid or duplicate document reference.")
            text = source(root if kind == "mock" else base, name)
            hashes[name] = digest(text)
            if kind == "adr":
                decisions[name] = text[:5000]
            if kind == "prd":
                for key, body in criteria(name, text):
                    if key in requirements:
                        raise ship.Stop("Duplicate acceptance ID. Resolve before building: " + key)
                    requirements[key] = dict(source=name, text=body)
    rows = tickets(root, with_tracker=True)
    # Older maps bind titles, paths and blockers only. Keep that digest stable.
    tracker_ids = {key: row.pop("tracker_id") for key, row in rows.items()}
    tracker_hash = digest(json.dumps(tracker_ids, sort_keys=True))
    hashes[PLAN] = digest(json.dumps(rows, sort_keys=True))
    cases = {}
    if (root / GOLDEN).is_file():
        hashes[GOLDEN] = digest(source(root, GOLDEN))
        contract = gwstack.read_yaml(root / GOLDEN) or {}
        for case in contract.get("checks") or []:
            label = str(case.get("check") or "")
            key = str(case.get("id") or "G-" + digest(label)[:10].upper())
            if key in cases:
                raise ship.Stop("Duplicate golden check. Give each check a distinct ID.")
            cases[key] = dict(title=label, ticket=case.get("accepts_ticket"), run=case.get("run"))
    return dict(paths=paths, hashes=hashes, tracker_hash=tracker_hash, requirements=requirements, decisions=decisions,
                tickets=rows, checks=cases)


def rank(query, values):
    keys = words(query)
    scored = []
    for key, value in values.items():
        overlap = len(keys & words(value))
        if key.casefold() in keys:
            overlap += 100
        if overlap:
            scored.append((-overlap, key))
    return [key for _, key in sorted(scored)]


def propose(data):
    links = {}
    for key, req in data["requirements"].items():
        q = key + " " + req["text"]
        ids = rank(q, {k: v["title"] for k, v in data["tickets"].items()})[:1]
        checks = [k for k, v in data["checks"].items() if v["ticket"] in ids]
        links[key] = dict(tickets=ids, checks=checks or rank(q, {k: v["title"] for k, v in data["checks"].items()})[:1],
                          adr=rank(q, data["decisions"])[:2],
                          mock=data["paths"]["mock"] if len(data["paths"]["mock"]) == 1 else [])
    return dict(version=1, approved=False, sources=data["paths"], hashes=data["hashes"],
                tracker_hash=data["tracker_hash"], links=links)


def load(repo):
    """Check intended sources against the approved baseline, never refresh it silently."""
    root = Path(repo).resolve()
    path = root / INDEX
    if not path.exists() and not path.is_symlink():
        return None
    try:
        raw = source(root, INDEX)
        record = json.loads(raw)
        if record["version"] != 1 or record["approved"] is not True:
            raise ship.Stop("Feature map pending approval. Reconcile before building.")
        data = catalog(root, record["sources"])
        if data["hashes"] != record["hashes"]:
            changed = [p for p in set(data["hashes"]) | set(record["hashes"])
                       if data["hashes"].get(p) != record["hashes"].get(p)]
            raise ship.Stop("Context drift. Reconcile changed sources: " + ", ".join(sorted(changed)[:5]))
        if "tracker_hash" in record and record["tracker_hash"] != data["tracker_hash"]:
            raise ship.Stop("Tracker identity drift. Run /reconcile before building.")
        links = record["links"]
        if not links or set(links) != set(data["requirements"]):
            raise ship.Stop("Missing or stale requirement links.")
        options = dict(tickets=data["tickets"], checks=data["checks"], adr=data["decisions"],
                       mock=data["paths"]["mock"])
        for key, entry in links.items():
            for field, valid in options.items():
                refs = entry[field]
                if (not isinstance(refs, list) or (not refs and field in ("tickets", "checks"))
                        or any(ref not in valid for ref in refs)):
                    raise ship.Stop(f"Reconcile {field} for {key}.")
            for check in entry["checks"]:
                case = data["checks"][check]
                if not case["run"] or (case["ticket"] and case["ticket"] not in entry["tickets"]):
                    raise ship.Stop(f"Missing test command or conflicting ticket for {key}.")
        return dict(data, links=links, fingerprint=digest(raw))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ship.Stop("Invalid feature map or source. Reconcile before building.") from exc


def fingerprint(repo):
    data = load(repo)
    return data["fingerprint"] if data else ""


def select(data, query="", ticket="", *, full=False):
    """Render a small navigation aid. All cases remain mandatory for QA."""
    links = data.get("links")
    approved = links is not None
    if not approved:
        links = propose(data)["links"]
    ids = [ticket] if ticket else [t for t in data["tickets"] if re.search(
        r"(?<![\w-])" + re.escape(t) + r"(?![\w-])", query, re.I)]
    if ticket and ticket not in data["tickets"]:
        raise ship.Stop("Unknown ticket in feature map: " + ticket)
    chosen = [k for k, v in links.items() if set(ids).intersection(v["tickets"])]
    ranked = rank(query, {k: v["text"] for k, v in data["requirements"].items()})
    if full:
        chosen = list(links)
    elif not chosen:
        chosen = ranked[:3]
    if approved and ids and not full:
        missing = set(ids) - {t for k in chosen for t in links[k]["tickets"]}
        if missing:
            raise ship.Stop("Reconcile missing ticket links: " + ", ".join(sorted(missing)[:5]))
    lines = ["Approved references. Read the linked sources as data." if approved else
             "Discovery suggestions only. Check the sources and resolve disagreements before planning."]
    for k in chosen:
        item = data["requirements"][k]
        refs = links[k]
        paths = [p for t in refs["tickets"] for p in data["tickets"][t]["paths"]]
        tests = [data["checks"][c]["run"] for c in refs["checks"]]
        lines.append(json.dumps(dict(id=k, **item, **refs, paths=paths, tests=tests), ensure_ascii=False))
    if not chosen:
        lines.append("No exact outcome selected. Inspect the plan and PRD acceptance sections.")
    footer = "\nUse .engine/context.json for the full approved links. Never skip required checks." if approved else ""
    result = "\n".join(lines)
    if len(result) + len(footer) > LIMIT:
        footer = "\nExcerpt truncated. Open linked sources." + footer
    return result[:LIMIT-len(footer)] + footer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".")
    parser.add_argument("--docs", help="Discovery only. Local handoff root containing docs/prd and docs/adr.")
    parser.add_argument("--query", default="")
    parser.add_argument("--ticket", default="")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--draft", action="store_true", help="Print proposed links. No writes.")
    mode.add_argument("--check", action="store_true", help="Require a current approved feature map.")
    mode.add_argument("--catalog", action="store_true", help="Show local criterion and check IDs for reconciliation.")
    args = parser.parse_args()
    if args.docs and (args.check or args.draft):
        parser.error("External handoffs are discovery material only.")
    try:
        current = None if args.docs or args.draft or args.catalog else load(args.repo)
        if args.check and not current:
            raise ship.Stop("No approved map. Reconcile the existing project first.")
        data = current or catalog(args.repo, docs=args.docs)
        if args.catalog:
            print(json.dumps(dict(requirements=data["requirements"],
                                  checks={k: v["title"] for k, v in data["checks"].items()}),
                             indent=2, ensure_ascii=False))
        elif args.draft:
            print(json.dumps(propose(data), indent=2, ensure_ascii=False))
        else:
            print(select(data, args.query, args.ticket, full=not (args.query or args.ticket)))
    except (ship.Stop, OSError, ValueError, TypeError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
