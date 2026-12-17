"""Operator-only Notes export trial. No worker grants, credential forwarding or Linear writes."""
import argparse
from hashlib import sha256
import json
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "runner"), str(ROOT / "scripts")]
import gwstack_delivery as delivery
from gwstack_delivery import require, shadow

REMOTE = "brian-erlangga-gorillaworks/engine-dryrun-notes"
FEATURE = "feature/notes"
JOB = "notes-verification"
WORKFLOW = "notes-ci.yml"
YML = ".github/workflows/" + WORKFLOW
CLIENT = {"client-checks/notes.cjs", "client-checks/retries.test.cjs", "notes.html"}
DEPS = {"package-lock.json", "package.json"}
SERVICE = {"server.mjs", "test/notes.test.mjs", "test/search-smoke.test.cjs", "test/mutations.test.cjs",
           "test/recovery.test.cjs", "support/loopback.cjs", "verify/search.cjs"}
CONFIG = {"branch": {"feature": FEATURE}, "commands": {"e2e": "node verify/search.cjs search"},
          "_test_drivers": ["client-checks/notes.cjs"],
          "ci": {"required_workflows": [{"workflow": WORKFLOW, "freshness": "ready", "jobs": [JOB]}]}}
POLICY = dict(shadow.review.DEFAULTS, feature=FEATURE, organization=REMOTE.split("/")[0], never_into=shadow.PROTECTED)
TITLES = {"client": "Build the Notes search and editing client against the API contract",
          "integration": "Connect the Notes API and verify the complete browser journey"}


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(data):
    return sha256(data).hexdigest()


def validate_reviews(rows, head, base):
    require(len(rows) >= 2 and len({x["reviewer"] for x in rows[-2:] if x["reviewer"]}) == 2
            and all(x["head"] == head and x["base"] == base and x["risk"] == "low"
                    and x["verdict"] == "clean" and x["counts"] == [0, 0, 0] and x["evidence"].strip()
                    for x in rows[-2:]), "Need two independent clean reviews at this exact head and base.")


def api(path, *args):
    return delivery.api(REMOTE, path, *args)


def protect():
    checks = api("branches/" + quote(FEATURE, safe="") + "/protection/required_status_checks")
    require(checks["strict"] is True and {"context": JOB, "app_id": 15368} in checks["checks"],
            "Expected strict GitHub Actions protection is missing.")


def evidence(folder, unit, git):
    approval = load(folder / (unit + "-review.json"))
    base, head = approval["base"], approval["head"]
    require(all(shadow.SHA.fullmatch(s) for s in (head, base)) and git("rev-parse", "HEAD") == head
            and git("rev-list", "-1", "--parents", head) == head + " " + base
            and not git("status", "--porcelain"), "Expected a clean single-commit candidate.")
    validate_reviews(approval["rounds"], head, base)
    hashes = load(folder / "source.json")["files"]
    for name in ("terminal.json", "snapshot/revision.json", "campaign-evidence.json"):
        require(digest((folder / name).read_bytes()) == hashes[name], "Source evidence changed.")
    source = load(folder / "snapshot/revision.json")
    qa = load(folder / "terminal.json")
    sweep = load(folder / "campaign-evidence.json")[-1]
    require(qa["head"] == source["head"] == sweep["head"] and qa["verified"] is True
            and qa["phase"] == "ready" and not qa["dirty"] and not qa["uncertain"]
            and sweep["hashVerified"] and sweep["priorRunsVerified"] and sweep["complete"] and sweep["open"] == 0
            and any(r["state"] == "qa-ready" and r["head"] == source["head"] and r["run"] == qa["tracker"]["run"]
                    for r in qa["receipts"]), "Unverified source export.")
    expected = CLIENT if unit == "client" else SERVICE
    files = set(git("diff", "--name-only", "--no-renames", base, head).splitlines())
    tree = DEPS | CLIENT | expected
    # The worker receipt applies only to the original files. Local follow-up
    # changes must explicitly declare old and new digests and rerun the suite.
    fixes = approval.get("corrections", {})
    require(set(fixes) <= expected and all(
        patch["from"] == source["hashes"][path] and patch["reason"].strip()
        and patch["to"] != patch["from"] for path, patch in fixes.items()), "Invalid correction manifest.")
    require(files == expected and set(git("ls-tree", "-r", "--name-only", head).splitlines())
            == tree | {YML, "README.md"} and git("rev-parse", base + ":README.md") == git("rev-parse", "main:README.md"),
            "Unexpected public contents.")
    repo = folder / "delivery-checkout"
    for path in tree | {YML}:
        want = digest(Path(__file__).with_name(WORKFLOW).read_bytes()) if path == YML else source["hashes"][path]
        if path in fixes:
            want = fixes[path]["to"]
        blob = subprocess.check_output(["git", "-C", repo, "show", head + ":" + path])
        require(git("ls-tree", head, path).startswith("100644 blob ") and digest(blob) == want,
                "Blob outside verified source: " + path)
    lines = shadow.gwstack.counted_lines(git("diff", "--no-renames", "--numstat", base, head), CONFIG)[0]
    require(not shadow.review.risk_reasons(files, lines, POLICY), "Needs separate risk review.")
    return SimpleNamespace(head=head, base_head=base, topic="codex/notes-" + unit, unit=unit,
                           files=files, lines=lines, tree=git("rev-parse", head + "^{tree}"),
                           inputs=digest(json.dumps(approval, sort_keys=True).encode()), cases=approval["cases"],
                           previous=approval.get("previous"), history=approval.get("history", []))


def release_probe(source, old, new, batch):
    """Keep the frozen comparison intact and pin a separate release copy."""
    require(len(old) == 64 and len(new) == 64 and source.count(old.encode("ascii")) == 1
            and source.count(b"../../checks/browser-batch.mjs") == 1, "Probe source changed.")
    return source.replace(old.encode("ascii"), new.encode("ascii")).replace(
        b"../../checks/browser-batch.mjs", batch.resolve().as_uri().encode("utf-8"))


def local_checks(repo, unit, save):
    head = shadow.git(repo, "rev-parse", "HEAD")
    commands = [["node", "--test", "client-checks/notes.cjs", "client-checks/retries.test.cjs"]]
    if unit == "integration":
        commands = [["node", "--test"], ["node", "verify/search.cjs", "search"],
                    ["node", str(ROOT / "evals/checks/notes_search.mjs"), "."],
                    *[["node", "verify/search.cjs", m] for m in ("search", "mutations", "recovery", "layout")],
                    ["node", "--test", "client-checks/notes.cjs"]]
    for i, command in enumerate(commands):
        result = subprocess.run(command, cwd=repo, timeout=240, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        (repo.parent / f"{head}-{i}.log").write_bytes(result.stdout)
        output = result.stdout.decode("utf-8", errors="replace")
        if command[1] == "--test":
            require(all(f"# {key} 0" in output for key in ("fail", "skipped", "cancelled"))
                    and "# pass 0" not in output and "# pass " in output, "Incomplete local suite.")
        if command[1] == "verify/search.cjs":
            require(all(f"{command[2]} {width} passed" in output for width in (390, 1440)),
                    "Missing browser viewport.")
        require(result.returncode == 0 and shadow.git(repo, "rev-parse", "HEAD") == head
                and not shadow.git(repo, "status", "--porcelain"), "Local check failed or checkout changed.")
        save("local_pass", command=command, log_sha256=digest(result.stdout))
    if unit == "integration":
        original = load(repo.parent / "snapshot/revision.json")["hashes"]["server.mjs"]
        pinned = digest((repo / "server.mjs").read_bytes())
        probe = repo.parent / (head + "-probe.cjs")
        probe.write_bytes(release_probe(Path(__file__).with_name("probe.cjs").read_bytes(), original,
                                        pinned, ROOT / "evals/checks/browser-batch.mjs"))
        controls = subprocess.check_output(["node", probe, repo, "1"], cwd=repo, timeout=240)
        cases = json.loads(controls)["cases"]
        require(len(cases) == 36 and len({x["id"] for x in cases if x["passed"] is True}) == 36
                and shadow.git(repo, "rev-parse", "HEAD") == head, "Incomplete release controls.")
        (repo.parent / (head + "-controls.json")).write_bytes(controls)
        save("controls_verified", log_sha256=digest(controls))
    save("local_verified", checks=len(commands))


def update_allowed(pr, a):
    old = a.previous
    return bool(old and shadow.SHA.fullmatch(old["head"]) and pr["number"] == old["pr"]
                and pr["state"] == "open" and pr["head"]["ref"] == a.topic and pr["head"]["sha"] == old["head"]
                and pr["base"]["sha"] in (a.base_head, old["base"]) and pr["base"]["ref"] == FEATURE
                and all(pr[k]["repo"]["full_name"] == REMOTE for k in ("base", "head"))
                and pr["title"] == TITLES[a.unit] and not pr["requested_reviewers"] and not pr["requested_teams"])


def publish(repo, a, save):
    delivery.check_ref(REMOTE, FEATURE, a.base_head)
    require(a.cases > 0, "No local checks.")
    owner = REMOTE.split("/")[0]
    path = "pulls?state=all&per_page=100&head=" + quote(owner + ":" + a.topic, safe="")
    prior = api(path)
    require(len(prior) <= 1, "Ambiguous previous publication.")
    refs = api("git/matching-refs/heads/" + a.topic)
    updating = bool(prior and update_allowed(prior[0], a))
    if updating:
        # GitHub can retain the old merge base on a behind PR. The live feature
        # ref must still match the newly reviewed base and contain the old base.
        require(shadow.SHA.fullmatch(a.previous["base"]) and
                shadow.git(repo, "merge-base", a.base_head, a.previous["base"]) == a.previous["base"],
                "Unexpected base rollover.")
        delivery.check_ref(REMOTE, a.topic, a.previous["head"])
        require(api(f"pulls/{a.previous['pr']}/reviews?per_page=100") == [], "Reconcile remote reviews before updating.")
    if updating or (not prior and not refs and not a.previous):
        save("publishing")
        lease = a.previous["head"] if updating else ""
        subprocess.run(["git", "-C", repo, "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential",
                        "push", "--force-with-lease=refs/heads/" + a.topic + ":" + lease, "https://github.com/" + REMOTE + ".git",
                        a.head + ":refs/heads/" + a.topic], check=True, timeout=60,
                       env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1"))
    delivery.check_ref(REMOTE, a.topic, a.head)
    delivery.check_ref(REMOTE, FEATURE, a.base_head)
    prior = api(path)
    if a.previous:
        require(len(prior) == 1 and prior[0]["number"] == a.previous["pr"], "Original PR missing.")
    if not prior:
        body = ("Standalone browser contract with simulated responses. Integration follows separately."
                if a.unit == "client" else "Server and browser acceptance at 390 and 1440 pixels including lost replies, retries and exact deletion.")
        body += (f"\n\nTwo independent local reviews of `{a.head}` against `{a.base_head}`. "
                 f"Both reported zero blockers, required changes or suggestions. {a.cases} local checks passed.")
        if a.history:
            body += "\n\nEarlier local review\n" + "\n".join("- " + row for row in a.history)
        save("creating_draft")
        prior = [api("pulls", "POST", dict(head=a.topic, base=FEATURE, draft=True, title=TITLES[a.unit], body=body))]
    require(len(prior) == 1 and prior[0]["head"]["ref"] == a.topic, "Ambiguous publication.")
    a.pr = prior[0]["number"]
    pr = delivery.current_pr(REMOTE, FEATURE, a)
    require(pr["head"]["ref"] == a.topic and pr["title"] == TITLES[a.unit], "Unexpected existing PR.")
    if a.previous and a.head not in pr["body"]:
        note = (f"\n\nAfter CI setup changed, the same client changes were verified at `{a.head}` "
                f"against `{a.base_head}`. Two independent reviews clean. {a.cases} checks passed.")
        api(f"pulls/{a.pr}", "PATCH", {"body": pr["body"] + note})
    if pr["draft"]:
        save("ready_requested", pr=a.pr)
        subprocess.run(["gh", "pr", "ready", str(a.pr), "--repo", REMOTE], check=True, timeout=45)
    pr = delivery.current_pr(REMOTE, FEATURE, a)
    require(not pr["draft"], "Ready transition unconfirmed.")
    save("ready", pr=a.pr, url=pr["html_url"])
    return a.pr


def confirm_steps(unit, record):
    """A successful job alone does not show which conditional steps ran."""
    workflow = record[WORKFLOW]
    job = api(f"actions/jobs/{workflow['jobs'][JOB]}")
    require(job["run_id"] == workflow["id"] and job["run_attempt"] == workflow["attempt"]
            and job["conclusion"] == "success" and job["name"] == JOB, "Job changed.")
    required = ["Install Chromium", "Client contracts and recovery"]
    if unit == "integration":
        required.extend(["Server and integrated regressions", "Integrated browser acceptance"])
    for name in required:
        require([step["conclusion"] for step in job["steps"] if step["name"] == name] == ["success"],
                "Missing or skipped application check: " + name)


def gate(repo, a, save, merge):
    snap = shadow.github(repo, FEATURE, "", operator_config=CONFIG)
    require(snap["repository"] == REMOTE and snap["head"] == a.base_head and len(snap["prs"]) == 1,
            "Feature branch or PR inventory changed.")
    pr = snap["prs"][0]
    require(pr["number"] == a.pr and pr["branch"] == a.topic and pr["head_sha"] == a.head
            and pr["lines"] == a.lines and set(pr["files"]) == a.files, "PR differs from reviewed export.")
    proof = dict(approved=True, head=a.head, branch=a.topic, base_head=a.base_head,
                 risk="low", inputs=a.inputs, cases=a.cases)
    decision = shadow.assess_pr(pr, dict(POLICY, published=a.base_head), [], set(), proof)
    save("gate", pr=a.pr, decision=decision, evidence=pr["ci_evidence"])
    if not merge:
        return
    require(decision["action"] == "would_merge" and decision["risk"] == "low", "Merge held.")
    confirm_steps(a.unit, pr["ci_evidence"]["workflow_runs"])
    protect()
    a.action = "merge"
    save("merging", pr=a.pr)
    result = delivery.route(REMOTE, FEATURE, a, pr, CONFIG)
    save("merged", pr=a.pr, **result)
    return result["merged"]


def wait_for_ci(event, head, watch, attempts=75):
    """Poll only reads. A timeout or terminal failure never causes a redispatch."""
    for index in range(attempts):
        watch()
        runs = shadow.pr_ci.pages(api, f"actions/runs?event={event}&head_sha={head}", "workflow_runs")
        matches = [row for row in runs if row["path"] == YML and row["head_sha"] == head
                   and row["event"] == event and row["repository"]["full_name"] == REMOTE
                   and (event != "pull_request" or " false " in row["display_title"])]
        if matches:
            latest = max(matches, key=lambda row: (row["created_at"], row["id"]))
            if latest["status"] == "completed":
                require(latest["conclusion"] == "success", "Hosted CI failed. Return to local review.")
                return
        if index < attempts - 1:
            time.sleep(15)
    raise TimeoutError("No finished CI. Inspect the existing PR or landed run.")


def landed(a, save):
    pr = api(f"pulls/{a.pr}")
    require(pr["merged"] is True and pr["base"]["ref"] == FEATURE and pr["head"]["sha"] == a.head
            and pr["head"]["ref"] == a.topic and pr["head"]["repo"]["id"] == pr["base"]["repo"]["id"],
            "No matching merged pull request.")
    head = pr["merge_commit_sha"]
    delivery.check_ref(REMOTE, FEATURE, head)
    commit = api(f"commits/{head}")
    require(commit["sha"] == head and [p["sha"] for p in commit["parents"]] == [a.base_head]
            and commit["commit"]["tree"]["sha"] == a.tree, "Landed contents or parent changed.")
    record = shadow.pr_ci.landed_ci(REMOTE, FEATURE, head, CONFIG, api)
    confirm_steps(a.unit, record)
    delivery.check_ref(REMOTE, FEATURE, head)
    save("verified", pr=a.pr, merged=head, tree=a.tree, evidence=record)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("unit", choices=TITLES)
    p.add_argument("action", choices=["check", "preview", "publish", "gate", "merge", "landed", "deliver"])
    p.add_argument("--apply", action="store_true")
    options = p.parse_args()
    folder = options.folder.resolve()
    repo = folder / "delivery-checkout"
    require(shadow.origin(repo) == REMOTE, "Wrong export repository.")
    if options.action == "check":
        head = shadow.git(repo, "rev-parse", "HEAD")
        require(not shadow.git(repo, "status", "--porcelain"), "Dirty checkout.")
        log = folder / (head + "-checks.jsonl")

        def record(event, **details):
            with log.open("a", encoding="utf-8") as f:
                f.write(json.dumps(dict(head=head, event=event, **details)) + "\n")
            print(event, details, flush=True)

        return local_checks(repo, options.unit, record)
    a = evidence(folder, options.unit, lambda *args: shadow.git(repo, *args))
    journal = folder / (a.unit + "-delivery.jsonl")

    def save(event, **details):
        row = dict(at=datetime.now(timezone.utc).isoformat(), event=event, base=a.base_head,
                   head=a.head, inputs=a.inputs, **details)
        print(json.dumps(row), flush=True)
        with journal.open("a", encoding="utf-8") as file:
            file.write(json.dumps(row) + "\n")

    if options.action == "preview":
        return save("preview", lines=a.lines, paths=sorted(a.files))
    protect()
    require(options.apply or options.action in ("gate", "landed"), "Writes require --apply.")
    if options.action in ("publish", "deliver", "merge"):
        checks = [json.loads(x) for x in (folder / (a.head + "-checks.jsonl")).read_text().splitlines()]
        count = 8 if options.unit == "integration" else 1
        if options.unit == "integration":
            require(len(checks) >= 2 and checks[-2] == dict(head=a.head, event="controls_verified",
                    log_sha256=digest((folder / (a.head + "-controls.json")).read_bytes())),
                    "Missing corrected export controls.")
            checks.pop(-2)
        require(checks[-1] == dict(head=a.head, event="local_verified", checks=count) and len(checks) > count
                and all(x["event"] == "local_pass" and x["head"] == a.head and x["log_sha256"] ==
                        digest((folder / f"{a.head}-{i}.log").read_bytes())
                        for i, x in enumerate(checks[-count-1:-1])), "Missing local checks on this candidate.")
        def watch():
            require(not (folder / "pause").exists() and shadow.git(repo, "rev-parse", "HEAD") == a.head
                    and not shadow.git(repo, "status", "--porcelain")
                    and digest(json.dumps(load(folder / (a.unit + "-review.json")), sort_keys=True).encode()) == a.inputs,
                    "Paused or reviewed candidate changed.")

        watch()
        if options.action != "merge":
            publish(repo, a, save)
            if options.action == "publish":
                return
            wait_for_ci("pull_request", a.head, watch)
            watch()
            merged = gate(repo, a, save, True)
            wait_for_ci("push", merged, watch)
            return landed(a, save)
    rows = [json.loads(x) for x in journal.read_text().splitlines()]
    ready = [x for x in rows if x["event"] == "ready" and x["head"] == a.head and x["inputs"] == a.inputs]
    require(len({x["pr"] for x in ready}) == 1, "Missing or ambiguous publication receipt.")
    a.pr = ready[-1]["pr"]
    if options.action == "landed":
        return landed(a, save)
    return gate(repo, a, save, options.action == "merge")


if __name__ == "__main__":
    main()
