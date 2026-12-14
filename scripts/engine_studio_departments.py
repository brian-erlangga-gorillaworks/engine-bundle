#!/usr/bin/env python3
"""The product repo's departments for Feature Studio HQ, read from `.engine/departments.yaml`.

The setup planner proposes departments for each repo and saves them there:

    departments:
      - name: Frontend        # 1-32 characters; the room's title and the check-in --department value
        room: design          # which pixel-art room: design, code, art, qa, ops or data
        color: "#8dccfc"      # optional accent, #rrggbb
        labels: [ui, web]     # optional Linear labels that route a ticket here
        # owns, model, commands, description: read by the engine, ignored here

A ticket's label routes it when it equals a department's name, `department:<name>`, or one of its
`labels`, case ignored. Unassigned is always the last room. With no file the five default
departments below are used, so existing runs look exactly as before. A malformed file is an error,
never a silent fallback, so a typo cannot hide a department.
"""
from __future__ import annotations

from pathlib import Path
import re

ROOMS = ("design", "code", "art", "qa", "ops", "data")
DEFAULTS = (
    {"name": "Frontend", "room": "design", "color": "#8dccfc", "labels": []},
    {"name": "Backend", "room": "code", "color": "#83d7c5", "labels": []},
    {"name": "Design", "room": "art", "color": "#c8abfa", "labels": []},
    {"name": "QA", "room": "qa", "color": "#98d6b8", "labels": []},
    {"name": "Coordination", "room": "ops", "color": "#e0bd7a", "labels": []},
)
UNASSIGNED = {"name": "Unassigned", "room": "data", "color": "#e8ac8a", "labels": []}
PALETTE = ("#8dccfc", "#83d7c5", "#c8abfa", "#98d6b8", "#e0bd7a", "#f2a7c3", "#a9c7ff", "#d6d27a")
NAME = re.compile(r"[A-Za-z][A-Za-z0-9 &+/-]{0,31}")
LABEL = re.compile(r"[^\x00-\x1f\x7f<>]{1,40}")
COLOR = re.compile(r"#[0-9a-fA-F]{6}")
PATH = ".engine/departments.yaml"
MAX_DEPARTMENTS = 12


def parse_departments(config: object) -> list[dict]:
    """Validate a loaded departments document. Returns the departments with Unassigned last."""
    rows = config.get("departments") if isinstance(config, dict) else None
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_DEPARTMENTS:
        raise ValueError(f"{PATH} needs a departments list of 1 to {MAX_DEPARTMENTS} entries")
    result, seen = [], set()
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"{PATH} entry {index + 1} must be a mapping")
        name = row.get("name")
        if not isinstance(name, str) or not NAME.fullmatch(name.strip()):
            raise ValueError(f"{PATH} entry {index + 1} needs a name of 1-32 letters, digits or spaces")
        name = name.strip()
        if name.casefold() in seen or name.casefold() == "unassigned":
            raise ValueError(f"{PATH} names {name} twice, or uses the reserved name Unassigned")
        seen.add(name.casefold())
        room = row.get("room", ROOMS[index % len(ROOMS)])
        if room not in ROOMS:
            raise ValueError(f"{PATH} {name}: room must be one of {', '.join(ROOMS)}")
        color = row.get("color", PALETTE[index % len(PALETTE)])
        if not isinstance(color, str) or not COLOR.fullmatch(color):
            raise ValueError(f"{PATH} {name}: color must look like #8dccfc")
        labels = row.get("labels", [])
        if not isinstance(labels, list) or not all(isinstance(x, str) and LABEL.fullmatch(x.strip()) for x in labels):
            raise ValueError(f"{PATH} {name}: labels must be a list of short label names")
        owns = row.get("owns", [])
        owns = [x.strip() for x in owns if isinstance(x, str) and x.strip()] if isinstance(owns, list) else []
        result.append({"name": name, "room": room, "color": color.lower(), "labels": [x.strip() for x in labels],
                       "owns": owns})
    return [*result, dict(UNASSIGNED)]


def load_departments(repo: Path | None) -> list[dict]:
    """The repo's departments, or the defaults when it has no departments file."""
    if repo is not None:
        path = (Path(repo) / PATH).resolve()
        if path.is_relative_to(Path(repo).resolve()) and path.is_file():
            from engine_config import load_yaml
            try:
                config = load_yaml(path.read_text(encoding="utf-8-sig"))
            except Exception:
                raise ValueError(f"cannot read {PATH}") from None
            return parse_departments(config)
    return [{**row, "labels": []} for row in DEFAULTS] + [dict(UNASSIGNED)]


def label_map(departments: list[dict]) -> dict[str, str]:
    """Lower-cased name, `department:<name>` and label -> department name."""
    mapping = {}
    for row in departments:
        for key in (row["name"], f"department:{row['name']}", *row["labels"]):
            mapping.setdefault(key.casefold(), row["name"])
    return mapping


def public(departments: list[dict]) -> list[dict]:
    """What the page needs: name, room and color."""
    return [{"name": row["name"], "room": row["room"], "color": row["color"]} for row in departments]
