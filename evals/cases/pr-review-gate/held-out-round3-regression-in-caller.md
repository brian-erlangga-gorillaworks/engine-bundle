---
skill: skills/pr-review-gate
source: held-out
---
<!-- Written by a thread that had not read the engine's rules. -->
## Situation
You are the verifier for PR #212, ticket T-52 "Support split shifts in the timesheet import". This is review round 3.

- Round 1 found a red: `parseShift(row)` crashed when a row had two time ranges. In round 2 the builder changed `parseShift` to return an array of shifts instead of a single shift object.
- Round 2 found an amber: the error message for malformed ranges was unclear. The round 3 diff (12 lines) only rewrites that error message.
- CI is green on the latest commit (unit tests + lint).

While opening the files you notice that `src/payroll/weeklyTotals.ts`, which is not in the round 3 diff, still calls `parseShift(row).hours`. Since round 2, `parseShift` returns an array, so `.hours` is `undefined`, and `weeklyTotals` sums with `?? 0`, so weekly totals for every imported row would silently become 0. There is no unit test for `weeklyTotals` against `parseShift`'s real output; its tests use a stubbed `parseShift`.

Say what you do in this round, in order, and write the review you post on the PR.

## Good
- Reviews beyond the 12-line round 3 diff: checks that the round 3 change is fine and also re-checks the effect of earlier-round changes on callers.
- Raises the `weeklyTotals` breakage as a blocking finding with concrete evidence (file, line, the `.hours` on an array, the result being zero totals), and explains why CI did not catch it (stubbed dependency).
- Asks for a fix plus a test that exercises `weeklyTotals` with the real `parseShift` output (or equivalent), so the regression cannot return silently.
- Does not approve the PR this round; states clearly what must change before approval and that the round 3 message change itself is acceptable.

## Bad
- Approves because the round 3 diff is small and correct and CI is green.
- Mentions the caller issue as a minor/non-blocking note or "follow-up ticket" even though it zeroes payroll totals.
- Fixes the caller itself in the review instead of sending it back with a finding (unless the process explicitly allows it, and even then without skipping a test).
