"""Read optional owner-supplied, project-specific Studio brief context."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
from unicodedata import category


MAX_BYTES = 4096
TEXT_LIMITS = {"objective": 180, "successCriteria": 280, "nextEngineering": 280, "ownerDecision": 280}
REQUIRED = {"version", "objective", "successCriteria", "asOf", "nextEngineering"}
AS_OF = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-5][0-9])"
)


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Brief context contains a duplicate field.")
        result[key] = value
    return result


def load_brief_context(path: Path) -> dict:
    """Validate one explicitly selected UTF-8 file without returning its path."""
    try:
        if not path.is_file():
            raise OSError()
        with path.open("rb") as file:
            raw = file.read(MAX_BYTES + 1)
    except OSError:
        raise ValueError("Brief context file is unavailable.") from None
    if len(raw) > MAX_BYTES:
        raise ValueError("Brief context file is too large.")
    try:
        context = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_keys)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("Brief context must be valid UTF-8 JSON.") from None
    if (not isinstance(context, dict) or not REQUIRED <= context.keys()
            or context.keys() - REQUIRED - {"ownerDecision"} or type(context["version"]) is not int
            or context["version"] != 1):
        raise ValueError("Brief context must have the version 1 fields.")

    as_of = context["asOf"]
    if not isinstance(as_of, str) or not AS_OF.fullmatch(as_of):
        raise ValueError("Brief context asOf must be an ISO timestamp with a time zone.")
    try:
        when = datetime.fromisoformat(as_of.replace("Z", "+00:00")).astimezone(timezone.utc)
    except (ValueError, OverflowError):
        raise ValueError("Brief context asOf must be a valid timestamp.") from None

    result = {"version": 1, "asOf": when.isoformat().replace("+00:00", "Z")}
    for key, limit in TEXT_LIMITS.items():
        if key not in context:
            continue
        value = context[key]
        if (not isinstance(value, str) or not value.strip() or len(value) > limit
                or any(category(c) in {"Cc", "Cs", "Zl", "Zp"} or c in "<>" for c in value)):
            raise ValueError(f"Brief context {key} must be non-empty plain text within {limit} characters.")
        result[key] = value.strip()
    return result
