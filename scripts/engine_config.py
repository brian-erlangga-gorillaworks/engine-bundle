#!/usr/bin/env python3
"""Load and merge engine config: engine defaults < .engine/config.yaml < run.yaml overrides.

Uses PyYAML when installed; otherwise a small loader for the YAML subset the engine
templates use (nested block maps, inline {..} maps, inline [..] lists, scalars, comments).
"""
from __future__ import annotations

import os
import re
import sys
from typing import Any

try:  # pragma: no cover - depends on the environment
    import yaml  # type: ignore

    def load_yaml(text: str) -> Any:
        return yaml.safe_load(text) or {}
except ImportError:  # pragma: no cover
    yaml = None

    def load_yaml(text: str) -> Any:
        return _SubsetLoader(text).load()


def _strip_comment(line: str) -> str:
    out, quote = [], None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            break
        out.append(ch)
    return "".join(out).rstrip()


def _scalar(tok: str) -> Any:
    tok = tok.strip()
    if tok == "" or tok in ("~", "null"):
        return None if tok else ""
    if (tok[0] == tok[-1]) and tok[0] in "\"'" and len(tok) >= 2:
        return tok[1:-1]
    if tok in ("true", "false"):
        return tok == "true"
    if re.fullmatch(r"-?\d+", tok):
        return int(tok)
    if re.fullmatch(r"-?\d+\.\d+", tok):
        return float(tok)
    if tok.startswith("{") or tok.startswith("["):
        return _inline(tok)
    return tok


def _split_top(body: str) -> list[str]:
    parts, depth, cur, quote = [], 0, [], None
    for ch in body:
        if quote:
            cur.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append("".join(cur))
            cur = []
            continue
        cur.append(ch)
    if "".join(cur).strip():
        parts.append("".join(cur))
    return parts


def _inline(tok: str) -> Any:
    tok = tok.strip()
    body = tok[1:-1]
    if tok.startswith("["):
        return [_scalar(p) for p in _split_top(body)]
    result = {}
    for part in _split_top(body):
        key, _, val = part.partition(":")
        result[key.strip()] = _scalar(val)
    return result


class _SubsetLoader:
    def __init__(self, text: str) -> None:
        self.lines = []
        for raw in text.splitlines():
            line = _strip_comment(raw)
            if line.strip():
                self.lines.append((len(line) - len(line.lstrip(" ")), line.strip()))
        self.i = 0

    def load(self) -> Any:
        return self._block(0) if self.lines else {}

    def _block(self, indent: int) -> Any:
        if self.lines[self.i][1].startswith("- "):
            items = []
            while self.i < len(self.lines) and self.lines[self.i][0] == indent and self.lines[self.i][1].startswith("- "):
                item = self.lines[self.i][1][2:].strip()
                if re.match(r"^[^\s\"'{\[][^:]*:(\s|$)", item):
                    # A list of maps: re-read "- key: val" as a map whose keys sit two columns in.
                    self.lines[self.i] = (indent + 2, item)
                    items.append(self._block(indent + 2))
                else:
                    items.append(_scalar(item))
                    self.i += 1
            return items
        result: dict[str, Any] = {}
        while self.i < len(self.lines):
            ind, text = self.lines[self.i]
            if ind < indent:
                break
            if ind > indent:
                raise ValueError(f"unexpected indent at: {text}")
            key, _, val = text.partition(":")
            self.i += 1
            if val.strip():
                result[key.strip()] = _scalar(val)
            elif self.i < len(self.lines) and self.lines[self.i][0] > ind:
                result[key.strip()] = self._block(self.lines[self.i][0])
            else:
                result[key.strip()] = None
        return result


def merge(base: Any, over: Any) -> Any:
    if isinstance(base, dict) and isinstance(over, dict):
        out = dict(base)
        for k, v in over.items():
            out[k] = merge(base.get(k), v) if k in base else v
        return out
    return base if over is None else over


def read(path: str) -> Any:
    with open(path, encoding="utf-8") as fh:
        return load_yaml(fh.read())


def engine_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# Role names that changed between versions: old name -> new name.
RENAMED_ROLES = {"reviewer": "verifier"}


def migrate(overlay: Any) -> Any:
    """Move renamed keys in a team or run overlay to their new names.

    A repo set up before v1.1 has models.roles.reviewer; v1.1 calls that role verifier.
    When both keys are present the new name wins and the old one is dropped.
    A repo set up before v1.8 has design.mockups; see design.source.
    A repo set up before v1.9 has flow.max_parallel_threads (a builder and its verifier counted
    as two); v1.9 counts tickets in flow.max_parallel_tickets, so N threads read as N // 2 tickets.
    A repo set up at v1.0 has models.tiers ids left as "": an empty id is dropped, so the
    engine default for that tier applies.
    """
    if not isinstance(overlay, dict):
        return overlay
    roles = (overlay.get("models") or {}).get("roles")
    if isinstance(roles, dict):
        for old, new in RENAMED_ROLES.items():
            if old in roles:
                value = roles.pop(old)
                roles.setdefault(new, value)
    design = overlay.get("design")
    if isinstance(design, dict) and "mockups" in design:
        # v1.8 replaced design.mockups with design.source. false keeps mockups off; true takes
        # the new default (po), since the engine no longer draws mockups unless asked to.
        mockups = design.pop("mockups")
        if mockups is False:
            design.setdefault("source", "off")
    tiers = (overlay.get("models") or {}).get("tiers") if isinstance(overlay.get("models"), dict) else None
    if isinstance(tiers, dict):
        # v1.0 shipped every tier as an empty placeholder (""), and a repo set up then still has
        # them; an empty id would replace the engine default with nothing. Empty means unset.
        for platform in list(tiers):
            ids = tiers[platform]
            if isinstance(ids, dict):
                for name in [k for k, v in ids.items() if v is None or (isinstance(v, str) and not v.strip())]:
                    del ids[name]
    flow = overlay.get("flow")
    if isinstance(flow, dict) and "max_parallel_threads" in flow:
        threads = flow.pop("max_parallel_threads")
        if isinstance(threads, int) and not isinstance(threads, bool):
            flow.setdefault("max_parallel_tickets", max(1, threads // 2))
    return overlay


ROLE_TIER_KEYS = ("tier", "small_tier", "high_risk_tier", "escalate_tier")


def tier_problems(cfg: dict) -> list[str]:
    """Every tier a role can be dispatched on that has no model id on a platform in use.

    A run whose tiers are empty cannot start a single thread on the right model, so every
    script that gates work (the ready check, dispatch) refuses rather than guess one.
    """
    models = cfg.get("models") if isinstance(cfg.get("models"), dict) else {}
    platforms = models.get("platforms") or ["claude"]
    if isinstance(platforms, str):
        platforms = [platforms]
    tiers = models.get("tiers") if isinstance(models.get("tiers"), dict) else {}
    roles = models.get("roles") if isinstance(models.get("roles"), dict) else {}
    needed: dict[str, list[str]] = {}
    for role, spec in roles.items():
        for key in ROLE_TIER_KEYS:
            name = (spec or {}).get(key) if isinstance(spec, dict) else None
            if name:
                needed.setdefault(str(name), []).append(role)
    problems = []
    for platform in platforms:
        ids = tiers.get(platform) if isinstance(tiers.get(platform), dict) else {}
        for name, users in sorted(needed.items()):
            value = ids.get(name)
            if not isinstance(value, str) or not value.strip():
                problems.append(f"models.tiers.{platform}.{name} has no model id ({', '.join(sorted(set(users)))} "
                                f"run on it). Fix: delete the empty line so the engine default applies, or set a model id")
    return problems


PROFILES = ("full", "lite")


def profile_path(name: str) -> str:
    return os.path.join(engine_root(), "templates", "engine", "profiles", f"{name}.yaml")


def load_merged(team_config: str | None, run_file: str | None, profile: str | None = None) -> dict:
    """engine defaults < team config < profile preset < run.yaml overrides.

    `profile` comes from run.yaml overrides, else the team config, else `full` (no preset).
    Pass `profile` to apply one regardless (the ledger compares a run's slots with its team's
    under the same profile). The preset sits over the team config because a team config copied
    from the template spells out every key, so a preset under it would change nothing.
    """
    cfg = read(os.path.join(engine_root(), "templates", "engine", "config.yaml"))
    team: dict = {}
    if team_config and os.path.exists(team_config):
        team = migrate(read(team_config)) or {}
        cfg = merge(cfg, team)
    over: dict = {}
    if run_file and os.path.exists(run_file):
        run = read(run_file) or {}
        over = migrate(run.get("overrides") or {}) or {}
    name = profile or over.get("profile") or (team.get("profile") if isinstance(team, dict) else None) or "full"
    if name not in PROFILES:
        raise ValueError(f"profile must be one of {', '.join(PROFILES)}, not {name!r}")
    if name != "full":
        cfg = merge(cfg, read(profile_path(name)))
    cfg = merge(cfg, over)
    cfg["profile"] = name
    return cfg


if __name__ == "__main__":
    import json

    print(json.dumps(load_merged(*(sys.argv[1:3] + [None, None])[:2]), indent=2))
