#!/usr/bin/env python3
"""Check a run's local integration, served proof, and final GitHub PR."""
from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager
import hashlib
import json
import re
import subprocess
import sys
import uuid
from pathlib import Path
from urllib.parse import quote

from engine_config import load_merged, load_yaml, read
from engine_file_size import DEFAULT_IGNORE, DEFAULT_MAX, scan
from engine_merge_check import gh_fetch, human_triggers, pages
from engine_pr_size import local_files, measure


ZERO = "0" * 40
OID = r"[a-f0-9]{40}"
DIGEST = r"[a-f0-9]{64}"
ID = r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}"
LINK = r"https?://[^\s<>]+"
MARKER = "engine-local-integration"
PROOF_ANNOTATION = "engine-local-proof"
ACTIONS_APP_ID = 15368


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def fields(value, names, reason):
    need(isinstance(value, dict) and value.keys() == set(names.split()), reason)


def unique_json(pairs):
    result = {}
    for key, value in pairs:
        need(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def decode(data):
    return json.loads(data, object_pairs_hook=unique_json)


def run(*args, data=None):
    proc = subprocess.run(args, input=data, capture_output=True)
    need(proc.returncode == 0, f"{args[0]} command failed ({proc.returncode})")
    return proc.stdout


def git(*args, data=None):
    return run("git", "--no-replace-objects", *args, data=data)


def sha(ref):
    return git("rev-parse", "--verify", ref).decode().strip()


def config(path):
    value = read(path)
    opt = value.get("local_integration") if isinstance(value, dict) else None
    fields(opt, "version approval repo target case_set_sha256 adapter_sha256 "
                "hosted_checks hosted_attestors final_reviewers max_lines target_guard guard_evidence legacy_prs legacy_tickets",
           "run.yaml needs an explicit local_integration opt-in")
    slug = (value.get("feature") or {}).get("slug")
    need(type(opt["version"]) is int and opt["version"] == 1 and matches(ID, slug),
         "unsupported integration version or invalid feature slug")
    need(matches(LINK, opt["approval"]) and matches(LINK, opt["guard_evidence"]),
         "record owner approval and target guard evidence in run.yaml")
    need(matches(r"[\w.-]+/[\w.-]+", opt["repo"]) and isinstance(opt["target"], str)
         and not opt["target"].startswith("-"), "invalid target repository or branch")
    git("check-ref-format", "refs/heads/" + opt["target"])
    for key in ("adapter_sha256", "case_set_sha256"):
        need(matches(DIGEST, opt[key]), "run.yaml needs full SHA-256 digests")
    need(type(opt["max_lines"]) is int and opt["max_lines"] > 0, "set a positive combined line limit")
    need(opt["target_guard"] == "exclusive-writer", "record exclusive target write authority")
    checks, reviewers = opt["hosted_checks"], opt["final_reviewers"]
    need(isinstance(checks, dict) and checks and all(
        isinstance(name, str) and name.strip() and type(app) is int and app > 0
        for name, app in checks.items()), "configure the full check name to GitHub App ID map")
    attestors = opt["hosted_attestors"]
    need(isinstance(attestors, dict) and all(
        isinstance(attestor, str) and name in checks and attestor in checks and attestor not in attestors
        and checks[name] == checks[attestor] == ACTIONS_APP_ID for name, attestor in attestors.items()),
         "carried checks need a direct GitHub Actions attestor from the same workflow run")
    need(isinstance(reviewers, list) and reviewers and all(matches(ID, r) for r in reviewers),
         "configure independent final GitHub reviewers")
    need(isinstance(opt["legacy_prs"], list) and all(type(n) is int and n > 0 for n in opt["legacy_prs"])
         and isinstance(opt["legacy_tickets"], list) and all(matches(ID, t) for t in opt["legacy_tickets"]),
         "record existing PRs and their tickets before activation")
    return slug, opt


def case_set(path, opt):
    data = path.read_bytes()
    need(digest(data) == opt["case_set_sha256"], "case set differs from the owner-approved revision")
    record = decode(data)
    fields(record, "version cases excluded", "invalid case set")
    need(matches(ID, record["version"]), "case set version is required")
    cases, excluded = record["cases"], record["excluded"]
    need(isinstance(cases, dict) and cases and isinstance(excluded, list), "case set is empty or invalid")
    for case, cells in cases.items():
        need(matches(ID, case) and isinstance(cells, list) and cells
             and all(matches(ID, c) for c in cells) and len(set(cells)) == len(cells), "invalid case/cell IDs")
    need(all(matches(ID, c) and c not in cases for c in excluded)
         and len(set(excluded)) == len(excluded), "invalid excluded case IDs")
    return record


def measured(left, right, cfg):
    return measure(local_files(left, right)[0], cfg)


def check_file_size(left, right, cfg):
    codebase = cfg["codebase"]
    limit = codebase.get("max_file_lines", DEFAULT_MAX)
    patterns = codebase.get("file_lines_ignore", DEFAULT_IGNORE)
    need(type(limit) is int and limit >= 0 and isinstance(patterns, list)
         and all(isinstance(p, str) for p in patterns), "invalid file size policy")
    if limit:
        need(all(row[4] == "already-over" for row in scan(left, right, limit, patterns)),
             "change exceeds the configured file size limit")


def candidate(plan, head, cfg, opt):
    fields(plan, "base tickets", "invalid integrated plan")
    base, tickets = plan["base"], plan["tickets"]
    need(matches(OID, base) and matches(OID, head) and isinstance(tickets, list) and tickets,
         "name the full target SHA and at least one ticket")
    need(sha(base + "^{commit}") == base, "target base is not a commit")
    previous, seen = base, set()
    for ticket in tickets:
        fields(ticket, "id base head integrated builder builder_login verifier review summary owner_yes",
               "invalid ticket review entry")
        tid, reviewed_base, reviewed, integrated = (ticket[key] for key in ("id", "base", "head", "integrated"))
        need(matches(ID, tid) and tid not in seen, "ticket ID missing or repeated")
        need(tid.casefold() not in {t.casefold() for t in opt["legacy_tickets"]},
             f"{tid}: existing ticket uses the per-ticket PR gates")
        seen.add(tid)
        need(all(matches(OID, s) for s in (reviewed_base, reviewed, integrated)), "full commit IDs required")
        need(matches(ID, ticket["builder"]) and matches(ID, ticket["verifier"]) and matches(ID, ticket["builder_login"])
             and ticket["builder"].casefold() != ticket["verifier"].casefold()
             and matches(LINK, ticket["review"]), f"{tid}: independent ticket review is required")
        need(git("show", "-s", "--format=%P", integrated).decode().split() == [previous, reviewed]
             and git("merge-base", "--all", previous, reviewed).decode().split() == [reviewed_base]
             and reviewed != reviewed_base, f"{tid}: reviewed head or integration parent changed")
        # Recompute the clean merge and compare its changes with the reviewed patch.
        tree = git("merge-tree", "--write-tree", previous, reviewed).decode().strip()
        need(sha(integrated + "^{tree}") == tree
             and patch(previous, integrated) == patch(reviewed_base, reviewed),
             f"{tid}: integrated change differs from reviewed patch")
        summary = ticket["summary"]
        fields(summary, "rounds findings fresh_start high_risk shared_contract codebase verified_at",
               f"{tid}: ticket review summary is incomplete")
        fields(summary["findings"], "red amber red_open amber_open", "invalid review counts")
        counts = summary["findings"]
        fields(summary["codebase"], "contract_changed", "invalid contract decision")
        need(summary["verified_at"] == reviewed and type(summary["rounds"]) is int and summary["rounds"] > 0
             and all(type(n) is int and n >= 0 for n in counts.values()) and counts["red_open"] == 0
             and (cfg["review"]["merge_when"] != "no-red-no-amber" or counts["amber_open"] == 0)
             and type(summary["fresh_start"]) is bool and type(summary["shared_contract"]) is bool
             and type(summary["codebase"]["contract_changed"]) is bool
             and (summary["high_risk"] is False or matches(ID, summary["high_risk"])),
             f"{tid}: ticket verdict is incomplete, stale, or has open findings")
        size = measured(reviewed_base, reviewed, cfg)
        need(size["verdict"] != "over", f"{tid}: ticket exceeds the configured size limit")
        check_file_size(reviewed_base, reviewed, cfg)
        files = git("diff", "--no-renames", "--name-only", "-z", reviewed_base, reviewed).decode().split("\0")
        triggers = human_triggers({**summary, "lines_non_test": size["counted"]}, cfg, files, size["counted"])
        if triggers or ticket["owner_yes"] is not None:
            need(matches(LINK, ticket["owner_yes"]), f"{tid}: owner approval required by triage")
        previous = integrated
    need(previous == head, "candidate is not the last reviewed integration commit")
    need(measured(base, head, cfg)["counted"] <= opt["max_lines"], "candidate exceeds the approved combined size limit")
    check_file_size(base, head, cfg)


def patch(left, right):
    diff = git("diff", "--binary", "--full-index", "--no-renames", "--no-ext-diff",
               "--no-textconv", "--no-color", "--unified=3",
               "--src-prefix=a/", "--dst-prefix=b/", left, right, "--")
    parts = re.split(rb"(?=^diff --git )", diff, flags=re.M)
    for i, part in enumerate(parts):
        if b"\nGIT binary patch\n" not in part and b"\n@@ " in part:
            # Earlier disjoint edits can shift line offsets and change blob IDs.
            # Keep hunk context, lengths, paths, modes and all changed lines.
            part = re.sub(rb"^index [0-9a-f]+\.\.[0-9a-f]+", b"index", part, flags=re.M)
            parts[i] = re.sub(rb"^@@ -\d+(,\d+)? \+\d+(,\d+)? @@", rb"@@ -\1 +\2 @@", part, flags=re.M)
    return b"".join(parts)


def clean(head):
    need(sha("HEAD") == head and not git("status", "--porcelain", "--untracked-files=all", "--ignore-submodules=none"),
         "candidate checkout is dirty or at a different head")


def ref_value(ref):
    proc = subprocess.run(["git", "show-ref", "--verify", "--hash", ref], capture_output=True)
    if proc.returncode == 128 and not proc.stdout:
        return ZERO
    need(proc.returncode == 0, "cannot read integration state")
    return proc.stdout.decode().strip()


def blob(value):
    return git("hash-object", "-w", "--stdin", data=encoded(value)).decode().strip()


def transaction(*commands):
    git("update-ref", "--stdin", data=("\n".join(commands) + "\n").encode())


@contextmanager
def proof_lock(slug):
    directory = Path(git("rev-parse", "--git-common-dir").decode().strip())
    with (directory / f"engine-local-integration-{slug}.lock").open("a+b") as lock:
        try:
            if sys.platform == "win32":
                import msvcrt

                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("another proof is running in this repository") from exc
        yield


def adapter(path, opt, action, request):
    need(digest(path.read_bytes()) == opt["adapter_sha256"], "adapter differs from the approved executable")
    return decode(run(sys.executable, str(path), action, data=encoded(request)))


def identity(path, opt, request):
    value = adapter(path, opt, "identity", request)
    fields(value, "head artifact runtime session", "served build identity is incomplete")
    need(value["head"] == request["head"] and matches(DIGEST, value["artifact"])
         and matches(DIGEST, value["runtime"]) and matches(ID, value["session"]), "served build identity is stale")
    return value


def score(roster, results):
    need(isinstance(results, dict) and results.keys() <= roster["cases"].keys(), "unknown case result")
    outcomes = {}
    for case, required in roster["cases"].items():
        cells = results.get(case, {})
        need(isinstance(cells, dict) and cells.keys() <= set(required)
             and all(v in ("pass", "fail", "blocked") for v in cells.values()), "invalid case cell result")
        outcomes[case] = {cell: cells.get(cell, "unrun") for cell in required}
    passed = sum(all(v == "pass" for v in cells.values()) for cells in outcomes.values())
    return {"passed": passed, "total": len(outcomes), "cells": outcomes, "excluded": roster["excluded"]}


def probe(path, opt, request):
    clean(request["head"])
    result = identity(path, opt, request)
    clean(request["head"])
    return result


def publish_manifest(record, plan):
    return {"version": 1, "head": record["head"], "run_config": record["run_config"],
            "case_set": record["case_set"], "proof": digest(encoded(record)), "plan": plan}


def hosted_plan(body):
    lines = (body or "").splitlines()
    markers = [i for i, line in enumerate(lines) if line.strip().startswith("```" + MARKER)]
    if not markers:
        return None
    need(len(markers) == 1, "expected one integration manifest")
    start = markers[0]
    need(lines[start].strip() == "```" + MARKER and start + 2 < len(lines)
         and lines[start + 2].strip() == "```", "invalid integration manifest block")
    value = decode(lines[start + 1])
    fields(value, "version head run_config case_set proof plan", "invalid integration manifest")
    return value


def pinned_config(args, base, slug):
    need(matches(OID, base), "target must be a full commit SHA")
    for path, file in ((f".engine/runs/{slug}/run.yaml", args.run), (".engine/config.yaml", args.config)):
        committed = load_yaml(git("show", f"{base}:{path}").decode("utf-8"))
        need(committed == read(file), "configuration differs from the pinned target")


def validate_manifest(manifest, head, base, opt, cfg):
    need(type(manifest["version"]) is int and manifest["version"] == 1 and manifest["head"] == head
         and manifest["run_config"] == digest(encoded(opt)) and manifest["case_set"] == opt["case_set_sha256"]
         and matches(DIGEST, manifest["proof"]), "manifest differs from the approved run or head")
    need(isinstance(manifest["plan"], dict) and manifest["plan"].get("base") == base, "manifest base is stale")
    candidate(manifest["plan"], head, cfg, opt)


def target(opt, base, fetch=gh_fetch):
    root = "repos/" + opt["repo"]
    path = f"{root}/branches/{quote(opt['target'], safe='')}"
    branch = fetch(path)
    need(branch["commit"]["sha"] == base, "target branch moved: rebuild and re-prove")


def activation(opt, base, run_file, fetch=gh_fetch):
    root = "repos/" + opt["repo"]
    need(fetch(root)["allow_squash_merge"] is True, "repository must allow squash merges")
    query = f"{root}/pulls?state=open&base={quote(opt['target'], safe='')}"
    need(all(p["number"] in opt["legacy_prs"] for p in pages(fetch, query)),
         "inventory every existing target PR in legacy_prs before opting in")
    template_checks = {"engine-pr-size", "engine-file-size", "engine-summary"}
    if template_checks & opt["hosted_checks"].keys():
        workflow = git("show", f"{base}:.github/workflows/engine-checks.yml").decode()
        need(template_checks <= opt["hosted_checks"].keys()
             and workflow.count('engine_local_integration.py ci --event "$GITHUB_EVENT_PATH" --annotate') == 3,
             "install the aggregate-aware engine CI jobs on the target before opting in")
        pin = read(run_file)["engine"]
        repo = re.sub(r"^(https://github\.com/|git@github\.com:)|\.git$", "", pin["repo"])
        need(matches(r"[\w.-]+/[\w.-]+", repo) and bool(pin["version"]), "invalid engine pin for hosted template")
        path = f"repos/{repo}/contents/scripts/engine_local_integration.py?ref={quote(pin['version'], safe='')}"
        source = fetch(path)
        need(source.get("type") == "file" and source.get("encoding") == "base64"
             and b'add_argument("--annotate"' in base64.b64decode(source.get("content", "")),
             "pinned engine lacks the aggregate CI attestation command")


def pr_gate(opt, manifest, number, fetch=gh_fetch, merged=False):
    root = "repos/" + opt["repo"]
    head, base = manifest["head"], manifest["plan"]["base"]
    pr = fetch(f"{root}/pulls/{number}")
    need(number not in opt["legacy_prs"], "existing PR uses the per-ticket gates")
    need(pr["head"]["sha"] == head and pr["base"]["ref"] == opt["target"]
         and all(pr[key]["repo"]["full_name"].casefold() == opt["repo"].casefold() for key in ("head", "base"))
         and hosted_plan(pr["body"]) == manifest, "PR does not publish the exact candidate manifest")
    if merged:
        need(pr["merged"] is True and matches(OID, pr["merge_commit_sha"]), "PR has no squash result")
        commit = fetch(f"{root}/commits/{pr['merge_commit_sha']}")
        need([p["sha"] for p in commit["parents"]] == [base] and commit["commit"]["tree"]["sha"] == sha(head + "^{tree}"),
             "squash parent or tree differs from the tested base and candidate")
        return pr["merge_commit_sha"]
    target(opt, base, fetch)
    need(pr["base"]["sha"] == base and pr["state"] == "open" and pr["draft"] is False
         and pr["mergeable"] is True and pr["mergeable_state"] == "clean",
         "PR base, readiness or branch policy blocks merge")
    latest = {}
    for review in sorted(pages(fetch, f"{root}/pulls/{number}/reviews"), key=lambda r: r["id"]):
        if review["state"] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            latest[review["user"]["login"].casefold()] = review
    need(all(r["state"] != "CHANGES_REQUESTED" for r in latest.values()), "PR has changes requested")
    eligible = {r.casefold() for r in opt["final_reviewers"]} - {pr["user"]["login"].casefold()}
    eligible -= {t["builder_login"].casefold() for t in manifest["plan"]["tickets"]}
    proof_line = PROOF_ANNOTATION + ": " + manifest["proof"]
    need(any(user in eligible and r["state"] == "APPROVED" and r["commit_id"] == head
             and proof_line in (r.get("body") or "").splitlines()
             for user, r in latest.items()), "independent approval at the candidate head is required")
    jobs = pages(fetch, f"{root}/commits/{head}/check-runs", "check_runs")
    checked = {}
    for name, app in opt["hosted_checks"].items():
        selected = [j for j in jobs if j["name"] == name and j["app"]["id"] == app]
        need(selected, f"missing required hosted check: {name}")
        job = max(selected, key=lambda j: j["id"])
        need(job["head_sha"] == head and job["status"] == "completed" and job["conclusion"] == "success"
             and any(p["number"] == number and p["head"]["sha"] == head and p["base"]["sha"] == base
                     for p in job["pull_requests"]), f"hosted check is stale or did not succeed: {name}")
        checked[name] = job
    workflows = {}
    for name, job in checked.items():
        attestor = opt["hosted_attestors"].get(name)
        if attestor:
            attesting_job = checked[attestor]
            run_id = actions_run(opt["repo"], attesting_job)
            if run_id not in workflows:
                run_jobs = pages(fetch, f"{root}/actions/runs/{run_id}/jobs?filter=all", "jobs")
                workflows[run_id] = {j["check_run_url"].casefold() for j in run_jobs
                                     if j.get("run_id") == int(run_id) and j.get("check_run_url")}
            need(all(f"https://api.github.com/{root}/check-runs/{j['id']}".casefold() in workflows[run_id]
                     for j in (job, attesting_job)), f"hosted check is from a different workflow run than its attestor: {name}")
        else:
            annotations = pages(fetch, f"{root}/check-runs/{job['id']}/annotations")
            proofs = {a.get("message") for a in annotations if a.get("title") == PROOF_ANNOTATION
                      and a.get("annotation_level") == "notice"}
            need(proofs == {manifest["proof"]}, f"hosted check lacks the current proof annotation: {name}")
    target(opt, base, fetch)
    return True


def actions_run(repo, job):
    url = job.get("details_url") or ""
    result = re.fullmatch(r"https://github\.com/" + re.escape(repo) + r"/actions/runs/(\d+)/job/\d+", url, re.I)
    need(result is not None, "carried check lacks a GitHub Actions run identity")
    return result.group(1)


def local(args, slug, opt, cfg):
    current = sha("HEAD")
    plan = decode(args.plan.read_bytes())
    base = plan["base"]
    pinned_config(args, base, slug)
    if args.action != "preflight" or plan.get("tickets"):
        candidate(plan, current, cfg, opt)
    else:
        fields(plan, "base tickets", "invalid integration plan")
        need(plan["tickets"] == [] and current == base, "start preflight at the target with an empty ticket list")
    if args.action in ("preflight", "prove", "report", "check-pr"):
        target(opt, base)
    roster = case_set(args.cases, opt)
    request = {"head": current, "cases": roster["cases"], "case_set": opt["case_set_sha256"],
               "base": plan["base"], "run_config": digest(encoded(opt)),
               "plan": digest(encoded(plan))}
    if args.action == "preflight":
        clean(current)
        need(digest(args.adapter.read_bytes()) == opt["adapter_sha256"], "adapter differs from the approved executable")
        if not plan["tickets"]:
            need(args.estimated_lines is not None and 0 <= args.estimated_lines <= opt["max_lines"],
                 "set an estimated batch size within the approved combined size limit")
            activation(opt, base, args.run)
        return {"verdict": "ready-to-prove", "head": current}
    directory = "refs/engine/local-integration/" + slug
    tested, attempt = directory + "/tested", directory + "/attempt"
    integrated, integrated_proof = directory + "/integrated", directory + "/integrated-proof"
    cleared = directory + "/cleared"
    old = ref_value(attempt)
    if args.action == "prove":
        previous = args.previous
        need(matches(OID, previous), "supply the previous promoted SHA, or 40 zeros initially")
        previous_proof = ref_value(integrated_proof)
        prior = None
        if previous != ZERO:
            prior = decode(git("cat-file", "blob", previous_proof))
            need(prior["head"] == previous, "previous promoted SHA is stale")
            if prior["base"] == base:
                need(previous == current or any(t["integrated"] == previous for t in plan["tickets"]),
                     "candidate drops the previously tested integration chain")
            else:
                need(git("merge-base", prior["base"], base).decode().strip() == prior["base"],
                     "new target does not descend from the last pinned target")
        nonce = uuid.uuid4().hex
        running = blob({**request, "nonce": nonce, "status": "running"})
        transaction(f"verify {integrated} {previous}", f"verify {integrated_proof} {previous_proof}",
                    f"update {attempt} {running} {old}")
        served = probe(args.adapter, opt, request)
        results = adapter(args.adapter, opt, "verify", {**request, "served": served})
        need(served == probe(args.adapter, opt, request), "served artifact, session or runtime changed during proof")
        fields(results, "integration cases", "adapter must report integrated checks and case results")
        need(results["integration"] in ("pass", "fail"), "adapter must report integrated checks")
        report = score(roster, results["cases"])
        failed = results["integration"] == "fail" or any("fail" in cells.values() for cells in report["cells"].values())
        if prior and prior["case_set"] == request["case_set"]:
            failed |= any(report["cells"][case][cell] != "pass"
                          for case, cells in prior["acceptance"]["cells"].items()
                          for cell, status in cells.items() if status == "pass")
        disposition = "incomplete" if failed else "passed" if report["passed"] == report["total"] else "provisional"
        record = {**request, "nonce": nonce, "served": served, "acceptance": report,
                  "integration": results["integration"], "status": disposition}
        saved = blob(record)
        target(opt, plan["base"])
        advance = [f"verify {integrated} {previous}", f"verify {integrated_proof} {previous_proof}"]
        if disposition != "incomplete":
            advance = [f"update {integrated} {current} {previous}",
                       f"update {integrated_proof} {saved} {previous_proof}"]
        if disposition == "passed":
            advance.append(f"update {tested} {current} {ref_value(tested)}")
        transaction(*advance, f"update {attempt} {saved} {running}")
        return result(record, plan)
    need(old != ZERO, "no local proof for this candidate")
    record = decode(git("cat-file", "blob", old))
    need(record["status"] != "running" and all(record.get(k) == v for k, v in request.items()),
         "local proof is stale or incomplete")
    if args.action != "verify-squash":
        need(record["served"] == probe(args.adapter, opt, request), "served artifact, session or runtime changed")
    need(ref_value(attempt) == old, "a newer proof attempt superseded this result")
    if args.action == "report":
        return result(record, plan)
    need(record["status"] == "passed" and ref_value(tested) == current and ref_value(integrated_proof) == old,
         "candidate has no complete local proof")
    manifest = publish_manifest(record, plan)
    receipt = {"pr": args.pr, "head": current, "base": base, "proof": manifest["proof"]}
    if args.action == "verify-squash":
        need(receipt == decode(git("cat-file", "blob", ref_value(cleared))),
             "no matching pre-merge hosted check and review receipt")
        merged = pr_gate(opt, manifest, args.pr, merged=True)
        need(ref_value(attempt) == old, "a newer proof attempt superseded this result")
        return {"verdict": "merged", "head": current, "base": base, "merged_sha": merged}
    previous_clearance = ref_value(cleared)
    pr_gate(opt, manifest, args.pr)
    saved = blob(receipt)
    transaction(f"verify {attempt} {old}", f"verify {tested} {current}",
                f"update {cleared} {saved} {previous_clearance}")
    return {"verdict": "ready", "head": current, "base": base}


def result(record, plan):
    return {"verdict": record["status"], "head": record["head"], "base": plan["base"],
            "acceptance": record["acceptance"], "integration_checks": record["integration"],
            "integrated_tickets": len(plan["tickets"]),
            "manifest": publish_manifest(record, plan) if record["status"] == "passed" else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("preflight", "prove", "report", "check-pr", "verify-squash", "ci"))
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--cases", type=Path)
    parser.add_argument("--adapter", type=lambda path: Path(path).resolve())
    parser.add_argument("--previous")
    parser.add_argument("--estimated-lines", type=int)
    parser.add_argument("--event", type=Path)
    parser.add_argument("--annotate", action="store_true", help="emit the validated proof as a GitHub Actions notice")
    parser.add_argument("--pr", type=int)
    args = parser.parse_args()
    try:
        cfg = load_merged(str(args.config), str(args.run))
        if args.action == "ci":
            event = decode(args.event.read_bytes())["pull_request"]
            manifest = hosted_plan(event["body"])
            if manifest is None:
                return 3  # legacy caller runs its normal check
            slug, opt = config(args.run)
            head, base = event["head"]["sha"], event["base"]["sha"]
            pinned_config(args, base, slug)
            need(event["base"]["ref"] == opt["target"] and sha("HEAD") == head
                 and event["number"] not in opt["legacy_prs"]
                 and event["head"]["repo"]["full_name"].casefold() == opt["repo"].casefold()
                 and event["base"]["repo"]["full_name"].casefold() == opt["repo"].casefold(),
                 "CI event does not identify the opted-in repository, branch and head")
            validate_manifest(manifest, head, base, opt, cfg)
            if args.annotate:
                print(f"::notice file=.engine/config.yaml,line=1,title={PROOF_ANNOTATION}::{manifest['proof']}")
            output = {"verdict": "manifest-checked", "head": head, "base": base}
        else:
            need(args.plan and args.cases and (args.adapter or args.action == "verify-squash"),
                 "supply --plan, --cases and the approved --adapter")
            need(args.pr and args.pr > 0 or args.action not in ("check-pr", "verify-squash"), "supply the final --pr number")
            slug, opt = config(args.run)
            if args.action == "prove":
                with proof_lock(slug):
                    output = local(args, slug, opt, cfg)
            else:
                output = local(args, slug, opt, cfg)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError) as exc:
        message = str(exc) if type(exc) is ValueError else "invalid input or failed command/API"
        print(json.dumps({"verdict": "unscored", "reason": message, "acceptance": None}))
        return 2
    print(json.dumps(output))
    return int(output["verdict"] == "incomplete")


if __name__ == "__main__":
    sys.exit(main())
