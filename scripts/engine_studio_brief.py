"""Build a read-only owner steering brief from one normalized Studio snapshot."""
from __future__ import annotations

from collections import Counter
import re
from urllib.parse import urlsplit

from engine_studio_pc import ISSUE_REFERENCE
from engine_studio_proofs import KINDS, REVISION, STATUSES, _is_evidence_url
from engine_studio_snapshot import safe_url, text, timestamp, utc


FINISHED = {"done", "completed", "closed", "merged"}
CANCELED = {"canceled", "cancelled"}
DUPLICATES = {"duplicate", "duplicates"}
STAGES = {
    "plan": "Planning", "planning": "Planning", "adopt": "Adoption",
    "plan gate": "Plan gate", "adoption gate": "Adoption gate", "design": "Design",
    "build": "Build", "verify": "Verification", "release": "Release",
}


def rows(value: object) -> list[dict]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def iso(value: object) -> str | None:
    stamp = timestamp(value)
    return utc(stamp) if stamp is not None else None


def issue_ref(value: object) -> str | None:
    value = text(value, limit=32).upper()
    return value if ISSUE_REFERENCE.fullmatch(value) else None


def evidence_url(value: object, issue: str | None) -> str | None:
    if isinstance(value, str) and _is_evidence_url(value, issue or ""):
        return value
    return (safe_url(value, issue) or None) if issue else None


def recorded_revision(value: object) -> str | None:
    return value if isinstance(value, str) and REVISION.fullmatch(value) else None


def issue_delivery(evidence: dict, items: dict) -> dict:
    source = evidence.get("Issue data")
    scope = evidence.get("Issue project scope")
    capture = iso(evidence.get("Issue export captured"))
    available = source == "Saved Linear issue fields"
    delivery = {
        "available": available, "source": source or "Unavailable", "scope": scope,
        "capturedAt": capture, "observed": len(items) if available or items else None,
        "total": None, "done": None, "open": None, "excluded": None,
        "percent": None, "byStatus": [], "milestones": [], "milestoneCoverage": None,
    }
    if not available:
        return delivery

    statuses: Counter[str] = Counter()
    groups: dict[str | None, Counter[str]] = {}
    excluded = 0
    for item in items.values():
        status = text(item.get("status"), "Unknown", limit=50).casefold()
        if status in CANCELED or status in DUPLICATES:
            excluded += 1
            continue
        statuses[status] += 1
        milestone = text(item.get("milestone"), limit=80) or None
        groups.setdefault(milestone, Counter())[status] += 1
    total = sum(statuses.values())
    done = sum(statuses[status] for status in FINISHED)
    milestone_coverage = sum(sum(group.values()) for key, group in groups.items() if key is not None)
    milestones = []
    if milestone_coverage:
        for milestone, group in sorted(groups.items(), key=lambda item: (item[0] is None, item[0] or "")):
            group_total = sum(group.values())
            group_done = sum(group[status] for status in FINISHED)
            milestones.append({"name": milestone, "total": group_total, "done": group_done,
                               "open": group_total - group_done, "percent": round(100 * group_done / group_total, 1)})
    delivery.update(
        total=total, done=done, open=total - done, excluded=excluded,
        percent=round(100 * done / total, 1) if total else None,
        byStatus=[{"status": status.title(), "count": count} for status, count in sorted(statuses.items()) if count],
        milestones=milestones, milestoneCoverage=milestone_coverage or None,
    )
    return delivery


def issue_rows(snapshot: dict) -> dict:
    return {ident: item for item in rows(snapshot.get("items")) if (ident := issue_ref(item.get("id")))}


def receipt_rows(value: object, *, review: bool = False) -> list[dict]:
    output = []
    for source in rows(value):
        title = text(source.get("title"), limit=160)
        status = text(source.get("status"), limit=20).lower()
        kind = text(source.get("kind"), limit=30)
        revision = recorded_revision(source.get("revision"))
        if not title or status not in STATUSES or not revision or (not review and kind not in KINDS):
            continue
        issue = issue_ref(source.get("issue"))
        record = {"title": title, "status": status, "revision": revision, "issue": issue,
                  "url": evidence_url(source.get("url"), issue)}
        if review:
            record["at"] = iso(source.get("at"))
        else:
            record["kind"] = kind
        if record not in output:
            output.append(record)
    return output


def verdict(receipts: list[dict], kind: str | None = None) -> str:
    states = {item["status"] for item in receipts if kind is None or item.get("kind") == kind}
    return next((state for state in ("failed", "pending", "proven") if state in states), "unknown")


def proof_summary(snapshot: dict) -> dict:
    receipts = receipt_rows(snapshot.get("proofs"))
    counts = Counter(receipt["status"] for receipt in receipts)
    ui, saved, e2e = (verdict(receipts, kind) for kind in ("ui-workflow", "persisted-result", "end-to-end"))
    revisions = {
        kind: {(receipt["revision"].lower(), receipt["issue"]) for receipt in receipts
               if receipt["kind"] == kind and receipt["status"] == "proven"
               and re.fullmatch(r"[0-9a-fA-F]{7,64}", receipt["revision"])}
        for kind in ("persisted-result", "end-to-end")
    }
    paired = sorted({pair[0] for pair in revisions["persisted-result"] & revisions["end-to-end"]})
    if saved in ("pending", "failed"):
        demo = {"status": "blocked", "label": "Saved-outcome demo not proven",
                "reason": f"The recorded persisted-result check is {saved}."}
    elif e2e in ("pending", "failed"):
        demo = {"status": "blocked", "label": "Full demo not proven",
                "reason": f"The recorded end-to-end check is {e2e}."}
    elif paired:
        demo = {"status": "receipt-backed", "label": "Match the demo to the verified revision",
                "reason": "End-to-end and saved-result receipts agree on revision "
                          + ", ".join(paired[:3]) + ". Confirm the demo target and owner clearance."}
    else:
        reason = ("UI workflow proof is available. A full demo still needs matching end-to-end and saved-result receipts."
                  if ui == "proven" else "No matching end-to-end and saved-result receipts are recorded.")
        demo = {"status": "not-established", "label": "Full demo evidence incomplete", "reason": reason}
    return {
        "status": verdict(receipts), "counts": {status: counts[status] for status in ("proven", "pending", "failed")}
        if receipts else None,
        "uiWorkflow": ui, "persistedResult": saved, "endToEnd": e2e, "demo": demo, "receipts": receipts,
    }


def review_summary(snapshot: dict) -> dict:
    receipts = receipt_rows(snapshot.get("independentReview"), review=True)
    loops = rows(snapshot.get("loops"))
    # Visibility of an active verifier is evidence of activity, not a disposition.
    native = [loop for loop in loops if loop.get("active") is True
              and isinstance(loop.get("provenance"), dict) and loop["provenance"].get("active") == "native-pc"]
    saved = [loop for loop in loops if isinstance(loop.get("provenance"), dict)
             and ("saved-state" in loop["provenance"].values()
                  or "saved-state" in (loop["provenance"].get("seats") or []))]
    active = len(native) if native or isinstance(snapshot.get("pc"), dict) and snapshot["pc"].get("available") is True else None
    findings = {"scope": "Visible review loops only", "redCoverage": 0, "amberCoverage": 0}
    for key, coverage in (("reds", "redCoverage"), ("ambers", "amberCoverage")):
        counts = [row[key] for row in loops if type(row.get(key)) is int and row[key] >= 0
                  and isinstance(row.get("provenance"), dict) and row["provenance"].get(key) == "saved-state"]
        findings[key] = sum(counts) if counts else None
        findings[coverage] = len(counts)
    status = "active" if active else "recorded" if saved or receipts else "unknown"
    return {"status": status, "active": active, "recorded": len(saved) if saved else None,
            "openFindings": findings, "disposition": verdict(receipts), "receipts": receipts}


def run_stage(snapshot: dict, pickup: dict, evidence: dict) -> dict:
    if snapshot.get("runState") == "paused" or pickup.get("status") == "paused":
        return {"status": "paused", "label": "Paused", "source": "Run view" if snapshot.get("runState") == "paused"
                else "Saved Engine Ledger", "capturedAt": None if snapshot.get("runState") == "paused" else iso(pickup.get("capturedAt"))}
    phase = text(pickup.get("phase"), limit=40).lower()
    if phase:
        return {"status": "phase-held" if pickup.get("status") == "phase-held" else "recorded",
                "label": STAGES.get(phase, phase.capitalize()), "source": "Saved Engine Ledger",
                "capturedAt": iso(pickup.get("capturedAt"))}
    return {"status": "unknown", "label": "Stage unrecorded", "source": "Saved Engine state" if
            evidence.get("Saved state updated") else "Unavailable", "capturedAt": None}


def steering(snapshot: dict, pickup: dict, stage: dict, proof: dict, items: dict,
             context: dict) -> tuple[list[dict], list[dict], list[dict]]:
    blockers: list[dict] = []
    actions: list[dict] = []

    def add_blocker(title: str, kind: str, source: str, issue: str | None = None, url: str | None = None) -> None:
        item = {"title": title, "kind": kind, "issue": issue, "url": url or issue_link(items, issue), "source": source}
        if item not in blockers:
            blockers.append(item)

    def add_action(title: str, source: str, issue: str | None = None, url: str | None = None, *, owner: bool = False) -> None:
        item = {"title": title, "issue": issue, "url": url or issue_link(items, issue), "source": source,
                "audience": "owner" if owner else "engineering"}
        if item not in actions:
            actions.append(item)

    if context["ownerDecision"]:
        add_action(context["ownerDecision"], "Explicit owner context", owner=True)
    for step in context["nextEngineering"]:
        add_action(step, "Explicit owner context")
    if stage["status"] == "paused":
        add_blocker("The run is paused.", "pause", stage["source"])
    for receipt in sorted(proof["receipts"], key=lambda value: value["kind"] != "persisted-result"):
        if receipt["status"] not in ("pending", "failed"):
            continue
        issue, url = receipt["issue"], receipt["url"]
        add_blocker(f'{receipt["title"]} ({receipt["status"]})', "proof", "Proof receipts", issue, url)
        add_action("Obtain the recorded proof." if receipt["status"] == "pending" else
                   "Resolve the failed proof and rerun its check.", "Proof receipts", issue, url)
    if proof["persistedResult"] == "unknown":
        add_action("Record the expected saved outcome on the proposed demo revision.", "Evidence gap")
    if stage["status"] == "phase-held":
        add_blocker("The saved pickup queue is held by the recorded phase.", "pickup", "Saved Engine Ledger")
        add_action("Confirm the current phase before allocating pickup slots.", "Saved Engine Ledger")
    elif pickup.get("status") == "slots-full":
        add_blocker("No pickup slots were free in the saved ledger.", "pickup", "Saved Engine Ledger")
    for row in rows(pickup.get("ranked")) + rows(pickup.get("waiting")):
        issue = issue_ref(row.get("id"))
        reason = text(row.get("recordedReason"), limit=150)
        if issue and reason:
            add_blocker(reason, "pickup", "Saved Engine Ledger", issue)
            if row.get("openBlockers"):
                add_action("Resolve the recorded pickup dependencies.", "Saved Engine Ledger", issue)
        elif issue and row.get("unverifiedBlockers"):
            add_blocker("Dependency evidence is incomplete.", "pickup", "Saved Engine Ledger", issue)
    for row in rows(snapshot.get("loops")):
        known = [row.get(key) for key in ("reds", "ambers")]
        issue = issue_ref(row.get("issue"))
        if issue and any(type(value) is int and value > 0 for value in known):
            add_blocker("Open findings in recorded review loop.", "review", "Saved Engine state", issue)
    if proof["demo"]["status"] == "receipt-backed":
        add_action("Match the demo target to the receipts and confirm clearance.", "Proof receipts")
    return blockers[:8], [row for row in actions if row["audience"] == "owner"][:5], [
        row for row in actions if row["audience"] == "engineering"][:5]


def issue_link(items: dict, issue: str | None) -> str | None:
    return evidence_url(items.get(issue, {}).get("url"), issue)


def decisions(snapshot: dict) -> list[dict]:
    output = []
    for row in rows(snapshot.get("ownerDecisions")):
        title = text(row.get("title"), limit=160)
        status = text(row.get("status"), limit=30).lower()
        if not title or status not in {"recorded", "held", "approved", "declined", "pending", "released"}:
            continue
        issue = issue_ref(row.get("issue"))
        output.append({"title": title, "at": iso(row.get("at")), "issue": issue,
                       "url": evidence_url(row.get("url"), issue), "status": status})
    return sorted(output, key=lambda row: row["at"] or "", reverse=True)[:6]


def owner_context(value: object) -> dict:
    context = value if isinstance(value, dict) else {}

    def lines(key: str) -> list[str]:
        value = context.get(key)
        values = value if isinstance(value, list) else [value]
        return [clean for item in values if (clean := text(item, limit=360))][:5]

    return {"objective": text(context.get("objective"), limit=360) or None,
            "successCriteria": lines("successCriteria"), "nextEngineering": lines("nextEngineering"),
            "ownerDecision": text(context.get("ownerDecision"), limit=360) or None, "asOf": iso(context.get("asOf"))}


def recent_events(snapshot: dict, items: dict) -> list[dict]:
    seen = set()
    events = []
    for row in rows(snapshot.get("events")):
        issue, at = issue_ref(row.get("issue")), iso(row.get("at"))
        title = text(row.get("title"), limit=160)
        if not issue or not title or not at or title.casefold() == "issue updated":
            continue
        key = title, issue, at
        if key not in seen:
            seen.add(key)
            events.append({"title": title, "at": at, "issue": issue,
                           "url": evidence_url(row.get("url"), issue) or issue_link(items, issue),
                           "source": text(row.get("source"), "Saved activity", limit=60)})
    return sorted(events, key=lambda row: row["at"], reverse=True)[:5]


def source_links(snapshot: dict) -> list[dict]:
    links = []
    for key, label, site, route in (
        ("projectUrl", "Project", "linear.app", "project"),
        ("featureUrl", "Feature branch", "github.com", "tree"),
    ):
        value = safe_url(snapshot.get(key))
        if value:
            parsed = urlsplit(value)
            if parsed.netloc == site and route in parsed.path.split("/"):
                links.append({"label": label, "url": value})
    return links


def brief_text(brief: dict) -> str:
    delivery, stage, proof, review = (brief[key] for key in ("delivery", "stage", "proof", "review"))
    progress = "Project issue inventory unavailable."
    if delivery["available"]:
        percentage = f' ({delivery["percent"]:g}%)' if delivery["percent"] is not None else ""
        progress = (f'{delivery["done"]} of {delivery["total"]} issues complete{percentage}. '
                    f'{delivery["excluded"]} canceled or duplicate excluded.')
    lines = [f'{brief["feature"]} — owner steering brief',
             f'Stage · {stage["label"]}',
             f'Delivery · {progress}',
             f'Issue capture · {delivery["capturedAt"] or "Unknown"}',
             f'Demo · {proof["demo"]["label"]}. {proof["demo"]["reason"]}',
             f'Proof · UI workflow {proof["uiWorkflow"]} · saved outcome {proof["persistedResult"]} · end-to-end {proof["endToEnd"]}.',
             f'Independent review disposition · {review["disposition"]}.']
    if delivery["scope"]:
        lines.append(f'Issue scope · {delivery["scope"]}')
    if objective := brief["context"]["objective"]:
        lines.append(f'Objective · {objective}')
    if criteria := brief["context"]["successCriteria"]:
        lines.extend(("", "Success criteria", *[f"- {criterion}" for criterion in criteria]))
    if milestones := delivery["milestones"]:
        lines.extend(("", "Milestone delivery"))
        lines.extend(f'- {row["name"] or "Unassigned"} · {row["done"]} of {row["total"]} complete' for row in milestones)
    for heading, key, empty in (
        ("Recorded blockers", "blockers", "No blocker evidence supplied."),
        ("Owner action", "nextOwnerActions", "No explicit owner action recorded."),
        ("Engineering next actions", "nextEngineeringActions", "No engineering next action established."),
        ("Owner decisions", "decisions", "No explicit decision supplied."),
        ("Recent activity", "events", "No issue-linked activity supplied."),
    ):
        lines.extend(("", heading))
        lines.extend(f'- {row["issue"] + " · " if row["issue"] else ""}{row["title"]}'
                     + (f' · {row["at"]}' if row.get("at") else "")
                     for row in brief[key])
        if not brief[key]:
            lines.append(empty)
    return "\n".join(lines)


def build_brief(snapshot: dict) -> dict:
    """Return structured steering evidence and a copyable brief without writing or fetching."""
    evidence = {text(item.get("label")): text(item.get("value")) for item in rows(snapshot.get("evidence"))}
    items = issue_rows(snapshot)
    candidate = snapshot.get("pickup")
    pickup = candidate if isinstance(candidate, dict) and candidate.get("source") == "saved-engine-ledger" else {}
    stage = run_stage(snapshot, pickup, evidence)
    proof = proof_summary(snapshot)
    context = owner_context(snapshot.get("briefContext"))
    blockers, owner_actions, engineering_actions = steering(snapshot, pickup, stage, proof, items, context)
    brief = {"version": 1, "feature": text(snapshot.get("displayName")) or text(snapshot.get("feature"), "Feature not linked"),
             "repo": text(snapshot.get("repo")) or None, "asOf": iso(snapshot.get("asOf")),
             "stage": stage, "delivery": issue_delivery(evidence, items), "proof": proof, "context": context,
             "review": review_summary(snapshot), "blockers": blockers, "nextActions": owner_actions + engineering_actions,
             "nextOwnerActions": owner_actions, "nextEngineeringActions": engineering_actions,
             "decisions": decisions(snapshot), "events": recent_events(snapshot, items), "links": source_links(snapshot)}
    brief["text"] = brief_text(brief)
    return brief
