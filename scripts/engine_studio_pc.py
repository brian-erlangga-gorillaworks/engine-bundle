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
TURNS_PER_WORKER = 10
MAX_EVENTS = 100
MAX_ASSIGNMENT_BYTES = 128 * 1024
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)
ALIAS = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,59}")
TASK = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _,().+-]{0,79}")
MODEL = re.compile(r"[A-Za-z][A-Za-z0-9._-]{0,63}")
ISSUE = re.compile(r"[A-Z][0-9A-Z]{0,11}-[1-9][0-9]{0,8}")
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


def _agent_alias(agent_path: object, worker_id: str) -> str:
    if isinstance(agent_path, str) and re.fullmatch(r"/root(?:/[A-Za-z0-9_-]{1,40})+", agent_path):
        return agent_path.rsplit("/", 1)[1]
    return f"Codex agent {worker_id[-6:]}"


def _assignments(path: Path | None, scope: set[str]) -> dict[str, dict[str, str]]:
    if path is None:
        return {}
    try:
        with Path(path).open("rb") as source:
            data = source.read(MAX_ASSIGNMENT_BYTES + 1)
        if len(data) > MAX_ASSIGNMENT_BYTES:
            raise ValueError
        payload = json.loads(data)
        if not isinstance(payload, dict) or type(payload.get("version")) is not int or payload["version"] != 1:
            raise ValueError
        entries = payload.get("assignments")
        if not isinstance(entries, dict):
            raise ValueError
        patterns = {"alias": ALIAS, "role": ALIAS, "department": ALIAS, "task": TASK, "issue": ISSUE}
        selected = {}
        for thread_id, fields in entries.items():
            if thread_id.lower() not in scope:
                continue
            if not isinstance(fields, dict) or fields.keys() - patterns.keys() or thread_id.lower() in selected:
                raise ValueError
            cleaned = {}
            for key, value in fields.items():
                label = _optional_label(value, patterns[key])
                if not label:
                    raise ValueError
                cleaned[key] = label
            selected[thread_id.lower()] = cleaned
        return selected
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


def _metadata(home: Path, root: str | None, project: str | None):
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
            rows, direct, archived = _scope(connection, root, project)
            records = []
            for row in rows:
                turns = connection.execute("""
                    SELECT turn_id, status, started_at, completed_at
                    FROM history.thread_turns WHERE thread_id = ?
                    ORDER BY rollout_ordinal DESC, turn_id DESC LIMIT ?
                """, (row[0], TURNS_PER_WORKER)).fetchall()
                records.append((row, turns))
            return records, direct, archived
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


def _events(thread_id: str, worker: dict, turns: list, now: datetime) -> list[dict]:
    events = []
    for turn_id, recorded, started, completed in turns:
        if not isinstance(turn_id, str) or not turn_id:
            continue
        state = RECORDED_STATES.get(recorded)
        marks = [("started", _time(started))]
        if state in {"completed", "interrupted", "failed"}:
            marks.append((state, _time(completed)))
        for status, at in marks:
            if at and at <= now:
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
    root_thread_id: str | None = None, *, project_id: str | None = None,
    codex_home: Path | None = None, assignments: Path | None = None,
    now: datetime | None = None, stale_minutes: int = 45,
) -> dict:
    """Read one explicit scope without reading names, prompts, rollouts, or turn items."""
    root = _selection(root_thread_id)
    project = _selection(project_id)
    if (root is None) == (project is None):
        raise CodexPcError("Choose exactly one Codex root thread or project.")
    if type(stale_minutes) is not int or not 1 <= stale_minutes <= 1440:
        raise CodexPcError("The Codex freshness window must be 1–1440 minutes.")
    now = now if now is not None else datetime.now(timezone.utc)
    if now.utcoffset() is None:
        raise CodexPcError("The Codex sample time must have a timezone.")
    home = Path(codex_home) if codex_home is not None else Path.home() / ".codex"
    records, direct, archived = _metadata(home, root, project)
    mapped = _assignments(assignments, {row[0].lower() for row, _ in records})
    workers, events = [], []
    for (thread_id, agent_path, model, thread_time), turns in records:
        worker_id = _public_id("worker", thread_id)
        entry = mapped.get(thread_id.lower(), {})
        root_worker = thread_id == root
        status, recorded, updated = _worker_state(turns, thread_time, now, stale_minutes)
        worker = {
            "id": worker_id,
            "name": entry.get("alias", "Coordinator" if root_worker else _agent_alias(agent_path, worker_id)),
            "role": entry.get("role", "Coordinator" if root_worker else "Unassigned"),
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
        events.extend(_events(thread_id, worker, turns, now))
    events.sort(key=lambda event: (event["at"], event["id"]), reverse=True)
    scope_label = "Desktop project and descendants" if project else "root and descendants"
    pc = {
        "available": True, "source": SOURCE, "scope": scope_label, "sampledAt": _utc(now),
        "freshnessMinutes": stale_minutes, "workerCount": len(workers),
        "activeCount": sum(worker["status"] == "active" for worker in workers),
    }
    if project:
        pc.update(projectRegisteredCount=direct, projectArchivedCount=archived)
    return {
        "workers": workers, "events": events[:MAX_EVENTS], "pc": pc,
        "evidence": [
            {"label": "Worker data", "value": SOURCE},
            {"label": "Codex scope", "value": scope_label},
            {"label": "Active signal", "value": f"Recorded in progress, started within {stale_minutes} minutes."},
        ],
    }
