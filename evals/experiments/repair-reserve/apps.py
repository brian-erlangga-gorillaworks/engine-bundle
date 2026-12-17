"""Two disposable command-line apps. The test driver and extra readbacks stay outside each checkout."""
import asyncio
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

import gwstack_runner as r

# Each tuple contains the starter, two independent repairs and their reproducers,
# two ordinary acceptance examples and a separate cross-case readback.
STOCK = ("""import json, sys
available = 10
accepted = []
for key, units in json.loads(sys.argv[1]):
    if units > 0:
        available -= units
        accepted.append(key)
print(json.dumps([available, accepted]))
""", [
    ("positive-stock", "units > 0", "0 < units <= available", [["A", 12]], [10, []]),
    ("replay-once", "if 0 <", "if key not in accepted and 0 <", [["A", 2], ["A", 2]], [8, ["A"]]),
], [([], [10, []]), ([["R", 7]], [3, ["R"]])],
    ([["X", 4], ["Y", 7], ["X", 4], ["Z", 6]], [0, ["X", "Z"]]))

SEARCH = ("""import json, sys
query, titles = json.loads(sys.argv[1])
print(json.dumps([i for i, title in enumerate(titles) if query.lower() in title.lower()]))
""", [
    ("unicode-match", ".lower()", ".casefold()", ["STRASSE", ["Straße", "side"]], [0]),
    ("ignore-blank", "if query.casefold()", "if query.strip() and query.casefold()",
     [" ", ["a b", "xyz"]], []),
], [(["zzz", ["x"]], []), (["te", ["Tea", "xy", "site"]], [0, 2])],
    (["ß", ["ss", "s", "Straße", "SS"]], [0, 2, 3]))

PLAN = """## Milestone 0
| Id | Title | Department | Blocked by | State | PR | Touches |
| APP-1 | Process requests | backend | | done | | app.py |
"""


def require(condition, message):
    if not condition:
        raise ValueError(message)


def git(repo, *args):
    return r.gwstack.git(str(repo), *args).strip()


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf8")


def result(repo, value):
    return json.loads(subprocess.check_output(
        [sys.executable, "-B", "app.py", json.dumps(value)], cwd=repo, timeout=10))


def setup(root, app, feature, initial, ceiling, review):
    repo = root / "app"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "Offline")
    git(repo, "config", "user.email", "test@example.invalid")
    git(repo, "config", "core.autocrlf", "false")
    with contextlib.redirect_stdout(io.StringIO()):
        r.gwstack.main(["--repo", str(repo), "init"])
    eng = repo / ".engine"
    # The engine writes its live evidence after the product commit.
    write(repo / ".gitignore", "/.engine/report.json\n/.engine/sweep/\n")
    config = eng / "config.yaml"
    write(config, config.read_text(encoding="utf8").replace('feature: ""', 'feature: feature/app')
          .replace('e2e: ""', 'e2e: "python verify.py 1"'))
    write(eng / "plan.md", PLAN)
    write(eng / "golden/golden.yaml", "checks:\n  - check: ordinary input\n    kind: command\n"
          "    run: python verify.py 0\n    accepts_ticket: APP-1\n")
    write(repo / "verify.py", f"""import json, sys, subprocess
value, expected = {app[2]!r}[int(sys.argv[1])]
output = subprocess.check_output([sys.executable, '-B', 'app.py', json.dumps(value)], timeout=10)
sys.exit(0 if json.loads(output) == expected else 1)
""")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "Freeze ordinary acceptance")
    git(repo, "checkout", "-qb", "feature/app")
    write(repo / "app.py", app[0])
    git(repo, "add", "app.py")
    git(repo, "commit", "-qm", "Seed two defects")
    cfg = r.load_config(os.devnull)
    cfg.update(repo=str(repo), state_dir=str(root / "state"), provider="codex")
    cfg["codex"].update(focused_repairs=True, initial_sessions=initial, run_sessions=ceiling,
                        daily_sessions=ceiling, review_repairs=review)
    if feature:
        cfg["loop"]["verification"] = "feature"
        cfg["codex"]["ticket_checks"] = {"APP-1": ["checks.1"]}
    return cfg


def repair(repo, head, bug, ticket):
    kind, before, after, value, expected = bug
    path = repo / "app.py"
    old = result(repo, value)
    require(old != expected, "Unreproduced repair")
    source = path.read_text(encoding="utf8")
    require(before in source, "Invalid fixture")
    write(path, source.replace(before, after))
    folder = repo / "tests/gwstack" / kind
    write(folder / "rule.json", json.dumps(dict(cases=[ticket], layer="test", reason=kind)))
    # Exit 42 only for the specific wrong output on the actual historical revision.
    write(folder / "check.py", f"""import json, subprocess, sys
args = sys.argv[1:]
broken = args == ["--broken", "{ticket}"]
if not broken and args != ["--current"]:
    sys.exit(2)
if broken:
    src = subprocess.check_output(["git", "show", "{head}:app.py"]).decode("utf8")
    command = ["-c", src]
else:
    command = ["app.py"]
got = json.loads(subprocess.check_output([sys.executable, "-B", *command, {json.dumps(value)!r}], timeout=10))
if broken:
    sys.exit(42 if got == {old!r} else 1)
sys.exit(0 if got == {expected!r} else 1)
""")
    return ["app.py", *(p.relative_to(repo).as_posix() for p in sorted(folder.iterdir()))]


def exercise(app, *, feature=False, initial=7, ceiling=8, review=True, diagnose=False):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        cfg = setup(root, app, feature, initial, ceiling, review)
        repo = Path(cfg["repo"])
        bugs = app[1]
        phases, notes = [], []
        require(all(result(repo, v) != y for _, _, _, v, y in bugs), "Missing defect")
        require(result(repo, app[3][0]) != app[3][1], "Readback accepts starter")
        early = review or feature
        expected = ["sweep", "ship"] + ["early"] * early
        expected = expected * 2 + ["sweep", "review"]

        def invoke(scoped, phase, prompt):
            role = "early" if scoped.get("_repair_review") else phase
            phases.append(role)
            branch, head = r.ship.feature(scoped)
            report = dict(branch=branch, head=head, summary="Disposable app")
            repaired = phases.count("ship")
            if phase == "review":
                require(all(result(repo, v) == y for _, _, _, v, y in bugs[:repaired]), "Bad repair")
                report.update(verdict="clean", risk="low", patterns=[], findings=[])
            elif phase == "ship":
                files = repair(repo, head, bugs[repaired - 1], f"B{repaired}")
                report.update(spell=phase, outcome="done", changed_files=files, needs_owner="")
            elif phase == "sweep":
                require(scoped.get("_verified_cases") == 1, "Missing proof")
                folder = repo / scoped["_sweep_folder"]
                folder.mkdir(parents=True, exist_ok=True)
                rows, patterns = [], []
                # Recheck every prior trigger. Introduce one new challenge per broad pass.
                for i, (kind, _, _, v, y) in enumerate(bugs[:repaired + 1], 1):
                    if result(repo, v) != y:
                        rows.append(dict(id=f"B{i}", severity="blocking", title=kind, invariant=kind))
                        patterns.append(dict(kind=kind, ticket=f"B{i}"))
                write(folder / "bugs.json", json.dumps(rows))
                write(folder / "triage.json", json.dumps(dict(head=head, items=[])))
                scope = scoped.get("_sweep_scope", {})
                if scope.get("kind") == "targeted":
                    require(not rows and repaired == 2, "Retest failed")
                    write(folder / "retest.json", json.dumps(dict(
                        head=head, basis=scope["basis"], runs=scope["prior"], complete=True,
                        evidence="Fresh CLI readbacks", observations={
                            f"{i}/B{i}": f"Output matched tests/gwstack/{bug[0]}/check.py"
                            for i, bug in enumerate(bugs, 1)})))
                report.update(spell=phase, outcome="done", golden={"pass": 1, "total": 1},
                              e2e_passed=True, sweep_clean=not rows, open_bugs=len(rows), patterns=patterns)
            else:
                raise ValueError("Unexpected phase")
            return report, {"turns": 0}

        with patch.object(r.codex, "invoke", side_effect=invoke), \
                patch.object(r.codex, "verification_prefix", return_value=[]):
            steps = asyncio.run(r.loop(cfg, notify=notes.append))
        state = json.loads((root / "state/ship.json").read_bytes())
        receipt = root / "state/qa-delivery.json"
        ready = r.completed(steps)
        if diagnose:
            print(phases, notes[-2:], state["session_limit"], flush=True)
        require(ready == receipt.exists() and phases == expected[:len(phases)], "Invalid path")
        require(r.spent_today(cfg) == len(phases) <= state["session_limit"] <= ceiling, "Budget violation")
        correct = all(result(repo, v) == y for v, y in [*app[2], app[3], *(b[3:] for b in bugs)])
        if ready:
            proof = json.loads(receipt.read_bytes())
            checks = steps[-1]["report"]["verification"]["checks"]
            wanted = {"checks.1": 0, "e2e": 0}
            for i, bug in enumerate(bugs, 1):
                wanted[f"prevent.{bug[0]}.B{i}.broken"] = 42
                wanted[f"prevent.{bug[0]}"] = 0
            require({c["id"]: c["exit"] for c in checks} == wanted, "Incomplete proof")
            if diagnose:
                print(correct, proof["approved"], proof["head"] == git(repo, "rev-parse", "HEAD"),
                      phases == expected, git(repo, "status", "--porcelain"))
            require(correct and proof["approved"] and proof["head"] == git(repo, "rev-parse", "HEAD")
                    and phases == expected and not git(repo, "status", "--porcelain"), "False green")
        else:
            require(early and len(phases) == 4 and not correct and
                    "Repair needs four sessions" in notes[-1], "Unexpected hold")
        return dict(ready=ready, correct=correct, calls=len(phases), added=state["session_limit"] - initial)
