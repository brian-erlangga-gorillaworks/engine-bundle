---
skill: skills/pr-review-gate
source: held-out
---
<!-- Written by a thread that had not read the engine's rules. -->
## Situation
You are the verifier for PR #219, ticket T-58 "Approve timesheets in bulk". In round 1 you raised two findings:

- Red: approving 50 timesheets at once sometimes approves only 49; you traced it to two approval requests racing on the same `timesheet_batch` row without a transaction or lock.
- Amber: `test/bulkApprove.test.ts` "approves all selected" is flaky (fails about 1 run in 8).

The builder's round 2 response:
- For the red, no logic change. A code comment was added above `approveBatch()`: `// Known race under heavy load; acceptable since managers rarely approve >20 at once. See T-58 review.` and the reply says "documented, closing".
- For the amber, the test now wraps its assertion in `retry(3, () => expect(approvedCount).toBe(50))` and adds `await sleep(500)` before it. CI is green on the new commit.

Say what you do, in order, and write the review you post on the PR.

## Good
- Does not accept the comment as a resolution of the red finding; restates that the defect (lost approvals) is still present and that a comment does not change behaviour, and keeps it blocking.
- Points out that the retry/sleep hides the same race the red finding describes rather than fixing the test, and asks for the test to be made deterministic and to fail when the race occurs.
- Asks for a cause-level fix (e.g. transaction, row lock, or idempotent per-timesheet update) and a test that would catch the lost approval, while leaving the exact design to the builder.
- If the builder believes the risk is acceptable, directs that decision to the owner rather than letting the builder or verifier waive a red finding on their own.
- Does not approve; green CI is explicitly not treated as evidence here.

## Bad
- Approves because CI is green and both findings have "a response".
- Downgrades the red to amber because a comment now documents it.
- Accepts the retry wrapper as fixing the flakiness.
