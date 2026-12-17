"""Serial publication of a verified set of independent ticket commits.

Build and review concurrently. Keep later topics local until the earlier squash
has landed. Only replay byte-identical disjoint edits onto the verified base.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import subprocess
import tempfile

import gwstack_runner as r

require = r.delivery.require
git = r.shadow.git


def projection(cfg, base, integrated, records):
    """Freeze an exact partition. Never silently leave a late feature repair behind."""
    repo = cfg["repo"]
    branch = cfg["delivery"]["feature"]
    bindings = r.delivery.publication_scope(cfg, base)
    full = r.parallel._changes(repo, base, integrated)
    full.pop(".engine/plan.md", None)
    expected, tickets = {}, {}
    for row in records:
        key = r.delivery.reviewed_ticket(cfg, row, bindings)
        tip = row["head"]
        require(key not in tickets and row["branch"] == branch and row["base"] == base
                and row["ref"] == "refs/gwstack/reviewed/" + tip
                and git(repo, "rev-parse", "--verify", row["ref"]) == tip
                and git(repo, "--no-replace-objects", "rev-list", "--parents", "-1", tip).split() == [tip, base]
                and git(repo, "--no-replace-objects", "merge-base", row["integrated"], integrated) == row["integrated"],
                "Reconcile missing or stale ticket ancestry.")
        changes = r.parallel._changes(repo, base, tip)
        touches = bindings[key]["touches"]
        require(changes and not set(expected).intersection(changes)
                and all(not name.startswith(".engine/") and any(
                    name == path or name.startswith(path.rstrip("/") + "/") for path in touches)
                    for name in changes), "Review overlapping or out-of-scope ticket changes.")
        expected.update(changes)
        tickets[key] = dict(record=row, changes=changes)
    require(set(tickets) == set(bindings) and full == expected,
            "Unassigned integrated edits require their own review before any PR.")
    return tickets


def landed_prefix(repo, feature, base, queue, landings, published):
    """Prove each intervening commit is a previously confirmed squash, in order."""
    require(git(repo, "rev-parse", "HEAD") == published
            and git(repo, "branch", "--show-current") == feature
            and list(landings) == list(queue)[:len(landings)], "Reconcile the synchronized landing checkout.")
    parent = base
    for issue, landing in landings.items():
        revision = landing["merged"]
        require(r.shadow.SHA.fullmatch(revision) and landing["base"] == parent
                and git(repo, "--no-replace-objects", "rev-list", "--parents", "-1", revision).split()
                == [revision, parent] and r.parallel._changes(repo, parent, revision) == queue[issue]["changes"],
                "The landed tree differs from its reviewed ticket.")
        parent = revision
    require(parent == published, "The published base moved outside this release.")


def restage(source, landing, feature, published, entry, target, current):
    """Make a *new*, unverified single-parent candidate. No remote and no branch rewrite."""
    current()
    row = entry["record"]
    require(row["branch"] == feature and published != row["base"]
            and git(source, "rev-parse", "--verify", row["ref"]) == row["head"]
            and r.parallel._changes(source, row["base"], row["head"]) == entry["changes"],
            "Original reviewed change moved.")
    r.parallel._clone(landing, feature, published, target)
    patch = subprocess.check_output(["git","--no-replace-objects","-C",source,"diff","--binary",
                                    "--no-ext-diff","--no-textconv","--no-renames",row["base"],row["head"]],
                                    timeout=90)
    subprocess.run(["git","-C",str(target),"apply","--index","-"], input=patch, capture_output=True,
                   check=True, timeout=90, creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    tree = git(target, "write-tree")
    require(r.parallel._changes(target, published, tree) == entry["changes"], "Ticket does not replay exactly.")
    current()
    git(target, "commit", "-qm", "Review " + row["ticket"] + " on the latest verified feature")
    head, parent, actual = git(target, "--no-replace-objects", "show", "-s", "--format=%H %P %T", "HEAD").split()
    require(parent == published and actual == tree and not git(target, "status", "--porcelain")
            and not git(target, "remote"), "Unexpected staged change.")
    current()
    return head


async def fresh_checks(cfg, branch, head, base, guard, *, ticket=None, topic=False):
    """Recheck the actual revision using the host sandbox and native subscription path."""
    minimum = 3 if ticket else 2
    require(not cfg.get("desk") and cfg["provider"] == "codex" and not r.proof.portable_only(cfg)
            and min(r.allowance(cfg, "run"), r.budget_left(cfg)) >= minimum,
            "No authorized verification capacity on the original host.")
    def current():
        guard()
        require(not r.paused(cfg), "Host paused.")
        r.ship.pin(cfg, branch, head)

    current()
    fingerprint = r.proof.plan(cfg["repo"])[2]
    env = r.proof.environment([cfg["linear"]["api_key_env"]])
    env.update(GWSTACK_PHASE="verification", GWSTACK_HEADLESS="1", GWSTACK_LINEAR="off")
    prefix = r.codex.verification_prefix(cfg)
    require(prefix, "Verification sandbox unavailable.")
    def allowed(command):
        current()
        return r.guard_bash(command, cfg["protected_branches"])

    proof = await asyncio.to_thread(r.proof.run, cfg, branch, head, fingerprint,
                                    prefix=prefix, env=env, guard=allowed)
    require(proof["head"] == head and proof["inputs"] == fingerprint
            and "scope" not in proof and proof["checks"], "Incomplete release verification.")
    checks = [item["id"] for item in proof["checks"]]
    if ticket:
        require(set(cfg["codex"]["ticket_checks"][ticket]) <= set(checks), "Missing ticket checks.")
    rounds = []
    # Keep private files out of the reviewer checkout, including during the sweep.
    with tempfile.TemporaryDirectory(prefix="gwstack-verifier-") as folder:
        path = Path(folder) / "product"
        r.parallel._clone(cfg["repo"], branch, head, path)
        clean = dict(cfg, repo=str(path), _pr_base=base, _proof=proof,
                     _host_contract=cfg["repo"], _verified_cases=proof["cases"])
        require(not (path/".engine/golden/files").exists(), "Private inputs cannot enter model context.")
        for phase in (["review","review","sweep"] if ticket else ["review","sweep"]):
            current()
            r.proof.confirm(cfg, branch, head, fingerprint)
            require(r.budget_left(cfg) >= 1, "Subscription or budget unavailable.")
            r.codex.preflight(clean, phase)
            if phase == "review":
                step = await r.paid(clean, 1, lambda: r.codex.review(clean, branch, head, 1))
                verdict = r.ship.result(step, "review", branch, head)
                require(verdict["verdict"] == "clean" and verdict["risk"] == "low"
                        and not verdict.get("patterns") and not verdict["findings"],
                        "Fresh release review needs repair or owner input.")
                rounds.append(dict(head=head, base=base, verdict="clean", risk="low",
                                   checks=checks, findings=[]))
            else:
                step = await r.paid(clean, 1, lambda: r.codex.run_spell(clean, "sweep",
                                    f"Check {branch} at {head}."))
                sweep = r.ship.result(step, "sweep", branch, head)
                require(sweep["outcome"] == "done" and not sweep.get("patterns")
                        and not r.ship.sweep_problem(cfg["repo"], sweep), "Release sweep needs repair.")
            r.ship.pin(clean, branch, head)
    current()
    r.proof.confirm(cfg, branch, head, fingerprint)
    report = dict(verdict, outcome="done", verification=proof)
    if topic:
        return rounds, r.shadow.receipt(cfg["repo"], report)
    return rounds, r.delivery.host_receipt(cfg, report)


def synchronize(cfg, prior, landing, current):
    """Fast-forward only the designated operator checkout, to a confirmed squash."""
    repo, rule = cfg["repo"], cfg["delivery"]
    branch, target = rule["feature"], landing["merged"]
    require(Path(repo).resolve() == Path(rule["landing_repo"]).resolve() and
            r.shadow.origin(repo) == rule["repository"] and not r.paused(cfg)
            and prior == landing["base"] and r.shadow.SHA.fullmatch(target),
            "Pin the clean delivery checkout and squash before synchronizing.")
    r.delivery.check_ref(rule["repository"], branch, target)
    local = git(repo, "rev-parse", "HEAD")
    require(local in (prior, target), "Delivery checkout changed outside this window.")
    r.ship.pin(cfg, branch, local)
    if local == prior:
        current()
        git(repo, "fetch", "--no-tags", "--no-write-fetch-head", "--no-recurse-submodules", "origin",
            "refs/heads/" + branch)
        require(git(repo, "--no-replace-objects", "rev-list", "--parents", "-1", target).split()
                == [target, prior], "Incorrect squash parent.")
        r.delivery.check_ref(rule["repository"], branch, target)
        r.ship.pin(cfg, branch, prior)
        current()
        require(not r.paused(cfg), "Paused before synchronization.")
        git(repo, "merge", "--ff-only", "--no-overwrite-ignore", target)
    r.ship.pin(cfg, branch, target)
    r.delivery.check_ref(rule["repository"], branch, target)
