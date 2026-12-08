---
name: "review-loop-runner"
description: "Run one ticket from dispatch to merge: a builder thread and a reviewer thread on separate machines, review rounds on a pushed ticket branch with no PR, one PR when clean, triage, and the coordinator's pinned merge."
---

# Review loop runner

The coordinator runs this for every ticket. It decides the two threads, carries their messages, triages the finished PR and merges the auto lane. The builder follows `skills/builder-ticket`; the reviewer follows `skills/pr-review-gate`. Gates: `gates/QUALITY-GATES.md`.

## Inputs
From `run.yaml` and `config.yaml`: the feature branch, `review.round_cap` (default 3), `review.merge_when` (default `no-red`), `review.high_risk_areas`, `review.human_review`, `ci.commands`, `flow.max_parallel_threads`. From Linear: the folded ticket (Gate 1).

## 1. Dispatch
1. Check Gate 1 (Folded line, not stale; an `Adopted` line counts). Check `flow.max_parallel_threads`: a builder and its reviewer count as two.
2. Run `scripts/engine-dispatch.sh <ticket> builder --run .engine/runs/<feature-slug>/run.yaml` and the same for `reviewer`, with `--risk high` on high-risk tickets and `--lines <folded size>`. Paste each line into the thread's brief and into the Linear state document.
3. Start the **reviewer thread first** (it waits), then the builder thread, each in its own cloud container, each with its brief from `templates/briefs/`. Each brief names the other thread so they can message each other directly. Ticket branch name: from `flow.ticket_branch` (default `{feature}--{ticket}`).
4. Set the ticket In Progress with the two dispatch lines as a comment.

## 2. Rounds (no PR, no CI)
1. The builder meets Gate 2, pushes the ticket branch and messages the reviewer: `Ready for round N at <sha>`. A plain branch push with no PR open runs no CI unless a workflow triggers on every branch push (engine-setup warns about that at kickoff; it never edits workflows).
2. The reviewer checks out that sha in its own container, runs `ci.commands` itself, runs the review and messages the builder its findings, ending `Round N, mutants M`. It also sends the coordinator one line: `<ticket> round N: R red, A amber`.
3. The builder fixes every red, and every amber that stays inside the ticket's files, each with a failing-then-passing test, pushes, and messages the new sha.
   **Waiting costs nothing.** Between rounds the reviewer parks: it ends its turn and is woken by the builder's `Ready for round N at <sha>` message. It never polls a branch or CI. Once the PR is open both threads end; the coordinator watches the PR's CI. A red required check gets a short builder thread on the same ticket branch to fix it, then a reviewer round on the new head; that head becomes the reviewed sha and the extra run is added to the summary's `ci_run` line.
4. Only a red earns another round. An amber outside the ticket's files becomes a follow-up ticket, listed in the summary. Blues are not raised. Under `review.merge_when: no-red-no-amber` every amber counts as red (`skills/pr-review-gate`).
5. At `round_cap` with a red still open: stop. No PR. Label the ticket `needs owner`, comment the open findings on it, and put one decision in the next batched message to the owner, with your recommendation: one more round, re-plan or split (the planner), or cancel. The branch stays as it is until they answer.

## 3. One PR
When the reviewer says `No red open at <sha>` and hands over the summary (`templates/briefs/REVIEW-SUMMARY.md`):
- The builder opens the PR **ready for review, not draft**, into the feature branch, at exactly that sha, with the summary as the PR body's last section, and posts the same summary as the PR's first comment. This is the PR's one CI run.
- The builder sets the ticket In Review and messages the coordinator the PR link. The builder and reviewer threads end.

## 3b. When the feature branch gains something every branch needs
A fix that all open work depends on (a CI speed-up, a test-runner fix, a shared contract) merges into the feature branch through its own ticket. The coordinator then tells every running builder once: merge the feature branch in **at your next push**. No push just for that. An open PR that is blocked on the old behaviour (for example its CI keeps timing out) goes through the merge-in path in section 5: a short clerical builder merges the feature branch in, a short reviewer confirms the PR's own diff is unchanged and names the new head. Workflow files are never edited by a builder (`skills/engine-setup`).

## 4. Triage (coordinator)
Read the summary's machine block. The PR goes to the **human lane** if any `review.human_review` trigger is on and matches:
- `high_risk`: the ticket touches an area in `review.high_risk_areas`;
- `lines_over`: non-test lines above the number (default 600);
- `shared_contract`: an API, schema, event or shared-file contract changed (the ticket has a shared-changes file);
- `rounds_at_cap`: rounds reached `round_cap`;
- `red_found_in_loop`: any red was found in any round (off by default);
- the PR touches CI workflows, infrastructure or deploy config (always human).
Otherwise the **auto lane**. Write the lane and the trigger into the summary's `triage` line by editing the summary comment.

Human lane: add the `needs-human-review` label to the PR and ticket, put it on the board's "need you" list, and include it in the next batched message to the owner with one line on why.

## 5. Merge (coordinator only)
Check Gate 6 by hand on the PR: head equals the reviewed sha, every required check green on it, no red open, auto lane (or the owner's own yes for a human-lane PR). Then:

```
gh api -X PUT repos/<owner>/<repo>/pulls/<n>/merge -f merge_method=squash -f sha=<reviewed sha>
```

The feature branch moving since the checks ran is normal: if GitHub reports the PR mergeable with no conflict and branch protection does not require up-to-date branches, merge as above. Only on a conflict, or when protection requires it: a short builder thread (clerical tier, same ticket branch) merges the feature branch in and pushes; the checks run again (a second CI run, added to the summary's `ci_run` line); a short reviewer thread confirms the PR's own diff is unchanged and names the new head; that head is now the reviewed sha. A conflict that changes the PR's own diff is a new review round, not a merge-in.

After the merge: the proof comment on the ticket (Gate 5), the ticket to Done, the state document and board updated, lessons from the summary's repeat kinds handed to `skills/findings-log`.

## Status stays true in Linear
In Progress at dispatch; In Review when the PR opens; Done only after the merge and the proof comment. Waiting on a decision: stays In Progress with a comment saying on what. Only the planner moves a ticket backwards or rewrites its text.

## Mutation checks
Only on tickets in `review.high_risk_areas` (`review.mutation_tests: high-risk-only`). The builder breaks each new guard once and shows the test that fails; the reviewer adds a few targeted mutants in a scratch copy. Elsewhere `mutants 0` is expected.

## Never
Merge into main, release or a protected branch; merge a PR whose head is not the reviewed sha (after a merge-in, the sha the reviewer confirmed); let the builder and reviewer share a thread or a container; open a PR before review is clean; use `[skip ci]`; accept a relayed yes.
