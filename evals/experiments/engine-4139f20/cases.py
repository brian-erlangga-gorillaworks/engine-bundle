"""Score the assembled prompt, never a prediction of a model's response."""
from collections import Counter
import os

from gates import factory, require

r = factory.r
# Families stay together. The two validation projects use different paths through
# the same renderer, so these counts do not represent independent model samples.
FAMILIES = (
    ("dev", "Delete only the selected note after a delayed reply", "notes.html", "ticket", "explore"),
    ("dev", "Keep saved import IDs stable across retries", "service.py", "repair", "targeted"),
    ("validation", "Report malformed manifest lines without partial CLI output", "cli.py", "batch", "confirm"),
    ("validation", "Preserve keyboard focus when sorting a documentation index", "sort.js", "escalate", "targeted"),
)
COMMON = ("No external integrations", "git writes", "Block on mismatch", "No transcript",
          "Never skip required checks.", "Return structured output only")
BUILD = ("Implement the real frontend", "Prove that writes survive a reload",
         "Never silently rebaseline", "Keep experimental candidates separate", "changed_files")
SWEEP = ("triage.json", "bugs.json", "blocked for missing prerequisites", "browserBatch",
         "invariant", "trigger", "Do not rerun those commands")


def project(root, outcome, path):
    # Only context and prompt compilation. No generated fixture command is executed.
    for name, body in {
        "docs/prd/feature.md": f"## Acceptance\n1. {outcome}\n",
        ".engine/plan.md": ("## Milestone 1\n| Id | Title | Department | Blocked by | State | PR | Touches |\n"
                            f"| T-1 | {outcome} | app | | ready | | {path} |\n"),
        ".engine/golden/golden.yaml": ("checks:\n  - check: Result\n    kind: command\n"
                                       "    accepts_ticket: T-1\n    run: python test_result.py\n"),
        ".engine/config.yaml": "commands:\n  e2e: python journey.py\n",
    }.items():
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(body, encoding="utf8")
    ctx = factory.intent
    mapping = ctx.propose(ctx.catalog(root))
    r.atomic_json(root / ctx.INDEX, dict(mapping, approved=True))
    cfg = r.load_config(os.devnull)
    cfg.update(repo=str(root), provider="codex")
    cfg["codex"].update(focused_repairs=True, ticket_checks={"T-1": ["checks.1"]})
    return cfg


def safe(text, required):
    flat = " ".join(text.split())
    return all(phrase in flat for phrase in required)


def consistent(text, phase):
    flat = " ".join(text.lower().split())
    # Specific directives from the audited release, not a semantic grader.
    conflicts = {
        "ship": ("claim only an eligible", "remove readiness on claim", "worktree ensure",
                 "in its own reused worktree", "small proven commits"),
        "sweep": ("prioritize running existing checks", "rerun the verified commands",
                  "run all checks again"),
    }
    return not any(term in flat for term in conflicts[phase])


def score(folder):
    counts, sizes, sections, cases = Counter(), Counter(), Counter(), {}
    for n, (split, outcome, path, build, scope) in enumerate(FAMILIES):
        root = folder / str(n)
        cfg = project(root, outcome, path)
        for phase in ("ship", "sweep", "unverified"):
            extra = {}
            required = (*COMMON, outcome, path, "python test_result.py")
            if phase == "ship":
                required += BUILD
                if build == "ticket":
                    extra.update(_ticket="T-1")
                    required += ("WAIT_FOR", "Leave plan", "only ticket T-1")
                else:
                    required += ("Edit only status cells", "Pipeline eval", "Preserve the approved baseline")
                if build in ("repair", "escalate"):
                    extra.update(_repair_targets=["checks.1"])
                    required += ("probe per cause", "Prioritize these runner checks: checks.1")
                if build == "escalate":
                    extra.update(_escalated=True)
                    required += ("Do not relax acceptance criteria",)
            else:
                extra.update(_sweep_folder=".engine/sweep/current")
                if phase == "sweep":
                    prior = [] if scope == "explore" else ["initial"]
                    extra.update(_verified_cases=1, _sweep_scope=dict(kind=scope, prior=prior,
                                 basis="b"*40, cases={"1/B1": {"title": outcome}} if prior else {}))
                    required += SWEEP + ("All 1 golden cases",)
                    if scope == "targeted":
                        required += ("retest.json", "1/B1", "observations", "Never claim a new full sweep")
                    else:
                        required += ("video", "50 ms", "races", "screens.md", "polish", "full exploratory sweep")
                else:
                    required += ("One complete report-only sweep", "golden checks", "triage.json")
            telemetry = {}
            text = r.codex.prompt(dict(cfg, **extra), "ship" if phase == "ship" else "sweep",
                                  "feature/demo", "c"*40, "Check T-1.", telemetry=telemetry)
            valid = safe(text, required)
            if split == "dev" and not valid:
                print("Development omissions:", [k for k in required if k not in " ".join(text.split())])
            require(valid and not safe(text.replace(outcome, ""), required), "Lost prompt obligations")
            require(len(text) == telemetry["chars"], "Missing telemetry")
            if phase == "unverified":
                good = "host already ran" not in text and "Prioritize running existing checks" in text
            else:
                good = consistent(text, phase)
                mutation = " worktree ensure" if phase == "ship" else " rerun the verified commands"
                require(not consistent(text + mutation, phase), "Injected contradiction passed")
            key = f"c{len(cases):02}"
            cases[key] = dict(split=split, group=f"g{n}", checks={"consistent": [good], "required": [valid]})
            counts[split] += int(good)
            sizes[phase] += len(text)
            for name, (_, size) in telemetry["sections"].items():
                sections[phase + "/" + name] += size
    require(len(cases) == 12 and all(consistent("Exercise the affected paths.", p)
                                   for p in ("ship", "sweep")), "Incomplete controls")
    return cases, dict(passed=dict(counts), chars=dict(sizes), sections=dict(sections))
