"""Opt-in delivery. Only live reads can authorize an action. No model runs here."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
from urllib.parse import quote

import gwstack
import gwstack_context as intent
import gwstack_shadow as shadow
import gwstack_ship as ship
import gwstack_ownership as owners


def require(ok, reason):
    if not ok:
        raise ship.Stop(reason)


def arguments(sub):
    verify = sub.add_parser("verify-pr")
    verify.add_argument("--checkout", required=True)
    verify.add_argument("--pr", type=int, required=True)
    deliver = sub.add_parser("deliver")
    deliver.add_argument("--action", required=True, choices=["push", "draft", "request-review", "review-summary", "merge", "move"])
    deliver.add_argument("--summary-digest", help="Exact reviewed preview required for a PR summary write")
    deliver.add_argument("--pr", type=int)
    deliver.add_argument("--ready-event", type=int, help="expected GitHub Ready or reopen event ID (0 for opened ready)")
    deliver.add_argument("--ticket")
    deliver.add_argument("--to", choices=["In Progress", "In Review", "Done"])
    deliver.add_argument("--apply", action="store_true")
    auto = sub.add_parser("autodeliver", help="select one verified push, feature merge or approved completion")
    auto.add_argument("--apply", action="store_true", help="requires explicit autonomous delivery permission")
    for command in (verify, deliver):
        command.add_argument("--head", required=True)
        command.add_argument("--base-head", required=True)


def context(cfg, args):
    repo = Path(cfg["repo"]).resolve()
    require(cfg["provider"] == "codex", "Use the Codex runner for this command.")
    require(not Path(cfg["state_dir"]).resolve().is_relative_to(repo)
            and not Path(args.config).resolve().is_relative_to(repo), "Use external config and state.")
    project = gwstack.load_config(str(repo))
    require(gwstack.load_status(str(repo)).get("run", {}).get("state") not in ("paused", "stopped"),
            "Feature paused or stopped.")
    feature, local = ship.feature(cfg)
    owners.clear(repo)
    require(project["branch"]["feature"] == feature and feature
            and not shadow._protected(feature, {"never_into": shadow.PROTECTED}),
            "Use the configured feature checkout.")
    ship.pin(cfg, feature, local)
    intent.fingerprint(repo)
    remote = shadow.origin(repo)
    if args.cmd in ("deliver", "autodeliver"):
        rule = cfg.get("delivery") or {}
        require(rule.get("repository") == remote and rule.get("feature") == feature,
                "Pin delivery.repository and delivery.feature in the external config.")
        if args.apply:
            require(rule.get("enabled") is True and isinstance(rule.get("allow"), list), "Delivery is disabled.")
            if args.cmd == "autodeliver":
                require(rule.get("autonomous") is True and (any(a in rule["allow"] for a in ("merge", "push"))
                        or ("move" in rule["allow"] and rule.get("linear_completion"))),
                        "Autonomous delivery needs an explicit permitted action.")
    return project, remote, feature, local


def scope(cfg, args):
    require(shadow.SHA.fullmatch(args.head) and shadow.SHA.fullmatch(args.base_head), "Supply full commit IDs.")
    project, remote, feature, local = context(cfg, args)
    if args.cmd in ("deliver", "autodeliver") and args.apply:
        require(args.action in cfg["delivery"]["allow"], "This delivery action is disabled.")
        if args.cmd == "deliver" and args.action in ("merge", "request-review"):
            require(getattr(args, "ready_event", None) is not None,
                    "Preview the PR first and supply --ready-event from its CI evidence.")
    if args.cmd == "verify-pr" or args.action not in ("push", "draft"):
        require(local == args.base_head, "Use a clean feature checkout at the published commit.")
    else:
        require(local == args.head and args.head != args.base_head, "Local candidate moved or already published.")
    if args.pr is not None:
        require(args.pr > 0, "Expected a positive PR number.")
    if getattr(args, "ready_event", None) is not None:
        require(args.action in ("merge", "request-review") and args.ready_event >= 0, "Invalid Ready event pin.")
    return project, remote, feature


def api(remote, path, method="GET", data=None):
    args = ["gh", "api", "--hostname", "github.com", "--method", method, f"repos/{remote}/{path}"]
    if data is not None:
        args += ["--input", "-"]
    result = subprocess.run(args, input=json.dumps(data) if data is not None else "", capture_output=True,
                            text=True, encoding="utf-8", check=True, timeout=45,
                            env=dict(os.environ, GH_PROMPT_DISABLED="1"))
    return json.loads(result.stdout)


def check_ref(remote, branch, expected):
    ref = api(remote, "git/ref/heads/" + quote(branch, safe="/"))
    require(ref["ref"] == "refs/heads/" + branch and ref["object"]["sha"] == expected,
            "Remote branch moved. Repeat verification.")


def current_pr(remote, feature, args):
    p = api(remote, f"pulls/{args.pr}")
    require(p["number"] == args.pr and p["state"] == "open" and p["base"]["ref"] == feature
            and p["base"]["sha"] == args.base_head and p["head"]["sha"] == args.head
            and p["head"]["repo"]["id"] == p["base"]["repo"]["id"] and p["head"]["ref"] != feature,
            "PR scope, head or base changed. Verify the current revision.")
    check_ref(remote, feature, args.base_head)
    return p


def topic_config(cfg, args, remote, feature):
    topic = Path(args.checkout).resolve()
    require(topic != Path(cfg["repo"]).resolve() and shadow.origin(topic) == remote
            and not Path(cfg["state_dir"]).resolve().is_relative_to(topic)
            and not Path(args.config).resolve().is_relative_to(topic), "Use a separate trusted PR checkout.")
    pr = current_pr(remote, feature, args)
    branch = pr["head"]["ref"]
    rules = shadow.review.review_config(cfg["repo"])
    rules["never_into"].extend([*shadow.PROTECTED, *cfg["protected_branches"]])
    require(not any(shadow._protected(b, rules) for b in (branch, feature)), "Protected branch.")
    scoped = dict(cfg, repo=str(topic), _pr_pin=(feature, branch, args.head), _pr_base=args.base_head)
    ship.pin(scoped, branch, args.head)
    require(shadow.git(topic, "merge-base", args.base_head, args.head) == args.base_head
            and args.head != args.base_head, "Update the PR to include the exact feature base before verification.")
    require(not shadow.git(topic, "diff", "--name-only", args.base_head, args.head, "--", ".engine/config.yaml"),
            "Review engine policy changes separately.")
    return scoped, branch


ISSUE_QUERY = """query($id: String!) {
 issue(id: $id) {
  id identifier updatedAt archivedAt project { id } state { name }
  team { key states(first:100) { nodes { id name } pageInfo { hasNextPage } } }
  labels(first:100) { nodes { name } pageInfo { hasNextPage } }
  children(first:1) { nodes { id } }
 }
}"""
MOVE = """mutation($id: String!, $state: String!) {
 issueUpdate(id: $id, input: {stateId: $state}) { success issue { identifier state { name } } }
}"""


def read_issue(query, key, project_id, team):
    issue = query(ISSUE_QUERY, {"id": key})["issue"]
    require(issue["identifier"] == key and issue["team"]["key"] == team
            and issue["project"]["id"] == project_id and not issue["archivedAt"]
            and not issue["labels"]["pageInfo"]["hasNextPage"]
            and not issue["team"]["states"]["pageInfo"]["hasNextPage"], "Incomplete or unrelated Linear issue.")
    return issue


def owner_flow(rule, key):
    protected = rule.get("flow_issues", [])
    require(isinstance(protected, list) and all(isinstance(k, str) and shadow.ISSUE.fullmatch(k)
                                                for k in protected), "Invalid delivery.flow_issues.")
    return key in protected


def tracker(cfg, args, project, keys, query):
    settings = project.get("linear") or {}
    if not settings.get("project"):
        require(args.action != "move", "No Linear project configured.")
        return None, {}
    require(keys and len(keys) <= 25, "Expected 1 to 25 linked tickets.")
    rule = cfg["delivery"]
    team = settings["team"]
    require(rule.get("linear_project_id") and rule.get("linear_project") == settings["project"]
            and rule.get("linear_team") == team, "Pin the Linear project, ID and team in the delivery config.")
    project_id = rule["linear_project_id"]
    data = dict(project=settings["project"], projectId=project_id, captured_at=gwstack.now(), issues=[])
    records = {}
    for key in sorted(keys):
        require(shadow.ISSUE.fullmatch(key) and key.startswith(team + "-"), "Ticket outside configured team.")
        issue = records[key] = read_issue(query, key, project_id, team)
        labels = [n["name"] for n in issue["labels"]["nodes"]]
        action = getattr(args, "action", None)
        if owner_flow(rule, key):
            # Only a human can accept paired dev evidence or check an existing PR for auto-close.
            if action == "move":
                require(args.to == "In Progress", "Flow review and completion require owner action.")
            elif action != "draft":
                labels.append("blocked")
        if issue["children"]["nodes"]:
            labels.append("blocked")
        data["issues"].append(dict(id=key, projectId=project_id, status=issue["state"]["name"],
                                   labels=labels, parentId=None))
    return data, records


def move(query, issue, target):
    key = issue["identifier"]
    current = read_issue(query, key, issue["project"]["id"], issue["team"]["key"])
    require(issue == current, "Linear changed during delivery.")
    matches = [s["id"] for s in issue["team"]["states"]["nodes"] if s["name"] == target]
    require(len(matches) == 1, "Missing or ambiguous target state.")
    result = query(MOVE, {"id": issue["id"], "state": matches[0]})["issueUpdate"]
    require(result["success"] is True and result["issue"]["identifier"] == key
            and result["issue"]["state"]["name"] == target, "Unconfirmed Linear update.")


def candidate(cfg, args, project, snapshot, query):
    repo, action = cfg["repo"], args.action
    require(snapshot["head"] == args.base_head, "Published feature moved.")
    if action in ("push", "draft"):
        require((cfg.get("delivery") or {}).get("publish_tickets") is not True,
                "Use approved post-verification ticket publication. Direct push and draft are disabled.")
        require(not args.pr and not args.ticket and not args.to, "Unexpected publish options.")
        require(not shadow.git(repo, "diff", "--name-only", args.base_head, args.head, "--", ".engine/config.yaml"),
                "Review delivery policy changes separately.")
        subjects = shadow.git(repo, "log", "--format=%s", f"{args.base_head}..{args.head}")
        keys = set(shadow.tickets(subjects, shadow.links(repo), (project.get("linear") or {}).get("team")))
    elif action == "move":
        require(args.ticket and args.to and not args.pr and args.head == args.base_head, "Pin the published feature and ticket.")
        keys = {args.ticket}
    else:
        require(args.pr and not args.ticket and not args.to, "Select one PR.")
        matches = [pr for pr in snapshot["prs"] if pr["number"] == args.pr and pr["head_sha"] == args.head]
        require(len(matches) == 1, "Missing or stale PR.")
        keys = set(matches[0]["tickets"])
    linear, records = tracker(cfg, args, project, keys, query)
    plan = shadow.build(repo, snapshot, linear, cfg["state_dir"], cfg["protected_branches"],
                        cfg["base_branch"], live=True)
    if action in ("push", "draft"):
        local = plan["local"]
        expected = "would_push" if action == "push" else "would_open_draft_pr"
        require(local["head"] == args.head and local["action"] == expected, "Local QA or publication gate held.")
        require(action != "draft" or len(keys) <= 1, "Split draft changes by ticket.")
        return dict(ticket=next(iter(keys), "") if action == "draft" else "", risk=local["risk"]), None
    if action == "move":
        allowed = any(r["ticket"] == args.ticket and r["action"] == "would_move" and r["target"] == args.to
                      for r in plan["linear"])
        require(allowed, "No verified transition for this issue.")
        return dict(ticket=args.ticket, target=args.to), records[args.ticket]
    decision = next(p for p in plan["prs"] if p["number"] == args.pr)
    expected = "would_merge" if action == "merge" else "would_request_review"
    require(decision["action"] == expected, "PR gate held. Check shadow for evidence, draft, CI or review blockers.")
    evidence = decision.get("ci_evidence")
    require(evidence and evidence.get("workflow_runs") and type(evidence.get("ready_event")) is int
            and (getattr(args, "ready_event", None) is None or args.ready_event == evidence["ready_event"])
            and getattr(args, "selected_ci", evidence) == evidence, "Missing or changed CI or Ready evidence.")
    if decision["risk"] == "risky":
        require(decision["reviewer"] == cfg["delivery"].get("reviewer"), "Pin the independent reviewer in delivery config.")
    return dict(pr=args.pr, reviewer=decision["reviewer"], risk=decision["risk"], reasons=decision["reasons"],
                updated_at=matches[0]["updated_at"], ci_evidence=evidence), None


def publish_ticket(cfg, record, guard, save):
    """Opt-in, per-ticket draft only. Local worker grants never enable GitHub."""
    policy = cfg.get("delivery") or {}
    if policy.get("publish_tickets") is not True:
        return None
    repo, feature, key = cfg["repo"], record["branch"], record["ticket"]
    owners.clear(repo)
    parent, tip = record["base"], record["head"]
    remote = shadow.origin(repo)
    require(not cfg.get("desk") and policy.get("enabled") is True and policy.get("autonomous") is True
            and remote == policy.get("repository") and feature == policy.get("feature")
            and isinstance(policy.get("allow"), list) and "ticket-pr" in policy["allow"]
            and isinstance(policy.get("tickets"), list) and key in policy["tickets"]
            and shadow.ISSUE.fullmatch(key) and shadow.SHA.fullmatch(tip) and shadow.SHA.fullmatch(parent)
            and not Path(cfg["state_dir"]).resolve().is_relative_to(Path(repo).resolve()), "Ticket draft not approved.")
    rounds = record["rounds"]
    require(record.get("status") == "integrated" and record.get("repo") == str(Path(repo).resolve())
            and len(rounds) >= 2 and all(
                row.get("base") == parent and row["head"] == tip and row["verdict"] == "clean"
                and row["risk"] == "low" and row.get("checks")
                and all(f["priority"] == "blue" for f in row["findings"]) for row in rounds[-2:]),
            "Require integration and two clean independent reviews of this exact ticket head and base.")
    branch = "gwstack/" + key.lower() + "-" + hashlib.sha256(feature.encode()).hexdigest()[:12]
    rules = shadow.review.review_config(repo)
    rules["never_into"].extend([*cfg["protected_branches"], *shadow.PROTECTED])
    require(not shadow._protected(branch, rules) and branch != feature and not shadow._protected(feature, rules),
            "Protected destination.")
    folder = Path(cfg["state_dir"])
    identity = hashlib.sha256(json.dumps([remote, feature, key]).encode()).hexdigest()
    receipt = folder / "units" / ("pr-" + identity + ".json")
    prior = json.loads(receipt.read_text(encoding="utf-8")) if receipt.exists() else {}
    proof = json.loads((folder / "qa-delivery.json").read_text(encoding="utf-8"))
    checked = proof["head"]
    require(proof["approved"] is True and proof["risk"] == "low" and proof["branch"] == feature
            and proof["repo"] == record["repo"] and proof.get("cases") and proof.get("inputs")
            and record["ref"] == "refs/gwstack/reviewed/" + tip, "Feature verification required.")

    def preflight():
        import gwstack_proof
        guard()
        gwstack_proof.confirm(cfg, feature, checked, proof["inputs"])
        check_ref(remote, feature, parent)
        require(shadow.origin(repo) == remote and shadow.git(repo, "rev-parse", record["ref"]) == tip
                and shadow.git(repo, "merge-base", parent, tip) == parent
                and shadow.git(repo, "merge-base", record["integrated"], checked) == record["integrated"],
                "Stale ticket candidate.")
        import gwstack_parallel as parallel
        changes = parallel._changes(repo, parent, tip)
        combined = parallel._changes(repo, parent, checked)
        require(changes and all(combined.get(p) == blob for p, blob in changes.items()),
                "Integrated changes differ from reviewed ticket. Repeat review on the corrected candidate.")

    def lookup():
        matches = api(remote, "pulls?state=all&head=" + quote(remote.split("/")[0] + ":" + branch, safe="")
                      + "&base=" + quote(feature, safe=""))
        require(isinstance(matches, list) and len(matches) <= 1, "Ambiguous ticket PR history.")
        if matches:
            pr = matches[0]
            require(pr["state"] == "open" and pr["head"]["ref"] == branch and pr["draft"] is True
                    and pr["base"]["ref"] == feature and pr["base"]["sha"] == parent
                    and pr["head"]["repo"]["id"] == pr["base"]["repo"]["id"], "Ticket PR changed.")
            return pr

    preflight()
    url = shadow.git(repo, "remote", "get-url", "--push", "--all", "origin")
    require(url == shadow.git(repo, "remote", "get-url", "origin"), "Unexpected push destination.")
    pr = lookup()
    old = pr["head"]["sha"] if pr else ""
    if prior:
        require(pr and prior["branch"] == branch and prior["base"] == parent
                and prior["head"] == old and prior.get("pr", pr["number"]) == pr["number"],
                "Unconfirmed or changed PR. Reconcile the previous receipt before retrying.")
    elif pr:
        raise ship.Stop("Existing draft lacks a matching receipt. Reconcile ownership before updating.")
    if old:
        check_ref(remote, branch, old)
        require(old == tip or (prior["status"] == "confirmed"
                and shadow.git(repo, "merge-base", old, tip) == old), "Stale tip or non-fast-forward update.")
    lines = [f"Independent checks for {key} against `{parent}`. Integration checks and CI remain separate."]
    for index, row in enumerate(rounds, 1):
        totals = [sum(f["priority"] == n for f in row["findings"]) for n in ("red", "yellow", "blue")]
        lines.append(f"Round {index} at {row['head']} · 🔴 {totals[0]} · 🟡 {totals[1]} · 🔵 {totals[2]}")
    body = "\n\n".join(lines)
    if old != tip:
        pending = dict(status="unconfirmed", head=tip, base=parent, branch=branch)
        if pr:
            pending["pr"] = pr["number"]
        save(receipt, pending)
        preflight()
        # Pin even the absent case. Never replace another writer's commit.
        dest = "refs/heads/" + branch
        subprocess.run(["git", "-C", repo, "push", "--porcelain", "--no-follow-tags", "--recurse-submodules=no",
                        f"--force-with-lease:{dest}:{old}", url, f"{tip}:{dest}"], check=True, capture_output=True,
                       stdin=subprocess.DEVNULL, timeout=90, env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    preflight()
    check_ref(remote, branch, tip)
    if not pr:
        require(not lookup(), "Draft appeared during publication. Reconcile before retry.")
        pr = api(remote, "pulls", "POST", dict(head=branch, base=feature, draft=True,
                                                title=f"{key} reviewed change", body=body))
    args = argparse.Namespace(pr=pr["number"], head=tip, base_head=parent)
    remote_pr = current_pr(remote, feature, args)
    require(remote_pr["draft"] is True and remote_pr["head"]["ref"] == branch,
            "Verify the draft before retrying.")
    if not old:
        require(remote_pr["body"] == body, "Verify the public draft summary.")
    result = dict(status="confirmed", pr=args.pr, head=tip, base=parent, branch=branch)
    save(receipt, result)
    return result


def publish_verified(cfg, branch, head, guard, save):
    policy = cfg.get("delivery") or {}
    if policy.get("publish_tickets") is not True:
        return
    require(not cfg.get("desk") and cfg.get("provider") == "codex"
            and cfg["codex"].get("ticket_checks") and policy.get("tickets"), "Missing mapped ticket authority.")
    folder = Path(cfg["state_dir"]) / "units"
    rows = [json.loads(p.read_text(encoding="utf-8")) for p in folder.glob("*.json")
            if shadow.SHA.fullmatch(p.stem)]
    for key in policy["tickets"]:
        eligible = [row for row in rows if row["ticket"] == key and row["branch"] == branch
                    and row.get("status") == "integrated" and row.get("repo") == str(Path(cfg["repo"]).resolve())
                    and shadow.git(cfg["repo"], "merge-base", row["integrated"], head) == row["integrated"]]
        require(len(eligible) == 1 and key in cfg["codex"]["ticket_checks"], "Reconcile the integrated change for " + key)
        publish_ticket(cfg, eligible[0], guard, save)


def publish(cfg, args, remote, feature, ticket):
    repo = cfg["repo"]
    draft = args.action == "draft"
    branch = "gwstack/delivery-" + args.head[:16] if draft else feature
    shadow.git(repo, "check-ref-format", "refs/heads/" + branch)
    rules = shadow.review.review_config(repo)
    rules["never_into"].extend([*cfg["protected_branches"], *shadow.PROTECTED])
    require(not shadow._protected(branch, rules) and (not draft or branch != feature), "Protected destination.")
    require(shadow.git(repo, "merge-base", args.head, args.base_head) == args.base_head, "Non-fast-forward push.")
    url = shadow.git(repo, "remote", "get-url", "--push", "--all", "origin")
    require(url == shadow.git(repo, "remote", "get-url", "origin") and shadow.origin(repo) == remote,
            "Unexpected push destination.")
    check_ref(remote, feature, args.base_head)
    ship.pin(cfg, feature, args.head)
    # A single non-forced refspec. Never use a configured mirror or push extra tags.
    subprocess.run(["git", "-C", repo, "push", "--porcelain", "--no-follow-tags", "--recurse-submodules=no",
                    url, f"{args.head}:refs/heads/{branch}"], check=True, capture_output=True,
                   stdin=subprocess.DEVNULL, timeout=90, env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    check_ref(remote, branch, args.head)
    if draft:
        check_ref(remote, feature, args.base_head)
        title = f"{ticket or 'Feature'} changes at {args.head[:12]}"
        if owner_flow(cfg.get("delivery", {}), ticket):
            title = "Part of " + title
        pr = api(remote, "pulls", "POST", dict(head=branch, base=feature, draft=True, title=title))
        require(pr["draft"] is True and pr["head"]["sha"] == args.head and pr["base"]["ref"] == feature,
                "Unconfirmed draft. Inspect the remote before retrying.")
        return {"pr": pr["number"], "branch": branch}
    return {"branch": feature}


def route(remote, feature, args, decision, project=None):
    if args.action == "merge":
        rules = api(remote, "branches/" + quote(feature, safe="") + "/protection/required_status_checks")
        require(rules["strict"] is True and (rules.get("contexts") or rules.get("checks")),
                "Automatic merge needs enforced up-to-date branch checks.")
    pr = current_pr(remote, feature, args)
    if args.action == "merge":
        state, evidence = shadow.pr_ci.evidence(remote, pr, project, lambda path: api(remote, path))
        require(state == "green" and evidence == decision["ci_evidence"],
                "CI or Ready evidence changed. Inspect the latest workflow attempt.")
        pr = current_pr(remote, feature, args)
    require(pr["updated_at"] == decision["updated_at"] and pr["draft"] is False
            and pr["mergeable"] is True and not pr["requested_teams"]
            and not pr["requested_reviewers"], "PR is no longer clear for delivery.")
    if args.action == "merge":
        require(pr["mergeable_state"] == "clean", "GitHub merge policy is not clear.")
        result = api(remote, f"pulls/{args.pr}/merge", "PUT", dict(sha=args.head, merge_method="squash"))
        require(result["merged"] is True, "Merge unconfirmed. Inspect the remote before retrying.")
        require(shadow.SHA.fullmatch(result["sha"]), "Merge returned an invalid commit ID.")
        squash = api(remote, "commits/" + result["sha"])
        require(squash["sha"] == result["sha"] and [p["sha"] for p in squash["parents"]] == [args.base_head],
                "Squash parent differs from verified feature. Inspect the merge before closing the ticket.")
        return {"merged": result["sha"]}
    reviewer = decision["reviewer"]
    result = api(remote, f"pulls/{args.pr}/requested_reviewers", "POST", {"reviewers": [reviewer]})
    require(any(r["login"].casefold() == reviewer for r in result["requested_reviewers"]),
            "Review request unconfirmed.")
    return {"requested": reviewer}


def review_note(cfg, args):
    return Path(cfg["state_dir"]) / "review-rounds" / f"{args.pr}-{args.head}-{args.base_head}.json"


def record_review(cfg, args, remote, feature, verdict, save):
    """The reviewer never gets a publishing tool. A failed review also needs a record."""
    import gwstack_reviewer as qa
    require(qa._valid(verdict, verdict["branch"], args.head), "Incomplete review findings.")
    path = review_note(cfg, args)
    rounds = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    rounds.append(dict(repository=remote, feature=feature, head=args.head, base=args.base_head,
                       pr=args.pr, at=gwstack.now(), report=verdict))
    save(path, rounds)


def review_summary(cfg, args, remote, feature, paused, save):
    import gwstack_reviewer as qa
    require(args.cmd == "deliver" and args.pr, "Select a PR for review-summary.")
    path = review_note(cfg, args)
    require(path.is_file(), "No recorded review for this PR head and base.")
    rounds = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(rounds, list) and rounds, "Missing review rounds.")
    pr = current_pr(remote, feature, args)
    def plain(value):
        # Render model material only as literal text. No mentions, images or embedded HTML.
        return "`" + " ".join(value.split()).replace("`", "'").replace("@", "＠") + "`"
    lines = ["## Independent review", f"Head `{args.head}` · Base `{args.base_head}`",
             "Agent findings only. CI, owner approvals and merge eligibility are separate."]
    for number, row in enumerate(rounds, 1):
        v = row["report"]
        require((row["repository"], row["feature"], row["head"], row["base"], row["pr"]) ==
                (remote, feature, args.head, args.base_head, args.pr)
                and qa._valid(v, pr["head"]["ref"], args.head), "Stale or malformed review.")
        items = v["findings"]
        levels = {"red": "🔴", "yellow": "🟡", "blue": "🔵"}
        totals = [sum(x["priority"] == k for x in items) for k in levels]
        lines += [f"### Round {number} · {v['verdict']} · {v['risk']} risk",
                  "🔴 {} blockers · 🟡 {} required fixes · 🔵 {} nitpicks".format(*totals),
                  plain(v["summary"])]
        lines.extend(f"- {levels[x['priority']]} {plain(x['title'])} — {plain(x['evidence'])}" for x in items)
    body = "\n\n".join(lines)
    require(len(body) <= 60000, "Review log too large. Reconcile before publishing.")
    digest = hashlib.sha256(json.dumps([remote, args.pr, body], ensure_ascii=False).encode()).hexdigest()
    result = dict(action=args.action, repository=remote, pr=args.pr, head=args.head, base_head=args.base_head,
                  body=body, summary_digest=digest)
    receipt = path.with_name(f"comment-{digest}.json")
    if receipt.exists():
        previous = json.loads(receipt.read_text(encoding="utf-8"))
        require(previous.get("status") == "confirmed", "Unconfirmed prior post. Reconcile GitHub first.")
        require(api(remote, f"issues/comments/{previous['id']}")["body"] == body, "Posted summary changed.")
        return dict(result, **previous)
    if not args.apply:
        return dict(result, status="preview")
    require(getattr(args, "summary_digest", None) == digest, "Inspect and approve the exact summary digest.")
    require(scope(cfg, args)[1:] == (remote, feature) and not paused(cfg), "Delivery scope changed.")
    current_pr(remote, feature, args)
    save(receipt, dict(status="unconfirmed", digest=digest))
    posted = api(remote, f"issues/{args.pr}/comments", "POST", {"body": body})
    comment = api(remote, f"issues/comments/{int(posted['id'])}")
    require(comment["body"] == body and comment["html_url"] ==
            f"https://github.com/{remote}/pull/{args.pr}#issuecomment-{posted['id']}", "Verify the posted summary.")
    current_pr(remote, feature, args)
    confirmed = dict(status="confirmed", id=posted["id"], url=comment["html_url"])
    save(receipt, confirmed)
    return dict(result, **confirmed)


def execute(cfg, args, query, paused, save):
    project, remote, feature = scope(cfg, args)
    require(not paused(cfg), "Paused.")
    if args.action == "review-summary":
        return review_summary(cfg, args, remote, feature, paused, save)
    snapshot = shadow.github(cfg["repo"], feature, (project.get("linear") or {}).get("team"))
    decision, issue = candidate(cfg, args, project, snapshot, query)
    if args.cmd == "autodeliver":
        require(args.action in ("merge", "push") and decision.get("risk") == "low",
                "Autonomous delivery requires a current low-risk verdict.")
    result = dict(action=args.action, repository=remote, feature=feature, head=args.head,
                  base_head=args.base_head, **decision)
    if not args.apply:
        return dict(result, status="preview")
    require(not paused(cfg) and scope(cfg, args) == (project, remote, feature), "Delivery scope changed.")
    path = Path(cfg["state_dir"]) / "last-delivery.json"
    save(path, dict(result, at=gwstack.now(), status="unconfirmed"))
    if args.action in ("push", "draft"):
        result.update(publish(cfg, args, remote, feature, decision["ticket"]))
    elif args.action == "move":
        check_ref(remote, feature, args.base_head)
        move(query, issue, args.to)
    else:
        result.update(route(remote, feature, args, decision, project))
    result.update(at=gwstack.now(), status="confirmed")
    save(path, result)
    if args.action == "merge":
        shadow.review.log_outcome(cfg["repo"], "merged", f"#{args.pr}", decision["risk"],
                                  f"Squash {result['merged']} on {feature}", reasons=decision["reasons"])
    return result


def autodeliver(cfg, args, query, paused, save):
    """Choose once from live evidence. Only execute's independent second read can authorize a write."""
    require(args.cmd == "autodeliver" and not paused(cfg), "Paused or invalid delivery command.")
    project, remote, feature, local = context(cfg, args)
    journal = Path(cfg["state_dir"]) / "last-delivery.json"
    if args.apply and journal.exists():
        require(json.loads(journal.read_text(encoding="utf-8")).get("status") == "confirmed",
                "Reconcile the unconfirmed delivery with the remote before another autonomous action.")
    repo = cfg["repo"]
    settings = project.get("linear") or {}
    snapshot = shadow.github(repo, feature, settings.get("team"))
    published = snapshot["head"]
    linear = None
    if settings.get("project"):
        keys = {key for pr in snapshot["prs"] for key in pr["tickets"]}
        if local != published:
            subjects = shadow.git(repo, "log", "--format=%s", f"{published}..{local}")
            keys.update(shadow.tickets(subjects, shadow.links(repo), settings.get("team")))
        if keys:
            linear, _ = tracker(cfg, args, project, keys, query)
    plan = shadow.build(repo, snapshot, linear, cfg["state_dir"], cfg["protected_branches"],
                        cfg["base_branch"], live=True)
    require(plan["local"]["head"] == local, "Checkout moved during selection.")
    decisions = []
    choice = None
    items = sorted(plan["prs"], key=lambda p: p["number"])
    if local != published:
        items.insert(0, plan["local"])
    for item in items:
        pr = item.get("number")
        action = "merge" if pr else "push"
        blocks = list(item["blocks"])
        if pr and local != published:
            blocks.append("sync the feature checkout before merging")
        if args.apply and action not in cfg["delivery"]["allow"]:
            blocks.append(f"{action} disabled")
        eligible = not blocks and item["risk"] == "low" and item["action"] == "would_" + action
        if eligible and choice is None:
            choice = argparse.Namespace(cmd=args.cmd, config=args.config, apply=args.apply,
                                        action=action, pr=pr, ticket=None, to=None,
                                        head=item["head"], base_head=published, selected_ci=item.get("ci_evidence"))
        disposition = "human_review" if item["risk"] == "risky" else "hold"
        decisions.append(dict(pr=pr, head=item["head"], risk=item["risk"], reasons=item["reasons"],
                              action=item["action"] if eligible else disposition, blocks=blocks,
                              shadow_action=item["action"]))
    if choice is None and cfg["delivery"].get("linear_completion") and local == published:
        from gwstack_progress import finish
        result = finish(cfg, args, project, snapshot, plan, query, paused, save)
        if result:
            return dict(result, decisions=decisions)
    if choice is None:
        return dict(status="idle", action="none", repository=remote, feature=feature, decisions=decisions)
    return dict(execute(cfg, choice, query, paused, save), decisions=decisions)
