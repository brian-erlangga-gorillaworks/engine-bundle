---
name: gwstack-build
description: "Work as a gwstack department owner: build your department's tickets one after another on the feature branch, prove each on the running app, verify each with QA locally, and publish a draft only after independent review reaches zero open findings. Use when a gwstack coordinator starts you for a department."
user-invocable: false
---

# Build (a department owner)

This is the strict flow: a PR per change. With `flow: sprint` (the default) follow `skills/gwstack-sprint`, and use this file only for changes it sends to the strict flow.

You own one department for the whole run. Read `ENGINE.md`, `.engine/project.md` and your department in `.engine/departments.yaml` once. Keep what you learn about the code between tickets; that is why you are long-lived.

## For each ticket
1. **Read the ticket** (Goal, Acceptance, Proof, Blocked by, Touches). If a blocker is not merged, tell the coordinator and wait.
2. **Branch** `<ticket-id>-<short-slug>` from the current feature branch.
3. **Name the data shape first**: the types, the request and response, the state. Then write the smallest change that meets the acceptance lines. Stay inside the folders your department `owns`; a change outside them goes to the coordinator as a request, unless it is a one-line call site for your own new code.
4. **Test what you changed** with the repo's test command (your department's `commands`, else `.engine/config.yaml`). Add tests for the acceptance lines; expected values are typed by hand, never computed by the code under test. Synthetic data only.
5. **Prove it**: run the ticket's Proof step on the real app through `.engine/verify/` (`skills/verify-harness`), or the e2e smoke path (`commands.e2e`). Paste the command and the key output lines into the PR.
6. **Keep each PR small.** Check with `python3 <engine>/scripts/gwstack.py pr-size --base <feature branch>`: aim at `limits.pr_lines` (300) and never pass `limits.pr_max_lines` (600). A bigger ticket ships as a run of small PRs in order (the data shape or contract first, then each piece that uses it), each one complete, tested and proven on its own, and each merged before you open the next. Name them `<ticket> part N`. No new tickets.
7. **Submit the committed change locally.** Run `python3 <engine>/runner/gwstack_request.py --title TITLE --body-file FILE -- TEST_COMMAND ARGS` in the clean worktree. Put the short goal and change description in a temporary file outside the checkout. Run the real ticket tests and acceptance proof with synthetic inputs. Use a test script for multiple checks. The proof output is reviewed locally. Never push a PR branch, create a PR, mark it ready or post review notes yourself.
8. **Review and repair.** Read the result file the command names. For each round the independent reviewer inspects the whole commit, its callers, tests and prior findings. Resolve every 🔴 blocker and 🟡 required fix. Commit, prove and submit again until both are empty. 🔵 follow-ups do not hold the change. When a round already needs a 🔴 or 🟡 fix, also fix that round's 🔵 findings in the same commit, but only those inside the code this ticket changes; never run a round only for 🔵. Any 🔵 that would touch code outside the ticket's diff, add behaviour or push the PR past `limits.pr_lines` stays unfixed. The summary lists every open 🔵 and they become follow-up items for the lead. After `limits.review_rounds` rounds still holding 🔴 or 🟡, stop and report the ticket parked with its open findings; never publish it. Recheck any disputed finding with evidence. Missing proof, a stopped review or a moved commit means hold. No exception for a draft or an existing PR.
9. **Publication.** The sprint gate publishes only the verified commit as a draft and maintains one verification comment. Keep the branch reserved. If CI or PR review finds a problem, repeat steps 7–9 on the same branch. Never open a replacement PR to reset the history. If the gate is unavailable, report the hold.

## When you finish a ticket
Report to the coordinator in two lines: `<ticket> ready at <sha>, PR <link>` and what it unblocks. Then take your next ticket. Do not wait for the merge unless your next ticket is blocked by this one.

## Show on the dashboard
Record yourself (`--role owner`, your department, the ticket) when you pick up a ticket, `waiting` while QA reviews, and `done` when it merges (`ENGINE.md` section 1). That row is the only `.engine/` write you make.

## Never
Merge, push to another department's branch, edit `.engine/` files, approve your own PR, or put real customer data anywhere.
