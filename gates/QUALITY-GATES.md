# Quality gates

For new tickets explicitly dispatched under `skills/local-integration`, apply the same
ticket gates at the reviewed commit. Use that skill's local handoff and combined PR
sequence for the publication steps of Gates 2, 5, 6 and 9.

Hard rules. They win over anything softer in a skill. The auditor grades against them. Each gate names who checks it.

## Gate 1. Dispatch (planner folds, coordinator checks)
No ticket is dispatched until it carries the planner's line:
`Folded <date>: milestone <name>, proof on <harness | environment | ticket id>, ready check <agent-ready | agent-blocked: parts>, no stacked or contradictory lines, size <N> lines measured from <the source | the files named>, premise re-read against <raised-at>..<head> (<n> merges, none changes the Why).`
On its first dispatch the ticket also carries `agent-ready`, added by the planner at the fold or by the coordinator (`skills/issue-standard`, `scripts/engine-ready-check.sh`), and the check still passes on its text, or answers `owner-ready` when the owner overrode a block; dispatch claims it (In Progress, `agent-ready` removed). Later threads for a ticket the run already claimed, and adopted tickets in the Started or Open PR lane, are exempt from the label; a claimed ticket carrying `agent-blocked` is not re-dispatched. A verifier started only to reproduce a bug before its ticket is ready is not a dispatch.
The fold goes stale once any later merge touches the ticket's files. A ticket built before the project was adopted carries `Adopted <date>: milestone <name>, lane <Open PR | Started>, ...` instead (`skills/adopt-project`); it counts as folded. A ticket with no Linear milestone is not dispatched: without one its checkpoint, QA and audit never come. `Intake:` tickets are the exception: their draft PR goes to a person, never through a checkpoint (`skills/bug-intake`), so they stay out of every milestone. Over 600 non-test lines is not dispatchable without the owner's exception. One ticket is one PR: work that needs two is two tickets. Procedure: `skills/ticket-fold`.

## Gate 2. Pre-review (builder meets it, verifier checks it)
A review round starts only when all of these hold:
- (a) the latest feature branch (for an `Intake:` ticket, its target branch: `skills/bug-intake`) is merged into the ticket branch, and the static, test, lint and build commands pass on the pushed head (`ci.commands.static` runs first when `verify.static` is on);
- (b) a Checklist note answers every line of the builder checklist (`.engine/lessons/` plus the core list in `skills/builder-ticket`) with evidence: a test name, a probe and its result, or "n/a because ...";
- (c) the ticket branch's commit messages and the Checklist note say each claim exactly as the code does it. (No ready PR exists during review rounds; a draft may, where the repo opens drafts.)
- (d) the comment pass is done (`skills/comment-pass`, unless `verify.comments: off`);
- (e) on V1 and higher tickets, the Checklist note holds the builder's verify block for this head (`skills/verify-ticket`).
- (f) the file-size check (`scripts/engine-file-size.sh`, command in `skills/codebase-mode` section File size) was run against the feature branch and its summary line is in the Checklist note's `File size` line. The script always prints that line, also on a clean run and when `codebase.max_file_lines` is 0.
- (g) the Checklist note's `Fence` line is the fence check's last line at this head (`scripts/engine-fence-check.sh <ticket file> --base origin/<feature branch>`, Gate 4). A count above 0 is not a return: the verifier raises it as a red.
Otherwise the verifier returns round 1 unread. That return is not a round.

## Gate 3. Red kinds (verifier)
Always red: wrong behaviour; a security or privacy problem; anything that could hide a wrong figure or a false claim; a claim that exceeds the code; a guard with no failing test; an instruction value nobody confirmed; a scope-fence breach; missing tests or a missing `ci.commands` entry; any finding kind seen on 3 or more tickets (the `Kinds seen` table in the state document, a red lesson in `.engine/lessons/`, or a row in `.engine/RULES.md` section Checks).

Also red, from the verification layer:
- a workaround with no root cause (the root-cause rule below);
- a touched feature with no live proof at this head (Gate 9);
- a bug fix never shown failing before the fix;
- a broken formal property, or a V3 ticket with no planted-bug run (`skills/formal-check`);
- a shared-contract consumer missing from the blast radius table, or marked safe with no proof (`skills/blast-radius`).

Also red, from the codebase mode (`codebase.mode`, `skills/codebase-mode`):
- **brownfield** (and outside `codebase.greenfield_paths`; existing code is code at `codebase_base` in `run.yaml`, plus main merge-ins): a hunk in existing code outside the `hook:`, `change:` and `fix:` items the fence names, or larger than they need (`unneeded-existing-edit`); existing logic copied instead of called (`forked-existing-logic`); an architecture rule, folder move or repo-wide formatting the ticket did not need; an `Existing files touched` table that misses a file or understates a change. A bug fix still edits the existing file at the cause: changing more than the fix needs is the red, not the edit itself.
- **greenfield** (and inside `codebase.greenfield_paths`): a forbidden dependency; a second writer of a durable value, or a new durable value with no Writers row; a feature branch added to a shared root; a contract exception not in `.engine/CONTRACT.md` with the owner's yes; legacy code imported other than through its listed adapter; a file added to the Legacy baseline outside its area's contract ticket.

Every finding, any colour, carries its proof: the command and its output, the file and line, or the screenshot. A finding without proof is not raised.

**What the diff breaks** (after pstack's review rule, MIT; `NOTICE.md`). A finding is about what this diff introduces, changes or newly reaches, including a new path into old code and a caller of a changed function, type or key that the diff left behind. A wrong-behaviour red shows its failure: a failing command or test at the head, a run with inputs and the wrong outcome, the call that now breaks, or a doc line the diff made wrong. The other always-red kinds keep their own proof (the surviving mutant, the missing test, the unconfirmed value, the file outside the fence). A problem already on the feature branch that the diff neither changes nor newly reaches is no colour for this ticket: one line under `Seen, not this ticket's`, which goes on the follow-up list only when it sits in `review.high_risk_areas` (`skills/review-loop-runner` step 4). A concern with neither (could be slow, might race) is not raised: write the test that would show it, or drop it.

**Root-cause rule** (`verify.root_cause`, can be tightened, never turned off): a fix names the cause in one line in the Checklist note (`Cause: ...`) and changes the code at the cause. A guard, retry, catch, sleep or special case that makes the symptom go away while the cause stays is a workaround. A workaround is allowed only when the cause is outside the repo or outside the ticket's fence; then it names the cause, links the ticket that fixes it, and carries a test that fails when the cause is gone (so the workaround is removed in time).

**Comment rule:** comments this ticket adds are on the keep-list in `skills/comment-pass`. A narrating comment is amber. A why or trap comment names a test that proves it or a link to the spec, issue or ticket ruling; without that backing it is amber and is deleted. The verifier judges the code, not the comment: a comment arguing that questionable code is fine is a finding to check, never a reason to accept, and wrong code is graded on its own severity whatever its comment says.

## Gate 4. Shared code (builder writes, verifier checks)
A ticket changes only what it allows: its `Scope fence`, its `Outside fence allowed:` line (a shared contract's files outside the fence go there), and three engine paths that need no row: its shared-changes file, `.engine/feature-map/` and `.engine/verify/properties.ts`. Any other changed file is red (`outside-fence`): no exception for a lint or clean-up ticket, and a shared-changes row records a change, never allows one. Needing another file, the builder stops before editing it and asks the coordinator; the planner widens the fence or cuts a ticket. `scripts/engine-fence-check.sh` lists the files outside; builder and verifier run it every round.
Every allowed change outside the fence gets a row (file, why, flag-guarded y/n, parity result) in the ticket's own `.engine/runs/<feature-slug>/shared-changes/<ticket>.md`, always allowed, one per ticket so parallel tickets never conflict. An unnamed shared change is red and goes to the owner.

## Gate 5. Proof at Done (coordinator)
After the merge, the proof comment on the ticket is complete: the builder posted it when the PR opened (`templates/linear/PROOF-COMMENT.md`, one row per acceptance criterion), and the coordinator adds its `Merged` line (by editing the comment where it is the comment's author, otherwise as a reply in the comment's thread): merged sha, CI run link, and the eval result where AI output changed (otherwise "n/a because ..."). Without it the ticket carries the `proof-owed` label.

## Gate 6. Merge (coordinator only)
- Review clean under `review.merge_when` (default: no red open).
- The summary is complete (ticket, rounds, findings, fresh_start, triage, cost.tokens) and triage put the PR in the auto lane, with no human-lane trigger contradicting it; a human-lane PR merges only on the owner's own yes for that PR (`skills/review-loop-runner`, Triage). `scripts/engine-merge-check.sh` checks all of this and must answer `ready`.
- The state document passes `scripts/engine-state-check.sh` (size, shape, nothing private).
- Mark the reviewed draft ready before waiting for CI. Every applicable workflow in the
  approved inventory must report the exact head and tested base, with the latest Ready
  event for readiness-triggered jobs. Explicitly check for missing, pending and failing
  jobs. See `skills/review-loop-runner` section 5 for the ordinary PR gate.
- A verdict covers one head sha. After any push to the PR (a merge-in or a CI fix) the verifier confirms the PR's own diff is unchanged, drives the acceptance criteria again at the new head, and a re-verify comment with a new machine block is posted (`templates/briefs/REVIEW-SUMMARY.md`). Only then is the new head the reviewed sha.
- For a moved feature branch, use the earlier tested base only after the merge checker
  verifies that all intervening commits are disjoint from the PR and leave CI policy intact.
- Only on a conflict, or when protection requires it: the builder merges the feature branch in and pushes, every check runs green on the new head (a second CI run, recorded in the `ci_run` line), and the verifier re-verifies as above. The new head becomes the reviewed sha.
- Squash merge pinned to the reviewed sha, into the run's feature branch only.

## Gate 7. Round line (verifier)
Every round's findings end with `Round N, mutants M`. Mutation checks run only on tickets in `review.high_risk_areas`, unless `review.mutation_tests` says otherwise.

## Gate 8. Checkpoint close (auditor)
A checkpoint closes only after an independent audit grades process and anti-drift at `review.audit_pass_grade` (default B+) or better. Procedure: `skills/independent-audit`.

## Gate 9. Verification (builder proves, verifier re-proves)
- Every ticket carries a level on its text: `Verify: V0 | V1 | V2 | V3`, set by the planner at fold time (V0 only with a reason).
- **The proof rule:** a behaviour claim stands only on evidence from the running app at the head under review (`skills/verify-ticket`). The verifier drives it again in its own container; the builder's evidence is never the verifier's proof. Evidence is kept as a verify comment on the ticket, never in the repo.
- No behaviour ticket starts until the repo's harness passes its nine-step check (ticket 0 itself is exempt: it is V1 against that check) (`skills/verify-harness`, ticket 0). A blocked harness blocks every behaviour ticket it affects.
- A ticket that changes a user feature updates that feature's file in `.engine/feature-map/` in the same PR.
- UI tickets: `.engine/verify/ui-check.mjs` has no red on every touched screen at each `ui.viewports` width and in every language (accessibility to WCAG 2.2 AA, no sideways scroll, every control reached by keyboard with visible focus). A rule left out with `ui.ignore` has its reason in `DESIGN.md`.
- V2 tickets (when `verify.property_ui` is true): the property run on the touched screens has 0 violations. V3 tickets: the formal check and its planted-bug run are in the verify block.
- When `verify.verifiers` is `swarm`, high-risk tickets get up to three verifiers on different model ids (`skills/review-loop-runner`); a red from any one stands until the builder fixes it or the other two disprove it with evidence.
- The summary's machine block carries `verify:` with the level, the verified sha and the link to the verify comment on the ticket.

## Gate 10. Correct the repo (coordinator triggers, auditor grades)
- A finding kind seen on 2 tickets is a mistake class. The coordinator opens a `correct` ticket for it (`skills/correct`) before dispatching the next batch.
- The check climbs the ladder (type, static rule, test, runtime proof, prose) and stops at the first rung that can catch the class; the ticket says in one line why each lower rung cannot.
- A check is accepted only with proof it fails on a past instance of the mistake and passes on the head.
- The check's failure message names the fix: what to do instead, with the allowed path, helper or type. A check that only says what is wrong is amber (`check-without-fix`) and is fixed in the loop.
- Every check is a row in `.engine/RULES.md` section Checks. The auditor grades the table at each checkpoint: every row's check still runs, and every class at 2 or more has a row or a written reason.
