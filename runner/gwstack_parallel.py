"""Isolated Codex builders for disjoint plan tickets. The host integrates one batch."""
from __future__ import annotations

import asyncio
from pathlib import Path
import re
import subprocess
import tempfile

import gwstack
import gwstack_queue as queue
import gwstack_review as review
import gwstack_ship as ship


def select(cfg, budget):
    cap = cfg["codex"].get("parallel_builders", 1)
    if type(cap) is not int or not 1 <= cap <= 4:
        raise ship.Stop("Set codex.parallel_builders to an integer from 1 to 4.")
    cap = min(cap, int(budget) - 2)  # keep a sweep and fresh review
    if cap < 2:
        return []
    repo = cfg["repo"]
    batch = queue.decide(repo, local_plan=True)
    if batch["action"] != "dispatch" or batch["active"] or batch["parked"]:
        return []
    rows = gwstack.plan_tickets(Path(repo, ".engine/plan.md").read_text(encoding="utf-8-sig"), strict=True)
    by_id = {row["id"]: row for row in rows}
    picks = []
    for item in batch["dispatch"][:cap]:
        row = by_id[item["id"]]
        paths = [p.strip().strip(chr(96)).replace("\\", "/") for p in row["touches"]]
        if (not row["milestone"] or item["role"] != "owner" or row["state"] not in ("todo", "ready")
                or not paths or any(p.startswith((".", "/")) or re.search(r"[*?\[\]{}:]", p)
                                    or ".." in Path(p).parts for p in paths)):
            return []
        picks.append((row["id"], paths))
    return picks if len(picks) >= 2 else []


def _clone(repo, branch, head, target):
    # Read parent objects without copying the whole repository or sharing a writable index.
    gwstack.git(repo, "clone", "-q", "--shared", "--single-branch", "--branch", branch, repo, str(target))
    gwstack.git(str(target), "remote", "remove", "origin")
    for key in ("user.name", "user.email"):
        value = gwstack.git(repo, "config", "--get", key, check=False).strip()
        if value:
            gwstack.git(str(target), "config", key, value)
    if gwstack.git(str(target), "rev-parse", "HEAD").strip() != head:
        raise ship.Stop("Checkout moved before dispatch.")


def _mark(plan, keys):
    lines = plan.read_bytes().decode("utf-8").splitlines(keepends=True)
    pending = set(keys)
    in_milestone = False
    for i, line in enumerate(lines):
        if line.startswith("## "):
            in_milestone = bool(re.match(r"^## Milestone \d+", line))
        if not in_milestone:
            continue
        match = gwstack.TICKET_ROW.match(line)
        if match and match[1] in pending:
            cells = re.split(r"(?<!\\)\|", line)
            if len(cells) < 7 or cells[5].strip() not in ("ready", "todo"):
                raise ship.Stop("Plan state changed during integration.")
            cells[5] = " done "
            lines[i] = "|".join(cells)
            pending.remove(match[1])
    if pending:
        raise ship.Stop("Parallel tickets are missing from the plan.")
    plan.write_bytes("".join(lines).encode("utf-8"))


def _changes(repo, base, tip):
    """Map each changed path to both file modes, full object IDs and change type."""
    raw = gwstack.git(repo, "--no-replace-objects", "diff", "--raw", "--no-abbrev", "--no-renames",
                      "--ignore-submodules=none", "-z", base, tip, "--").split("\0")[:-1]
    return dict(zip(raw[1::2], raw[::2], strict=True))


def _integrate(cfg, root, branch, head, picks, results, paused):
    repo = cfg["repo"]
    keys = [k for k, _ in picks]
    if len(results) != len(keys) or len(set(keys)) != len(keys):
        raise ship.Stop("Expected one worker result per distinct ticket.")
    stage = root / "combined"
    _clone(repo, branch, head, stage)
    expected = {}
    for index, ((key, allowed), step) in enumerate(zip(picks, results)):
        worker = str(root / str(index))
        tip = gwstack.git(worker, "rev-parse", "HEAD").strip()
        report = ship.result(step, "ship", branch, tip)
        if (report["outcome"] != "done" or tip == head or
                gwstack.git(worker, "--no-replace-objects", "rev-list", "--parents", "-1", tip).split() != [tip, head]):
            raise ship.Stop(f"Worker {key} did not complete one local commit.")
        ship.pin(dict(cfg, repo=worker), branch, tip)
        changed = _changes(worker, head, tip)
        if not changed or any(p.startswith(".engine/") or not any(p == a or p.startswith(a.rstrip("/") + "/")
                              for a in allowed) for p in changed):
            raise ship.Stop(f"Worker {key} changed files outside its ticket.")
        if expected.keys() & changed.keys() or sorted(changed) != sorted(report.get("changed_files", [])):
            raise ship.Stop(f"Worker {key} overlaps another ticket or differs from its reported paths.")
        expected.update(changed)
        patch = subprocess.check_output(["git", "-C", worker, "--no-replace-objects", "diff", "--binary", "--no-ext-diff",
                                         "--no-textconv", "--no-renames", head, tip])
        subprocess.run(["git", "-C", str(stage), "apply", "--index", "-"], input=patch,
                       check=True, capture_output=True)
    _mark(stage / ".engine/plan.md", keys)
    gwstack.git(str(stage), "add", ".engine/plan.md")
    tree = gwstack.git(str(stage), "write-tree").strip()
    combined = _changes(str(stage), head, tree)
    paths = list(combined)
    if not combined.pop(".engine/plan.md", None) or combined != expected:
        raise ship.Stop("Combined patch differs from the worker commits.")
    project = gwstack.load_config(repo)
    size = gwstack.counted_lines(gwstack.git(str(stage), "diff", "--no-renames", "--numstat", head, tree), project)[0]
    limit = project["limits"]["commit_lines"]
    if type(limit) is not int or limit < 1 or size > limit:
        raise ship.Stop("Combined commit exceeds limits.commit_lines. Split the batch.")
    if review.risk_reasons(paths, size, review.review_config(repo), eval_watch=review.eval_watch_globs(repo)):
        raise ship.Stop("Combined changes require separate review.")
    gwstack.git(str(stage), "commit", "-qm", "gwstack: " + " ".join(keys))
    commit = gwstack.git(str(stage), "--no-replace-objects", "show", "-s", "--format=%H %P %T", "HEAD").split()
    if commit[1:] != [head, tree]:
        raise ship.Stop("Combined commit changed its parent or checked tree.")
    tip = commit[0]
    ship.pin(dict(cfg, repo=str(stage)), branch, tip)

    def check_target():
        ship.pin(cfg, branch, head)
        if paused(cfg) or select(cfg, len(picks) + 2) != picks:
            raise ship.Stop("Queue changed or paused during parallel work.")

    check_target()
    gwstack.git(repo, "fetch", "--no-tags", "--no-write-fetch-head", str(stage), tip)
    check_target()
    gwstack.git(repo, "merge", "--ff-only", "--no-edit", "--no-overwrite-ignore", tip)
    ship.pin(cfg, branch, tip)


async def run(cfg, branch, head, picks, runner, paid, paused, history):
    with tempfile.TemporaryDirectory(prefix="gwstack-batch-") as tmp:
        root = Path(tmp)
        for i in range(len(picks)):
            _clone(cfg["repo"], branch, head, root / str(i))
        ship.pin(cfg, branch, head)
        if paused(cfg) or select(cfg, len(picks) + 2) != picks:
            raise ship.Stop("Queue changed or paused before dispatch.")

        async def work(i, key, paths):
            worker = dict(cfg, repo=str(root / str(i)), _phase="ship", _ticket=key)
            task = f"Only implement and test {key}. Allowed paths: {', '.join(paths)}."
            return await paid(worker, 1, lambda: runner(worker, "ship", task, 1))

        # paid() reserves synchronously before yielding. All workers join before integration.
        results = await asyncio.gather(*(work(i, *pick) for i, pick in enumerate(picks)), return_exceptions=True)
        history.extend(step for step in results if isinstance(step, dict))
        if any(isinstance(step, BaseException) for step in results):
            raise ship.Stop("A parallel builder failed. Batch discarded.")
        _integrate(cfg, root, branch, head, picks, results, paused)
