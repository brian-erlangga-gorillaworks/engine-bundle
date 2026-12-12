#!/usr/bin/env python3
"""Print the dispatch line for one thread: which model tier, model id and effort, and why.

  engine-dispatch.sh <ticket> <role> [--risk high|normal] [--lines N] [--red] [--failed N]
                     [--platform claude|codex] [--config .engine/config.yaml]
                     [--run .engine/runs/<slug>/run.yaml]

Output:  <ticket> <role> platform=<platform> tier=<tier> model=<id> effort=<effort> because <rule>

--platform is the platform the run's builders use. A role marked cross_family (the verifier)
moves to the other platform when models.platforms lists both and that platform maps the tier.
--failed is the count that reached the threshold on this ticket: fix attempts that left one
red open, or builder threads ended for a stall (skills/review-loop-runner 4c; counts are never
added together). At the role's escalate_after_failures the fresh thread moves to escalate_tier
and one effort step up.
Risk alone never moves a builder to a bigger model; only failed runs do.
Exit 0 on success; 2 on bad input; 3 when the tier has no model id configured
(the line is still printed, with model=unset, so the coordinator sees what to fix).
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine_config import RENAMED_ROLES, load_merged  # noqa: E402

EFFORTS = ("low", "medium", "high", "xhigh", "max")


def decide(cfg: dict, role: str, risk: str, lines: int, red: bool, failed: int = 0) -> tuple[str, str, list[str]]:
    roles = (cfg.get("models") or {}).get("roles") or {}
    if role not in roles:
        raise KeyError(f"unknown role '{role}'; known: {', '.join(sorted(roles))}")
    spec = roles[role] or {}
    tier, effort = spec.get("tier"), spec.get("effort")
    if not tier or effort not in EFFORTS:
        raise ValueError(f"models.roles.{role} needs a tier and an effort in {EFFORTS}")
    why = [f"{role} base {tier}/{effort}"]

    small_max = spec.get("small_lines_max")
    if spec.get("small_tier") and risk == "normal" and small_max and 0 < lines <= int(small_max):
        tier = spec["small_tier"]
        small_effort = spec.get("small_effort") or effort
        if small_effort not in EFFORTS:
            raise ValueError(f"models.roles.{role}.small_effort must be one of {EFFORTS}")
        effort = small_effort
        why.append(f"{lines} lines, not high-risk -> {tier}/{effort}")

    if risk == "high" and spec.get("high_risk_tier"):
        tier = spec["high_risk_tier"]
        why.append(f"high-risk -> {tier}")

    raised = False
    raise_to = spec.get("raise_effort_to")
    if raise_to:
        if raise_to not in EFFORTS:
            raise ValueError(f"models.roles.{role}.raise_effort_to must be one of {EFFORTS}")
        hits = []
        conds = spec.get("raise_when") or []
        if "high-risk" in conds and risk == "high":
            hits.append("high-risk")
        if "lines-over-400" in conds and lines > 400:
            hits.append(f"{lines} lines")
        if "red-found" in conds and red:
            hits.append("red found")
        if hits and EFFORTS.index(raise_to) > EFFORTS.index(effort):
            effort = raise_to
            raised = True
            why.append(f"{' and '.join(hits)} -> {effort}")

    escalated = False
    after = spec.get("escalate_after_failures") or 0
    if isinstance(after, bool) or not str(after).isdigit():
        raise ValueError(f"models.roles.{role}.escalate_after_failures must be a whole number, 0 (off) or more")
    after = int(after)
    if failed < 0:
        raise ValueError("--failed must be 0 or more: pass the number of failed runs of this brief")
    if after > 0 and failed >= after:
        to_tier = spec.get("escalate_tier") or tier
        effort = EFFORTS[min(EFFORTS.index(effort) + 1, len(EFFORTS) - 1)]
        tier = to_tier
        escalated = True
        why.append(f"{failed} failed runs of this brief -> {tier}/{effort}")

    level = (cfg.get("models") or {}).get("effort_level") or "normal"
    if level not in ("lean", "normal", "max"):
        raise ValueError("models.effort_level must be lean, normal or max")
    step = {"lean": -1, "normal": 0, "max": 1}[level]
    if step < 0 and escalated:
        why.append(f"effort level lean, kept: escalated {role}")
    elif step < 0 and role in ("verifier", "formal-verifier") and (risk == "high" or raised):
        why.append(f"effort level lean, kept: {'high-risk' if risk == 'high' else 'raised'} {role}")
    elif step:
        moved = EFFORTS[min(max(EFFORTS.index(effort) + step, 0), len(EFFORTS) - 1)]
        if moved != effort:
            effort = moved
            why.append(f"effort level {level} -> {effort}")
    return tier, effort, why


PLATFORMS = ("claude", "codex")


def pick_platform(cfg: dict, role: str, tier: str, platform: str, why: list[str]) -> str:
    models = cfg.get("models") or {}
    spec = (models.get("roles") or {}).get(role) or {}
    available = models.get("platforms") or [platform]
    if not spec.get("cross_family") or platform not in PLATFORMS:
        return platform
    other = PLATFORMS[1 - PLATFORMS.index(platform)]
    if other in available and ((models.get("tiers") or {}).get(other) or {}).get(tier):
        why.append(f"cross-family -> {other}")
        return other
    return platform


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="engine-dispatch.sh", description=__doc__.splitlines()[0])
    ap.add_argument("ticket")
    ap.add_argument("role")
    ap.add_argument("--risk", choices=("high", "normal"), default="normal")
    ap.add_argument("--lines", type=int, default=0)
    ap.add_argument("--red", action="store_true")
    ap.add_argument("--failed", type=int, default=0)
    ap.add_argument("--platform", default="claude")
    ap.add_argument("--config", default=".engine/config.yaml")
    ap.add_argument("--run", default=None)
    args = ap.parse_args(argv)

    if args.role in RENAMED_ROLES:
        new = RENAMED_ROLES[args.role]
        print(f"engine-dispatch: role '{args.role}' is now '{new}'; using '{new}'", file=sys.stderr)
        args.role = new

    try:
        cfg = load_merged(args.config, args.run)
        tier, effort, why = decide(cfg, args.role, args.risk, args.lines, args.red, args.failed)
        platform = pick_platform(cfg, args.role, tier, args.platform, why)
    except (KeyError, ValueError, OSError) as exc:
        print(f"engine-dispatch: {exc}", file=sys.stderr)
        return 2

    model = (((cfg.get("models") or {}).get("tiers") or {}).get(platform) or {}).get(tier) or ""
    print(f"{args.ticket} {args.role} platform={platform} tier={tier} model={model or 'unset'} effort={effort} because {'; '.join(why)}")
    if not model:
        print(f"engine-dispatch: set models.tiers.{platform}.{tier} in .engine/config.yaml", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
