"""Read one explicitly selected Studio proof metadata feed without fetching evidence.

The owner supplies the JSON array and attests to its contents. Studio displays
only validated metadata from that explicit file.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
from unicodedata import category
from urllib.parse import urlsplit


class ProofFeedError(ValueError):
    """An unreadable file or invalid proof metadata."""


MAX_BYTES = 128 * 1024
MAX_ROWS = 200
REQUIRED = {"title", "kind", "revision", "status"}
OPTIONAL = {"issue", "url"}
KINDS = {"build", "ui-workflow", "persisted-result", "end-to-end", "reader", "parity"}
STATUSES = {"proven", "pending", "failed"}
ISSUE = re.compile(r"[A-Z][0-9A-Z]{0,15}-[0-9]{1,12}", re.ASCII)
REVISION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", re.ASCII)
PRIVATE_TITLE = re.compile(
    r"[<>]|https?://|[\w.+-]+@[\w-]+\.[\w.-]+|"
    r"\b[A-Z]:[\\/]|/(?:Users|home|root|mnt)/|\\\\|\b(?:gh[pousr]_|github_pat_)|"
    r"\b(?:password|client[_ -]?secret|access[_ -]?token)\s*[:=]",
    re.I,
)
GITHUB_PATH = re.compile(
    r"/[A-Za-z0-9-]+/[A-Za-z0-9_.-]+/"
    r"(?:pull/[0-9]+(?:/(?:checks|files|commits))?|commit/[0-9A-Fa-f]{7,64}|"
    r"actions/runs/[0-9]+(?:/job/[0-9]+)?)"
)
GITHUB_FRAGMENT = re.compile(r"(?:issuecomment-[0-9]+|discussion_r[0-9]+|step:[0-9]+:[0-9]+)")
LINEAR_FRAGMENT = re.compile(r"comment-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)


def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ProofFeedError("Proof metadata JSON contains a duplicate field.")
    return fields


def _title(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 160 or PRIVATE_TITLE.search(value):
        return None
    if any(category(char).startswith("C") or char in "\u2028\u2029" for char in value):
        return None
    return value.strip() or None


def _is_evidence_url(value: object, issue: str) -> bool:
    if (not isinstance(value, str) or len(value) > 300 or not value.startswith("https://")
            or re.search(r"[^!-~]", value) or "?" in value or value.endswith("#")):
        return False
    try:
        url = urlsplit(value)
    except ValueError:
        return False

    segments = url.path.split("/")
    if any(segment in {".", ".."} for segment in segments):
        return False
    if url.netloc == "github.com":
        return bool(GITHUB_PATH.fullmatch(url.path)
                    and (not url.fragment or GITHUB_FRAGMENT.fullmatch(url.fragment)))
    if url.netloc == "linear.app" and issue:
        pattern = rf"/[A-Za-z0-9-]+/issue/{re.escape(issue)}(?:/[A-Za-z0-9-]+)?"
        return bool(re.fullmatch(pattern, url.path)
                    and (not url.fragment or LINEAR_FRAGMENT.fullmatch(url.fragment)))
    return False


def _row(value: object, index: int) -> dict[str, str | None]:
    prefix = f"Proof row {index}"
    if not isinstance(value, dict) or not REQUIRED <= value.keys() <= REQUIRED | OPTIONAL:
        raise ProofFeedError(f"{prefix} must contain exactly the permitted metadata fields.")

    title = _title(value["title"])
    if title is None:
        raise ProofFeedError(f"{prefix} needs a plain metadata title.")
    kind, status = value["kind"], value["status"]
    if not isinstance(kind, str) or kind not in KINDS:
        raise ProofFeedError(f"{prefix} has an unsupported kind.")
    if not isinstance(status, str) or status not in STATUSES:
        raise ProofFeedError(f"{prefix} has an unsupported status.")
    issue, revision = value.get("issue", ""), value["revision"]
    if not isinstance(issue, str) or (issue and not ISSUE.fullmatch(issue)):
        raise ProofFeedError(f"{prefix} has an invalid issue identifier.")
    if not isinstance(revision, str) or not REVISION.fullmatch(revision):
        raise ProofFeedError(f"{prefix} must name a valid revision.")
    url = value.get("url")
    if url is not None and not _is_evidence_url(url, issue):
        raise ProofFeedError(f"{prefix} has an unapproved evidence URL.")
    return {"title": title, "kind": kind, "issue": issue, "revision": revision,
            "status": status, "url": url}


def load_proofs(path: str | Path) -> list[dict[str, str | None]]:
    """Load a UTF-8 JSON array. One invalid row rejects the complete feed."""
    if str(path).startswith(("//", "\\\\")):
        raise ProofFeedError("Proof metadata must use a local file path.")
    source = Path(path)
    try:
        if not source.is_file():
            raise ProofFeedError("Cannot read the selected proof metadata file.")
        with source.open("rb") as file:
            raw = file.read(MAX_BYTES + 1)
    except OSError:
        raise ProofFeedError("Cannot read the selected proof metadata file.") from None
    if len(raw) > MAX_BYTES:
        raise ProofFeedError(f"Proof metadata exceeds {MAX_BYTES} bytes.")
    try:
        rows = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_object)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ProofFeedError("Proof metadata must be valid UTF-8 JSON.") from None
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        raise ProofFeedError(f"Proof metadata must be a JSON array with at most {MAX_ROWS} rows.")
    return [_row(value, index) for index, value in enumerate(rows, 1)]
