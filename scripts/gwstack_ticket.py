"""Offline proposal and single-issue pickup checks. The calling connector owns live reads and identity."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time

RISKS = ("account_or_secret", "sensitive_or_settings", "human_judgment",
         "second_repo", "design_decision", "migration_contention")
HOLDS = {"needs owner", "needs-owner", "agent-blocked", "blocked", "external-dep",
         "proof-owed", "checkpoint", "needs-human-review"}


def held(labels):
    return bool(labels & HOLDS) or any(t.startswith("⏸") for t in labels)


def text(value):
    return isinstance(value, str) and value.strip().casefold() not in {
        "", "none", "tbd", "unknown", "n/a", "?", "todo", "pending"}


def strings(values):
    return isinstance(values, list) and all(map(text, values)) and len(set(values)) == len(values)


def digest(ticket):
    return hashlib.sha256(json.dumps(ticket, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def propose(ticket):
    """Check evidence shape, never decide that a human approved a ticket."""
    missing = [k for k in ("issue", "team", "project", "problem", "goal", "start", "rules", "excluded")
               if not text(ticket.get(k))]
    for field in ("touches", "context", "dependencies", "decisions"):
        items = ticket.get(field)
        if (not strings(items) or (field in ("touches", "context") and not items)
                or (field == "dependencies" and ticket.get("issue") in items)):
            missing.append(field)
    cases = ticket.get("acceptance")
    if not isinstance(cases, list) or not cases or not all(
            isinstance(case, dict) and all(text(case.get(k)) for k in ("criterion", "expected", "proof"))
            for case in cases):
        missing.append("acceptance")
    if ticket.get("context_approved") is not True:
        missing.append("context approval")
    if ticket.get("decisions"):
        missing.append("owner decision")
    risks = ticket.get("risks")
    local = []
    for name in RISKS:
        check = risks.get(name) if isinstance(risks, dict) else None
        if not isinstance(check, dict) or type(check.get("yes")) is not bool or not text(check.get("why")):
            missing.append(name)
        elif check["yes"]:
            local.append(name)
    return {"action": "hold" if missing else "local" if local else "propose_only",
            "missing": missing, "local_reasons": local, "digest": digest(ticket)}


def pickup(ticket, owner, read_live, *, now=time.time):
    """Compare a trusted human decision with one newly normalized issue. No side effects."""
    def hold(reason):
        return {"action": "hold", "reason": reason}

    proposed = propose(ticket)
    if proposed["action"] != "propose_only":
        return hold("unresolved or local-only ticket")
    if (owner.get("human_verified") is not True or not text(owner.get("approval_ref"))
            or not text(owner.get("assignee")) or owner.get("digest") != proposed["digest"]):
        return hold("missing human approval of this scope")
    live = read_live(ticket["issue"])
    stamp = live.get("read_at")
    if type(stamp) not in (int, float) or not 0 <= now() - stamp <= 60:
        return hold("require a fresh connector read")
    if live.get("complete") is not True or digest(live.get("ticket")) != proposed["digest"]:
        return hold("incomplete read or ticket, scope, rules or context changed")
    labels = live.get("labels")
    if not strings(labels):
        return hold("unknown labels")
    tags = {label.strip().casefold() for label in labels}
    if ("agent-ready" not in tags or held(tags) or tags & {"gw:ship", "gw:loop"}
            or live.get("state") != "Todo" or live.get("assignee") != owner["assignee"]):
        return hold("check owner label, holds, assignment and status")
    blockers = live.get("blocked_by")
    if (not isinstance(blockers, dict) or set(blockers) != set(ticket["dependencies"])
            or any(state != "completed" for state in blockers.values())):
        return hold("incomplete, changed or open blocking relations")
    for check in ("access", "conflict_free", "review_capacity", "repo_adopted"):
        if live.get(check) is not True:
            return hold("recheck " + check)
    return {"action": "eligible_one", "issue": ticket["issue"], "digest": proposed["digest"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("propose", "check-pickup"))
    args = parser.parse_args()
    try:
        data = json.load(sys.stdin)
        result = (propose(data) if args.mode == "propose" else
                  pickup(data["ticket"], data["owner"], lambda _: data["live"]))
    except (ValueError, KeyError, TypeError, AttributeError, OSError):
        result = {"action": "hold", "reason": "missing or malformed ticket evidence"}
    print(json.dumps(result))
    return int(result["action"] == "hold")


if __name__ == "__main__":
    sys.exit(main())
