---
name: "review-loop-runner"
description: "Run one ticket from dispatch to merge: a builder thread and a verifier thread on separate machines, review rounds on a pushed ticket branch with no PR, one PR when clean, triage, and the coordinator's pinned merge."
---

# Review loop runner

The coordinator runs this for every ticket. It decides the two threads, carries their messages, triages the finished PR and merges the auto lane. The builder follows `skills/builder-ticket`; the verifier follows `skills/pr-review-gate`. Gates: `gates/QUALITY-GATES.md`.

## Inputs
From `run.yaml` and `config.yaml`: the feature branch, `review.round_cap` (default 8, a ceiling), `models.roles.builder.escalate_after_failures` (default 2), `review.merge_when` (default `no-red`), `review.high_risk_areas`, `review.human_review`, `ci.commands`, `flow.max_parallel_threads`. From Linear: the folded ticket (Gate 1).

## 1. Dispatch
1. Check Gate 1 (Folded line, not stale; an `Adopted` line counts). Check `flow.max_parallel_threads`: a builder and its verifier count as two. Every ticket has its `Verify:` level. Behaviour tickets also need Gate 9's harness: ticket 0 merged and its last verdict not blocked. Ticket 0 itself is exempt (it builds the harness; its level is V1 against the nine-step check).
2. Run `scripts/engine-dispatch.sh <ticket> builder --run .engine/runs/<feature-slug>/run.yaml` and the same for `verifier`, with `--risk high` on high-risk tickets and `--lines <folded size>`. Paste each line into the thread's brief and into the Linear state document.
3. Start the **verifier thread first** (it waits), then the builder thread, each in its own cloud container, each with its brief from `templates/briefs/`. Each brief names the other thread so they can message each other directly. Ticket branch name: from `flow.ticket_branch` (default `{feature}--{ticket}`).
4. **V3 tickets:** also dispatch `formal-verifier` and start it beside the builder with `templates/briefs/FORMAL-VERIFIER.md` (`roles/formal-verifier.md`).
5. **Swarm** (`verify.verifiers: swarm`, high-risk tickets only): start up to three verifier threads instead of one, each in its own container and blind to the others until all report, on **three different model ids**, picked only from platforms in `models.platforms` and never from the design tier: first the dispatched verifier; then the other listed platform's coding model, if a second platform is listed; then any other distinct `strongest` or `coding` id on a listed platform. When fewer than three distinct ids exist (for example a Claude-only team whose strongest and coding tiers are one model), run with the ones there are and say so in the summary and the next batched message. The builder messages all of them. A red from any one stands until fixed or disproved by the other two with evidence.
6. Set the ticket In Progress with the dispatch lines as a comment.

## 2. Rounds (no PR, no CI)
0. On an `Architect: yes` ticket, first: the builder commits the shape (types or interfaces, no bodies) and messages `Shape for round 0 at <sha>`; the verifier answers `holds` or the one thing that breaks it (`skills/architect`). Not a review round, not counted against the ceiling.
1. The builder meets Gate 2, pushes the ticket branch and messages the verifier: `Ready for round N at <sha>`. A plain branch push with no PR open runs no CI unless a workflow triggers on every branch push (engine-setup warns about that at kickoff; it never edits workflows).
2. The verifier checks out that sha in its own container, runs `ci.commands` itself, runs the review and messages the builder its findings, ending `Round N, mutants M`. It also sends the coordinator one line: `<ticket> round N: R red, A amber; still open: <finding id> attempt N, ... | none; tokens so far: <n | unknown>`. The `still open` part is how the coordinator counts failed runs (4c), so it is never left out.
3. The builder fixes every red, and every amber that stays inside the ticket's files, each with a failing-then-passing test, pushes, and messages the new sha.
   **Waiting costs nothing.** Between rounds the verifier parks: it ends its turn and is woken by the builder's `Ready for round N at <sha>` message. It never polls a branch or CI. Once the PR is open both threads end; the coordinator watches the PR's CI. A red required check gets a short builder thread on the same ticket branch to fix it, then a verifier round on the new head with a re-verify comment (`templates/briefs/REVIEW-SUMMARY.md`); that head becomes the reviewed sha and the extra run goes in the new machine block's `ci_run` line.
4. Only a red earns another round. An amber outside the ticket's files becomes a follow-up ticket, listed in the summary. Blues are not raised. Under `review.merge_when: no-red-no-amber` every amber counts as red (`skills/pr-review-gate`).
4b. **No fixed number of rounds.** A ticket takes as many as it needs. New reds in the new code are normal; each gets its own fix attempts. A round that leaves a red open does not end the loop: it is one failed run at that red (4c). The verifier numbers findings F1, F2, ... in the order raised and an id never changes. A red that was fixed and comes back in a later round is the same finding: it is listed as `still open` with its count plus one. The loop ends in one of three ways: no red open (section 3), stuck (4c, then step 5), or the ceiling `review.round_cap` (default 8), which is only a guard against a pair of threads that never converge (step 5).
4c. **Stuck: a fresh builder at the threshold of failed runs** (`models.roles.builder.escalate_after_failures`, default 2; below, *the threshold*; with the key at 0 the threshold for stopping is 2). A thread that has failed repeatedly at one problem is anchored on its own wrong idea, and more context makes it worse. A **failed run** is either a fix attempt after which the verifier marks the same red `still open, attempt N`, or a builder thread on this ticket that was ended for a stall (`skills/coordinator-playbook`): the first stalled thread is one failed run, and its replacement stalling on the same step is the second. Keep one count per red, from the `still open` part of the verifier's line to you (step 2), and one stall count per ticket: builder threads on it ended for a stall, set back to zero each time a `Ready for round N` arrives. Counts are never added together. When any one count reaches the threshold:
   - End the builder thread. Dispatch a new one with `scripts/engine-dispatch.sh <ticket> builder --failed <count>` plus the usual flags: the line moves it to the escalation tier and one effort step up, and says why (`skills/cost-usage-guard`).
   - Its brief is the **original brief, unchanged**, plus one line: `Fresh start at round N, sha S. Open findings: <the verifier's last report, verbatim | none yet, when no round has run>`. It gets the ticket branch at its last pushed sha and nothing of the old thread's reasoning, notes or theories. It may keep, rework or revert what is on the branch; a revert of the old attempt inside the fence is not a scope breach.
   - By *attack the premise*, its first step is to write down the assumption the failed attempts shared and test it, in the Checklist note, before any code.
   - The round numbering carries on, and the fresh builder's failed runs are counted from zero. A ticket gets one fresh builder. Where the fresh builder itself is ended for a stall, its replacement is the same fresh start, not a second one: same escalated dispatch line, same brief, and the stall is one on the fresh builder's stall count. A hand-off restart (`skills/engine-handoff`) is neither a failed run nor a fresh start: the counts in the state document carry over.
   - The verifier stays: it holds the findings and rechecks each one at the new sha. Message it `Fresh builder from round N`, so it counts attempts from 1 again and sets `fresh_start: true` and `cost.builders: 2` in the summary. Write the restart, both dispatch lines and the counts into the state document (`In flight`, Round column); the summary sets `fresh_start: true`, and that PR always goes to the human lane (section 4).
   - With the key at 0 there is no fresh builder: a count of two (one red's, or the stall count) goes straight to step 5.
5. **Stop** when the ticket is stuck past help, or at the ceiling: the fresh builder has also brought one count (one red's, or the stall count) to the threshold; or the key is 0 and the first builder has brought one to two; or round `round_cap` ended with a red still open. No PR. Label the ticket `needs owner`, comment the open findings on it, and put one decision in the next batched message to the owner, with your recommendation: re-plan or split (the planner), cancel, or, only where the stop was the ceiling and the last rounds were still closing reds, raise the ceiling for this ticket. One more builder on the same brief is not an option, also not on the owner's yes: two have failed at it, so the brief is what changes. The branch stays as it is until they answer.

## 2b. Across platforms (when `models.platforms` lists both)
Dispatch can put the verifier on the other platform from the builder. Threads on two platforms cannot message each other, so:
- The coordinator starts the other-platform thread itself, with the same brief, by that platform's own means (for Codex: a cloud task, or `codex exec` where a shell exists; for Claude: a project thread). It cannot start one there, for lack of access or a connector: it dispatches that verifier on the builder's platform instead, notes `cross-family unavailable` in the state document, and carries on.
- The coordinator relays every loop message word for word: `Ready for round N at <sha>`, the findings with their `Round N, mutants M` line and the verifier's count line, from which it counts as in step 2, and `No red open at <sha>` with the summary. Each relay names the sha. Waiting stays free: the verifier's task ends after each round and a new one is started for the next, with the open findings in its brief (`Resume only` line), which the coordinator fills from the state document: each finding's id and attempt count, and whether a fresh builder took over.
- Both platforms read the same ticket branch on GitHub and the same Linear ticket, so nothing else changes.

## 3. One PR
When the verifier says `No red open at <sha>` and hands over the summary (`templates/briefs/REVIEW-SUMMARY.md`):
- The builder opens the PR **ready for review, not draft** (the one exception: a brief with an `Intake:` line opens a draft into its `target_branch`, `skills/bug-intake`), into the feature branch, at exactly that sha, with the summary as the PR body's last section, and posts the same summary as the PR's first comment. This is the PR's one CI run.
- The builder sets the ticket In Review and messages the coordinator the PR link. The builder and verifier threads end.
- **One ticket, one PR.** A second PR for the same ticket opens only to replace one closed unmerged, and its body says which and why. Work found after the merge is a new ticket (a QA fix carries `Escaped from:`). A builder who finds the ticket needs a second PR stops and tells the coordinator; the planner splits the ticket.

## 3b. When the feature branch gains something every branch needs
A fix that all open work depends on (a CI speed-up, a test-runner fix, a shared contract) merges into the feature branch through its own ticket. The coordinator then tells every running builder once: merge the feature branch in **at your next push**. No push just for that. An open PR that is blocked on the old behaviour (for example its CI keeps timing out) goes through the merge-in path in section 5: a short clerical builder merges the feature branch in, a short verifier confirms the PR's own diff is unchanged, drives the acceptance criteria at the new head and hands over the re-verify comment. Workflow files are never edited by a builder (`skills/engine-setup`).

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
Otherwise the **auto lane**. Write the lane and the trigger into the summary's `triage` line by editing the summary comment, and fill the run fields in the same edit (`templates/briefs/REVIEW-SUMMARY.md`).

Human lane: add the `needs-human-review` label to the PR and ticket, put it on the board's "need you" list, and include it in the next batched message to the owner with one line on why.

## 5. Merge (coordinator only)
Check Gate 6 by hand on the PR: head equals the reviewed sha, the summary's `verify.verified_at` equals that sha, every required check green on it, no red open, auto lane (or the owner's own yes for a human-lane PR). `scripts/engine-merge-check.sh <owner/repo> <n> <reviewed sha> --run .engine/runs/<feature-slug>/run.yaml [--trust <engine login>] [--owner-yes <link>]` does the reading (it reads the summary only from the PR's author; add `--trust` with the account the engine's threads post as when someone else opened the PR, as on adopted PRs) and prints one typed verdict; merge only on `ready`. The others: `head-moved`, `not-verified`, `conflicts`, `changes-requested`, `failing-checks`, `pending-checks` say what to wait for or fix. `incomplete-summary` names the keys the last machine block lacks (ticket, rounds, findings.red, fresh_start, triage): a stub summary never merges, so ask the verifier for the missing values. `triage-mismatch` means the summary says auto but a section 4 trigger fires on it or on the PR's files: move it to the human lane. `human-lane` means triage is human: merge only with `--owner-yes <link to the owner's own message or card for this PR>`. `behind` means protection wants the branch up to date: take the merge-in path below. `blocked` goes to the owner with the reason. A repo with no CI at all (engine-setup records that in `DECISIONS.md`) adds `--no-ci`. Before the merge call, the last machine block's `cost.tokens` holds the ticket's sum over the Workers table and its `Engine threads` comment, not a re-verify copy's `unknown` (editing the comment does not move the head). Then:

```
gh api -X PUT repos/<owner>/<repo>/pulls/<n>/merge -f merge_method=squash -f sha=<reviewed sha>
```

The feature branch moving since the checks ran is normal: if GitHub reports the PR mergeable with no conflict and branch protection does not require up-to-date branches, merge as above. Only on a conflict, or when protection requires it: a short builder thread (clerical tier, same ticket branch) merges the feature branch in and pushes; the checks run again (a second CI run); a short verifier thread confirms the PR's own diff is unchanged, drives the acceptance criteria at the new head, and the re-verify comment is posted with the new machine block; that head is now the reviewed sha. A conflict that changes the PR's own diff is a new review round, not a merge-in.

After the merge: the proof comment on the ticket (Gate 5), the ticket to Done, the state document and board updated, the summary's finding kinds counted by `skills/findings-log` (a kind at 2 becomes a `correct` ticket, Gate 10).

## Status stays true in Linear
In Progress at dispatch; In Review when the PR opens; Done only after the merge and the proof comment. Waiting on a decision: stays In Progress with a comment saying on what. Only the planner moves a ticket backwards or rewrites its text.

## Mutation checks
Only on tickets in `review.high_risk_areas` (`review.mutation_tests: high-risk-only`). The builder breaks each new guard once and shows the test that fails; the verifier adds a few targeted mutants in a scratch copy. Elsewhere `mutants 0` is expected.

## Never
Start a second fresh builder on one ticket, or hand a fresh builder the old thread's reasoning; merge into main, release or a protected branch; merge a PR whose head is not the reviewed sha (after a merge-in, the sha the verifier confirmed); let the builder and verifier share a thread or a container; open a PR before review is clean; use `[skip ci]`; accept a relayed yes.
