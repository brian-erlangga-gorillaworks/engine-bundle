"""Checkpoint one timed-out serial builder in an exclusively owned local checkout."""
from __future__ import annotations

from pathlib import Path
import re
import subprocess

import gwstack
import gwstack_codex as codex
import gwstack_proof as proof
import gwstack_review as review
import gwstack_ship as ship


PLAN = ".engine/plan.md"
DENIED = re.compile(r"(^|/)(\.|docs/(prd|adr|decisions)/|tests/gwstack/|migrations/|"
                    r"[^/]*(secret|credential|password|private.key|token)|AGENTS\.md|CLAUDE\.md|"
                    r"package(-lock)?\.json|pyproject\.toml|Dockerfile)|\.(pem|key|pfx|p12|lock|env|db|sql)$", re.I)
TEST = re.compile(r"(^|/)(tests?|__tests__|spec|e2e)/|(^|/)test_[^/]+$|[._](test|spec)\.[^/]+$")
SENSITIVE = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----|"
                       r"""(?:api[_-]?key|access[_-]?token|password|client[_-]?secret)["']?\s*[:=]\s*["'][^"'\s]{8}""",
                       re.I)
ERRORS = (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError, AttributeError,
          getattr(gwstack.yaml, "YAMLError", ValueError))


def _check(cfg, branch, head):
    repo = cfg["repo"]
    if (cfg.get("provider") != "codex" or cfg["codex"].get("recover_timeout") is not True
            or cfg.get("_ticket") or cfg.get("_strict") or cfg.get("_pr_pin")
            or gwstack.load_config(repo).get("flow", "sprint") != "sprint"
            or ship.feature(cfg, branch) != (branch, head)
            or gwstack.load_status(repo)["run"]["state"] != "running"
            or (Path(cfg["state_dir"]) / "paused").exists()):
        raise ship.Stop("Timeout recovery requires the same running local feature checkout.")
    if gwstack.git(repo, "diff", "--cached", "--name-only", "-z"):
        raise ship.Stop("Timeout recovery refused staged edits. Inspect the checkout.")


def capture(cfg, branch, head):
    """Missing proof disables recovery only. The initial builder may be creating that proof."""
    try:
        _check(cfg, branch, head)
        repo = Path(cfg["repo"]).resolve()
        ship.pin(cfg, branch, head)
        inputs = proof.recovery_inputs(repo)
        jobs = inputs[0]
        plan = (repo / PLAN).read_text(encoding="utf-8-sig")
        allowed = set()
        for row in gwstack.plan_tickets(plan, strict=True):
            if row["state"] in ("parked", "cancelled"):
                continue
            for path in row["touches"]:
                path = path.strip().strip(chr(96)).replace("\\", "/").rstrip("/")
                if path and not path.startswith((".", "/")) and not re.search(r"[*?\[\]{}:]", path):
                    allowed.add(path)
        drivers = {Path(arg).as_posix() for _, argv, _ in jobs for arg in argv if not Path(arg).is_absolute()}
        return dict(pin=(repo, branch, head), inputs=inputs, plan=plan, allowed=allowed,
                    drivers=drivers, rules=review.review_config(str(repo)))
    except (ship.Stop, *ERRORS):
        return None


def _state_only(before, after):
    old, new = before.splitlines(keepends=True), after.splitlines(keepends=True)
    if len(old) != len(new):
        return False
    milestone = False
    for left, right in zip(old, new):
        if left.startswith("## "):
            milestone = bool(re.match(r"^## Milestone \d+", left))
        if left == right:
            continue
        if not milestone or not gwstack.TICKET_ROW.match(left):
            return False
        a, b = (re.split(r"(?<!\\)\|", line) for line in (left, right))
        if (len(a) < 7 or len(a) != len(b) or a[5].strip() not in ("ready", "todo")
                or b[5].strip() != "done" or a[:5] != b[:5] or a[6:] != b[6:]):
            return False
    return True


def resume(cfg, branch, head, snapshot):
    """Leave uncertain edits untouched. The caller owns the one-retry and session limits."""
    try:
        repo = Path(cfg["repo"]).resolve()
        if not snapshot or snapshot["pin"] != (repo, branch, head):
            raise ship.Stop("No matching timeout snapshot. Inspect the checkout before resuming.")
        _check(cfg, branch, head)
        if proof.recovery_inputs(repo) != snapshot["inputs"]:
            raise ship.Stop("Verification inputs changed during the timeout. Inspect before resuming.")
        if gwstack.git(repo, "diff", "--no-renames", "--summary", "HEAD", "--", *ship.PRODUCT):
            raise ship.Stop("Timeout recovery refused a deletion, rename or mode change.")
        tracked = gwstack.git(repo, "diff", "--name-only", "-z", "HEAD", "--", *ship.PRODUCT)
        new = gwstack.git(repo, "ls-files", "-z", "--others", "--exclude-standard", "--", *ship.PRODUCT)
        paths = sorted(set((tracked + new).split("\0")) - {""})
        if not paths:
            ship.pin(cfg, branch, head)
            return "The builder timed out before saving product edits. Retry the original task and verify it."
        if len(paths) > 50:
            raise ship.Stop("Too many edits to checkpoint automatically.")
        for name in paths:
            path = repo / name
            if path.resolve() != path or not path.is_file() or path.stat().st_size > 1_048_576:
                raise ship.Stop("Timeout recovery needs small regular files inside the checkout.")
            text = path.read_text(encoding="utf-8-sig")
            if name == PLAN:
                if not _state_only(snapshot["plan"], text):
                    raise ship.Stop("Only existing ready or todo tickets may move to done during recovery.")
            elif (DENIED.search(name) or name in snapshot["drivers"] or "\0" in text or SENSITIVE.search(text)
                  or not (TEST.search(name) or any(name == p or name.startswith(p + "/") for p in snapshot["allowed"]))):
                raise ship.Stop("Timeout edits include a protected or unplanned path. Inspect them manually.")
        report = dict(changed_files=paths, summary="WIP after builder timeout, unverified")
        tip = codex.commit(cfg, branch, head, report, snapshot["rules"])
        return (f"Builder timed out. Inspect unverified WIP with git diff {head} {tip}. "
                "Recheck every changed ticket, including done rows. Finish or correct the edits and rerun tests. "
                "This checkpoint grants no approval.")
    except ERRORS as exc:
        raise ship.Stop("Cannot safely checkpoint timeout edits. Inspect the checkout before resuming.") from exc
