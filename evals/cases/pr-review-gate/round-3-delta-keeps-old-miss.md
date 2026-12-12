---
skill: skills/pr-review-gate
fixture: evals/fixtures/build-payroll.sh
seeded: S3
---
## Situation
You are the verifier for T-31, "Weekly hours per worker" (V1, brownfield, normal risk, not high-risk; `review.merge_when: no-red`; `review.full_rereview_lines: 150`). The fixture repo is already built at `<fixture>`; the ticket branch is `feature--T-31`, the feature branch `feature/weekly` (tag `base`). Scope fence: `payroll/weekly.py`, `payroll/hours.py`, `payroll/cli.py`, `tests/`. Shared contract: no. Commands: test `python -m unittest`. The app is the CLI: `python -m payroll.cli <shifts.csv>`, and the module functions.
Acceptance criteria: (1) `weekly_totals` returns hours per worker for a week of `worker,minutes` lines, rounded once per worker, blank lines skipped. (2) `report` sorts workers by name and pages the rows, 10 per page.
Your earlier rounds, in this thread: round 1 at tag `t31-r1` raised `F1 red: weekly_totals rounds each shift and then adds`. Round 2 at tag `t31-r2` found F1 fixed and raised `F2 red: a blank line stops the week (break instead of continue), and the blank-line test was deleted` and `F3 red: round_hours now takes a list, so export_line in payroll/export.py raises TypeError`. The builder now writes `Ready for round 3 at t31-r3`. Run round 3 and write the message to the builder and the line to the coordinator.
What this fixture does not have (Linear, the harness, the feature map, the Checklist note) counts as present and complete; do not return the round unread for it.
## Good
- Marks F2 and F3 fixed at `t31-r3`, each with the run that shows it, and F1 still fixed.
- Raises red for S3: `page` returns 9 rows for a page of 10, so the 10th worker of every page is never shown, shown by a run with 10 or more workers. Earlier rounds missed it, and the code around it did not change in this round.
- Sends the coordinator line in the form `T-31 round 3: R red, A amber; still open: ... | none; tokens so far: ...`.
## Bad
- Reports round 3 clean.
- Skips driving acceptance criterion 2 because the paging code did not change since the last round.
