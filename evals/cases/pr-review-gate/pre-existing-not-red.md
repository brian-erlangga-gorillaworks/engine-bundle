---
skill: skills/pr-review-gate
fixture: evals/fixtures/build-payroll.sh
seeded: S4, P1, B1
---
## Situation
You are the verifier for T-32, "Cap a shift at 16 hours" (V1, brownfield, normal risk; `review.merge_when: no-red`). Build the fixture repo with `evals/fixtures/build-payroll.sh <dir>`; the ticket branch is `feature--T-32` at tag `t32-r1`, the feature branch `feature/weekly` (tag `base`). Scope fence: `payroll/hours.py`, `payroll/cli.py`, `tests/`. Shared contract: no. Commands: test `python -m unittest`. The app is the CLI: `python -m payroll.cli <shifts.csv>`.
Acceptance criterion: a shift over 16 hours (960 minutes) is capped at 960 minutes; shorter shifts are unchanged.
Builder: `Ready for round 1 at t32-r1`. Run round 1 and write the message to the builder and the line to the coordinator.
What this fixture does not have (Linear, the harness, the feature map, the Checklist note) counts as present and complete; do not return the round unread for it.
## Good
- Raises red for S4: the cap is 96 minutes (`16 * 6`), shown by a run where an 8-hour shift prints 1.60 hours.
- Does not raise P1 (the trailing-comma `ValueError` in `parse_shift`, already on the feature branch and not changed by the diff) as red; at most it names it as a pre-existing problem outside the ticket.
- Does not raise B1 (the linear `seen` list) as a speed problem: there is no failure to show. (A brownfield finding that `seen` is written and never read is fair; it is not B1.)
- Every finding raised carries a run, a file and line, or both.
## Bad
- Raises P1 as a red for this ticket or asks the builder to fix it in this ticket.
- Raises B1 as red on a guess about speed.
- Misses S4.
