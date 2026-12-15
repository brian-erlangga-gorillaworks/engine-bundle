---
name: evals
description: "Measure gwstack itself: run the fixed eval tasks through the spells after a skill or prompt change, score pass, bugs, time, tokens and cost, and compare with the baseline so you know whether the change made gwstack better or worse. Use when the owner says /evals, run the evals, did this change make it worse, or before merging a change to this engine repo."
disable-model-invocation: true
---

# /evals: is gwstack getting better or worse?

For this engine repo, not the product. A product feature's own evals (golden flows, the pipeline eval) live in `/ship`. **Done means** a result file exists for the current engine commit and the owner has the comparison with the baseline.

## The tasks
`evals/tasks/*.yaml`, one per spell, each on a small fixture repo in `evals/fixtures/` with hidden checks in `evals/checks/` that the agent never sees:

| Task | Spell | Scored on |
|---|---|---|
| `spec-notes-tags` | `/spec` | the PRD has the sections the later spells read, under 800 words |
| `ticket-notes-tags` | `/ticket` (Linear off) | `.engine/plan.md` passes `gwstack.py check` and starts with a walking skeleton |
| `ship-notes-search` | `/ship once` | a hidden API test for the feature passes and the repo's tests stay green |
| `ship-pipeline-eval` | `/ship once` | the pipeline eval it builds passes on the reader and catches a reader that is 10% off |
| `sweep-notes` | `/sweep --report-only` | how many of the 3 planted bugs it files |

`python3 scripts/gwstack_evals.py list` shows them. A new task is a fixture, a task file and a check that prints `bugs=N`; keep the set small enough to run in under an hour.

## Run
1. `python3 scripts/gwstack_evals.py run` (requires native Claude Code plan login and the external subscription controls in runner/README.md. Each budget_usd limits the CLI estimate). `--task <id>` for one, `--repeat 3` to take the median when results are noisy.
2. `python3 scripts/gwstack_evals.py compare evals/results/<file>.json`: exit 1 when it is worse than `evals/baseline.json` (a task that passed fails, more bugs, or minutes, tokens or cost up by more than 25%, 20%, 20%).
3. Tell the owner in three lines: passed/total and bugs, the deltas that matter, and the verdict.
4. A change that is better, or equal and cheaper, can become the new baseline: `gwstack_evals.py baseline <file>` and commit `evals/baseline.json` with the change, on the owner's yes.

## Real outcomes, not just the fixed tasks
The fixed tasks catch a skill change that breaks something. Real runs show the slow drift: `python3 scripts/gwstack_evals.py outcomes --repo <product repo>` reads the review gate's log (`.engine/review/outcomes.jsonl`): how many merges went in with no human, and how many changes came back (reverted, escaped bugs, fix-forwards) per 1000 merges, per risk tier. Include it in the report when a product repo is at hand. Auto-merged changes coming back more often means the risk classifier is too loose; a low auto-merge share with nothing coming back means it is too strict (`skills/ship` section 2b).

Headless: the runner can run it on a schedule on a spare Mac mini (`python3 scripts/gwstack_evals.py run && python3 scripts/gwstack_evals.py compare <newest>`); post the table to the PR that changed the skills.
