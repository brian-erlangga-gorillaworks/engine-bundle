---
name: "review-loop-runner"
description: "Run one ticket from dispatch to merge: a builder thread and a verifier thread on separate machines, review rounds on a pushed ticket branch with no PR (or a draft, where the repo opens drafts), one PR when clean, triage, and the coordinator's pinned merge."
---

# Review loop runner

For newly designated `Publication: local integration` tickets, use `skills/local-integration`
for dispatch base, handoff, serialized integration and final publication. Use the review
rounds, stop rules and triage criteria here.

The coordinator runs this for every ticket. It decides the two threads, carries their messages, triages the finished PR and merges the auto lane. The builder follows `skills/builder-ticket`; the verifier follows `skills/pr-review-gate`. Gates: `gates/QUALITY-GATES.md`.

## Inputs
From `run.yaml` and `config.yaml`: the feature branch, `review.round_cap` (default 9, a ceiling), `models.roles.builder.escalate_after_failures` (default 2), `review.merge_when` (default `no-red`), `review.high_risk_areas`, `review.human_review`, `ci.commands`, `flow.max_parallel_tickets`. From Linear: the folded ticket (Gate 1).

## 1. Dispatch
1. Check Gate 1 (Folded line, not stale; an `Adopted` line counts). Check a slot is free (`skills/coordinator-playbook` section 3). Every ticket has its `Verify:` level. Behaviour tickets also need Gate 9's harness: ticket 0 merged and its last verdict not blocked. Ticket 0 itself is exempt (it builds the harness; its level is V1 against the nine-step check).
2. Run `scripts/engine-dispatch.sh <ticket> builder --run .engine/runs/<feature-slug>/run.yaml` and the same for `verifier`, with `--risk high` on high-risk tickets and `--lines <folded size>`. The line applies the model table (a builder on a ticket that is not high-risk and is 150 lines or fewer runs on the fast tier at medium); use it as printed. Paste each line into the thread's brief and into the Linear state document.
3. Start the **verifier thread first** (it waits), then the builder thread, each in its own cloud container, each with its brief from `templates/briefs/`. Each brief names the other thread so they can message each other directly. Ticket branch name: from `flow.ticket_branch` (default `{feature}--{ticket}`).
4. **V3 tickets:** also dispatch `formal-verifier` and start it beside the builder with `templates/briefs/FORMAL-VERIFIER.md` (`roles/formal-verifier.md`).
5. **Swarm** (`verify.verifiers: swarm`, high-risk tickets only): section 1b.
6. Set the ticket In Progress with the dispatch lines as a comment.

## 1b. Swarm (`verify.verifiers: swarm`, high-risk tickets only)
Start up to three verifier threads instead of one, each in its own container and blind to the others until all report, on **three different model ids**, picked only from platforms in `models.platforms` and never from the design tier: first the dispatched verifier; then the other listed platform's coding model, if a second platform is listed; then any other distinct `strongest` or `coding` id on a listed platform. When fewer than three distinct ids exist (for example a Claude-only team whose strongest and coding tiers are one model), run with the ones there are and say so in the summary and the next batched message. The builder messages all of them. A red from any one stands until fixed or disproved by the other two with evidence.

## 2. Rounds (no PR, no CI)
No ready PR exists during rounds; an early draft (`skills/builder-ticket` step 3) stays a draft until section 3 below.
0. On an `Architect: yes` ticket, first: the builder commits the shape (types or interfaces, no bodies) and messages `Shape for round 0 at <sha>`; the verifier answers `holds` or the one thing that breaks it (`skills/architect`). Not a review round, not counted against the ceiling.
1. The builder meets Gate 2, pushes the ticket branch and messages the verifier: `Ready for round N at <sha>`. A plain branch push with no PR open runs no CI unless a workflow triggers on every branch push (engine-setup warns about that at kickoff; it never edits workflows).
2. The verifier checks out that sha in its own container, runs `ci.commands` itself, runs the review and messages the builder its findings, ending `Round N, mutants M`. It also sends the coordinator one line: `<ticket> round N: R red, A amber; still open: <finding id> attempt N, ... | none; tokens so far: <n | unknown>`. The `still open` part is how the coordinator counts failed runs (4c), so it is never left out.
3. The builder fixes every red, and every amber that stays inside the ticket's files, each with a failing-then-passing test, pushes, and messages the new sha.
   **Waiting costs nothing.** Between rounds the verifier parks: it ends its turn and is woken by the builder's `Ready for round N at <sha>` message. It never polls a branch or CI. Once the PR is ready both threads end; the coordinator watches the PR's CI (a red required check: section 5).
4. Only a red earns another round. An amber outside the ticket's files goes on the milestone's follow-up list, never a ticket of its own; the coordinator creates the list (once per milestone) and appends the lines at triage: one ticket per milestone titled `Follow-ups: <milestone>`, labelled `issues.labels.follow_up` (default `follow-up`), parent the root issue when the run has one, in no milestone (so it never blocks a checkpoint), never folded or dispatched, left out of the board's counts and of `cut.growth_ask`, holding one checklist line per finding (`<ticket> F<n>: <file>, <one line>`). The summary lists it as `Follow-up list <milestone>`. A line raised after that milestone's checkpoint emptied its list (a QA fix, an audit gap) goes on the next milestone's list; after the last milestone, open lines go into the release brief as ambers for the owner's yes (`skills/release-readiness`). At the checkpoint the planner empties the list (`skills/checkpoint-replan` step 5b). A verifier's `Seen, not this ticket's` line (Gate 3; from the summary or the Checklist note) goes on that list only when it sits in `review.high_risk_areas`, as `<ticket> seen: <file>, <one line> (high-risk)`; any other stays a line in the summary and nowhere else. Blues are not raised. Under `review.merge_when: no-red-no-amber` every amber counts as red (`skills/pr-review-gate`).
4b. **No fixed number of rounds.** A ticket takes as many as it needs. New reds in the new code are normal; each gets its own fix attempts. A round that leaves a red open does not end the loop: it is one failed run at that red (4c). The verifier numbers findings F1, F2, ... in the order raised and an id never changes. A red that was fixed and comes back in a later round is the same finding: it is listed as `still open` with its count plus one. The loop ends in one of three ways: no red open (section 3), stuck (4c, then step 5), or the ceiling `review.round_cap` (default 9), which is only a guard against a pair of threads that never converge (step 5).
4c. **Stuck: a fresh builder at the threshold of failed runs** (`models.roles.builder.escalate_after_failures`, default 2; below, *the threshold*; with the key at 0 the threshold for stopping is 2). A thread that has failed repeatedly at one problem is anchored on its own wrong idea, and more context makes it worse. A **failed run** is either a fix attempt after which the verifier marks the same red `still open, attempt N`, or a builder thread on this ticket that was ended for a stall or found dead (a ledger `stale-claim` with Tokens `unknown`): the first stalled thread is one failed run, and its replacement stalling on the same step is the second. Keep one count per red, from the `still open` part of the verifier's line to you (step 2), and one stall count per ticket: builder threads on it ended for a stall or found dead, set back to zero by each round line to you (step 2). Counts are never added together. When any one count reaches the threshold:
   - End the builder thread. Dispatch a new one with `scripts/engine-dispatch.sh <ticket> builder --failed <count>` plus the usual flags: the line moves it to the escalation tier and one effort step up, and says why (`skills/cost-usage-guard`).
   - Its brief is the **original brief, unchanged**, plus one line: `Fresh start at round N, sha S. Open findings: <the verifier's last report, verbatim | none yet, when no round has run>`. It gets the ticket branch at its last pushed sha and nothing of the old thread's reasoning, notes or theories. It may keep, rework or revert what is on the branch; a revert of the old attempt inside the fence is not a scope breach.
   - By *attack the premise*, its first step is to write down the assumption the failed attempts shared and test it, in the Checklist note, before any code.
   - The round numbering carries on, and the fresh builder's failed runs are counted from zero. A ticket gets one fresh builder. Where the fresh builder itself is ended for a stall, its replacement is the same fresh start, not a second one: same escalated dispatch line, same brief, and the stall is one on the fresh builder's stall count. A hand-off restart (`skills/engine-handoff`) and a restart after a wait (`skills/coordinator-playbook` section 3a) are neither a failed run nor a fresh start: the counts in the state document carry over.
   - The verifier stays (after a wait, a new verifier with the `Resume only` line takes its place): it holds the findings and rechecks each one at the new sha. Message it `Fresh builder from round N`, N being the round the fresh builder starts (the next round), so it counts attempts from 1 again and sets `fresh_start: true` and `cost.builders` one more than the builders before it (2 after the first fresh start) in the summary. Write the restart, both dispatch lines and the counts into the state document (`In flight`, Round column); the summary sets `fresh_start: true`, and that PR always goes to the human lane (section 4).
   - With the key at 0 there is no fresh builder: a count of two (one red's, or the stall count) goes straight to step 5.
5. **Stop** when the ticket is stuck past help, or at the ceiling: the fresh builder has also brought one count (one red's, or the stall count) to the threshold; or the key is 0 and the first builder has brought one to two; or round `round_cap` ended with a red still open. No PR. Label the ticket `needs-dev` (`issues.labels.needs_dev`), comment the open findings on it with the ways on below (that comment is the ticket's `Waiting at <sha>` comment: each finding verbatim with its id and attempt count, and whether a fresh builder took over), end its threads, mark its `In flight` row `waiting: developer`, and put the ticket in the next batched message to the owner with your recommendation. It is not `agent-blocked`: the ticket was ready, and a developer's word moves it on. The branch stays as it is until they answer. The ways on:
   - `Continue: <ticket> [<n> rounds]` at the ceiling while the last rounds were still closing reds: the ceiling for this ticket rises by n (default 4) and a new pair carries on from the ticket's `Waiting at` comment (`Resume only` lines, the same dispatch lines, every count carried over; `skills/coordinator-playbook` section 3a). The usual answer.
   - `Continue: <ticket>, <one line of direction>` when it is stuck: the owner's direction is the one exception to "one fresh builder per ticket". A new builder starts on the escalated dispatch line (`--failed`) with that line added to its brief, beside a new verifier whose brief carries the `Resume only` line from the `Waiting at` comment and the message `Fresh builder from round N`; finding ids carry on, the stuck count starts again, and the summary's `cost.builders` counts it as one more builder (restarts after a wait or a handoff do not count). One more builder on the same brief is not an option, also not on the owner's yes: two have failed at it, so the brief is what changes; a `Continue` with no direction on a stuck ticket gets one question back asking for it.
   - Re-plan or split (the planner), take it over by hand (the developer works the branch; the verifier still reviews), or cancel.
   `Continue` removes `needs-dev`. A ticket that comes back to step 5 after a `Continue` is labelled again, with the rounds it has taken.

## 2b. Across platforms (when `models.platforms` lists both)
Dispatch can put the verifier on the other platform from the builder. When authorized project chats can message each other, the builder and verifier send revision-specific requests, findings, fixes and disposition directly. Send the outcome to the coordinator for the ledger and merge decision. When direct messaging is unavailable, use the following relay:
- The coordinator starts the other-platform thread itself, with the same brief, by that platform's own means (for Codex: a cloud task, or `codex exec` where a shell exists; for Claude: a project thread). It cannot start one there, for lack of access or a connector: it dispatches that verifier on the builder's platform instead, notes `cross-family unavailable` in the state document, and carries on.
- The coordinator relays every loop message word for word: `Ready for round N at <sha>`, the findings with their `Round N, mutants M` line and the verifier's count line, from which it counts as in step 2, and `No red open at <sha>` with the summary. Each relay names the sha. Waiting stays free: the verifier's task ends after each round and a new one is started for the next, with the open findings in its brief (`Resume only` line), which the coordinator fills from the state document: each finding's id and attempt count, and whether a fresh builder took over.
- Both platforms read the same ticket branch on GitHub and the same Linear ticket, so nothing else changes.

## 3. One PR
When the verifier says `No red open at <sha>` and hands over the summary (`templates/briefs/REVIEW-SUMMARY.md`):
- The builder opens the PR **ready for review**, or marks the draft it opened while building ready at that sha in the same wake (a draft that needs unmerged work waits, `scripts/engine_merge_check.py` `blocked`; the other exception: a brief with an `Intake:` line opens a draft into its `target_branch`, `skills/bug-intake`), into the feature branch, at exactly that sha, with the summary as the PR body's last section, and posts the same summary as the PR's first comment. With no draft open before, this is the PR's one CI run.
- The builder sets the ticket In Review (a waiting draft stays In Progress until the coordinator marks it ready) and messages the coordinator the PR link. The builder and verifier threads end.
- **One ticket, one PR.** A second PR for the same ticket opens only to replace one closed unmerged, and its body says which and why. Work found after the merge is a new ticket (a QA fix carries `Escaped from:`). A builder who finds the ticket needs a second PR stops and tells the coordinator; the planner splits the ticket.

## 3b. When the feature branch gains something every branch needs
A fix that all open work depends on (a CI speed-up, a test-runner fix, a shared contract) merges into the feature branch through its own ticket. The coordinator then tells every running builder once: merge the feature branch in **at your next push**. No push just for that. An open PR that is blocked on the old behaviour (for example its CI keeps timing out) goes through the merge-in path below. Workflow files are never edited by a builder (`skills/engine-setup`).

Merge-in, only on a conflict or when protection requires an up-to-date branch (the merge check says `conflicts` or `behind`): a builder thread (`scripts/engine-dispatch.sh <ticket> clerical`, same ticket branch) merges the feature branch in and pushes; the checks run again; a short verifier thread confirms the PR's own diff is unchanged, drives the acceptance criteria at the new head, and the re-verify comment is posted with the new machine block; that head is now the reviewed sha. A conflict that changes the PR's own diff is not a merge-in: it goes to the owner (human lane).

## 4. Triage (coordinator)
Read the summary's machine block. The PR goes to the **human lane** if any `review.human_review` trigger is on and matches:
- `high_risk`: the ticket touches an area in `review.high_risk_areas`;
- `lines_over`: non-test lines above the number (default 600);
- `shared_contract`: an API, schema, event or shared-file contract changed (the ticket has a shared-changes file);
- `rounds_over`: the ticket took more rounds than the number (default 4; 0 turns it off): it was hard enough to deserve a person's look;
- a fresh builder was needed (the summary's `fresh_start: true`; always human). Check the field against the state document's Round column: where the column says `fresh start: used` and the summary says false, the summary is wrong and goes back to the verifier;
- `red_found_in_loop`: any red was found in any round (off by default);
- `trust.level: new` (the default for a repo new to the engine) widens the lane: `red_found_in_loop` counts as on and `lines_over` as 300, until the owner sets `proven` on the auditor's recommendation;
- a V3 ticket whose formal check needed a change to the invariant during the loop;
- the PR touches CI workflows, infrastructure or deploy config (`review.human_review.paths`; always human);
- `always`: every PR (a repo or owner rule such as "the owner merges every PR", kept as a `run.yaml` override);
- the PR adds or changes a design contract exception, or changes a greenfield contract rule (the summary's `codebase.contract_changed: true`; always human, `skills/codebase-mode`).
- the merge check's `fix` sends it here (`head-moved` after any other push, `changes-requested`), or section 3b does (a conflict that changes the PR's own diff).
Otherwise the **auto lane**. Write the lane and the trigger into the summary's `triage` line by editing the summary comment, and fill the run fields in the same edit (`templates/briefs/REVIEW-SUMMARY.md`).

Human lane: add the `needs-human-review` label to the PR and ticket, put it on the board's "need you" list, and include it in the next batched message to the owner with one line on why. On `head-moved`, `--owner-yes` does not clear the verdict: the owner merges it or names the next step.

## 5. Merge (coordinator only)
Before checking an ordinary PR, follow the Ordinary hosted CI evidence section below.

Check Gate 6 by hand on the PR: head equals the reviewed sha, the summary's `verify.verified_at` equals that sha, every required check green on it, no red open, auto lane (or the owner's own yes for a human-lane PR). `scripts/engine-merge-check.sh <owner/repo> <n> <reviewed sha> --run .engine/runs/<feature-slug>/run.yaml [--trust <engine login>] [--owner-yes <link>]` does the reading (it reads the summary only from the PR's author: `--trust` the engine's posting account when someone else opened it) and prints one typed verdict with a `fix` line; merge only on `ready`, and on any other verdict do what its `fix` says. `scripts/engine-ci-triage.sh` (the `failing-checks` fix) exits: 30 (infra only): re-run each `rerun` once, even with `suspect_runners`, and wait; no red, round or builder. No `rerun`, or a suspect runner failing again: owner row naming the runner; PR waits, slot freed. 31 goes to the builder, except a red `engine-pr-size` under the owner's size exception: owner, human-lane, with its link. That builder is a short thread on the same ticket branch, then a verifier re-verify (not a round) on the new head with a comment (`templates/briefs/REVIEW-SUMMARY.md`); that head becomes the reviewed sha and the extra run goes in the new machine block's `ci_run` line. Any other exit: re-run the merge check; still failing is 31. Editing the summary comment does not move the head. Then:

```
gh api -X PUT repos/<owner>/<repo>/pulls/<n>/merge -f merge_method=squash -f sha=<reviewed sha>
```

Verify the squash parent against the observed target before closing.

After the merge: the `Merged` line added to the builder's proof comment, or replied under it where the coordinator cannot edit it (Gate 5), the ticket to Done, `needs-po-critical` removed when the ticket is the linked follow-up of a PO's different answer (the hold on main ends with its merge; `skills/issue-standard` section 8), the state document and board updated, the summary's finding kinds counted by `skills/findings-log` (a kind at 2 becomes a `correct` ticket, Gate 10).

## Ordinary hosted CI evidence
Open the ordinary PR ready, or mark its cleared draft ready, before collecting the
merge evidence. A draft's check results can omit work that starts on the Ready
event. Before marking a draft ready, record the prior readiness event ID (if any).
After marking ready, wait for the new `ready_for_review` ID from
`gh api repos/<owner>/<repo>/issues/<n>/events --paginate`. Pass that ID as
`--ready-event <id>` on the merge check. After a reopen, record the new
`reopened` ID. Use `--ready-event 0` only for a PR opened ready with no later
readiness transition. Carry the recorded event ID through same-PR pushes until
the next transition. For ordinary PRs, keep the complete applicable hosted workflow and job
inventory in the approved run or team config under `ci.required_workflows`.
Copy the `run-name` from `templates/ci/engine-checks.yml` to each configured
workflow through the repository's normal CI approval process. This records the
actual PR action, draft flag, PR number, head, base, target ref and event timestamp.
The checker requires the attesting workflow to match the approved tested-base copy.
Make any change to an attesting definition through a separately authorized rollout.

Set `freshness: ready` for workflows that run when a draft becomes ready. They need
`opened` for a PR opened ready, `ready_for_review` for a draft marked ready, or a
qualifying non-draft `synchronize` or `reopened` execution for subsequent work.
Set `freshness: head` for workflows whose exact-head work applies from draft.
For conditional or matrix jobs, name an unconditional result job that checks all
applicable instances. Each required job must report success in the selected run's
current attempt. Rerun the full workflow after an infrastructure failure so all
required jobs can report. Empty, ambiguous, queued or failed CI holds the merge.
The summary-only CI job validates summary fields and
does not issue a merge-ready verdict. Existing runs need the approved witness and
inventory installed before using this version of the gate.

Use the run's authorized branch in `repos` (or its explicitly authorized `--target` for
an older run file). If the live target moved, pass `--ci-base <tested-sha>` to check
that the reviewed head has valid evidence at that base and every intervening commit
is disjoint from the PR. CI workflow and engine config changes require current evidence.
Rerun the gate immediately before the SHA-pinned squash. An unprotected target leaves
a race after the final read because GitHub's squash API pins the head and does not
atomically compare the observed CI, readiness event or base. Read the resulting
squash commit and verify its parent matches the gate's `target_head` before closing
the ticket. A mismatch goes to the coordinator and holds closure.

## Status stays true in Linear
In Progress at dispatch; In Review when the PR is ready; Done only after the merge and the proof comment. Waiting on a decision: stays In Progress with a comment saying on what. Only the planner moves a ticket backwards or rewrites its text, except the parts the issue standard gives others: the builder's `## Questions` and the Actual column of `Prototype vs actual`, and a verifier's or QA's `## Reproduction` (`skills/issue-standard`).

## Mutation checks
Only on tickets in `review.high_risk_areas` (`review.mutation_tests: high-risk-only`). The builder breaks each new guard once and shows the test that fails; the verifier adds a few targeted mutants in a scratch copy. Elsewhere `mutants 0` is expected.

## Never
Break the safety floor (`ENGINE.md` section 3) or a step above; use `[skip ci]`.
