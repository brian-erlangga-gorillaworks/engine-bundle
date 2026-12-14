"""Project saved Engine review loops and observed native Codex verifier turns."""
from __future__ import annotations

from pathlib import Path
import re

from engine_studio_pc import ISSUE_REFERENCE, SOURCE
from engine_studio_snapshot import table


PC_ID = re.compile(r"pc-worker-[0-9a-f]{24}")
REVIEW_ROLES = {
    "verifier": "Verifier", "independent verifier": "Verifier",
    "formal verifier": "Formal Verifier", "reviewer": "Reviewer",
    "independent reviewer": "Reviewer", "formal reviewer": "Formal Verifier",
}
SAVED = "saved-state"
NATIVE = "native-pc"
UNAVAILABLE = "unavailable"
PAUSED = "run-paused"
COUNT = r"([0-9]{1,5}|unknown|[-–—])"


def state_paused(text: str) -> str:
    """Why the saved v1 state says not to dispatch: a rollover or a pause in progress, else ''."""
    m = re.search(r"^\*\*Active coordinator:\*\*\s*(.+?)\s*$", text, re.M)
    if m and "rolling over" in m.group(1).lower():
        return "the coordinator is rolling over"
    sec = re.search(r"^##\s+Paused for handoff\s*$(.*?)(?=^##\s|\Z)", text, re.M | re.S | re.I)
    if sec and re.search(r"^\s*[-*]\s+\S+-\d+", sec.group(1), re.M):
        return "the run is paused for handoff"
    return ""


def ticket(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip().upper()
    return value if ISSUE_REFERENCE.fullmatch(value) else None


def status_from_step(value: str) -> tuple[str, str | None]:
    # Classify the recorded stage, without exporting the state document's prose.
    step = value.strip().strip("`").casefold()
    waiting = re.match(r"^waiting(?:\s*:\s*([a-z]+)|\b)", step)
    if waiting:
        detail = {
            "ci": "Waiting for CI.", "owner": "Waiting for the owner.",
            "slot": "Waiting for a work slot.", "developer": "Waiting for a developer.",
        }
        return "waiting", detail.get(waiting[1], "Waiting for the recorded handoff.")
    if re.match(r"^builder\s+(?:fix(?:es|ing)?|address(?:es|ing)?|correct(?:s|ing)?|repair(?:s|ing)?)\b", step):
        return "builder-fixing", "Builder applies review fixes."
    if re.match(
        r"^(?:(?:formal[ -])?(?:verifier|reviewer)\s+(?:round|review(?:s|ing)?|"
        r"verif(?:y|ies|ying)|re[ -]?verif(?:y|ies|ying))|re[ -]?verif(?:y|ies|ying))\b",
        step,
    ):
        return "verifying", "Verifier reviews the candidate."
    return "unknown", None


def recorded_number(value: str) -> int | None:
    return int(value) if value.isascii() and value.isdecimal() else None


def saved_fields(row: dict[str, str]) -> dict:
    round_cell = re.fullmatch(r"([0-9]{1,5})(?:\s+\([^\r\n]*\))?", row.get("Round", "").strip("` "))
    sha = row.get("Last sha", "").strip("` ").lower()
    counts = re.fullmatch(
        rf"(?:red\s*:?\s*)?{COUNT}(?:\s+reds?)?\s*/\s*(?:amber\s*:?\s*)?{COUNT}(?:\s+ambers?)?",
        row.get("Open red / amber", "").strip("` "), re.I,
    )
    status, next_step = status_from_step(row.get("Next step, owner", ""))
    return {
        "round": recorded_number(round_cell[1]) if round_cell else None,
        "sha": sha if re.fullmatch(r"[0-9a-f]{7,64}", sha) else None,
        "reds": recorded_number(counts[1]) if counts else None,
        "ambers": recorded_number(counts[2]) if counts else None,
        "status": status, "nextStep": next_step,
    }


def load_rows(path: Path | None, run: str | None) -> tuple[list[dict], bool]:
    if path is None:
        return [], False
    try:
        saved = Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        return [], False
    heading = re.search(r"(?m)^# Engine state:[ \t]+([^\r\n]+)", saved)
    if not heading or (run is not None and heading[1].strip() != run):
        return [], False
    paused = bool(state_paused(saved))
    try:
        return table(saved, "In flight", {"Ticket"}), paused
    except ValueError:
        return [], paused


def recorded_seats(row: dict[str, str], issue: str) -> list[dict]:
    seats = []
    for role in ("Builder", "Verifier"):
        value = row.get(role, "").strip("` -–—").casefold()
        if (value not in ("", "?", "unknown", "none", "n/a", "unassigned", "pending", "tbd", "recorded",
                          "not assigned", "no verifier", "verifier", "builder")
                and not value.startswith("<")):
            seats.append({"id": f"saved-{issue}-{role.lower()}", "role": role, "active": False, "source": SAVED})
    return seats


def native_seats(workers: list[dict]) -> dict[str, tuple[str | None, str]]:
    seats = {}
    for worker in workers:
        if (not isinstance(worker, dict) or worker.get("source") != SOURCE
                or worker.get("status") != "active" or worker.get("recordedStatus") != "inProgress"):
            continue
        ident, role = worker.get("id"), worker.get("role")
        if not isinstance(ident, str) or not PC_ID.fullmatch(ident) or not isinstance(role, str):
            continue
        role_key = " ".join(re.split(r"[\s_-]+", role.casefold().strip()))
        normalized = REVIEW_ROLES.get(role_key, "Builder" if role_key == "builder" else "")
        if normalized:
            issue = ticket(worker.get("issue"))
            # An invalid nonempty assignment is different from an absent one.
            if issue is not None or worker.get("issue") in (None, ""):
                seats[ident] = issue, normalized
    return seats


def build_loops(workers: list[dict], state_path: Path | None = None, paused: bool = False,
                pc_connected: bool = False, *, run: str | None = None) -> list[dict]:
    """Explain review stages and active verifier turns without granting review authority.

    Only native active turns with an explicitly recorded verifier, formal verifier or
    reviewer role count as active verification. Saved rows describe the recorded stage.
    """
    rows, saved_pause = load_rows(state_path, run)
    paused = paused or saved_pause
    by_issue: dict[str, dict] = {}
    for row in rows:
        cell = row["Ticket"].strip("` ")
        link = re.fullmatch(r"\[([^\]]+)\]\([^)]+\)", cell)
        issue = ticket(link[1] if link else cell)
        if issue is not None:
            by_issue[issue] = row

    linked: dict[str, list[dict]] = {}
    unlinked = []
    for ident, (issue, role) in native_seats(workers if pc_connected else []).items():
        seat = {"id": ident, "role": role, "active": not paused, "source": NATIVE}
        if issue is not None and (role != "Builder" or issue in by_issue):
            linked.setdefault(issue, []).append(seat)
        elif issue is None and role != "Builder" and not paused:
            unlinked.append(seat)

    def loop(ident: str, issue: str | None, row: dict | None, current: list[dict]) -> dict | None:
        fields = saved_fields(row or {})
        seats = recorded_seats(row or {}, issue) if issue else []
        native_review = [seat for seat in current if seat["role"] != "Builder"]
        saved_review = (any(seat["role"] == "Verifier" for seat in seats)
                        or fields["status"] in ("verifying", "builder-fixing")
                        or any((fields[key] or 0) > 0 for key in ("round", "reds", "ambers")))
        if not saved_review and not native_review:
            return None
        provenance = {key: SAVED if value is not None and value != "unknown" else UNAVAILABLE
                      for key, value in fields.items()}
        seats = [seat for seat in seats if not any(other["role"] == seat["role"] for other in current)] + current
        active = any(seat["active"] for seat in native_review)
        if paused:
            fields.update(status="paused", nextStep="Run paused.")
            provenance.update(status=PAUSED, nextStep=PAUSED)
        elif active and fields["status"] == "unknown":
            fields["status"] = "verification-observed"
            provenance["status"] = NATIVE
        provenance["active"] = PAUSED if paused else NATIVE if pc_connected else UNAVAILABLE
        provenance["seats"] = sorted({seat["source"] for seat in seats})
        return {"id": ident, "issue": issue, "active": active, **fields, "seats": seats, "provenance": provenance}

    loops = [entry for issue in dict.fromkeys((*by_issue, *linked))
             if (entry := loop(f"ticket-{issue}", issue, by_issue.get(issue), linked.get(issue, []))) is not None]
    loops.extend(entry for seat in unlinked if (entry := loop(f"unlinked-{seat['id']}", None, None, [seat])) is not None)
    return sorted(loops, key=lambda row: (not row["active"], row["issue"] is None))
