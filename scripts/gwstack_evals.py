#!/usr/bin/env python3
"""gwstack evals: run a fixed set of tasks through the spells after each skill change, and compare.

  gwstack_evals.py list
  gwstack_evals.py run     [--task ID ...] [--repeat N] [--out FILE] [--dry-run] [--keep]
  gwstack_evals.py compare RESULT [--baseline evals/baseline.json]
  gwstack_evals.py baseline RESULT                  make RESULT the new evals/baseline.json
  gwstack_evals.py outcomes --repo PATH [--days N]  real-run outcomes of the review gate in a product repo

Each task (evals/tasks/*.yaml) copies a fixture repo into a fresh git checkout, runs one spell headless
through runner/gwstack_runner.py (native Claude Code with subscription approval), then runs hidden checks the agent never sees.
Scores per task: pass, bugs (failed checks, or the `bugs=N` a check prints), minutes, tokens and cost.
`compare` exits 1 when the result is worse than the baseline: a task that passed now fails, more bugs,
or time, tokens or cost up by more than the thresholds. `--dry-run` skips the CLI (for testing this script).
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import datetime as dt
import glob
import hashlib
from pathlib import Path
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from typing import Any, Callable

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwstack  # noqa: E402

ROOT = gwstack.ROOT
EVALS = os.path.join(ROOT, "evals")
THRESHOLDS = {"minutes": 0.25, "tokens": 0.20, "cost_usd": 0.20}


def load_tasks(ids: list[str] | None = None) -> list[dict]:
    tasks = []
    for path in sorted(glob.glob(os.path.join(EVALS, "tasks", "*.yaml"))):
        t = gwstack.read_yaml(path)
        if not ids or t["id"] in ids:
            tasks.append(t)
    missing = set(ids or []) - {t["id"] for t in tasks}
    if missing:
        raise SystemExit(f"no such task: {', '.join(sorted(missing))}")
    return tasks


def eval_identity(tasks):
    """Keep fixtures, task prompts and hidden checks fixed while tuning an engine skill."""
    root = Path(EVALS)
    h = hashlib.sha256(json.dumps(tasks, sort_keys=True).encode())
    for folder in ["checks", *sorted({"fixtures/" + t["fixture"] for t in tasks})]:
        for path in sorted((root / folder).rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
                h.update(path.relative_to(root).as_posix().encode() + b"\0")
                h.update(hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def fill(cmd: str, repo: str) -> tuple[str, dict[str, str]]:
    return gwstack.eval_command(cmd, repo=repo, evals=EVALS, engine=ROOT)


def make_repo(task: dict, repo: str) -> None:
    """A fresh git checkout of the fixture on a feature branch, plus the task's setup commands."""
    shutil.copytree(os.path.join(EVALS, "fixtures", task["fixture"]), repo, dirs_exist_ok=True)
    identity = {"GIT_AUTHOR_NAME": "eval", "GIT_AUTHOR_EMAIL": "eval",
                "GIT_COMMITTER_NAME": "eval", "GIT_COMMITTER_EMAIL": "eval"}
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-qm", "fixture"], ["checkout", "-qb", "feature/eval"]):
        subprocess.run(["git", "-C", repo, *args], check=True, env={**os.environ, **identity}, capture_output=True)
    for cmd in task.get("setup") or []:
        full, env = fill(cmd, repo)
        subprocess.run(full, shell=True, cwd=repo, check=True, env={**env, **identity}, capture_output=True)


def run_checks(task: dict, repo: str) -> tuple[int, list[dict]]:
    bugs, results = 0, []
    for check in task.get("checks") or []:
        full, env = fill(check["cmd"], repo)
        proc = subprocess.run(full, shell=True, cwd=repo, env=env, capture_output=True, text=True, timeout=600)
        m = re.findall(r"^bugs=(\d+)\s*$", proc.stdout, re.M)
        n = int(m[-1]) if m else (0 if proc.returncode == 0 else 1)
        if proc.returncode != 0:
            n = max(n, 1)
        bugs += n
        results.append({"name": check["name"], "ok": proc.returncode == 0, "bugs": n,
                        "output": (proc.stdout + proc.stderr).strip()[-800:]})
    return bugs, results


async def run_task(task: dict, spell_runner: Callable, keep: bool = False) -> dict:
    prefix = f"gweval-{task['id']}-"
    # TemporaryDirectory retries removal of read-only Git objects on Windows.
    with contextlib.nullcontext(tempfile.mkdtemp(prefix=prefix)) if keep else tempfile.TemporaryDirectory(prefix=prefix) as repo:
        make_repo(task, repo)
        cfg = {"provider": "claude", "repo": repo, "engine": ROOT, "model": "claude-sonnet-5-5", "effort": "high", "base_branch": "main",
               "protected_branches": ["main"], "budget": {"run_usd": float(task.get("budget_usd", 10)),
                                                          "daily_usd": 1e9, "max_turns": 400},
               "linear": {"api_key_env": "GWSTACK_EVAL_NO_LINEAR"}}
        step = await spell_runner(cfg, task["spell"], task.get("input", ""), float(task.get("budget_usd", 10)))
        bugs, checks = run_checks(task, repo)
        measured = (all(type(step.get(k)) is int for k in ("tokens_in", "tokens_out"))
                    and step["tokens_in"] > 0 and step["tokens_out"] >= 0 and not step.get("partial_usage"))
        return {"id": task["id"], "spell": task["spell"], "pass": bugs == 0 and step.get("ok", False),
                "bugs": bugs, "minutes": round(step.get("seconds", 0) / 60, 2),
                "usage_complete": measured, "seconds": step.get("seconds"),
                "tokens": step["tokens_in"] + step["tokens_out"] if measured else None,
                "cost_usd": (None if step.get("cost_unknown") or step.get("cost_usd") is None
                             else round(float(step["cost_usd"]), 4)), "turns": step.get("turns", 0),
                "subtype": step.get("subtype", ""), "checks": checks, **({"repo": repo} if keep else {})}


async def dry_runner(cfg: dict, spell: str, text: str, budget: float) -> dict:
    return {"ok": True, "subtype": "success", "seconds": 60.0, "tokens_in": 1000, "tokens_out": 100,
            "cost_usd": 0.01, "turns": 1}


def aggregate(runs: list[dict]) -> dict:
    """Median per task across repeats; a task passes only if every repeat passed."""
    by: dict[str, list[dict]] = {}
    for r in runs:
        by.setdefault(r["id"], []).append(r)
    tasks = {}
    for tid, rs in by.items():
        tasks[tid] = {"pass": all(r["pass"] for r in rs), "runs": len(rs)}
        for k in ("bugs", "minutes", "tokens", "cost_usd"):
            values = [r[k] for r in rs]
            tasks[tid][k] = None if None in values else statistics.median(values)
    total = {}
    for k in ("bugs", "minutes", "tokens", "cost_usd"):
        values = [t[k] for t in tasks.values()]
        total[k] = None if None in values else round(sum(values), 4)
    total["passed"] = sum(t["pass"] for t in tasks.values())
    total["tasks"] = len(tasks)
    return {"tasks": tasks, "total": total}


def git_sha() -> str:
    try:
        return subprocess.run(["git", "-C", ROOT, "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    except OSError:
        return ""


def compare(result: dict, baseline: dict, thresholds: dict = THRESHOLDS) -> list[str]:
    out = []
    if baseline.get("contract") and result.get("contract") != baseline["contract"]:
        out.append("evaluation tasks or grading fixtures changed")
    for tid, base in baseline.get("tasks", {}).items():
        now = result["tasks"].get(tid)
        if now is None:
            out.append(f"{tid}: missing baseline task")
            continue
        if base.get("runs") and now.get("runs") != base["runs"]:
            out.append(f"{tid}: repeat count changed")
        if base["pass"] and not now["pass"]:
            out.append(f"{tid}: passed in the baseline, fails now")
        if now["bugs"] > base["bugs"]:
            out.append(f"{tid}: bugs {base['bugs']} -> {now['bugs']}")
        for key, limit in thresholds.items():
            if base[key] is None:
                continue
            if now[key] is None:
                out.append(f"{tid}: {key} no longer measured")
            elif base[key] > 0 and now[key] > base[key] * (1 + limit):
                out.append(f"{tid}: {key} {base[key]} -> {now[key]} (over +{limit:.0%})")
    return out


def table(result: dict, baseline: dict | None = None) -> str:
    def display(value, prefix=""):
        return "unknown" if value is None else f"{prefix}{value}"

    rows = ["| task | pass | bugs | minutes | tokens | cost |", "|---|---|---|---|---|---|"]
    for tid, t in sorted(result["tasks"].items()):
        b = (baseline or {}).get("tasks", {}).get(tid)
        def delta(k):
            return f" ({t[k] - b[k]:+g})" if b and None not in (t[k], b[k]) else ""
        rows.append(f"| {tid} | {'yes' if t['pass'] else 'NO'} | {t['bugs']}{delta('bugs')} | {t['minutes']}{delta('minutes')} "
                    f"| {display(t['tokens'])}{delta('tokens')} | {display(t['cost_usd'], '$')}{delta('cost_usd')} |")
    tot = result["total"]
    rows.append(f"\n{tot['passed']}/{tot['tasks']} passed, {tot['bugs']} bugs, {tot['minutes']} min, "
                f"{display(tot['tokens'])} tokens, {display(tot['cost_usd'], '$')}")
    return "\n".join(rows)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="gwstack_evals.py", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    r = sub.add_parser("run")
    r.add_argument("--task", action="append")
    r.add_argument("--repeat", type=int, default=1)
    r.add_argument("--out")
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--keep", action="store_true", help="keep each task's repo for inspection")
    c = sub.add_parser("compare")
    c.add_argument("result")
    c.add_argument("--baseline", default=os.path.join(EVALS, "baseline.json"))
    b = sub.add_parser("baseline")
    b.add_argument("result")
    oc = sub.add_parser("outcomes")
    oc.add_argument("--repo", required=True)
    oc.add_argument("--days", type=int, default=30)
    args = p.parse_args(argv)

    if args.cmd == "list":
        for t in load_tasks():
            print(f"{t['id']:24} /{t['spell']:22} fixture {t['fixture']}, {len(t.get('checks') or [])} check(s)")
        return 0
    if args.cmd == "run":
        if args.dry_run:
            spell_runner = dry_runner
        else:
            sys.path.insert(0, os.path.join(ROOT, "runner"))
            from gwstack_runner import run_spell  # type: ignore
            spell_runner = run_spell
        runs = []
        tasks = load_tasks(args.task)
        if args.repeat < 1 or not tasks or any(not t.get("checks") for t in tasks):
            p.error("need positive repeats and checked tasks")
        contract = eval_identity(tasks)
        for task in tasks:
            for i in range(args.repeat):
                print(f"running {task['id']} ({i + 1}/{args.repeat})", file=sys.stderr, flush=True)
                runs.append(asyncio.run(run_task(task, spell_runner, args.keep)))
        if eval_identity(load_tasks(args.task)) != contract:
            p.error("tasks or grading fixtures changed during evaluation")
        result = {"contract": contract, "at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "engine": git_sha(),
                  "dry_run": args.dry_run, **aggregate(runs), "runs": runs}
        out = args.out or os.path.join(EVALS, "results", f"{result['at'].replace(':', '')}-{result['engine'] or 'local'}.json")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=2)
        base_path = os.path.join(EVALS, "baseline.json")
        base = json.load(open(base_path)) if os.path.exists(base_path) else None
        print(table(result, base))
        print(f"\nwrote {out}")
        return 0 if result["total"]["passed"] == result["total"]["tasks"] else 1
    if args.cmd == "compare":
        result = json.load(open(args.result))
        if not os.path.exists(args.baseline):
            print(f"no baseline at {args.baseline}: run `gwstack_evals.py baseline {args.result}` to make one")
            print(table(result))
            return 0
        base = json.load(open(args.baseline))
        print(table(result, base))
        worse = compare(result, base)
        for line in worse:
            print(f"worse: {line}")
        print("verdict: " + ("worse than the baseline" if worse else "no regression"))
        return 1 if worse else 0
    if args.cmd == "outcomes":
        import gwstack_review as gr
        repo = os.path.abspath(args.repo)
        st = gr.stats(gr.read_outcomes(repo, args.days), float(gr.review_config(repo).get("target_auto_share", 0.5)))
        print(f"last {args.days} days: {st['merged']} merged, {st['auto_share']:.0%} with no human, "
              f"came back per 1000: low {st['came_back_per_1000']['low']}, risky {st['came_back_per_1000']['risky']}")
        for line in st["advice"]:
            print(f"advice: {line}")
        return 0
    if args.cmd == "baseline":
        result = json.load(open(args.result))
        if result.get("dry_run"):
            print("refusing: a dry run is not a baseline", file=sys.stderr)
            return 1
        keep = {k: result[k] for k in ("at", "engine", "tasks", "total")}
        if "contract" in result:
            keep["contract"] = result["contract"]
        with open(os.path.join(EVALS, "baseline.json"), "w", encoding="utf-8") as fh:
            json.dump(keep, fh, indent=2)
            fh.write("\n")
        print("wrote evals/baseline.json")
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
