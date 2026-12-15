#!/usr/bin/env python3
"""gwstack review gate: classify each change by risk, auto-merge the low-risk ones, send the risky ones to
one human, and log outcomes so the classifier can be tuned.

  gwstack_review.py classify [--base REF] [--head REF] [--files F ...] [--ai low|risky --ai-reason TEXT] [--repo PATH]
  gwstack_review.py [--repo PATH] merge --pr N --reviewed-head SHA --ai low|risky [--owner-repo OWNER/REPO] [--ai-reason TEXT]
  gwstack_review.py outcome merged|reverted|escaped-bug|fixed-forward --ref PR_OR_SHA [--tier low|risky] [--note TEXT] [--repo PATH]
  gwstack_review.py stats [--days N] [--repo PATH]

Low risk: no risky path, under the size limit, prompt or reader changes that leave the pipeline eval
exactly where it was, and the AI reviewer (QA) also says low. Low risk + green checks + done contract
+ a clean AI review = auto-merge into the feature branch, no human. Risky = one human, the owner.
Never more than one human. Nothing is ever auto-merged into the base branch or a protected branch.
Settings: `review:` in .engine/config.yaml. Outcomes: .engine/review/outcomes.jsonl.
Exit 0 ok (classify: low; merge: merged), 1 not (classify: risky; merge: refused), 2 usage error.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import json
import os
import subprocess
import sys
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwstack  # noqa: E402

DEFAULT_RISKY = {
    "auth": ["**/auth/**", "**/login/**", "**/session*", "**/permissions/**", "**/rbac/**"],
    "credentials": ["**/.env*", "**/secrets/**", "**/*credential*", "**/*.pem", "**/*.key"],
    "billing": ["**/billing/**", "**/payments/**", "**/invoice*/**", "**/stripe/**"],
    "user data": ["**/migrations/**", "**/schema.*", "**/*pii*", "**/privacy/**"],
    "ci and deploy": [".github/workflows/**", "**/Dockerfile", "**/terraform/**", "**/k8s/**"],
}
DEFAULTS: dict[str, Any] = {
    "auto_merge": True,
    "human_reviewer": "",          # the one human for risky changes (a GitHub login); empty: the owner
    "max_humans": 1,               # never more than 1
    "max_auto_lines": 600,         # changed non-test lines; bigger is risky
    "risky_paths": DEFAULT_RISKY,
    "eval_moves_are_risky": True,  # a prompt/reader change that changes the pipeline eval result needs the human
    "target_auto_share": 0.5,      # what `stats` aims for: at least this share of merges with no human
}


def review_config(repo: str) -> dict:
    cfg = gwstack.load_config(repo) if os.path.exists(os.path.join(repo, ".engine", "config.yaml")) else {}
    out = json.loads(json.dumps(DEFAULTS))
    out.update((cfg.get("review") or {}))
    out["max_humans"] = min(int(out.get("max_humans", 1)), 1)  # one human at most, whatever the file says
    branch = cfg.get("branch") or {}
    out["base"] = branch.get("base", "main")
    out["feature"] = branch.get("feature", "")
    out["never_into"] = sorted({out["base"], "main", "master", *(out.get("never_into") or [])})
    out["strict_paths"] = cfg.get("strict_paths") or []
    return out


def _match(path: str, pattern: str) -> bool:
    return fnmatch.fnmatch(path, pattern) or (pattern.startswith("**/") and fnmatch.fnmatch(path, pattern[3:]))


def eval_watch_globs(repo: str) -> list[str]:
    path = os.path.join(repo, ".engine", "evals", "pipeline.yaml")
    if not os.path.exists(path):
        return []
    return list((gwstack.read_yaml(path) or {}).get("watch") or [])


def eval_moved(repo: str) -> tuple[bool, str]:
    """Run the pipeline eval and say whether any case, field or smoke result differs from the baseline."""
    import gwstack_pipeline_eval as pe
    try:
        cfg, path = pe.load(repo, None)
    except pe.ConfigError as exc:
        return True, f"pipeline eval cannot run: {exc}"
    base_path = os.path.join(os.path.dirname(path), str(cfg.get("baseline", "baseline.json")))
    if not os.path.exists(base_path):
        return True, "pipeline eval has no baseline"
    base = json.load(open(base_path, encoding="utf-8"))
    now = pe.baseline_of(pe.evaluate(repo, cfg))
    if now["cases"] != base.get("cases") or now["smoke"] != base.get("smoke"):
        return True, "the pipeline eval result changed from the baseline"
    return False, "pipeline eval unchanged"


def risk_reasons(files: list[str], lines: int, cfg: dict, *, eval_watch: list[str] = (),
                 eval_result: tuple[bool, str] | None = None) -> list[str]:
    """Independent path, size and eval checks that can also run before a local commit."""
    reasons = []
    for area, globs in (cfg.get("risky_paths") or {}).items():
        hit = sorted({f for f in files for g in globs if _match(f, g)})
        if hit:
            reasons.append(f"{area}: {', '.join(hit[:5])}")
    hit = sorted({f for f in files for g in cfg.get("strict_paths") or [] if _match(f, g)})
    if hit:
        reasons.append(f"strict path: {', '.join(hit[:5])}")
    if lines > int(cfg.get("max_auto_lines", 600)):
        reasons.append(f"{lines} changed lines, over max_auto_lines {cfg['max_auto_lines']}")
    touches_eval = [f for f in files for g in eval_watch if _match(f, g)]
    if touches_eval and cfg.get("eval_moves_are_risky", True):
        moved, why = eval_result if eval_result is not None else (True, "touches the pipeline but the eval was not run")
        if moved:
            reasons.append(f"prompt or reader change: {why}")
    return reasons


def classify(files: list[str], lines: int, cfg: dict, *, eval_watch: list[str] = (),
             eval_result: tuple[bool, str] | None = None, ai: str | None = None, ai_reason: str = "") -> dict:
    """Combine deterministic checks with the reviewer's risk verdict."""
    reasons = risk_reasons(files, lines, cfg, eval_watch=eval_watch, eval_result=eval_result)
    if ai == "risky":
        reasons.append(f"AI reviewer: {ai_reason or 'risky'}")
    elif ai is None:
        reasons.append("no AI risk verdict yet (QA gives one in its review)")
    tier = "risky" if reasons else "low"
    return {"tier": tier, "humans": 1 if tier == "risky" else 0, "reasons": reasons,
            "files": len(files), "lines": lines}


def merge_decision(pr: dict, files: list[str], lines: int, checks_green: bool, reviews: list[dict],
                   cfg: dict, verdict: dict) -> tuple[bool, str]:
    """Whether the gate may merge this PR now, and why."""
    base = pr.get("base", "")
    if base in cfg["never_into"] or any(fnmatch.fnmatch(base, p) for p in cfg["never_into"]):
        return False, f"never auto-merged into {base}: that is the owner's call"
    if not cfg.get("feature"):
        return False, "set branch.feature in .engine/config.yaml before merging"
    if base != cfg["feature"]:
        return False, f"base is {base}, not the feature branch {cfg['feature']}"
    if pr.get("draft"):
        return False, "draft"
    if not checks_green:
        return False, "checks are not green on the head"
    if not cfg.get("auto_merge", True) and verdict["tier"] == "low":
        return False, "auto_merge is off in .engine/config.yaml"
    if verdict["tier"] == "low":
        return True, "low risk, green, AI review clean: merged with no human"
    human = cfg.get("human_reviewer") or pr.get("owner", "")
    approved = [r for r in reviews if r.get("state") == "APPROVED" and r.get("commit_id") == pr.get("head_sha")
                and (not human or r.get("user") == human)]
    if approved:
        return True, f"risky, approved by {approved[-1]['user']} at the head"
    return False, f"risky ({'; '.join(verdict['reasons'])}): waiting on one human review from {human or 'the owner'}"


# ---------------------------------------------------------------- outcomes

def outcomes_path(repo: str) -> str:
    return os.path.join(repo, ".engine", "review", "outcomes.jsonl")


def log_outcome(repo: str, kind: str, ref: str, tier: str = "", note: str = "", reasons: list[str] | None = None) -> dict:
    row = {"at": gwstack.now(), "kind": kind, "ref": ref, "tier": tier, "note": note, "reasons": reasons or []}
    os.makedirs(os.path.dirname(outcomes_path(repo)), exist_ok=True)
    with open(outcomes_path(repo), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")
    return row


def read_outcomes(repo: str, days: int | None = None) -> list[dict]:
    if not os.path.exists(outcomes_path(repo)):
        return []
    rows = [json.loads(line) for line in open(outcomes_path(repo), encoding="utf-8") if line.strip()]
    if days:
        cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)
        rows = [r for r in rows if gwstack.parse_time(r["at"]) >= cutoff]
    return rows


def stats(rows: list[dict], target: float = 0.5) -> dict:
    merged = [r for r in rows if r["kind"] == "merged"]
    tier_of = {r["ref"]: r["tier"] for r in merged}
    by = {"low": 0, "risky": 0}
    for r in merged:
        by[r["tier"]] = by.get(r["tier"], 0) + 1
    bad = {"low": 0, "risky": 0}
    for r in rows:
        if r["kind"] in ("reverted", "escaped-bug", "fixed-forward"):
            t = r.get("tier") or tier_of.get(r["ref"], "low")
            bad[t] = bad.get(t, 0) + 1
    n = len(merged)
    share = by["low"] / n if n else 0.0
    rate = {t: (bad[t] / by[t] if by[t] else 0.0) for t in by}
    advice = []
    if n >= 10 and rate["low"] > 0.05:
        advice.append(f"{rate['low']:.0%} of auto-merged changes came back: read their reasons and add the paths they share to review.risky_paths")
    if n >= 10 and share < target and rate["low"] <= 0.02:
        advice.append(f"only {share:.0%} auto-merged (target {target:.0%}) and low-risk changes rarely come back: "
                      f"narrow review.risky_paths or raise max_auto_lines, starting with the reason that sends the most changes to a human")
    reasons: dict[str, int] = {}
    for r in merged:
        if r["tier"] == "risky":
            for reason in r.get("reasons") or []:
                key = reason.split(":")[0]
                reasons[key] = reasons.get(key, 0) + 1
    return {"merged": n, "auto_merged": by["low"], "auto_share": round(share, 3),
            "human_reviewed": by["risky"], "came_back": bad,
            "came_back_per_1000": {t: round(1000 * rate[t], 1) for t in rate},
            "top_risky_reasons": sorted(reasons.items(), key=lambda kv: -kv[1])[:5], "advice": advice}


# ---------------------------------------------------------------- git and GitHub

def git_files(repo: str, base: str, head: str) -> tuple[list[str], int]:
    numstat = subprocess.run(["git", "-C", repo, "diff", "--numstat", f"{base}...{head}"],
                             check=True, capture_output=True, text=True).stdout
    files = [line.split("\t")[2] for line in numstat.splitlines() if line.count("\t") >= 2]
    return files, gwstack.counted_lines(numstat)[0]


def gh(*args: str) -> Any:
    out = subprocess.run(["gh", "api", *args], check=True, capture_output=True, text=True).stdout
    return json.loads(out) if out.strip() else {}


def pr_facts(owner_repo: str, number: int) -> tuple[dict, list[str], int, bool, list[dict]]:
    p = gh(f"repos/{owner_repo}/pulls/{number}")
    files = gh(f"repos/{owner_repo}/pulls/{number}/files?per_page=100")
    names = [f["filename"] for f in files]
    lines = sum(f.get("additions", 0) + f.get("deletions", 0) for f in files if not gwstack.NOT_COUNTED.search(f["filename"]))
    runs = gh(f"repos/{owner_repo}/commits/{p['head']['sha']}/check-runs?per_page=100").get("check_runs", [])
    green = bool(runs) and all(r.get("status") == "completed" and r.get("conclusion") in ("success", "neutral", "skipped") for r in runs)
    reviews = [{"state": r["state"], "user": r["user"]["login"], "commit_id": r.get("commit_id")}
               for r in gh(f"repos/{owner_repo}/pulls/{number}/reviews?per_page=100")]
    pr = {"base": p["base"]["ref"], "head_sha": p["head"]["sha"], "draft": p.get("draft", False),
          "owner": owner_repo.split("/")[0]}
    return pr, names, lines, green, reviews


def origin_repo(repo: str) -> str:
    url = subprocess.run(["git", "-C", repo, "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
    tail = url.split("github.com")[-1].lstrip(":/")
    return tail.removesuffix(".git")


# ---------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="gwstack_review.py", description=__doc__.splitlines()[0])
    p.add_argument("--repo", default=".")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("classify")
    c.add_argument("--base")
    c.add_argument("--head", default="HEAD")
    c.add_argument("--files", nargs="*")
    c.add_argument("--lines", type=int, default=0)
    m = sub.add_parser("merge")
    m.add_argument("--pr", type=int, required=True)
    m.add_argument("--reviewed-head", required=True, help="full commit SHA reviewed by the independent reviewer")
    m.add_argument("--owner-repo")
    for q in (c, m):
        q.add_argument("--ai", choices=("low", "risky"), required=q is m)
        q.add_argument("--ai-reason", default="")
        q.add_argument("--skip-eval", action="store_true", help="do not run the pipeline eval (it counts as moved)")
    o = sub.add_parser("outcome")
    o.add_argument("kind", choices=("merged", "reverted", "escaped-bug", "fixed-forward"))
    o.add_argument("--ref", required=True)
    o.add_argument("--tier", choices=("low", "risky"), default="")
    o.add_argument("--note", default="")
    s = sub.add_parser("stats")
    s.add_argument("--days", type=int)
    args = p.parse_args(argv)
    repo = os.path.abspath(args.repo)
    cfg = review_config(repo)

    if args.cmd in ("classify", "merge"):
        if args.cmd == "classify":
            if args.files is not None:
                files, lines = args.files, args.lines
            else:
                files, lines = git_files(repo, args.base or cfg["feature"] or cfg["base"], args.head)
        else:
            owner_repo = args.owner_repo or origin_repo(repo)
            pr, files, lines, green, reviews = pr_facts(owner_repo, args.pr)
            if not args.reviewed_head or args.reviewed_head != pr["head_sha"]:
                print(f"not merged: review must cover the current PR head {pr['head_sha']}")
                return 1
        watch = eval_watch_globs(repo)
        touches = any(_match(f, g) for f in files for g in watch)
        result = eval_moved(repo) if touches and not args.skip_eval else None
        verdict = classify(files, lines, cfg, eval_watch=watch, eval_result=result, ai=args.ai, ai_reason=args.ai_reason)
        if args.cmd == "classify":
            print(json.dumps(verdict, indent=2))
            return 0 if verdict["tier"] == "low" else 1
        ok, why = merge_decision(pr, files, lines, green, reviews, cfg, verdict)
        if not ok:
            print(f"not merged: {why}")
            return 1
        # GitHub checks the SHA again in case a push landed after pr_facts.
        try:
            response = gh("-X", "PUT", f"repos/{owner_repo}/pulls/{args.pr}/merge",
                          "-f", "merge_method=squash", "-f", f"sha={args.reviewed_head}")
        except subprocess.CalledProcessError as exc:
            print(f"merge unconfirmed for #{args.pr}: {exc.stderr or exc}", file=sys.stderr)
            return 1
        if response.get("merged") is not True:
            print(f"merge unconfirmed for #{args.pr}: {response.get('message', 'check the PR')}")
            return 1
        log_outcome(repo, "merged", f"#{args.pr}", verdict["tier"], why, verdict["reasons"])
        print(f"merged #{args.pr}: {why}")
        return 0
    if args.cmd == "outcome":
        print(json.dumps(log_outcome(repo, args.kind, args.ref, args.tier, args.note)))
        return 0
    if args.cmd == "stats":
        print(json.dumps(stats(read_outcomes(repo, args.days), float(cfg.get("target_auto_share", 0.5))), indent=2))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
