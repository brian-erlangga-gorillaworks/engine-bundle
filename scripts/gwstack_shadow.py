"""Preview delivery decisions. Only local Git reads, optional GitHub GETs and JSON on stdout."""
from __future__ import annotations

import argparse
from collections import Counter
import datetime as dt
import fnmatch
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import quote

import gwstack
import gwstack_pr_ci as pr_ci
import gwstack_proof as proof
import gwstack_review as review
import gwstack_ship as ship

SHA = re.compile(r"[a-f0-9]{40}")
ISSUE = re.compile(r"\b[A-Z][0-9A-Z]*-\d+\b")
PROTECTED = ("master", "main", "production", "release/*")


def _read(args):
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1", GH_PROMPT_DISABLED="1")
    return subprocess.run(args, check=True, stdin=subprocess.DEVNULL, capture_output=True,
                          encoding="utf-8", env=env, timeout=45).stdout.strip()


def git(repo, *args):
    return _read(["git", "--no-optional-locks", "-C", str(repo), *args])


def origin(repo):
    url = git(repo, "remote", "get-url", "origin").removesuffix(".git")
    match = re.fullmatch(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
                         r"([\w.-]+/[\w.-]+)", url)
    if not match or set(match[1].split("/")) & {".", ".."}:
        raise ValueError("Unsupported GitHub origin")
    return match[1]


def links(repo):
    path = Path(repo) / ".engine/linear-map.md"
    aliases = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            cols = [c.strip().strip(chr(96)) for c in line.strip().strip("|").split("|")]
            if len(cols) >= 2 and ISSUE.fullmatch(cols[0]) and ISSUE.fullmatch(cols[1]):
                if aliases.setdefault(cols[0], cols[1]) != cols[1]:
                    raise ValueError("Ambiguous plan mapping")
    return aliases


def tickets(text, aliases, team):
    ids = {aliases.get(code, code) for code in ISSUE.findall(text)}
    return sorted(k for k in ids if team and k.startswith(team + "-"))


_ci = pr_ci.summary


def github(repo, feature, team):
    """Only GET. Bound page sizes and refuse to infer absent facts from truncated lists."""
    remote = origin(repo)
    aliases = links(repo)
    config = gwstack.load_config(repo)

    def get(path):
        return json.loads(_read(["gh", "api", "--method", "GET", f"repos/{remote}/{path}", "--hostname", "github.com"]))

    def checks(sha):
        return _ci(get(f"commits/{sha}/check-runs?per_page=100"), get(f"commits/{sha}/status?per_page=100"))

    def ref():
        return get("git/ref/heads/" + quote(feature, safe="/"))["object"]["sha"]

    now, head = gwstack.now(), ref()
    raw = get("pulls?state=open&per_page=100&base=" + quote(feature, safe=""))
    if len(raw) >= 100:
        raise ValueError("Incomplete PR inventory")
    prs = []
    for item in raw:
        n = int(item["number"])
        p = get(f"pulls/{n}")
        sha = p["head"]["sha"]
        files = get(f"pulls/{n}/files?per_page=100")
        votes = get(f"pulls/{n}/reviews?per_page=100")
        ci, evidence = pr_ci.evidence(remote, p, config, get)
        final = get(f"pulls/{n}")
        if (len(votes) >= 100 or p["changed_files"] != len(files) or p["state"] != "open"
                or p["base"]["ref"] != feature or not SHA.fullmatch(p["base"]["sha"])
                or final["updated_at"] != p["updated_at"] or final["head"]["sha"] != sha
                or p["number"] != n or final["number"] != n or final["draft"] != p["draft"]
                or final["base"]["sha"] != p["base"]["sha"] or final["state"] != "open"
                or any(final[side]["ref"] != p[side]["ref"] or
                       (final[side]["repo"] or {}).get("id") != (p[side]["repo"] or {}).get("id")
                       for side in ("head", "base"))):
            raise ValueError("Incomplete or moving PR")
        prs.append(dict(number=n, base=p["base"]["ref"], head_sha=sha, draft=p["draft"], updated_at=p["updated_at"],
                        base_sha=p["base"]["sha"],
                        branch=p["head"]["ref"], same_repo=(p["head"].get("repo") or {}).get("id") == p["base"]["repo"]["id"],
                        author=p["user"]["login"], mergeable=final["mergeable"],
                        merge_state=final["mergeable_state"], ci=ci, ci_evidence=evidence,
                        requested=[r["login"] for r in p["requested_reviewers"]], teams=bool(p["requested_teams"]),
                        reviews=[dict(user=v["user"]["login"], state=v["state"], commit_id=v["commit_id"])
                                 for v in votes if v["user"]],
                        tickets=tickets(p["title"] + " " + p["head"]["ref"], aliases, team),
                        files=[name for f in files for name in (f.get("previous_filename"), f["filename"]) if name],
                        lines=sum(f["changes"] for f in files if not gwstack.NOT_COUNTED.search(f["filename"]))))
    ci = checks(head)
    if ref() != head:
        raise ValueError("Feature head changed during collection")
    return dict(repository=remote, feature=feature, head=head, captured_at=now, ci=ci, prs=prs)


def receipt(repo, report):
    """Compact handoff created only by a completed independent QA pass."""
    verification = report["verification"]
    contract = gwstack.read_yaml(Path(repo) / ".engine/golden/golden.yaml")
    accepted = [case.get("accepts_ticket") for group in ("files", "checks") for case in contract.get(group) or []]
    return dict(repo=str(Path(repo).resolve()), branch=report["branch"], head=report["head"], inputs=verification["inputs"],
                approved=report["verdict"] == "clean" and report["outcome"] == "done",
                risk=report.get("risk", "unknown"), cases=verification["cases"],
                tickets=sorted({t for t in accepted if isinstance(t, str) and ISSUE.fullmatch(t)}))


def fresh(stamp, now):
    age = (now - gwstack.parse_time(stamp)).total_seconds()
    return -60 <= age <= 3600


def _risk(paths, lines, policy, watch, ai, high):
    if (not isinstance(paths, list) or not paths or type(lines) is not int or lines < 0
            or not all(isinstance(p, str) and p.strip() for p in paths)):
        raise ValueError("Incomplete diff")
    reasons = review.risk_reasons(paths, lines, policy, eval_watch=watch)
    if high:
        reasons.append("High-risk tracker label")
    if ai == "risky":
        reasons.append("Independent reviewer marked risky")
    return ("risky" if reasons else "low" if ai == "low" else "unknown"), reasons


def _protected(name, policy):
    return not name or any(fnmatch.fnmatchcase(name, pat) for pat in policy["never_into"])


def assess_pr(pr, policy, watch, high, evidence, waive_human=False):
    sha, branch = pr["head_sha"], pr["branch"]
    if not SHA.fullmatch(sha) or type(pr["number"]) is not int or pr["number"] <= 0:
        raise ValueError("Missing PR identity")
    proof_at_head = (evidence.get("approved") is True and evidence.get("head") == sha
                     and evidence.get("branch") == branch and evidence.get("base_head") == policy["published"]
                     and re.fullmatch("[0-9a-f]{64}", evidence.get("inputs", ""))
                     and type(evidence.get("cases")) is int and evidence["cases"] > 0
                     and evidence.get("risk") in ("low", "risky"))
    risk, reasons = _risk(pr["files"], pr["lines"], policy, watch,
                          evidence.get("risk") if proof_at_head else None, high.intersection(pr["tickets"]))
    blocks = []
    if (pr["base"] != policy["feature"] or _protected(pr["base"], policy) or _protected(branch, policy)
            or pr["same_repo"] is not True or branch == pr["base"]):
        blocks.append("outside permitted branch scope")
    if pr["draft"] is not False:
        blocks.append("draft")
    if pr.get("base_sha", policy["published"]) != policy["published"]:
        blocks.append("PR base differs from published feature")
    if pr["mergeable"] is not True:
        blocks.append("conflict" if pr["mergeable"] is False else "mergeability unknown")
    if pr["ci"] != "green":
        blocks.append("checks " + pr["ci"])
    if not proof_at_head or risk == "unknown":
        blocks.append("needs independent proof on current head and base")

    # GitHub returns reviews in submission order. Comments do not replace votes.
    votes = {}
    for vote in pr["reviews"]:
        if vote["state"] in ("CHANGES_REQUESTED", "APPROVED", "DISMISSED"):
            user = vote["user"].casefold()
            votes[user] = {**vote, "user": user}
    if any(v["state"] == "CHANGES_REQUESTED" for v in votes.values()):
        blocks.append("changes requested")
    target = str(policy.get("human_reviewer") or "").strip().casefold()
    requested = {u.casefold() for u in pr["requested"]}
    action = "hold"
    human = risk == "risky" and not waive_human
    if human and (policy["max_humans"] != 1 or not target
                  or target in (pr["author"].casefold(), policy["organization"])
                  or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,38}", target)):
        blocks.append("configure one independent human reviewer")
    if pr["teams"] or requested - ({target} if human else set()):
        blocks.append("existing review requests need reconciliation")
    if not blocks:
        current = votes.get(target, {})
        if human and (current.get("state") != "APPROVED" or current.get("commit_id") != sha):
            action = "await_review" if target in requested else "would_request_review"
        elif policy["auto_merge"] is not True:
            blocks.append("auto_merge disabled")
        elif pr["merge_state"] != "clean":
            blocks.append("GitHub merge policy not clear")
        else:
            # The owner's waiver lets a risky PR take the low-risk merge path. Its reasons stay on record.
            ok, why = review.merge_decision(pr, pr["files"], pr["lines"], True, list(votes.values()),
                                             {**policy, "human_reviewer": target},
                                             {"tier": "low" if waive_human else risk, "reasons": reasons})
            if ok:
                action = "would_merge"
            else:
                blocks.append(why)
    return dict(number=pr["number"], head=sha, risk=risk, reasons=reasons, action=action, blocks=blocks,
                reviewer=target if human else "", tickets=pr["tickets"], ci=pr["ci"])


def tracker(linear, cfg, now):
    if linear is None:
        return {}, set(), set()
    project, team = cfg.get("project"), cfg.get("team")
    if (not project or not team or linear["project"] != project or not linear["projectId"]
            or not fresh(linear["captured_at"], now) or not isinstance(linear["issues"], list)):
        raise ValueError("Missing, stale or unrelated tracker snapshot")
    states, hold, high = {}, set(), set()
    for item in linear["issues"]:
        key = item["id"]
        if (key in states or not ISSUE.fullmatch(key) or not key.startswith(team + "-")
                or item["projectId"] != linear["projectId"] or not isinstance(item["labels"], list)):
            raise ValueError("Ambiguous tracker snapshot")
        states[key] = item["status"]
        labels = {label.casefold() for label in item["labels"]}
        if labels & {"high-risk", "needs-human-review", "prod-touch", "security"}:
            high.add(key)
        if (labels & {"needs owner", "agent-blocked", "blocked", "external-dep", "proof-owed", "checkpoint"}
                or any(label.startswith("⏸") for label in labels)):
            hold.add(key)
        if item["parentId"]:
            hold.add(item["parentId"])
    return states, hold, high


def reconcile(states, hold, prs, landed, accepted):
    rows = []
    for key in sorted(set(landed) | {k for pr in prs for k in pr["tickets"]}):
        current = states.get(key)
        if current in ("Done", "Duplicate", "Canceled"):
            continue
        work = [pr for pr in prs if key in pr["tickets"]]
        target, reason = "", "reference alone cannot prove acceptance"
        if key in hold or current not in ("Todo", "In Progress", "In Review"):
            reason = "missing, parked, parent or outside active workflow"
        elif len(work) > 1 or any(len(p["tickets"]) != 1 for p in work):
            reason = "ambiguous PR mapping"
        elif work:
            pr = work[0]
            if current == "Todo":
                target, reason = "In Progress", "open PR"
            elif current == "In Progress" and pr["action"] != "hold":
                target, reason = "In Review", "PR ready for review"
            else:
                continue
        elif key in accepted:
            target, reason = "Done", "verified ticket case on green published feature"
        rows.append(dict(ticket=key, current=current, action="would_move" if target else "hold",
                         target=target, reason=reason))
    return rows


def _json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _receipt(repo, state, branch, head, blocks):
    root = Path(state) if state else None
    if root and (root / "qa-delivery.json").exists() and (root / "ship.json").exists():
        qa, run = _json(root / "qa-delivery.json"), _json(root / "ship.json")
        if (not (root / "paused").exists() and run["state"] == "ready"
                and qa["approved"] is True and qa["repo"] == str(Path(repo).resolve())
                and qa["head"] == run["head"] == head and qa["branch"] == run["branch"] == branch
                and qa["risk"] in ("low", "risky")):
            _, count, digest = proof.plan(repo)
            if count > 0 and count == qa["cases"] and digest == qa["inputs"]:
                return qa
    blocks.append("missing or stale QA receipt for this checkout and commit")
    return {}


def pr_receipt(state, repo, snapshot, pr, now):
    """A live decision can only use a verifier receipt from outside both checkouts."""
    if not state or type(pr["number"]) is not int or pr["number"] < 1:
        return {}
    path = Path(state) / f"qa-pr-{pr['number']}.json"
    if not path.is_file():
        return {}
    try:
        qa = _json(path)
        topic = Path(qa["repo"]).resolve()
        if (not topic.is_dir() or path.resolve().is_relative_to(topic) or path.resolve().is_relative_to(Path(repo).resolve())
                or not fresh(qa["verified_at"], now) or qa["number"] != pr["number"]
                or qa["feature"] != snapshot["feature"] or qa["base_head"] != snapshot["head"]
                or qa["repository"] != snapshot["repository"] or qa["head"] != pr["head_sha"]
                or qa["branch"] != pr["branch"] or origin(topic) != snapshot["repository"]
                or gwstack.load_status(str(topic)).get("run", {}).get("state") in ("paused", "stopped")
                or git(topic, "branch", "--show-current") != pr["branch"]
                or git(topic, "rev-parse", "HEAD") != qa["head"]
                or git(topic, "status", "--porcelain", "--", *ship.PRODUCT)):
            return {}
        _, count, digest = proof.plan(str(topic))
        if count == qa["cases"] and digest == qa["inputs"]:
            return qa
    except (OSError, subprocess.SubprocessError, ship.Stop, ValueError, TypeError, KeyError, AttributeError):
        pass
    return {}


def build(repo, snapshot, linear=None, state=None, protected=(), base="", simulations=None, *, live=False,
          waive_human=False):
    now = dt.datetime.now(dt.timezone.utc)
    config = gwstack.load_config(repo)
    policy = review.review_config(repo)
    policy["never_into"].extend([*PROTECTED, *protected])
    remote, feature, published = origin(repo), policy["feature"], snapshot["head"]
    if (snapshot["repository"] != remote or snapshot["feature"] != feature or _protected(feature, policy)
            or not SHA.fullmatch(published) or not fresh(snapshot["captured_at"], now)
            or (base and base != policy["base"])):
        raise ValueError("Stale snapshot or unexpected repository, feature or base")
    policy.update(published=published, organization=remote.split("/")[0].casefold())
    watch = review.eval_watch_globs(repo)
    cfg = config.get("linear") or {}
    states, hold, high = tracker(linear, cfg, now)
    prs, seen = [], set()
    mentions = Counter(key for pr in snapshot["prs"] for key in pr["tickets"])
    for pr in snapshot["prs"]:
        if pr["number"] in seen:
            raise ValueError("Duplicate PR")
        seen.add(pr["number"])
        evidence = (pr_receipt(state, repo, snapshot, pr, now) if live
                    else (simulations or {}).get(str(pr["number"]), {}))
        item = assess_pr(pr, policy, watch, high, evidence, waive_human)
        if live and not pr.get("ci_evidence"):
            item["blocks"].append("missing verified workflow and Ready event evidence")
            item["action"] = "hold"
        if pr.get("ci_evidence"):
            item["ci_evidence"] = pr["ci_evidence"]
        if any(mentions[k] > 1 for k in pr["tickets"]):
            item["blocks"].append("multiple open PRs for this issue")
            item["action"] = "hold"
        if cfg.get("project") and (len(pr["tickets"]) != 1 or any(
                k in hold or states.get(k) not in ("Todo", "In Progress", "In Review") for k in pr["tickets"])):
            item["blocks"].append("confirm linked active tracker issue")
            item["action"] = "hold"
        prs.append(item)

    head = git(repo, "rev-parse", "HEAD")
    branch = git(repo, "branch", "--show-current")
    blocks, landed = [], []
    ahead = behind = None
    aliases, team = links(repo), cfg.get("team")
    try:
        ahead, behind = map(int, git(repo, "rev-list", "--left-right", "--count", f"{head}...{published}").split())
        landed = tickets(git(repo, "log", "-100", "--format=%s", published), aliases, team)
    except subprocess.CalledProcessError:
        blocks.append("published commit unavailable locally")
    if branch != feature or behind:
        blocks.append("checkout differs from or is behind published feature")
    if git(repo, "status", "--porcelain", "--untracked-files=normal", "--", *ship.PRODUCT):
        blocks.append("uncommitted product changes")
    try:
        qa = _receipt(repo, state, branch, head, blocks)
    except ship.Stop as exc:
        qa = {}
        blocks.append(str(exc))
    action, risk, reasons = "hold", "unknown", []
    if ahead and not behind:
        paths = git(repo, "diff", "--no-renames", "--name-only", "-z", published, head).strip("\0").split("\0")
        lines = gwstack.counted_lines(git(repo, "diff", "--no-renames", "--numstat", published, head))[0]
        ids = tickets(git(repo, "log", "--format=%s", f"{published}..{head}"), aliases, team)
        risk, reasons = _risk(paths, lines, policy, watch, qa.get("risk"), high.intersection(ids))
        if cfg.get("project") and (not ids or any(k in hold or states.get(k) not in
                                                  ("Todo", "In Progress", "In Review") for k in ids)):
            blocks.append("confirm active tracker scope")
        if any(p["head"] == head or set(ids).intersection(p["tickets"]) for p in prs):
            blocks.append("existing PR covers candidate")
        if not blocks:
            direct = risk == "low" and config.get("flow") == "sprint" and snapshot["ci"] == "green"
            action = "would_push" if direct else "would_open_draft_pr"
    elif not blocks:
        action = "up_to_date"
    accepted = qa.get("tickets", []) if not blocks and head == published and snapshot["ci"] == "green" else []
    usable = [p for p in prs if "outside permitted branch scope" not in p["blocks"]]
    changes = reconcile(states, hold, usable, landed, accepted) if linear else []
    if git(repo, "rev-parse", "HEAD") != head or git(repo, "branch", "--show-current") != branch:
        raise ValueError("Checkout moved during preview")
    return dict(mode="shadow", repository=remote, feature=feature, published=published, ci=snapshot["ci"],
                captured_at=snapshot["captured_at"], local=dict(head=head, branch=branch, ahead=ahead,
                behind=behind, action=action, blocks=blocks, risk=risk, reasons=reasons), prs=prs,
                tracker_count=len(states) if linear else None, linear=changes)


def arguments(parser):
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--github", action="store_true", help="Read GitHub with gh api GET")
    source.add_argument("--snapshot", help="Offline GitHub snapshot for rehearsal")
    parser.add_argument("--linear", help="Local JSON snapshot of project issues")


def run(args, repo, state=None, protected=(), base=""):
    try:
        if args.github:
            cfg = gwstack.load_config(repo)
            feature = cfg["branch"]["feature"]
            if not feature:
                raise ValueError("Missing feature branch")
            snapshot = github(repo, feature, (cfg.get("linear") or {}).get("team"))
        else:
            snapshot = _json(args.snapshot)
        result = build(repo, snapshot, _json(args.linear) if args.linear else None, state, protected, base,
                       None if args.github else snapshot.get("simulations"), live=args.github)
        result["source"] = "github-get" if args.github else "offline rehearsal"
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, subprocess.SubprocessError, ship.Stop, KeyError, TypeError, AttributeError, ValueError) as exc:
        print(json.dumps({"mode": "shadow", "error": type(exc).__name__, "action": "hold",
                          "reason": "Check GitHub access, checkout configuration and snapshot scope, shape and age."}))
        return 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--state-dir")
    arguments(parser)
    args = parser.parse_args()
    sys.exit(run(args, args.repo, args.state_dir))
