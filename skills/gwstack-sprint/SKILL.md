---
name: gwstack-sprint
description: "The default gwstack build flow: the owner tests and sends feedback, the lead fans it out to the departments at once, departments commit small changes straight to the feature branch, QA keeps the branch green and reverts what breaks, Linear is synced in batches, and QA reviews each milestone's whole diff once. Everything stays on the feature branch. Use when config flow is sprint (the default)."
user-invocable: false
---

# Sprint (the default flow)

The loop the owner should feel: **test the app, say what is wrong, a few minutes later it is fixed on the feature branch, test again.** No PR, CI wait or review round sits between a change and the owner's next test. Review still happens, once per milestone, on the whole diff. Everything stays on the feature branch: gwstack never opens or merges anything into the base branch; that is the owner's call, outside gwstack.

Read `ENGINE.md` once, then your part below. `.engine/config.yaml` `flow: strict` turns this off and the run uses `skills/gwstack-build` and `skills/gwstack-qa` for every change.

## Worktrees: one per department, reused
- Every agent works in its slot's worktree: `python3 <engine>/scripts/gwstack.py worktree ensure <department> [--slot N]` creates it the first time (branch `gw/<slot>` from the feature branch) and reuses it after. The lead uses `worktree ensure lead`.
- Uncommitted edits you find in your worktree are a dead builder's unfinished work on the same ticket: no other agent shares your slot. Read them, keep what fits the ticket (commit it after its tests pass) and drop the rest with `git stash`. Never stop because "another process is working" there.
- Never start an agent with the platform's worktree isolation, and never run `git worktree add` yourself: one worktree per agent per task is how a run piles up 145 of them.
- At the start of a run, and when the owner asks, the lead runs `worktree prune` (a dry run), shows the owner the count, and runs `worktree prune --apply` on the owner's yes. It removes only clean worktrees whose commits are on the remote, and never deletes a branch.

## The lead (the coordinator)
1. **Feedback in, fanned out at once.** A screenshot or a message from the owner is the top of every queue. Read it as a picky user (`skills/gwstack-fix` section Steering by screenshot), split it into items with one department each, record the new queue rows and dispatch the selected work as `F<n>: <problem>. Screen: <where>. Done when: <the check that shows it fixed>.` Record each item (`status ticket F<n> --department <d> --state in_progress --title "<problem>"`). Reply to the owner in one line: `Got it: <n> items, frontend 2, backend 1.` Start only the work that fits the queue. Keep other feedback ready for the next batch.
   Then, in the same pass, file each item in Linear as a sub-issue of the feature issue it belongs to (label `bug` or `feedback` and its department, the screenshot described without real data), so the tree stays the record. Linear is written after the hand-off, never before it.
2. **Between feedback**, the scripted queue selects the next safe batch, as in `skills/gwstack-run` section 2.
3. **Tell the owner when to test.** When QA reports a head green that contains items the owner sent: `Ready to test at <sha>: F12 <problem>, F13 <problem>.` One line, batched.
4. **Linear in batches, never a gate.** Every `limits.linear_sync_hours` (2) and at each milestone end, in one pass: move issues whose acceptance passes on the green head to Done, each with one comment saying what landed and its commits (that comment is what the next agent reads as a blocker's result), and close a feature issue when all its parts are done. Only you write Linear in the sprint flow; departments and QA report to you. Agents never wait on Linear.
5. **Milestone review, on the feature branch.** When a milestone's tickets are done, note the green head as its end (its start is the previous milestone's end, or for milestone 0 the point where the feature branch left the base branch) and ask fresh QA for the milestone pass (below). When it is clean, tell the owner in one line, with the golden results and the screenshots. No PR to the base branch.
6. **Stuck**: `skills/gwstack-run` section 4, reading "no merge" as "no green head with new work".

## A department
Load your slice of the plan once per item (`ENGINE.md` section 6): the issue, its parent feature, its siblings' states, its blockers. For each item or ticket, in your worktree:
1. `git pull --rebase origin <feature>`.
2. Reproduce it: a failing test or Playwright step for a behaviour change (`skills/gwstack-fix` steps 2 and 3). A pure refactor or copy change needs none.
3. Make the smallest change, inside the folders your department `owns`. A change another department owns goes to it as an item, through the lead.
4. Run the fast checks: the tests and lint for the touched paths, and the item's own check. Green, or no push.
5. Commit one complete change: `<department>: <what> (<F-id or ticket>)`. Check `python3 <engine>/scripts/gwstack.py commit-size`: over `limits.commit_lines` (150), split it into commits that each pass on their own.
5b. Classify it (`skills/ship` section 2b): `python3 <engine>/scripts/gwstack_review.py classify --base origin/<feature> --ai <low|risky> --ai-reason "<why>"`, giving your own honest risk verdict. Risky (exit 1): do not push to the feature branch. Take the strict flow (`skills/gwstack-build` steps 7 to 9): submit the local commit for independent review. Only the gate publishes a draft once 🔴 and 🟡 reach zero (🔵 are listed as follow-ups). Tell the lead `F12 risky PR #<n>`.
6. Low risk: push straight to the feature branch: `git pull --rebase origin <feature>`, rerun step 4 if the rebase brought in changes to your files, then `git push origin HEAD:<feature>`. Rejected: pull, rebase and push again.
7. Report one line to the lead: `F12 pushed <sha>`. Take the next item.

**Take the strict flow instead** (a branch, a PR, a QA round, the gate merges; `skills/gwstack-build`) when step 5b says risky, or the change touches money totals, auth, permissions, personal data or a migration, or changes a contract another department builds against.

A revert from QA comes with the failing step and its screenshot. Fix forward and push again; do not revert the revert.

## QA: guard the branch
QA does not review each commit. It keeps the feature branch green, and reviews everything once per milestone.

1. **Watch the head.** Whenever the feature branch has moved and the last run has finished (at most every 10 minutes): run `commands.e2e`, drive every golden file (`skills/gwstack-qa` section Golden acceptance), and screenshot the screens the new commits touched, reading them as in the bug hunt's step 2. Then skim the new commits' diff for two things only: real data, and a change to `strict_paths` that skipped the strict flow.
2. **Green**: tell the lead `green at <sha>`.
3. **Red**: find the commit that broke it among the new ones (`git bisect run` with the failing step), push `git revert <sha>` to the feature branch with the message `revert: <sha> breaks <step> (QA)`, and send its department the failing step and the screenshot. Do the same for real data or a skipped strict change. Reverts are the only commits QA pushes to the feature branch; QA never fixes product code.
4. **Bugs you see** that no commit caused go to the lead as feedback items, with a failing step, the same way as the owner's.
5. **At a milestone's end**: the bug hunt (`skills/gwstack-qa` section Bug hunt; its bugs become items, not tickets), then the full review of the milestone's diff (`git diff <start>..<end>`, the shas the lead gives you): round 1 over the whole diff, round 2 on the fixes only, a second reviewer for high-risk parts (`skills/gwstack-qa`). Departments fix findings as commits on the feature branch. `clean at <sha>` goes to the lead.

## Show on the dashboard
Every agent records itself as in `ENGINE.md` section 1. Departments set `--ticket F<n>` while on an item; QA sets `--note "green at <sha>"` or `--note "reverted <sha>"`.
