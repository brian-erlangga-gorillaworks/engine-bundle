"""Offline /ticket comparison. No model, tracker, repo edits or network. Optional disposable factory trial."""
import argparse
import asyncio
import copy
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import gwstack
import gwstack_cut as cut


def evidence(*names, effort=5):
    return dict(slots=len(names), costs=dict(review=1, integration=1, coordination=1, final=2),
                jobs={f"check.{i}": f"verify {name}" for i, name in enumerate(names, 1)},
                parts=[dict(id=f"T{i}", goal=f"Verify {name}", outcome=name, milestone=0, writes=[name],
                            reads=[], resources=[], checks=[f"check.{i}"], needs={}, merge_after={}, effort=effort)
                       for i, name in enumerate(names, 1)])


def scenarios():
    independent = evidence("export.py", "preferences.js", "invoice.css")
    yield "Independent outcomes", independent
    serial = evidence("schema.sql", "backfill.py", "switch.py")
    serial["parts"][1]["needs"] = {"T1": "Requires new columns"}
    serial["parts"][2]["needs"] = {"T2": "Requires completed backfill"}
    yield "Ordered migration", serial
    mixed = evidence("api.py", "ui.js", "pdf.css", "storage.py")
    mixed["parts"][1]["needs"] = {"T1": "Requires response contract"}
    mixed["parts"][3]["writes"] = ["API.py"]
    mixed["parts"][3]["goal"] = "Persist records in API.py"
    yield "File contention plus independent work", mixed
    fixture = evidence("export.py", "preferences.js")
    for p in fixture["parts"]:
        p["resources"] = ["only shared browser tenant"]
    yield "Exclusive fixture", fixture
    tiny = evidence("a.js", "b.js", effort=1)
    tiny["costs"]["coordination"] = 5
    yield "Coordination exceeds savings", tiny
    cohesive = evidence("form.js", "form.test.js", effort=2)
    for p in cohesive["parts"]:
        p.update(outcome="Submit a valid form once", bundle="submit", checks=["check.1", "check.2"])
    yield "Implementation and coupled proof", cohesive


def notes(home):
    repo = home / "notes"
    profile = json.loads((home / "profile.json").read_text(encoding="utf-8-sig"))
    current = cut.from_plan(repo, profile)
    yield "Notes existing approvals", current
    # Diagnostic counterfactual only. Every original check and path remains mandatory.
    no_edges = copy.deepcopy(current)
    for p in no_edges["parts"]:
        p["needs"] = {}
    no_edges["assumptions"] = ["Ablation only. Removing edges is forbidden on the approved graph."]
    yield "Notes ignore blockers for diagnosis only", no_edges

    # Derive the coverage of outcome groups from the product contract.
    # The available approved plan records the paths, milestone and proof for each outcome.
    # Aggregate same-outcome tasks into one candidate owner, retaining ALL obligations.
    prd = "\n".join(p.read_text(encoding="utf8") for p in sorted((repo / "docs/prd").glob("*.md")))
    expected = set(re.findall(r"\bAC\d+\b", prd))
    golden = gwstack.read_yaml(repo / ".engine/golden/golden.yaml")["checks"]
    by_job = {f"checks.{i}": set(re.findall(r"\bAC\d+\b", case["check"]))
              for i, case in enumerate(golden, 1)}
    plan = (repo / ".engine/plan.md").read_text(encoding="utf-8-sig")
    names = dict((int(k), title.strip()) for k, title in re.findall(r"(?m)^## Milestone (\d+) · (.+)$", plan))
    groups = {}
    for p in current["parts"]:
        groups.setdefault(p["milestone"], []).append(p)
    # Only compare this greenfield alternative when each milestone has one parent outcome.
    for section in re.split(r"(?m)^## Milestone ", plan)[1:]:
        cut.require(len(re.findall(r"(?m)^\[[A-Z]+-\d+ · ", section)) == 1, "Ambiguous parent group")
    ids = {p["id"]: f"P{m+1}" for m, group in groups.items() for p in group}
    fresh = copy.deepcopy(current)
    fresh["assumptions"] = ["Counterfactual requiring approval. One builder per parent outcome.",
                            "Same work estimates, source goals, tests, paths and inter-outcome blockers.",
                            "Internal steps retain their original sequence but share one review."]
    fresh["parts"] = []
    covered = set()
    for m, group in groups.items():
        checks = sorted({c for p in group for c in p["checks"]})
        criteria = sorted({a for c in checks for a in by_job.get(c, set())})
        # A broad integrated check may cover earlier outcomes as well.
        covered.update(criteria)
        fresh["parts"].append(dict(id=ids[group[0]["id"]], milestone=m, outcome=names[m],
            goal=names[m] + " (" + ", ".join(criteria) + ")", effort=sum(p["effort"] for p in group),
            writes=sorted({s for p in group for s in p["writes"]}), checks=checks,
            needs={ids[b]: "Cross-outcome dependency from approved plan" for p in group for b in p["needs"]
                   if ids[b] != ids[p["id"]]}, merge_after={}, resources=[], reads=[],
            original_steps=[{"id":p["id"], "goal":p["goal"], "requires":p["needs"]} for p in group]))
    cut.require(covered == expected and covered, "Incomplete PRD coverage")
    yield "Notes proposed outcome comparison only", fresh


def replay(home, ignore_edges=False):
    """Run the actual selector on in-memory plan copies without touching paused state."""
    sys.path.insert(0, str(ROOT / "runner"))
    import gwstack_parallel as parallel
    cfg = json.loads((home / "profile.json").read_text(encoding="utf-8-sig"))
    repo = home / "notes"
    cfg["repo"] = str(repo)
    plan = repo / ".engine/plan.md"
    rows = gwstack.plan_tickets(plan.read_text(encoding="utf-8-sig"), strict=True)
    status = gwstack.load_status(repo)
    status["run"].update(state="running", stop_reason="")
    if ignore_edges:
        for row in rows:
            row["blocked_by"] = []
    batches = []
    with patch.object(gwstack, "plan_tickets", side_effect=lambda *a, **k: copy.deepcopy(rows)), \
            patch.object(gwstack, "load_status", return_value=status):
        while any(row["state"] != "done" for row in rows):
            picks = [k for k, _ in parallel.select(cfg, len(rows)+2)]
            cut.require(picks and all(any(t["id"] == k and t["state"] != "done" for t in rows)
                                      for k in picks), "Unexpected queue hold in selector replay")
            batches.append(picks)
            for row in rows:
                if row["id"] in picks:
                    row["state"] = "done"
    return batches


def trial():
    """Known fixes and scripted verdicts. Real Git integration, browser, service and journey checks."""
    import gwstack_factory as factory
    r = factory.r
    runs = []
    for width in (1, 2):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = factory.setup(Path(tmp), 2, False)
            repo = Path(cfg["repo"])
            cfg["loop"]["verification"] = "feature"
            cfg = r.feature_gate.automatic(cfg)
            proposal = cut.propose(cut.from_plan(repo, cfg, verified={"DEMO-1"}))
            recommended = proposal["candidates"][proposal["selected"]]
            cut.require(recommended["peak"] == 2, "Failed to recognize independent work")
            cfg["codex"].update(parallel_builders=1 if width == 1 else recommended["slots"],
                                run_sessions=10, daily_sessions=10, ticket_checks=proposal["ticket_checks"])
            before = [factory.exercise(repo, mode) for mode in ("service", "visual")]
            cut.require(before == [42, 42], "Fixture did not detect both defects")
            notes, phases = [], []
            events = []
            def scripted(worker, phase, prompt):
                phases.append([phase, worker.get("_ticket")])
                return factory.scripted(worker, phase, prompt)
            def measured(*args, **kwargs):
                start = time.monotonic()
                ret = original(*args, **kwargs)
                events.append([args[4], ret[0], round(time.monotonic()-start, 2)])
                return ret
            original = r.proof._job
            picks = r.parallel.select(cfg, 10)
            cut.require({k for k, _ in picks} == {p["id"] for p in
                        (proposal["candidates"][0] if width == 1 else recommended)["tickets"] if p["start"] == 0},
                        "Runner and proposal disagree on initial pickup")
            start = time.monotonic()
            with patch.object(r.codex, "invoke", side_effect=scripted), \
                    patch.object(r.codex, "verification_prefix", return_value=[]), \
                    patch.object(r.proof, "_job", side_effect=measured):
                steps = asyncio.run(r.loop(cfg, notify=notes.append))
            cut.require(r.completed(steps), str(notes[-2:]))
            cut.require(len(events) == 5 and all(code == 0 for _, code, _ in events), str(events))
            runs.append(dict(width=width, first=[k for k, _ in picks], phases=phases, checks=events, proposal=proposal,
                             seconds=round(time.monotonic()-start, 2), detected_before=before,
                             tree=factory.git(repo, "rev-parse", "HEAD^{tree}")))
    cut.require(runs[0]["tree"] == runs[1]["tree"], "Integrated outputs differ")
    return runs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notes", type=Path, help="Read-only home containing profile.json and notes/")
    parser.add_argument("--trial", action="store_true")
    args = parser.parse_args()
    cases = list(scenarios())
    results = {}
    if args.notes:
        cases.extend(notes(args.notes))
        results["selector_replay"] = dict(original=replay(args.notes), no_edges_diagnostic=replay(args.notes, True))
        root = args.notes / "notes"
        results["source_sha256"] = {str(p.relative_to(args.notes)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in [args.notes / "profile.json", root / ".engine/plan.md", root / ".engine/golden/golden.yaml",
                      root / "server.mjs", root / "verify/search.cjs", *sorted((root / "docs/prd").glob("*.md")),
                      *sorted((root / "docs/adr").glob("*.md")), *sorted((root / ".engine/mocks").rglob("index.html"))]}
    results["cases"] = {name: dict(input=data, **cut.propose(data)) for name, data in cases}
    if args.trial:
        results["scripted_trial"] = trial()
    print(json.dumps(results, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
