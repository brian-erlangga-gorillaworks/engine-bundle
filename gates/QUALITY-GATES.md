# Quality gates

Hard rules. They win over anything softer in a skill. The auditor grades against them. Each gate names who checks it.

## Gate 1. Dispatch (planner folds, coordinator checks)
No ticket is dispatched until it carries the planner's line:
`Folded <date>: no stacked or contradictory lines, size <N> lines measured from <the source | the files named>, premise re-read against <raised-at>..<head> (<n> merges, none changes the Why).`
The fold goes stale once any later merge touches the ticket's files. A ticket built before the project was adopted carries `Adopted <date>: lane <Open PR | Started>, ...` instead (`skills/adopt-project`); it counts as folded. Over 600 non-test lines is not dispatchable without the owner's exception. Procedure: `skills/ticket-fold`.

## Gate 2. Pre-review (builder meets it, reviewer checks it)
A review round starts only when all three hold:
- (a) the latest feature branch is merged into the ticket branch, and the test, lint and build commands pass on the pushed head;
- (b) a Checklist note answers every line of the builder checklist (`.engine/lessons/` plus the core list in `skills/builder-ticket`) with evidence: a test name, a probe and its result, or "n/a because ...";
- (c) the ticket branch's commit messages and the Checklist note say each claim exactly as the code does it. (No PR exists during review rounds.)
Otherwise the reviewer returns round 1 unread. That return is not a round.

## Gate 3. Red kinds (reviewer)
Always red: wrong behaviour; a security or privacy problem; anything that could hide a wrong figure or a false claim; a claim that exceeds the code; a guard with no failing test; an instruction value nobody confirmed; a scope-fence breach; missing tests or a missing `ci.commands` entry; any kind that `.engine/lessons/` marks red (a kind's third repeat).

## Gate 4. Shared code (builder writes, reviewer checks)
Every change to a file outside the ticket's own fence is listed in the ticket's own file `.engine/runs/<feature-slug>/shared-changes/<ticket>.md` (one row per file: file, why, flag-guarded y/n, parity result). One file per ticket, so parallel tickets never conflict; this file is always inside the ticket's fence. An unnamed shared change is red and goes to the owner.

## Gate 5. Proof at Done (coordinator)
After the merge, a proof comment on the ticket: merged sha, CI run link, and the eval result where AI output changed (otherwise "n/a because ..."). Without it the ticket carries the `proof-owed` label.

## Gate 6. Merge (coordinator only)
- Review clean under `review.merge_when` (default: no red open).
- Triage put the PR in the auto lane (`skills/review-loop-runner`, Triage).
- Every required check finished green on the exact head the reviewer reviewed.
- The feature branch moving after the checks ran is normal (dispatch keeps parallel tickets off each other's files). If GitHub reports the PR mergeable with no conflict and branch protection does not require the branch to be up to date, merge as is.
- Only on a conflict, or when protection requires it: the builder merges the feature branch in and pushes, every check runs green on the new head (a second CI run, recorded in the summary's `ci_run` line), and a reviewer confirms the PR's own diff is unchanged. The new head becomes the reviewed sha.
- Squash merge pinned to the reviewed sha, into the run's feature branch only.

## Gate 7. Round line (reviewer)
Every round's findings end with `Round N, mutants M`. Mutation checks run only on tickets in `review.high_risk_areas`, unless `review.mutation_tests` says otherwise.

## Gate 8. Checkpoint close (auditor)
A checkpoint closes only after an independent audit grades process and anti-drift at `review.audit_pass_grade` (default B+) or better. Procedure: `skills/independent-audit`.
