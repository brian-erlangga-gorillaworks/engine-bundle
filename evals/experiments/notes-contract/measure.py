"""Derive planning evidence from replay boundaries, exercise queue selection in a copy."""
from pathlib import Path
import json
import sys
import tempfile

import replay
sys.path.insert(0, str(replay.ENGINE / "runner"))
import gwstack_recut as recut
import gwstack_worker as worker
import gwstack_parallel as parallel


def observations(repo):
    project = recut.gwstack.load_config(str(repo))
    adr = "docs/adr/0001-notes-search.md"
    sources = [project["spec"], adr, replay.MOCK, "server.mjs", "test/notes.test.mjs",
               "verify/search.cjs", "package.json", ".engine/golden/golden.yaml"]
    driver = recut.read(repo, "verify/search.cjs")
    notes = ["Approve independent client file ownership and the two new scoped suites.",
             "Decide retry identity for writes with an uncertain response. Preserve the approved API semantics."]
    if "**/api/notes*" in driver:
        notes.append("This older recovery driver missed DELETE by ID in replay. Reconcile with the tested starter before use.")
    return dict(project=project["linear"]["project"], branch=project["branch"]["feature"],
                inputs=recut.fingerprint(repo, sources), jobs=recut.job_map(repo), contract=adr,
                references=[replay.MOCK], approval_questions=notes,
                basis="Scripted, isolated HTTP and Chromium trials. Relative effort estimates only. "
                      "The final browser checks dominate replay time. No model speedup measured.",
                surfaces=[
                    dict(goal="Filter titles and mutate only the intended note over HTTP",
                         criteria=["AC01", "AC02", "AC03", "AC04", "AC05"],
                         oracle="Seeded loopback HTTP, literal query, IDs and survivor list",
                         checks=["checks.1"], effort=8),
                    dict(goal="Keep search, edit, retry and keyboard state in the browser",
                         criteria=["AC01", "AC02", "AC03", "AC04", "AC05", "AC06"],
                         oracle="Real Chromium with isolated intercepted API responses and the approved visual shell",
                         checks=[], effort=11)],
                integration=dict(goal="Serve the page with the real API and verify every journey", route="web",
                                 writes=["server.mjs"], reads=["client/index.html"], resources=[], effort=2),
                costs=dict(review=1, integration=1, coordination=1, final=8), single_effort=20)


def record(repo):
    # This file is a controlled experiment. Production planning never imports this scenario.
    data = observations(repo)
    sources = list(data["inputs"])
    snapshot = recut.inventory(repo, sources)
    checks = {}
    outputs = []
    for i, (s, name) in enumerate(zip(data["surfaces"], replay.WRITES, strict=True), 6):
        product, suite = replay.WRITES[name]
        label = f"checks.{i}"
        checks[label] = ["node", "<engine>/evals/checks/node-suite.mjs", "--file=" + suite]
        s.update(route="web", writes=[product, suite], reads=[], resources=[], outcome="Edit matches",
                 control=replay.MUTANT[name][2], provides=[name], requires=["contract"])
        s["checks"].append(label)
        outputs.append(s)
    criteria = sorted({c for s in outputs for c in s["criteria"]})
    join = dict(data["integration"], provides=["journey"], requires=list(replay.WRITES), criteria=criteria,
                oracle="Real browser and API", control="Wrong survivors", outcome="Edit matches",
                checks=list(snapshot["frozen_jobs"])+list(checks))
    single = dict(join, requires=["contract"], effort=data["single_effort"], reads=[],
                  writes=sorted(set(sum(replay.WRITES.values(), []))))
    return dict(sources=sources, source_digest=snapshot["source_digest"], criteria=criteria, slots=2, auto=True,
                proposed_checks=checks, costs=data["costs"], available={"contract": data["contract"]},
                alternatives=[dict(name="single", work=[single]), dict(name="split", work=outputs+[join])])


def exercise(starter):
    data = record(starter)
    output = recut.compare(starter, data)
    print(json.dumps(output, indent=2))
    with tempfile.TemporaryDirectory() as tmp:
        repo = replay.clone(starter, Path(tmp) / "scratch")
        plan = repo / ".engine/plan.md"
        plan.write_text(output["draft"], encoding="utf8")
        path = repo / ".engine/status.json"
        status = json.loads(path.read_text(encoding="utf8"))
        status["run"].update(state="running", stop_reason="")
        path.write_text(json.dumps(status), encoding="utf8")
        golden = repo / ".engine/golden/golden.yaml"
        with golden.open("a", encoding="utf8") as file:
            for label, argv in output["proposed_checks"].items():
                job = dict(check="Isolated proof " + label, run=" ".join(argv))
                file.write('\n  - check: "' + job["check"] + '"\n    kind: command\n    run: "' + job["run"] + '"\n')
        cfg = dict(repo=str(repo), codex=output["proposed_profile"])
        select = lambda: [k for k, _ in parallel.select(cfg, 10)]
        initial = select()
        assert len(initial) == 2 and initial == output["first"], initial
        scope = worker.scope(repo)
        jobs = {name: argv for name, argv, _ in replay.proof.plan(repo)[0]}
        assert list(jobs)[:7] == list(output["frozen_jobs"]) and len(jobs) == 9
        rows = recut.gwstack.plan_tickets(output["draft"], strict=True)
        for i, k in enumerate(initial):
            files = next(r["touches"] for r in rows if r["id"] == k)
            name = next(n for n, paths in replay.WRITES.items() if set(paths) == {v.strip() for v in files})
            replay.prepare(repo, name)
            for check in cfg["codex"]["ticket_checks"][k]:
                replay.run(repo, jobs[check])
            assert scope == worker.scope(repo)
            parallel._mark(plan, [k])
            if i == 0:
                assert select() == initial[1:], select()
        final = select()
        assert len(final) == 1 and final[0] not in initial
        assert set(cfg["codex"]["ticket_checks"][final[0]]) == jobs.keys()
        print("QUEUE PASS", initial, final, "scope unchanged, all nine checks bound")
        replay.wire(repo)
        for k, argv in jobs.items():
            replay.run(repo, argv)
            print("Integrated", k, "passed", flush=True)
        assert scope == worker.scope(repo)


if __name__ == "__main__":
    exercise(Path(sys.argv[1]).resolve())
