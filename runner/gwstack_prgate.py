"""Sprint PR gate: Python merges reviewed, green run PRs into the feature branch.

No model merges. Builders submit local commits for verification before the gate opens a draft.
The gate reads GitHub live, has a fresh read-only reviewer check each new PR head, and squash-merges
the exact reviewed head when CI is green and GitHub reports the PR clean. It runs beside the build
pass inside `loop()`, or on its own with `gwstack_runner.py pr-gate [--watch]`.

Everything is opt-in from the owner's external runner config, never from the repository:

    delivery:
      repository: org/product        # pinned, must match origin
      feature: feature/x             # pinned, must match branch.feature
      enabled: true
      autonomous: true
      allow: [merge, draft]           # draft enables the verified local publication queue
      gate: sprint                   # turns this gate on
      branches: ["gw/*"]             # head branches it may merge (default: the engine's worktrees)
      adopted_prs: {}               # "123": exact remote head for the local gw/pr-123 branch
      waive_human_review: false      # true: risky PRs merge without the one human review
      review_model: ""               # optional reviewer model; must differ from the builders
      review_usd: 15                 # cap for each fresh review
      daily_usd: 150                 # the gate's own daily ledger, separate from the build's
      reviews_per_pass: 2            # reviews started per pass
      review_parallel: 4             # reviews running at once, each in its own gate clone
"""
from __future__ import annotations

import asyncio
import fnmatch
import json
import os
import urllib.request
import re
from pathlib import Path
import subprocess
from typing import Callable
from urllib.parse import quote

import gwstack
import gwstack_delivery as delivery
import gwstack_shadow as shadow
import gwstack_ship as ship
import gwstack_verification as qa
import gwstack_publication as publication

require = delivery.require
POLICY_FILES = (".engine/config.yaml",)
DEFAULT_BRANCHES = ("gw/*",)
MAX_ITEMS = 100
MAX_FAILED_REVIEWS = 2  # failed or invalid gate reviews at one head before the gate stops paying for it


def settings(cfg: dict) -> dict | None:
    """The owner's delivery block when the sprint gate is on, else None."""
    rule = cfg.get("delivery") or {}
    on = (rule.get("gate") == "sprint" and rule.get("enabled") is True and rule.get("autonomous") is True
          and isinstance(rule.get("allow"), list) and "merge" in rule["allow"])
    return rule if on else None


def never(cfg: dict) -> list[str]:
    return [*shadow.PROTECTED, *cfg["protected_branches"], cfg["base_branch"]]


def adopted(rule):
    """Only the external config may bind a local gw/pr-N alias to an existing PR."""
    mapping = rule.get("adopted_prs", {})
    require(isinstance(mapping, dict), "Expected an adopted PR map.")
    out = {}
    for number, branch in mapping.items():
        require(str(number).isascii() and str(number).isdecimal() and int(number) > 0
                and isinstance(branch, str) and branch and not any(c in branch for c in "*?[")
                and branch != rule.get("feature") and not branch.startswith("gw/pr-")
                and branch not in out.values() and int(number) not in out,
                "Invalid or ambiguous PR branch binding.")
        out[int(number)] = branch
    return out


def scope(cfg: dict) -> tuple[dict, str, str]:
    rule = settings(cfg)
    require(rule is not None, "The PR gate is off. Set delivery.gate: sprint with enabled, autonomous "
                              "and allow: [merge] in the external runner config.")
    repo = Path(cfg["repo"]).resolve()
    require(not Path(cfg["state_dir"]).resolve().is_relative_to(repo), "Keep runner state outside the checkout.")
    feature = (gwstack.load_config(str(repo)).get("branch") or {}).get("feature") or ""
    remote = shadow.origin(str(repo))
    require(rule.get("repository") == remote and rule.get("feature") == feature,
            "Pin delivery.repository and delivery.feature in the external config.")
    require(not shadow._protected(feature, {"never_into": never(cfg)}), "The feature branch is protected.")
    return rule, remote, feature


def state(cfg: dict) -> Path:
    folder = Path(cfg["state_dir"]) / "pr-gate"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def load_receipt(cfg: dict, number: int) -> dict:
    path = state(cfg) / f"pr-{number}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) and data.get("number") == number else {}


def latest_votes(votes: list[dict]) -> dict[str, dict]:
    """GitHub returns reviews in submission order. Comments do not replace votes."""
    out = {}
    for vote in votes:
        if vote.get("user") and vote["state"] in ("CHANGES_REQUESTED", "APPROVED", "DISMISSED"):
            user = vote["user"]["login"].casefold()
            out[user] = dict(user=user, state=vote["state"], commit_id=vote.get("commit_id"))
    return out


def assess(pr: dict, files: list[dict], ci: str, votes: list[dict], receipt: dict, *, policy: dict,
           watch: list[str], feature: str, protected: list[str], branches: list[str], waived: bool) -> dict:
    """One PR's decision: merge, review or hold. Pure, so every rule is testable offline."""
    head, branch, number = pr["head"]["sha"], pr["head"]["ref"], pr["number"]
    blocks = []
    if (pr["state"] != "open" or pr["base"]["ref"] != feature or branch == feature
            or (pr["head"].get("repo") or {}).get("id") != pr["base"]["repo"]["id"]
            or shadow._protected(branch, {"never_into": protected})):
        blocks.append("outside the feature branch scope")
    if not any(fnmatch.fnmatchcase(branch, pattern) for pattern in branches):
        blocks.append(f"{branch} is not a run branch ({', '.join(branches)})")
    names = [n for f in files for n in (f.get("previous_filename"), f["filename"]) if n]
    lines = sum(int(f.get("changes") or 0) for f in files if not gwstack.NOT_COUNTED.search(f["filename"]))
    if not files or len(files) != pr["changed_files"] or len(files) >= MAX_ITEMS:
        blocks.append("incomplete file list")
        names = names or ["unknown"]
    if any(name in POLICY_FILES for name in names):
        blocks.append("changes engine policy, so the owner merges it")
    if ci != "green":
        blocks.append("checks " + ci)
    current = latest_votes(votes)
    if any(v["state"] == "CHANGES_REQUESTED" for v in current.values()):
        blocks.append("changes requested")
    reviewed = (receipt.get("head") == head and receipt.get("verdict") == "clean"
                and receipt.get("risk") in ("low", "risky")
                and all(receipt.get(k) == [] for k in qa.BLOCKING))
    risk, reasons = shadow._risk(names, lines, policy, watch, receipt.get("risk") if reviewed else None, set())
    # Run PRs open as drafts. GitHub reports a draft as "draft" or, in some repositories, "clean"; the
    # gate marks it ready only after the fresh review passes, then merges on a later pass once CI is green.
    draft = pr["draft"] is not False
    if pr.get("mergeable") is not True or pr.get("mergeable_state") not in (("draft", "clean") if draft else ("clean",)):
        blocks.append(f"GitHub merge state {pr.get('mergeable_state') or 'unknown'}")
    action = "hold"
    failed = int(receipt.get("attempts") or 0) if receipt.get("failed_head") == head else 0
    if not blocks:
        if failed >= MAX_FAILED_REVIEWS:
            blocks.append(f"review failed {failed} times at this head, so the gate waits for a new commit: "
                          + str(receipt.get("summary", ""))[:300])
        elif receipt.get("head") == head and not reviewed:
            blocks.append("fresh review found changes at this head: " + str(receipt.get("summary", ""))[:300])
        elif not reviewed:
            action = "review"
        elif risk == "risky" and not waived:
            target = str(policy.get("human_reviewer") or "").strip().casefold()
            vote = current.get(target, {})
            if target and vote.get("state") == "APPROVED" and vote.get("commit_id") == head:
                    action = "merge"
            else:
                blocks.append(f"risky ({'; '.join(reasons)}): waiting on one human review"
                              + (f" from {target}" if target else ""))
        else:
            action = "merge"
        if action == "merge" and draft:
            action = "ready"
    return dict(number=number, head=head, branch=branch, action=action, risk=risk, reasons=reasons,
                blocks=blocks, waived=bool(waived and risk == "risky" and action == "merge"))


# ---------------------------------------------------------------- the review checkout

def git(path, *args) -> str:
    return subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=600,
                          env=dict(os.environ, GIT_TERMINAL_PROMPT="0")).stdout.strip()


def checkout(cfg: dict, rule: dict, remote: str, slot: int = 0) -> Path:
    """A clone owned by the gate, outside the lead's checkout, so reviews never touch its work.
    Each parallel reviewer (delivery.review_parallel) gets its own clone, numbered by slot."""
    repo = Path(cfg["repo"]).resolve()
    path = Path(os.path.expanduser(str(rule.get("checkout") or state(cfg) / "checkout"))).resolve()
    if slot:
        path = path.with_name(f"{path.name}-{int(slot)}")
    require(not path.is_relative_to(repo) and not repo.is_relative_to(path), "Keep the gate checkout separate.")
    if not (path / ".git").exists():
        url = git(repo, "remote", "get-url", "origin")
        # The first clone of a large product repository can take minutes; later passes reuse it.
        partial = path.with_name(path.name + ".partial")
        if partial.exists():
            subprocess.run(["rm", "-rf", str(partial)] if os.name != "nt" else ["cmd", "/c", "rmdir", "/s", "/q", str(partial)],
                           check=False, capture_output=True, timeout=600)
        # Copy the lead's local repository (no network), then point origin at GitHub. Fresh clones of a large
        # product repo from GitHub time out on slow links; fetches later bring in only what is new.
        subprocess.run(["git", "clone", "--quiet", "--no-checkout", str(repo), str(partial)],
                       check=True, capture_output=True, stdin=subprocess.DEVNULL, timeout=3600,
                       env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
        git(partial, "remote", "set-url", "origin", url)
        os.replace(partial, path)
    require(shadow.origin(str(path)) == remote, "The gate checkout points at another repository.")
    return path


def prepare(path: Path, feature: str, number: int, head: str, branch: str = "") -> str:
    """Check out the exact PR head on a local branch named like the PR's, so `git branch` agrees
    with the branch the reviewer is told. Returns the merge base with the published feature."""
    git(path, "fetch", "--quiet", "--no-tags", "origin", f"+refs/pull/{number}/head:refs/gwstack/pr/{number}",
        f"+refs/heads/{feature}:refs/remotes/origin/{feature}")
    require(git(path, "rev-parse", f"refs/gwstack/pr/{number}") == head, "PR head moved during fetch.")
    if branch:
        git(path, "check-ref-format", "--branch", branch)
        git(path, "checkout", "--quiet", "--force", "-B", branch, head)
    else:
        git(path, "checkout", "--quiet", "--detach", "--force", head)
    git(path, "clean", "-fdq")
    return git(path, "merge-base", f"refs/remotes/origin/{feature}", head)


def ci_text(runs: dict) -> str:
    done = [r["name"] for r in runs.get("check_runs", []) if r.get("conclusion") == "success"]
    return (f"GitHub CI on this exact head: every completed check passed ({len(done)} green: "
            f"{', '.join(sorted(set(done)))[:600]}). The gate supplies no other execution evidence. "
            "Judge the change from the diff, its tests and this CI result.")


async def review_pr(cfg, rule, remote, feature, pr, runs, reviewer, paid, budget_left, api=None, slot=0) -> dict:
    number, head, branch = pr["number"], pr["head"]["sha"], pr["head"]["ref"]
    path = await asyncio.to_thread(checkout, cfg, rule, remote, slot)
    base = await asyncio.to_thread(prepare, path, feature, number, head, branch)
    rows = publication.history(cfg, branch, number)
    receipt = await publication.check(cfg, rule, path, branch, head, base, ci_text(runs), rows, "PR",
                                      reviewer, paid, budget_left)
    publication.save(cfg, branch, number, rows)
    saved = dict(receipt, number=number)
    if receipt["verdict"] == "blocked" and not receipt.get("usage_limit"):
        # Missing evidence or a failed session is not a finding: try again on a later pass, but stop paying
        # for the same head after MAX_FAILED_REVIEWS failures. A new commit resets the count.
        before = load_receipt(cfg, number)
        saved.update(failed_head=head, head="",
                     attempts=(int(before.get("attempts") or 0) if before.get("failed_head") == head else 0) + 1)
    delivery_save(state(cfg) / f"pr-{number}.json", saved)
    return receipt


def verified_local(rows, branch, head):
    local = next((i for i in range(len(rows) - 1, -1, -1) if rows[i]["stage"] == "Local"), None)
    return local is not None and qa.approved(rows[:local + 1], branch, head, "Local")


def review_status(rows, branch, head):
    if not rows or rows[-1]["head"] != head:
        return "Not verified yet" if not rows else "New commit · verification required"
    if rows[-1]["verdict"] == "blocked":
        return "Verification incomplete"
    if qa.previous(rows):
        return "Changes required"
    if not verified_local(rows, branch, head):
        return "Local verification required"
    if qa.approved(rows, branch, head, "PR"):
        return "Verification passed"
    return "Local verification passed · awaiting PR review"


def ledger(cfg: dict, rule: dict) -> dict:
    """The gate's own spend books, so a long build pass's reservation can't starve reviews.

    The build reserves its whole remaining allowance per session; the gate keeps a separate
    daily ledger in state/pr-gate, capped by delivery.daily_usd (sessions for Codex).
    """
    daily = float(rule.get("daily_usd", 150))
    books = dict(cfg, state_dir=str(state(cfg)))
    books["budget"] = dict(cfg.get("budget") or {}, daily_usd=daily, run_usd=daily)
    if cfg.get("provider") == "codex":
        books["codex"] = dict(cfg.get("codex") or {}, daily_sessions=int(daily), run_sessions=int(daily))
    return books


def delivery_save(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


# ---------------------------------------------------------------- ready and merge

READY = "mutation($id: ID!) { markPullRequestReadyForReview(input: {pullRequestId: $id}) { pullRequest { isDraft } } }"


def graphql(query: str, **variables) -> dict:
    args = ["gh", "api", "graphql", "--hostname", "github.com", "-f", "query=" + query]
    for key, value in variables.items():
        args += ["-f", f"{key}={value}"]
    result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", check=True, timeout=45,
                            stdin=subprocess.DEVNULL, env=dict(os.environ, GH_PROMPT_DISABLED="1"))
    return json.loads(result.stdout)


def ready(remote, feature, decision, api=None, mark=None) -> dict:
    """Take a reviewed draft out of draft. CI reruns on Ready; a later pass merges it."""
    api = api or delivery.api
    number, head = decision["number"], decision["head"]
    pr = api(remote, f"pulls/{number}")
    require(pr["state"] == "open" and pr["draft"] is True and pr["head"]["sha"] == head
            and pr["base"]["ref"] == feature, "PR changed before Ready.")
    result = (mark or (lambda node: graphql(READY, id=node)))(pr["node_id"])
    require(result["data"]["markPullRequestReadyForReview"]["pullRequest"]["isDraft"] is False, "Ready unconfirmed.")
    return dict(number=number, head=head, ready=True)



def merge(cfg, remote, feature, decision, api=None) -> dict:
    """Squash the exact reviewed head. GitHub must still report the PR open, clean and unchanged."""
    api = api or delivery.api
    number, head = decision["number"], decision["head"]
    pr = api(remote, f"pulls/{number}")
    require(pr["state"] == "open" and pr["head"]["sha"] == head and pr["base"]["ref"] == feature
            and pr["draft"] is False and pr["mergeable"] is True and pr["mergeable_state"] == "clean",
            "PR changed before the merge.")
    result = api(remote, f"pulls/{number}/merge", "PUT", dict(sha=head, merge_method="squash"))
    require(result.get("merged") is True and shadow.SHA.fullmatch(result.get("sha") or ""),
            "Merge unconfirmed. Inspect the PR before the next pass.")
    squash = api(remote, "commits/" + result["sha"])
    require(squash["sha"] == result["sha"] and len(squash["parents"]) == 1, "Unexpected merge commit shape.")
    note = f"Squash {result['sha']} on {feature} by the PR gate"
    if decision.get("waived"):
        note += " (owner waived human review)"
    shadow.review.log_outcome(cfg["repo"], "merged", f"#{number}", decision["risk"], note,
                              reasons=decision["reasons"])
    return dict(number=number, head=head, merged=result["sha"], risk=decision["risk"], waived=decision["waived"])


LINEAR_DONE = """query($id:String!){ issue(id:$id){ id state{ type } team{ states(filter:{type:{eq:"completed"}}){
  nodes{ id position } } } } }"""


def close_ticket(cfg, pr, notify=lambda message: None) -> str | None:
    """Move the merged PR's Linear issue to Done, so the board matches the branch. Needs the run's
    Linear key; without one, or on any Linear error, the merge stands and the lead's sync catches up."""
    key_env = (cfg.get("linear") or {}).get("api_key_env") or "LINEAR_API_KEY"
    found = re.search(r"\b([A-Z][A-Z0-9]{0,9})-(\d+)\b", pr.get("title") or "") or re.search(
        r"\b([a-z][a-z0-9]{0,9})-(\d+)\b", (pr.get("head") or {}).get("ref") or "")
    if not found or not os.environ.get(key_env):
        return None
    ident = f"{found.group(1).upper()}-{found.group(2)}"
    try:
        def call(query, variables):
            req = urllib.request.Request("https://api.linear.app/graphql", method="POST",
                                         data=json.dumps(dict(query=query, variables=variables)).encode(),
                                         headers={"Content-Type": "application/json",
                                                  "Authorization": os.environ[key_env]})
            with urllib.request.urlopen(req, timeout=30) as resp:
                out = json.load(resp)
            require(not out.get("errors"), "Linear refused the update.")
            return out["data"]
        issue = call(LINEAR_DONE, dict(id=ident))["issue"]
        if issue["state"]["type"] in ("completed", "canceled"):
            return ident
        done = min(issue["team"]["states"]["nodes"], key=lambda n: n["position"])
        ok = call("mutation($id:String!,$s:String!){ issueUpdate(id:$id, input:{stateId:$s}){ success } }",
                  dict(id=issue["id"], s=done["id"]))["issueUpdate"]["success"]
        require(ok, "Linear did not move the issue.")
        notify(f"Moved {ident} to Done after merging #{pr['number']}.")
        return ident
    except (OSError, ValueError, KeyError, TypeError, ship.Stop) as exc:
        notify(f"Merged #{pr['number']}, but could not move {ident} to Done ({type(exc).__name__}).")
        return None


def mark_done(cfg, number, branch: str = "") -> list[str]:
    """Record a merged PR's tickets as done in status.json, so the lead's queue stops handing them out
    and the dashboard counts them. Best effort: the merge stands either way.

    A row names its PR, or (when it recorded none) is named by the branch: gw/n0 is ticket N0."""
    def same(key):
        return str(key).replace("-", "").casefold()
    leaf = same(branch.rsplit("/", 1)[-1]) if branch else ""
    try:
        status = gwstack.load_status(cfg["repo"])
        hit = [t for t in status.get("tickets") or []
               if (re.search(rf"/pull/{int(number)}/?$|^#?{int(number)}$", str(t.get("pr") or "").strip())
                   or (leaf and not t.get("pr") and same(t.get("id") or "") == leaf))
               and (t.get("state") != "done" or not t.get("merged_pr"))]
        for t in hit:
            t["state"], t["merged_pr"] = "done", int(number)
        if hit:
            gwstack.save_status(cfg["repo"], status)
        return [t["id"] for t in hit]
    except (OSError, ValueError, TypeError, AttributeError):
        return []


# ---------------------------------------------------------------- one pass and the watcher

def why(exc: Exception) -> str:
    """Name the failure, with the tail of a command's stderr so a hold is actionable."""
    detail = getattr(exc, "stderr", None)
    if isinstance(detail, bytes):
        detail = detail.decode("utf-8", "replace")
    tail = " ".join(str(detail or "").split())[-300:]
    command = getattr(exc, "cmd", None)
    name = " ".join(map(str, command[:3])) if isinstance(command, (list, tuple)) else ""
    return type(exc).__name__ + (f" in {name}" if name else "") + (f": {tail}" if tail else "")


# PR-stage reviews running in the background (watch mode), by PR number.
PR_JOBS: dict[int, "publication.Job"] = {}


async def run_pass(cfg: dict, *, reviewer, paid, budget_left: Callable, paused: Callable,
                   notify: Callable[[str], None] = lambda message: None, api=None, mark=None,
                   background: bool = False) -> dict:
    api = api or delivery.api
    rule, remote, feature = scope(cfg)
    policy = shadow.review.review_config(cfg["repo"])
    watch = shadow.review.eval_watch_globs(cfg["repo"])
    protected = never(cfg)
    branches = list(rule.get("branches") or DEFAULT_BRANCHES)
    bindings = adopted(rule)
    waived = delivery.waived(cfg)
    budget = int(rule.get("reviews_per_pass", 2))
    # Reviews run side by side, each in its own gate clone; ready and merge stay one at a time.
    parallel = max(1, int(rule.get("review_parallel", 4)))
    local, slots = asyncio.Queue(), asyncio.Queue()
    for slot in range(parallel):
        local.put_nowait(slot)          # local commits: background reviews that outlive this pass
        slots.put_nowait(parallel + slot)  # PR-stage reviews in this pass, on their own clones
    listed = await asyncio.to_thread(api, remote, "pulls?state=open&per_page=100&base=" + quote(feature, safe=""))
    require(len(listed) < MAX_ITEMS, "Too many open PRs to read in one page.")
    budget = await publication.requests(cfg, listed, budget, reviewer, paid, budget_left, api, paused, local,
                                        wait=not background)
    left, merged, act = [budget], [], asyncio.Lock()

    async def one(item):
        number = item["number"]
        try:
            # GitHub calls block; run them off the event loop so background reviews and other PRs keep moving.
            call = asyncio.to_thread
            pr = await call(api, remote, f"pulls/{number}")
            files, votes, runs, status = await asyncio.gather(
                call(api, remote, f"pulls/{number}/files?per_page=100"),
                call(api, remote, f"pulls/{number}/reviews?per_page=100"),
                call(api, remote, f"commits/{pr['head']['sha']}/check-runs?per_page=100"),
                call(api, remote, f"commits/{pr['head']['sha']}/status?per_page=100"))
            ci = shadow.pr_ci.summary(runs, status)
            branch, head = pr["head"]["ref"], pr["head"]["sha"]
            pinned = bindings.get(number) == branch
            allowed = branches + [branch] if pinned else branches
            if (number in bindings and not pinned) or branch in {f"gw/pr-{n}" for n in bindings}:
                allowed = []
            args = dict(policy=policy, watch=watch, feature=feature, protected=protected,
                        branches=allowed, waived=waived)
            managed = (pr["base"]["ref"] == feature and pr["state"] == "open" and
                       (pr["head"].get("repo") or {}).get("id") == pr["base"]["repo"]["id"] and
                       (any(fnmatch.fnmatchcase(branch, pattern) for pattern in allowed)
                        or number in rule.get("audit_only", [])))
            rows = publication.history(cfg, branch, number) if managed else []
            local = verified_local(rows, branch, head)
            # delivery.pr_review "new_commits": a PR whose head is the exact commit local review passed
            # needs no second review of the same diff; CI on the PR remains the gate's new evidence.
            again = str(rule.get("pr_review") or "always") != "new_commits"
            settled = bool(rows) and qa.accepted(rows[-1])  # yellow accepted as follow-ups: no second review
            receipt = rows[-1] if local and (qa.approved(rows, branch, head, "PR") or (
                (not again or settled) and qa.approved(rows, branch, head, "Local"))) else {}
            if settled and receipt:
                receipt = dict(receipt, verdict="clean", yellow=[], blue=receipt["blue"] + receipt["yellow"])
            decision = assess(pr, files, ci, votes, receipt, **args)
            if (not local or (rows[-1]["verdict"] == "changes" and not settled)
                    or number in rule.get("audit_only", [])):
                decision["action"] = "hold"
                decision["blocks"].append(review_status(rows, branch, head))
            job = PR_JOBS.get(number)
            if job is not None and not job.done():
                decision["action"] = "hold"
                decision["blocks"].append("PR review running")
            elif decision["action"] == "review" and background and left[0] > 0 and not paused(cfg):
                # Review in the background on a free PR clone; a later pass reads the receipt and merges.
                # The pass never waits on a review, so merges and new local reviews keep flowing.
                taken = {j["slot"] for j in PR_JOBS.values() if not j.done()}
                free = [n for n in range(parallel, 2 * parallel) if n not in taken]
                decision["action"] = "hold"
                if free:
                    left[0] -= 1
                    task = asyncio.ensure_future(review_pr(cfg, rule, remote, feature, pr, runs, reviewer, paid,
                                                           budget_left, api, slot=free[0]))
                    PR_JOBS[number] = publication.Job(task, free[0])
                    decision["blocks"].append("PR review started")
                else:
                    decision["blocks"].append("Waiting for a free PR reviewer")
            elif decision["action"] == "review" and left[0] > 0 and not paused(cfg):
                left[0] -= 1
                slot = await slots.get()
                try:
                    await review_pr(cfg, rule, remote, feature, pr, runs, reviewer, paid, budget_left, api, slot=slot)
                finally:
                    slots.put_nowait(slot)
                pr = api(remote, f"pulls/{number}")
                require(pr["head"]["sha"] == head and pr["head"]["ref"] == branch, "PR moved during review.")
                rows = publication.history(cfg, branch, number)
                receipt = rows[-1] if qa.approved(rows, branch, head, "PR") else {}
                decision = assess(pr, files, ci, votes, receipt, **args)
                if not receipt:
                    decision["action"] = "hold"
                    decision["blocks"].append(review_status(rows, branch, head))
            if managed and not paused(cfg):
                await call(qa.sync, api, remote, number, qa.render(rows, head, ci, review_status(rows, branch, head)))
            async with act:
                if decision["action"] == "ready" and not paused(cfg):
                    await call(ready, remote, feature, decision, api, mark)
                    decision["action"] = "marked_ready"
                    notify(f"PR gate marked #{number} ready after a clean review. It merges once CI is green.")
                if decision["action"] == "merge" and not paused(cfg):
                    done = await call(merge, cfg, remote, feature, decision, api)
                    merged.append(done)
                    decision["action"] = "merged"
                    notify(f"PR gate merged #{number} ({decision['risk']}) into {feature} as {done['merged'][:12]}.")
                    await call(close_ticket, cfg, pr, notify)
                    await call(mark_done, cfg, number, (pr.get("head") or {}).get("ref") or "")
        except ship.Stop as exc:
            decision = dict(number=number, action="hold", blocks=[str(exc)])
        except (OSError, subprocess.SubprocessError, KeyError, ValueError, TypeError) as exc:
            decision = dict(number=number, action="hold", blocks=[f"could not read or merge ({why(exc)})"])
        return decision

    decisions = [] if paused(cfg) else list(await asyncio.gather(
        *(one(item) for item in sorted(listed, key=lambda p: p["number"]))))
    result = dict(at=gwstack.now(), repository=remote, feature=feature, merged=merged, decisions=decisions)
    delivery_save(state(cfg) / "last-pass.json", result)
    return result


async def watch(cfg: dict, *, minutes: float | None = None, stop: asyncio.Event | None = None, **hooks) -> None:
    """Run passes until stopped. Errors hold one pass, never the build."""
    stop = stop or asyncio.Event()
    delay = 60 * float(minutes if minutes is not None else (cfg["delivery"].get("poll_minutes") or cfg["poll_minutes"]))
    while not stop.is_set():
        try:
            result = await run_pass(cfg, background=True, **hooks)
            acts = {}
            for d in result["decisions"]:
                acts[d.get("action", "hold")] = acts.get(d.get("action", "hold"), 0) + 1
            print(f"{result['at']} pass: " + (", ".join(f"{n} {a}" for a, n in sorted(acts.items())) or "no open PRs")
                  + "".join(f"; #{d['number']} held: {d['blocks'][0][:160]}" for d in result["decisions"] if d.get("blocks")),
                  flush=True)
        except ship.Stop as exc:
            print(f"{gwstack.now()} pass held: {exc}", flush=True)
            delivery_save(state(cfg) / "last-pass.json", dict(at=gwstack.now(), held=str(exc)))
        except (OSError, subprocess.SubprocessError, KeyError, ValueError, TypeError) as exc:
            print(f"{gwstack.now()} pass held: {why(exc)}", flush=True)
            delivery_save(state(cfg) / "last-pass.json", dict(at=gwstack.now(), held=why(exc)))
        busy = (publication.busy() or any(not j.done() for j in PR_JOBS.values())
                or any(qa.inbox(cfg["repo"]).glob("*.json")))
        try:
            # While reviews run or commits wait, look again every minute so a free reviewer starts the next one.
            await asyncio.wait_for(stop.wait(), timeout=min(delay, 60) if busy else delay)
        except asyncio.TimeoutError:
            pass
