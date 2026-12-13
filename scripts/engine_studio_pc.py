"""Read local Codex turn metadata for a Studio scope, without opening transcripts."""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3


MAX_WORKERS = 256
PC_RECENT_MINUTES = 60
TURNS_PER_WORKER = 10
MAX_EVENTS = 100
MAX_ASSIGNMENT_BYTES = 128 * 1024
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
ALIAS = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,59}")
TASK = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _,().+-]{0,79}")
SEAT = re.compile(r"[A-Za-z0-9_-]{1,40}")
MODEL = re.compile(r"[A-Za-z][A-Za-z0-9._-]{0,63}")
ISSUE_REFERENCE = re.compile(r"(?:[A-Z][0-9A-Z]{0,11}-[1-9][0-9]{0,8}|#[1-9][0-9]{0,8})")
RECORDED_STATES = {
    "inProgress": "active",
    "completed": "completed",
    "interrupted": "interrupted",
    "failed": "failed",
    "waiting": "waiting",
    "waitingOnApproval": "waiting",
    "waitingForInput": "waiting",
}
SOURCE = "local recorded Codex turns"
REQUIRED_COLUMNS = {
    "threads": {"id", "agent_path", "model", "updated_at", "archived"},
    "thread_spawn_edges": {"parent_thread_id", "child_thread_id"},
    "thread_turns": {"thread_id", "turn_id", "rollout_ordinal", "status", "started_at", "completed_at"},
}


class CodexPcError(ValueError):
    """A safe error message for the Studio dashboard."""


def _selection(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not UUID.fullmatch(value):
        raise CodexPcError("Choose a valid Codex thread or project UUID.")
    return value.lower()


def _public_id(kind: str, *parts: str) -> str:
    digest = hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()[:24]
    return f"pc-{kind}-{digest}"


def _time(value: object) -> datetime | None:
    # Current history records Unix seconds. Accept milliseconds if the store migrates.
    if type(value) is not int or value <= 0:
        return None
    if value >= 100_000_000_000:
        value /= 1_000
    try:
        return datetime.fromtimestamp(value, timezone.utc)
    except (OSError, OverflowError, ValueError):
        return None


def _utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _optional_label(value: object, pattern: re.Pattern[str]) -> str:
    return value if isinstance(value, str) and pattern.fullmatch(value) else ""


def _agent_seat(agent_path: object) -> str:
    if isinstance(agent_path, str) and re.fullmatch(r"/root(?:/[A-Za-z0-9_-]{1,40})+", agent_path):
        return agent_path.rsplit("/", 1)[1]
    return ""


def _assignment_fields(fields: object) -> dict[str, str]:
    patterns = {"alias": ALIAS, "role": ALIAS, "department": ALIAS, "task": TASK, "issue": ISSUE_REFERENCE}
    if not isinstance(fields, dict) or fields.keys() - patterns.keys():
        raise CodexPcError("Codex assignment metadata is unavailable or invalid.")
    cleaned = {key: _optional_label(value, patterns[key]) for key, value in fields.items()}
    if any(not label for label in cleaned.values()):
        raise CodexPcError("Codex assignment metadata is unavailable or invalid.")
    return cleaned


def _assignments(path: Path | None) -> tuple[dict, dict[str, dict[str, str]]]:
    if path is None:
        return {}, {}
    try:
        with Path(path).open("rb") as source:
            data = source.read(MAX_ASSIGNMENT_BYTES + 1)
        if len(data) > MAX_ASSIGNMENT_BYTES:
            raise ValueError
        payload = json.loads(data)
        if not isinstance(payload, dict) or type(payload.get("version")) is not int or payload["version"] != 1:
            raise ValueError
        entries = payload.get("assignments", {})
        seats = payload.get("seats", {})
        if not isinstance(entries, dict) or not isinstance(seats, dict):
            raise ValueError
        if any(not SEAT.fullmatch(name) for name in seats):
            raise ValueError
        normalized = {thread_id.lower(): fields for thread_id, fields in entries.items()}
        if len(normalized) != len(entries):
            raise ValueError
        return normalized, {name: _assignment_fields(fields) for name, fields in seats.items()}
    except (OSError, UnicodeError, ValueError, RecursionError):
        raise CodexPcError("Codex assignment metadata is unavailable or invalid.") from None


def _scope(connection: sqlite3.Connection, root: str | None, project: str | None):
    if project:
        direct, archived = connection.execute("""
            SELECT COUNT(*), COUNT(CASE WHEN archived != 0 THEN 1 END)
            FROM main.threads WHERE project_id = ?
        """, (project,)).fetchone()
        if not direct:
            raise CodexPcError("The selected project has no registered local Codex threads.")
        seeds = "SELECT id FROM main.threads WHERE project_id = ? AND archived = 0"
        child_scope = "AND (child.project_id IS NULL OR child.project_id = '' OR child.project_id = ?)"
        parameters = (project, project, MAX_WORKERS + 1)
    else:
        direct = archived = None
        seeds = "SELECT id FROM main.threads WHERE id = ? AND archived = 0"
        child_scope = ""
        parameters = (root, MAX_WORKERS + 1)

    rows = connection.execute(f"""
        WITH RECURSIVE scope(id) AS (
            {seeds}
            UNION
            SELECT child.id
            FROM scope
            JOIN main.thread_spawn_edges AS edge ON edge.parent_thread_id = scope.id
            JOIN main.threads AS child ON child.id = edge.child_thread_id
            WHERE child.archived = 0 {child_scope}
            LIMIT ?
        )
        SELECT t.id, t.agent_path, t.model, t.updated_at
        FROM scope JOIN main.threads AS t USING (id)
        ORDER BY t.id
    """, parameters).fetchall()
    if not rows and root:
        raise CodexPcError("The selected root is not registered as a non-archived local Codex thread.")
    if len(rows) > MAX_WORKERS:
        raise CodexPcError("The selected Codex scope is too large for a complete Studio snapshot.")
    return rows, direct, archived


def _whole_pc_scope(connection: sqlite3.Connection, now: datetime, match_seats: bool):
    """Select by recorded turn time, never by a thread title or file timestamp."""
    upper_ms = int(now.timestamp() * 1000)
    lower_ms = upper_ms - PC_RECENT_MINUTES * 60 * 1000
    lower_seconds, upper_seconds = (lower_ms + 999) // 1000, upper_ms // 1000
    rows = connection.execute("""
        WITH recent AS (
            SELECT thread_id, MAX(MAX(
                CASE
                    WHEN started_at BETWEEN :lower_ms AND :upper_ms THEN started_at
                    WHEN started_at BETWEEN :lower_seconds AND :upper_seconds THEN started_at * 1000
                    ELSE 0
                END,
                CASE
                    WHEN completed_at BETWEEN :lower_ms AND :upper_ms THEN completed_at
                    WHEN completed_at BETWEEN :lower_seconds AND :upper_seconds THEN completed_at * 1000
                    ELSE 0
                END
            )) AS observed_at
            FROM history.thread_turns
            WHERE started_at BETWEEN :lower_ms AND :upper_ms
               OR started_at BETWEEN :lower_seconds AND :upper_seconds
               OR completed_at BETWEEN :lower_ms AND :upper_ms
               OR completed_at BETWEEN :lower_seconds AND :upper_seconds
            GROUP BY thread_id
        )
        SELECT t.id, CASE WHEN :match_seats THEN t.agent_path END, t.model, t.updated_at, COUNT(*) OVER ()
        FROM recent JOIN main.threads AS t ON t.id = recent.thread_id
        WHERE t.archived = 0
        ORDER BY recent.observed_at DESC, t.id
        LIMIT :maximum
    """, {
        "lower_ms": lower_ms, "upper_ms": upper_ms,
        "lower_seconds": lower_seconds, "upper_seconds": upper_seconds,
        "maximum": MAX_WORKERS, "match_seats": match_seats,
    }).fetchall()
    return [row[:4] for row in rows], rows[0][4] if rows else 0


def _metadata(
    home: Path, root: str | None, project: str | None, pc_wide: bool, now: datetime, match_seats: bool,
):
    state = (home / "state_5.sqlite").absolute().as_uri() + "?mode=ro"
    history = (home / "thread_history_1.sqlite").absolute().as_uri() + "?mode=ro"
    try:
        with closing(sqlite3.connect(state, uri=True, timeout=2)) as connection:
            connection.execute("PRAGMA query_only = ON")
            connection.execute("ATTACH DATABASE ? AS history", (history,))
            connection.execute("BEGIN")
            for table, required in REQUIRED_COLUMNS.items():
                database = "history" if table == "thread_turns" else "main"
                columns = {row[1] for row in connection.execute(f"PRAGMA {database}.table_info({table})")}
                if not required.issubset(columns) or (project and table == "threads" and "project_id" not in columns):
                    raise CodexPcError("This Codex installation has an unsupported local metadata schema.")
            if pc_wide:
                rows, discovered = _whole_pc_scope(connection, now, match_seats)
                direct = archived = None
            else:
                rows, direct, archived = _scope(connection, root, project)
                discovered = len(rows)
            records = []
            for row in rows:
                thread_id = row[0]
                if root:
                    origin = "This chat" if thread_id == root else "Child agent"
                else:
                    has_parent = connection.execute("""
                        SELECT EXISTS (
                            SELECT 1 FROM main.thread_spawn_edges AS edge
                            JOIN main.threads AS parent ON parent.id = edge.parent_thread_id
                            WHERE edge.child_thread_id = ? AND parent.id != edge.child_thread_id
                        )
                    """, (thread_id,)).fetchone()[0]
                    origin = "Child agent" if has_parent else "Local session"
                turns = connection.execute("""
                    SELECT turn_id, status, started_at, completed_at
                    FROM history.thread_turns WHERE thread_id = ?
                    ORDER BY rollout_ordinal DESC, turn_id DESC LIMIT ?
                """, (thread_id, TURNS_PER_WORKER)).fetchall()
                records.append((row, turns, origin))
            return records, direct, archived, discovered
    except sqlite3.Error:
        raise CodexPcError("Could not read the local Codex metadata databases.") from None


def _worker_state(turns: list, thread_time: object, now: datetime, stale_minutes: int):
    if not turns:
        updated = _time(thread_time)
        return "unknown", "unknown", updated if updated and updated <= now else None
    _, raw, started_at, completed_at = turns[0]
    status = RECORDED_STATES.get(raw, "unknown")
    started = _time(started_at)
    completed = _time(completed_at)
    updated = completed or started

    if status == "active":
        if not started or started > now:
            status = "unknown"
        elif now - started > timedelta(minutes=stale_minutes):
            status = "stale"
    return status, raw if raw in RECORDED_STATES else "unknown", updated if updated and updated <= now else None


def _events(
    thread_id: str, worker: dict, turns: list, now: datetime, since: datetime | None,
) -> list[dict]:
    events = []
    for turn_id, recorded, started, completed in turns:
        if not isinstance(turn_id, str) or not turn_id:
            continue
        state = RECORDED_STATES.get(recorded)
        marks = [("started", _time(started))]
        if state in {"completed", "interrupted", "failed"}:
            marks.append((state, _time(completed)))
        for status, at in marks:
            if at and at <= now and (since is None or at >= since):
                events.append({
                    "id": _public_id("event", thread_id, turn_id, status),
                    "at": _utc(at),
                    "title": f"{worker['name']} turn {status}",
                    "issue": worker["issue"],
                    "workerId": worker["id"],
                    "status": status,
                    "source": SOURCE,
                })
    return events


def read_pc_snapshot(
    root_thread_id: str | None = None, *, project_id: str | None = None, pc_wide: bool = False,
    codex_home: Path | None = None, assignments: Path | None = None,
    now: datetime | None = None, stale_minutes: int = 45,
) -> dict:
    """Read one explicit scope without reading names, prompts, rollouts, or turn items."""
    root = _selection(root_thread_id)
    project = _selection(project_id)
    if sum((root is not None, project is not None, pc_wide is True)) != 1:
        raise CodexPcError("Choose exactly one Codex root thread, project, or whole-PC view.")
    if type(stale_minutes) is not int or not 1 <= stale_minutes <= 1440:
        raise CodexPcError("The Codex freshness window must be 1–1440 minutes.")
    now = now if now is not None else datetime.now(timezone.utc)
    if now.utcoffset() is None:
        raise CodexPcError("The Codex sample time must have a timezone.")
    home = Path(codex_home) if codex_home is not None else Path.home() / ".codex"
    assignments_by_thread, seats = _assignments(assignments)
    records, direct, archived, discovered = _metadata(home, root, project, pc_wide, now, bool(seats))
    workers, events = [], []
    event_window = now - timedelta(minutes=PC_RECENT_MINUTES) if pc_wide else None
    for (thread_id, agent_path, model, thread_time), turns, origin in records:
        worker_id = _public_id("worker", thread_id)
        seat = _agent_seat(agent_path)
        entry = {**seats.get(seat, {}), **_assignment_fields(assignments_by_thread.get(thread_id.lower(), {}))}
        root_worker = thread_id == root
        default_name = seat if seat and not pc_wide else f"Codex agent {worker_id[-6:]}"
        status, recorded, updated = _worker_state(turns, thread_time, now, stale_minutes)
        worker = {
            "id": worker_id,
            "name": entry.get("alias", "Coordinator" if root_worker else default_name),
            "role": entry.get("role", "Coordinator" if root_worker else "Unassigned"),
            "origin": origin,
            "department": entry.get("department", "Unassigned"),
            "issue": entry.get("issue", ""),
            "task": entry.get("task", ""),
            "status": status,
            "recordedStatus": recorded,
            "updatedAt": _utc(updated) if updated else None,
            "model": _optional_label(model, MODEL),
            "source": SOURCE,
        }
        workers.append(worker)
        events.extend(_events(thread_id, worker, turns, now, event_window))
    events.sort(key=lambda event: (event["at"], event["id"]), reverse=True)
    scope_label = "whole PC" if pc_wide else "Desktop project and descendants" if project else "root and descendants"
    evidence = [
        {"label": "Worker data", "value": SOURCE},
        {"label": "Codex scope", "value": scope_label},
        {"label": "Active signal", "value": f"Recorded in progress, started within {stale_minutes} minutes."},
    ]
    pc = {
        "available": True, "source": SOURCE, "scope": scope_label, "sampledAt": _utc(now),
        "freshnessMinutes": stale_minutes, "workerCount": len(workers),
        "activeCount": sum(worker["status"] == "active" for worker in workers),
    }
    if project:
        pc.update(projectRegisteredCount=direct, projectArchivedCount=archived)
    if pc_wide:
        pc.update(
            recentWindowMinutes=PC_RECENT_MINUTES, discoveredCount=discovered,
            truncated=discovered > len(workers),
        )
        evidence.append({
            "label": "Whole-PC window",
            "value": (f"Non-archived threads with a recorded turn start or completion in the last "
                      f"{PC_RECENT_MINUTES} minutes. Showing {len(workers)} of {discovered}."),
        })
    return {"workers": workers, "events": events[:MAX_EVENTS], "pc": pc, "evidence": evidence}
