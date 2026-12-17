#!/usr/bin/env python3
"""Export one Engine run to a Studio JSON snapshot, offline.

Use --issues for a complete saved Linear issue list (array, or issues/nodes
envelope) and --state for the saved Engine state Markdown document. Both are
optional. Without them the snapshot describes the local run, with no live
worker or issue claims. Do not include descriptions or comments in a saved
issue list. The output carries only the fields used by Studio.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import urlsplit

from engine_config import load_yaml
from engine_studio_departments import label_map, load_departments, public
from engine_studio_context import load_brief_context


SLUG = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)*", re.I)
ISSUE = re.compile(r"[A-Z][0-9A-Z]*-\d+")
ISO = re.compile(r"\d{4}-\d{2}-\d{2}T\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:\d\d)")
PRIVATE = re.compile(
    r"[\x00-\x1f\x7f<>]|https?://|[\w.+-]+@[\w-]+\.[\w.-]+|"
    r"\b[A-Z]:[\\/]|/(?:Users|home|root|mnt)/|\\\\|\b(?:gh[pousr]_|github_pat_)|"
    r"\b(?:password|client[_ -]?secret|access[_ -]?token)\s*[:=]",
    re.I,
)
DEPARTMENTS = label_map(load_departments(None))
MAX_EVENTS = 60


def text(value: object, default: str = "", limit: int = 180) -> str:
    if not isinstance(value, str):
        return default
    value = value.strip()
    return value if value and len(value) <= limit and not PRIVATE.search(value) else default


def name(value: object) -> str:
    if isinstance(value, dict):
        return text(value.get("displayName")) or text(value.get("name"))
    return text(value)


def department(explicit: object, labels: object = (), mapping: dict[str, str] | None = None) -> str:
    mapping = DEPARTMENTS if mapping is None else mapping
    if direct := mapping.get(name(explicit).casefold()):
        return direct
    if isinstance(labels, dict):
        labels = labels.get("nodes")
    if not isinstance(labels, list):
        return "Unassigned"
    keys = (re.sub(r"^department:\s*", "department:", name(label).casefold().strip()) for label in labels)
    found = {mapping[key] for key in keys if key in mapping}
    return found.pop() if len(found) == 1 else "Unassigned"


def timestamp(value: object) -> datetime | None:
    if not isinstance(value, str) or not ISO.fullmatch(value):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def safe_url(value: object, issue: str | None = None) -> str:
    if not isinstance(value, str) or len(value) > 300 or re.search(r"\s", value):
        return ""
    try:
        url = urlsplit(value)
        if url.scheme != "https" or url.username or url.password or url.port or url.query or url.fragment:
            return ""
    except ValueError:
        return ""
    segments = url.path.strip("/").split("/")
    if not all(re.fullmatch(r"[A-Za-z0-9_.-]+", segment) and segment not in (".", "..") for segment in segments):
        return ""
    if issue:
        linear = (url.netloc == "linear.app" and len(segments) in (3, 4)
                  and segments[1] == "issue" and segments[2].upper() == issue)
        github = (url.netloc == "github.com" and len(segments) == 4
                  and segments[2] in ("issues", "pull") and segments[3].isdigit())
        return value if linear or github else ""
    return value


def repo_file(repo: Path, relative: str) -> Path:
    path = (repo / relative).resolve()
    if not path.is_relative_to(repo):
        raise ValueError(f"{relative} must stay inside the selected repo")
    return path


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")[:64].strip("-")
    return slug if SLUG.fullmatch(slug) else ""


def v2_run(repo: Path) -> tuple[str, dict] | None:
    """A v2 engine keeps its one run in .engine/config.yaml (version: 2), not in .engine/runs/.

    Returns (slug, run-shaped config) or None. The slug comes from the Linear project's URL slug,
    then the feature branch, then the repo folder. The stall window is limits.stall_hours (default 2).
    """
    try:
        path = repo_file(Path(repo).resolve(), ".engine/config.yaml")
        config = load_yaml(path.read_text(encoding="utf-8-sig")) if path.is_file() else None
    except Exception:
        return None
    if not isinstance(config, dict) or config.get("version") != 2:
        return None
    linear = config.get("linear") if isinstance(config.get("linear"), dict) else {}
    branch = config.get("branch") if isinstance(config.get("branch"), dict) else {}
    project = str(linear.get("project") or "")
    match = re.search(r"/project/([^/?#]+)", project)
    feature_branch = str(branch.get("feature") or "")
    slug = (slugify(match.group(1) if match else project) or slugify(feature_branch.rsplit("/", 1)[-1])
            or slugify(Path(repo).resolve().name) or "run")
    feature = {"slug": slug}
    if isinstance(config.get("name"), str):
        feature["name"] = config["name"]
    repos = [{"primary": True, "feature_branch": feature_branch}]
    if isinstance(config.get("repo"), str):
        repos[0]["url"] = config["repo"]
    limits = config.get("limits") if isinstance(config.get("limits"), dict) else {}
    hours = limits.get("stall_hours", 2)
    stall = hours * 60 if type(hours) is int and 0 <= hours <= 8760 else 120
    run = {"feature": feature, "linear": {"project": project}, "repos": repos,
           "overrides": {"flow": {"stall_minutes": stall}}}
    return slug, run


def read_run(repo: Path, run: str) -> tuple[dict, dict, int]:
    if not SLUG.fullmatch(run):
        raise ValueError("--run must be an Engine run slug")
    path = f".engine/runs/{run}/run.yaml"
    if not repo_file(repo, path).is_file() and (v2 := v2_run(repo)) and v2[0] == run:
        config = v2[1]
        stall = stall_setting(config["overrides"], 45, ".engine/config.yaml")
        return config, config["repos"][0], stall
    try:
        config = load_yaml(repo_file(repo, path).read_text(encoding="utf-8-sig"))
    except Exception:
        raise ValueError(f"cannot read the selected {path}") from None
    feature = config.get("feature") if isinstance(config, dict) else None
    if not isinstance(feature, dict) or feature.get("slug") != run:
        raise ValueError("selected run.yaml must identify the selected feature slug")
    repos = config.get("repos")
    if not isinstance(repos, list) or not repos or not all(isinstance(item, dict) for item in repos):
        raise ValueError("selected run.yaml has no valid repos list")
    primary = [item for item in repos if item.get("primary") is True]
    if len(primary) != 1 and len(repos) != 1:
        raise ValueError("selected run.yaml must identify one primary repo")

    stall = 45
    team_path = repo_file(repo, ".engine/config.yaml")
    if team_path.is_file():
        try:
            team = load_yaml(team_path.read_text(encoding="utf-8-sig"))
        except Exception:
            raise ValueError("cannot read the repo's .engine/config.yaml") from None
        stall = stall_setting(team, stall, ".engine/config.yaml")
    stall = stall_setting(config.get("overrides", {}), stall, "run.yaml overrides")
    return config, (primary or repos)[0], stall


def stall_setting(config: object, default: int, source: str) -> int:
    if isinstance(config, dict) and isinstance(config.get("flow"), dict):
        setting = config["flow"].get("stall_minutes")
        if setting is not None:
            if type(setting) is not int or not 0 <= setting <= 525_600:
                raise ValueError(f"invalid flow.stall_minutes in {source}")
            return setting
    return default


def table(text_: str, section: str, required: set[str]) -> list[dict[str, str]]:
    lines = re.split(r"(?m)^##[ \t]+", text_)
    for block in lines[1:]:
        heading, _, body = block.partition("\n")
        if heading.strip() != section:
            continue
        rows = [re.split(r"(?<!\\)\|", line.strip()[1:-1])
                for line in body.splitlines() if line.strip().startswith("|") and line.strip().endswith("|")]
        if len(rows) < 2:
            raise ValueError(f"saved state has no {section} table")
        headings = [cell.strip() for cell in rows[0]]
        headings = ["At" if cell.startswith("At (") else cell for cell in headings]
        if len(headings) != len(set(headings)) or not required.issubset(headings):
            raise ValueError(f"saved state has unexpected {section} columns")
        if len(rows[1]) != len(headings) or any(not re.fullmatch(r":?-+:?", cell.strip()) for cell in rows[1]):
            raise ValueError(f"saved state has a malformed {section} separator")
        if any(len(row) != len(headings) for row in rows[2:]):
            raise ValueError(f"saved state has a malformed {section} row")
        return [dict(zip(headings, (cell.strip() for cell in row))) for row in rows[2:]]
    return []


def project_keys(project: object, project_id: object = None) -> set[str]:
    entries = [project_id]
    if isinstance(project, dict):
        entries.extend(project.get(key) for key in ("url", "id", "slug", "slugId"))
    else:
        entries.append(project)
    keys = set()
    for entry in entries:
        if url := safe_url(entry):
            parts = urlsplit(url).path.strip("/").lower().split("/")
            if urlsplit(url).netloc == "linear.app" and len(parts) >= 3 and parts[1] == "project":
                keys.update(("url:" + "/".join(parts[:3]), "id:" + parts[2]))
        elif isinstance(entry, str) and re.fullmatch(r"[\w-]{1,128}", entry, re.ASCII):
            keys.add("id:" + entry.lower())
    return keys


def verify_project(keys: set[str], accepted: set[str], source: str) -> None:
    urls = {key for key in keys if key.startswith("url:")}
    expected_urls = {key for key in accepted if key.startswith("url:")}
    if not keys.intersection(accepted) or (urls and expected_urls and not urls.issubset(expected_urls)):
        raise ValueError(f"{source} project does not match the selected run")


def read_issues(path: Path, expected: set[str]) -> tuple[list[dict], str, object]:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError):
        raise ValueError("cannot read the saved issues JSON") from None
    envelope = value if isinstance(value, dict) else {}
    if envelope:
        page_info = envelope.get("pageInfo") or {}
        if envelope.get("hasNextPage") is True or (isinstance(page_info, dict) and page_info.get("hasNextPage") is True):
            raise ValueError("saved issues are incomplete: include all pages")
        value = envelope.get("issues", envelope.get("nodes"))
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ValueError("saved issues must be a list of issue objects")
    scope = "Unverified: no saved project binding"
    accepted = expected.copy()
    if envelope.get("project") is not None or envelope.get("projectId") is not None:
        binding = project_keys(envelope.get("project"), envelope.get("projectId"))
        verify_project(binding, accepted, "saved issue list")
        accepted.update(binding)
        scope = "Verified against the saved issue-list project"
    scoped_rows = 0
    for row in value:
        if row.get("project") is not None or row.get("projectId") is not None:
            row_project = project_keys(row.get("project"), row.get("projectId"))
            verify_project(row_project, accepted, "saved issue row")
            if not row_project.issubset(accepted):
                raise ValueError("saved issue row has an unverified project reference")
            scoped_rows += 1
    if scope.startswith("Unverified") and scoped_rows:
        scope = ("Verified against every saved issue's project" if scoped_rows == len(value)
                 else "Partially verified: some saved issues have no project binding")
    return value, scope, envelope.get("capturedAt")


def capture_time(value: object, now: datetime) -> str:
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2} \d\d:\d\d:\d\d UTC", value):
        value = value.removesuffix(" UTC").replace(" ", "T") + "Z"
    at = timestamp(value)
    return utc(at) if at is not None and at <= now else "Unknown: no valid capture timestamp"


def add_issues(raw: list[dict], now: datetime, mapping: dict[str, str] | None = None) -> tuple[dict, list[dict]]:
    items = {}
    events = []
    for row in raw:
        ident = text(row.get("identifier") or row.get("id")).upper()
        if not ISSUE.fullmatch(ident) or ident in items:
            raise ValueError("saved issues contain a missing or duplicate ticket identifier")
        issue_status = name(row.get("status")) or name(row.get("state")) or text(row.get("statusType"), "Unknown")
        items[ident] = {"id": ident, "title": text(row.get("title"), ident),
                        "department": department(row.get("department"), row.get("labels"), mapping),
                        "status": issue_status, "owner": name(row.get("assignee")) or "Unassigned",
                        "url": safe_url(row.get("url"), ident)}
        for key, title in (("createdAt", "Issue opened"), ("updatedAt", "Issue updated"),
                           ("completedAt", "Issue completed")):
            if (at := timestamp(row.get(key))) is not None and at <= now:
                events.append({"at": utc(at), "title": title, "issue": ident})
    return items, events


def worker_status(value: str, now: datetime, stall: int) -> tuple[str, str | None]:
    match = ISO.search(value)
    stamp = timestamp(match.group()) if match else None
    if stamp is not None and stamp > now:
        stamp = None
    if re.match(r"^(?:ended|done|stopped|closed|dead)\b", value, re.I):
        return "ended", utc(stamp) if stamp else None
    if re.match(r"^running\b", value, re.I) and stamp is not None:
        return ("stale" if stall and now - stamp > timedelta(minutes=stall) else "running"), utc(stamp)
    return "unknown", utc(stamp) if stamp else None


def read_state(path: Path, run: str, repo: str, items: dict, *, now: datetime, stall: int,
               issues_supplied: bool, mapping: dict[str, str] | None = None) -> tuple[list[dict], list[dict], str]:
    try:
        state = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        raise ValueError("cannot read the saved state document") from None
    if not re.search(rf"(?m)^# Engine state: {re.escape(run)}[ \t]*$", state):
        raise ValueError("saved state does not identify the selected Engine run")
    workers = []
    events = []
    occurrences: Counter[tuple[str, str, str]] = Counter()
    seen_links: set[tuple[str, str]] = set()
    for row in table(state, "Workers", {"Title", "Role", "Ticket", "State"}):
        issue = row["Ticket"].upper()
        role = text(row["Role"], "Unknown", limit=60)
        if not ISSUE.fullmatch(issue):
            continue
        worker_name = text(row["Title"], f"{role} {issue}")
        link_cell = row.get("Link", "")
        markdown_link = re.fullmatch(r"\[[^\]]*\]\(([^()]+)\)", link_cell)
        if markdown_link:
            link_cell = markdown_link[1]
        platform = text(row.get("Platform")).casefold()
        link = safe_url(link_cell)
        if not link and re.fullmatch(r"codex://threads/[A-Fa-f0-9-]{36}", link_cell):
            link = link_cell
        if platform and link:
            linked = (platform, link)
            if linked in seen_links:
                raise ValueError("saved state repeats the same worker link")
            seen_links.add(linked)
            identity = ["link", *linked]
        else:
            basis = (issue, role, worker_name)
            occurrences[basis] += 1
            identity = ["row", *basis, str(occurrences[basis])]
        scoped = json.dumps([repo, run, *identity], separators=(",", ":"))
        worker_id = "worker-" + hashlib.sha256(scoped.encode()).hexdigest()[:24]
        status, updated = worker_status(row["State"], now, stall)
        explicit = department(row.get("Department"), (), mapping)
        workers.append({"id": worker_id, "name": worker_name, "role": role, "status": status,
                        "department": (items.get(issue, {}).get("department", "Unassigned")
                                       if explicit == "Unassigned" and not row.get("Department") else explicit),
                        "issue": issue, "updatedAt": updated})
    for row in table(state, "Dispatch lines", {"Ticket", "Role", "At"}):
        issue = row["Ticket"].upper()
        if ISSUE.fullmatch(issue) and (at := timestamp(row["At"])) is not None and at <= now:
            events.append({"at": utc(at), "title": "Dispatched " + text(row["Role"], "worker", limit=60),
                           "issue": issue})
    if not issues_supplied:
        for row in table(state, "In flight", {"Ticket", "Next step, owner"}):
            issue = row["Ticket"].upper()
            if ISSUE.fullmatch(issue) and issue not in items:
                waiting = row["Next step, owner"].casefold().startswith("waiting:")
                items[issue] = {"id": issue, "title": issue, "department": "Unassigned",
                                "status": "Waiting" if waiting else "In flight", "owner": "Unassigned", "url": ""}
    run_line = re.search(r"(?mi)^\*\*Run:\*\*[^\r\n]*?\bupdated[ \t]+([^ \t\r\n]+)", state)
    return workers, events, capture_time(run_line.group(1) if run_line else None, now)


def build_snapshot(repo: Path, run: str, *, issues: Path | None = None, state: Path | None = None,
                   now: datetime | None = None, brief_context: Path | None = None) -> dict:
    """Read the selected local run and explicit optional exports without writing."""
    repo = Path(repo).resolve()
    if now is None:
        now = datetime.now(timezone.utc)
    if now.utcoffset() is None:
        raise ValueError("snapshot time needs a timezone")
    config, primary, stall = read_run(repo, run)
    departments = load_departments(repo)
    mapping = label_map(departments)
    repo_url = safe_url(primary.get("url"))
    if repo_url:
        repo_name = urlsplit(repo_url).path.strip("/").removesuffix(".git")
    else:
        repo_name = text(repo.name, "Unspecified repository")
    manifest = f".engine/runs/{run}/run.yaml"
    sources = [{"label": "Run metadata", "value": manifest if repo_file(repo, manifest).is_file() else ".engine/config.yaml"},
               {"label": "Repository identity", "value": "Configured primary repository" if repo_url else "Local directory name"},
               {"label": "Freshness", "value": "Offline snapshot. Export time does not verify current issue or worker state."}]
    engine = config.get("engine")
    version = text(engine.get("version")) if isinstance(engine, dict) else ""
    branch = text(primary.get("feature_branch"))
    if version:
        sources.append({"label": "Engine version", "value": version})
    if branch:
        sources.append({"label": "Feature branch", "value": branch})

    items, events = {}, []
    if issues is not None:
        linear = config.get("linear")
        expected = project_keys(linear.get("project")) if isinstance(linear, dict) else set()
        raw, scope, captured_at = read_issues(Path(issues), expected)
        items, events = add_issues(raw, now, mapping)
        sources.extend([{"label": "Issue project scope", "value": scope},
                        {"label": "Issue export captured", "value": capture_time(captured_at, now)}])
    workers = []
    if state is not None:
        workers, dispatches, updated = read_state(Path(state), run, repo_name, items, now=now, stall=stall,
                                                  issues_supplied=issues is not None, mapping=mapping)
        events.extend(dispatches)
        sources.append({"label": "Saved state updated", "value": updated})
    sources.extend([
        {"label": "Issue data", "value": ("Saved Linear issue fields" if issues is not None else
                                         "Ticket IDs from saved In flight table only" if state is not None else
                                         "Unavailable without a saved issue list or state document")},
        {"label": "Worker data", "value": ("Saved Engine state Workers table. Stale uses report age. Unlinked IDs are snapshot row estimates."
                                          if state is not None else
                                          "Unavailable without a saved state document")},
    ])
    events.sort(key=lambda event: (event["at"], event["issue"], event["title"]), reverse=True)
    snapshot = {"repo": repo_name, "feature": run, "asOf": utc(now), "departments": public(departments), "workers": workers,
                "items": list(items.values()), "events": events[:MAX_EVENTS], "evidence": sources}
    if brief_context is not None:
        snapshot["briefContext"] = load_brief_context(brief_context)
    return snapshot


def write_snapshot(path: Path, snapshot: dict) -> None:
    # Build the snapshot before creating a temporary file. An interrupted write
    # does not replace a usable prior snapshot.
    scratch = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False) as output:
            scratch = output.name
            json.dump(snapshot, output, ensure_ascii=False, indent=2)
            output.write("\n")
        os.replace(scratch, path)
    finally:
        if scratch is not None and os.path.exists(scratch):
            os.unlink(scratch)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--run", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--issues", type=Path)
    parser.add_argument("--state", type=Path)
    parser.add_argument("--brief-context", type=Path, help="Opt-in local owner brief context")
    args = parser.parse_args(argv)
    try:
        inputs = [path.resolve() for path in (args.issues, args.state, args.brief_context) if path is not None]
        if args.output.suffix.lower() != ".json" or args.output.resolve() in inputs:
            raise ValueError("--output must be a separate .json file")
        snapshot = build_snapshot(args.repo, args.run, issues=args.issues, state=args.state,
                                  brief_context=args.brief_context)
        if args.brief_context is not None:
            from engine_studio_brief import build_brief
            snapshot["brief"] = build_brief(snapshot)
        write_snapshot(args.output, snapshot)
    except (OSError, ValueError) as error:
        message = error if isinstance(error, ValueError) else "cannot write the requested output JSON"
        print(f"engine-studio-snapshot: {message}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
