"""Summarize one actual run. Reject unmatched sessions and count cached input once."""
import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path


def publication_gaps(desk):
    """Explain missing prerequisites from the tracker. Only delivery can authorize a write."""
    tracker = desk["tracker"]
    rounds = desk["ticketRounds"]
    gaps = {}
    for unit, issues in tracker["assignments"].items():
        reviews = [row for row in rounds if row["ticket"] == unit]
        reasons = []
        if len(issues) != 1 or unit != issues[0]:
            reasons.append("Local assignment needs an explicit publication unit")
        if (len(reviews) < 2 or not all(row["verdict"] == "clean" for row in reviews[-2:])
                or not all(reviews[-1].get(k) and reviews[-1][k] == reviews[-2].get(k)
                           for k in ("head", "base"))):
            reasons.append("Two clean reviews at the same head and base are missing")
        if reasons:
            gaps[unit] = dict(issues=issues, reasons=reasons)
    return gaps


def measure(worker, desk, start):
    run = worker["marker"]["run"]
    receipts = [item for item in desk["receipts"] if item["run"] == run]
    sessions, ledger = worker["sessions"], desk["ledger"]
    if (len(receipts) != 1 or receipts[0]["sessions"] != len(sessions)
            or len(ledger) != len(sessions) or desk["tracker"]["run"] != run
            or receipts[0]["head"] != desk["head"] or worker["worker"]["head"] != desk["head"]):
        raise ValueError("Unmatched run, revision or session inventory")
    receipt = receipts[0]
    finish = receipt["at"]
    if not start.tzinfo or start.timestamp() >= finish:
        raise ValueError("Supply the timestamp of dispatch with offset")
    groups, models, periods = {}, {}, []
    for session, call in zip(sessions, ledger):
        if (any(session[key] != call[key] for key in ("spell", "at", "seconds", "tokens_in", "tokens_out"))
                or session["report"]["head"] != call["head"] or not session["launched"]):
            raise ValueError("Unmatched model call")
        end = datetime.fromisoformat(session["at"]).timestamp()
        elapsed = session["seconds"]
        if elapsed <= 0 or end > finish+1 or end-elapsed < start.timestamp()-1:
            raise ValueError("Session outside recorded interval")
        periods.append((end-elapsed, end))
        role = call["spell"]
        if role == "ship":
            role = "ticket-build" if call["ticket"] else "feature-build-or-repair"
        elif role == "review":
            role = "repair-review" if call["repairReview"] else ("ticket-review" if call["ticket"] else "final-review")
        cache, inp, output = (session[k] for k in ("tokens_cache_read", "tokens_in", "tokens_out"))
        if not (0 <= cache <= inp and output >= 0):
            raise ValueError("Inconsistent usage")
        for store, label in ((groups, role), (models, call["model"]+" "+call["effort"])):
            store.setdefault(label, Counter()).update(calls=1, tokens=inp+output,
                cached_input=cache, fresh_input=inp-cache, output=output, agent_seconds=elapsed)
    covered, last = 0, start.timestamp()
    for left, right in sorted(periods):
        covered += max(0, right-max(last,left))
        last = max(right,last)
    total = sum(groups.values(), Counter())
    duration = finish-start.timestamp()
    return dict(run=run, engine=desk["engine"], starter=desk["starter"], head=desk["head"],
                state=receipt["state"], dispatch_to_receipt_seconds=duration,
                model_active_seconds=round(covered,1), between_calls_seconds=round(duration-covered,1),
                overlapping_seconds=round(total["agent_seconds"]-covered,1),
                total=total, phases=groups, models=models, publication_gaps=publication_gaps(desk))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--dispatch", type=datetime.fromisoformat, required=True)
    args = parser.parse_args()
    pair = [json.loads((args.folder / name).read_bytes()) for name in ("worker-readback.json", "terminal.json")]
    print(json.dumps(measure(*pair, args.dispatch), indent=2))
