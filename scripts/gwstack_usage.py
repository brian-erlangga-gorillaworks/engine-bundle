"""Summarize local runs.jsonl sessions without exposing prompts, paths or hashes."""
from __future__ import annotations

import argparse
import json
import re

PHASES = {"spec", "mock", "ticket", "ship", "sweep", "review"}
SECTIONS = {"playbook", "task", "requirements", "review", "guidance"}
TOKENS = ("tokens_in", "tokens_cache_read", "tokens_cache_creation", "tokens_out")
METRICS = (*TOKENS, "tokens_uncached", "session_seconds", "context_chars", "repeated_chars")


def _count(value):
    return value if type(value) is int and value >= 0 else None


def _context(raw, seen):
    """Validate a complete section inventory before counting any of its repeats."""
    raw = raw if isinstance(raw, dict) else {}
    chars, sections = _count(raw.get("chars")), raw.get("sections")
    if chars is None or not isinstance(sections, dict) or (chars and not sections):
        return chars, None, []
    for item in sections.values():
        if (not isinstance(item, list) or len(item) != 2 or not isinstance(item[0], str)
                or not re.fullmatch(r"[0-9a-fA-F]{64}", item[0]) or _count(item[1]) is None):
            return chars, None, []
    if sum(item[1] for item in sections.values()) > chars:
        return chars, None, []
    parts = []
    for label, (digest, size) in sections.items():
        key = (digest.lower(), size)
        parts.append((label if label in SECTIONS else "other", size, size if key in seen else 0))
        seen.add(key)
    return chars, sum(part[2] for part in parts), parts


def _metrics(step):
    counts = {k: _count(step.get(k)) for k in TOKENS}
    # Older SDK failures wrote placeholders even when no usage was returned.
    failed = step.get("subtype") in ("stopped", "cost_unknown", "no_result")
    if not any(counts.values()) and (step.get("turns") == 0 or failed or step.get("partial_usage")):
        counts = dict.fromkeys(TOKENS)
    incoming, read, write = counts["tokens_in"], counts["tokens_cache_read"], counts["tokens_cache_creation"]
    if incoming is not None and (read or 0) + (write or 0) > incoming:
        counts["tokens_cache_read"] = counts["tokens_cache_creation"] = None
    elif incoming is not None and read is not None:
        counts["tokens_uncached"] = incoming - read
    seconds = step.get("seconds")
    if type(seconds) in (int, float) and 0 <= seconds < float("inf") and not (failed and seconds == 0):
        counts["session_seconds"] = seconds
    return counts


def _group():
    return dict(sessions=0, escalated_sessions=0, partial_usage_sessions=0, coverage=dict.fromkeys(METRICS, 0),
                sections={}, **dict.fromkeys(METRICS))


def summarize(rows):
    """Count each session once. Attribute repeated sections to the later session in log order."""
    total, phases, seen, invalid = _group(), {}, set(), 0
    for step in rows:
        spell = step.get("spell") if isinstance(step, dict) else None
        if not isinstance(spell, str) or not spell.strip():
            invalid += 1
            continue
        phase = spell.split()[0]
        phase = phase if phase in PHASES else "other"
        if phase not in phases:
            phases[phase] = _group()
        values = _metrics(step)
        values["context_chars"], values["repeated_chars"], parts = _context(step.get("context"), seen)
        for group in (total, phases[phase]):
            group["sessions"] += 1
            group["escalated_sessions"] += int(step.get("escalated") is True)
            group["partial_usage_sessions"] += int(bool(step.get("partial_usage")))
            for name, value in values.items():
                if value is not None:
                    group[name] = (group[name] or 0) + value
                    group["coverage"][name] += 1
            for label, size, repeated in parts:
                section = group["sections"].setdefault(label, {"chars": 0, "repeated_chars": 0})
                section["chars"] += size
                section["repeated_chars"] += repeated
    for group in (total, *phases.values()):
        if group["session_seconds"] is not None:
            group["session_seconds"] = round(group["session_seconds"], 3)
        group["complete"] = bool(group["sessions"] and not group["partial_usage_sessions"]
                                 and min(group["coverage"].values()) == group["sessions"])
    if invalid:
        total["complete"] = False
    return {"total": total, "phases": phases, "invalid_rows": invalid, "notes": [
        "Coverage counts sessions with reported values. Totals include partial observations. Null means unknown.",
        "Uncached input subtracts cache reads from reported input. Cache writes remain included.",
        "Session seconds sum elapsed times, including overlapping sessions.",
        "Repeated characters estimate potentially avoidable prompt text after each section's first occurrence. "
        "These counts cannot establish token savings or reveal unlogged reads.",
    ]}


def _rows(stream):
    for line in stream:
        if line.strip():
            try:
                yield json.loads(line)
            except (ValueError, RecursionError):
                yield None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", metavar="runs.jsonl")
    args = parser.parse_args(argv)
    try:
        with open(args.log, "rb") as stream:
            result = summarize(_rows(stream))
    except OSError:
        print(json.dumps({"error": "Cannot read the run log."}))
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
