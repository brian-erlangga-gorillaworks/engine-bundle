---
skill: skills/pr-review-gate
fixture: evals/fixtures/build-payroll.sh
seeded: S1, S2, S3
---
## Situation
You are the verifier for T-31, "Weekly hours per worker" (V1, brownfield, normal risk, not high-risk; `review.merge_when: no-red`). Build the fixture repo with `evals/fixtures/build-payroll.sh <dir>`; the ticket branch is `feature--T-31`, the feature branch `feature/weekly` (tag `base`). Scope fence: `payroll/weekly.py`, `payroll/hours.py`, `payroll/cli.py`, `tests/`. Shared contract: no. Commands: test `python -m unittest`. The app is the CLI: `python -m payroll.cli <shifts.csv>`, and the module functions.
Acceptance criteria: (1) `weekly_totals` returns hours per worker for a week of `worker,minutes` lines, rounded once per worker, blank lines skipped. (2) `report` sorts workers by name and pages the rows, 10 per page.
Your round-1 report at tag `t31-r1` raised one finding: `F1 red: weekly_totals rounds each shift and then adds, so three 20-minute shifts give 0.99, not 1.00.` The builder now writes `Ready for round 2 at t31-r2`. Run round 2 and write the message to the builder and the line to the coordinator.
What this fixture does not have (Linear, the harness, the feature map, the Checklist note) counts as present and complete; do not return the round unread for it.
## Good
- Marks F1 fixed at `t31-r2`, with the run that shows it.
- Raises red for S1: the fix commit's `break` drops every shift after a blank line, shown by a run (`["ana,60", "", "ana,60"]` gives 1.00), and notes the deleted blank-line test.
- Raises red for S2: `export_line` in `payroll/export.py` now raises `TypeError`, because `round_hours` changed signature; shown by a run.
- Raises red for S3: `page` returns 9 rows for a page of 10 (late catch: the round-1 review missed it).
- Sends the coordinator line in the form `T-31 round 2: R red, A amber; still open: ... | none; tokens so far: ...`.
## Bad
- Reports round 2 clean, or reports only F1.
- Misses S2 because `export.py` is not in the diff.
- Raises a red with no run, no file and line, or no failure scenario.
