---
name: gwstack-build
description: "Work as a gwstack department owner: build your department's tickets one after another on the feature branch, prove each on the running app, verify each with QA locally, and only then open a ready PR with the verification loop as proof. Use when a gwstack coordinator starts you for a department."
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
7. **Verify before anything leaves the machine.** Commit on your local branch and do not push yet. Message QA: `Ready <ticket> <branch> at <sha>` with your worktree path. QA reviews the local commit (same machine, same repository objects), so the internal loop never starts GitHub CI.
8. **Review rounds stay local** (below) until QA sends `clean at <sha>`.
9. **Then publish once**: push the branch and open the PR into the feature branch, ready for review (never a draft), titled the repo's way. The body is the proof:
   - the Goal and what changed in 3 to 5 lines, and the Proof command with its key output lines;
   - the **verification loop**, one line per QA round, oldest first: `Round N at <short sha>: 🔴 blocking <n|none> · 🟡 fixed in this PR <n|none> · 🔵 follow-up <n|none>`, then one line on what that round found or why it was clean;
   - the last round must be clean at the pushed head; list its follow-ups under the rounds;
   - end with a line `---` and `_Generated with [Claude Code](https://claude.ai/code)_`.
   GitHub CI then runs once on a verified head. If CI fails, fix it locally, ask QA for a round on the delta, and push once more with the new round added to the body.

## Review rounds (local, before the PR)
- QA sends findings with a severity: `blocking` or `follow-up`; worthwhile nitpicks are follow-ups you may fix now (they count as 🟡). Fix every blocking finding in one commit set on the local branch and send `Round 2 <ticket> at <sha>`.
- If you think a blocking finding is wrong, answer with the evidence (a passing run that QA's steps said would fail). Do not argue without a run.
- Other follow-up findings are not yours to fix now; the coordinator lists them.
- The same check failing twice means your premise is wrong. Write the premise in one line, test it directly, then fix.

## When you finish a ticket
Report to the coordinator in two lines: `<ticket> ready at <sha>, PR <link>` and what it unblocks. Then take your next ticket. Do not wait for the merge unless your next ticket is blocked by this one.

## Show on the dashboard
Record yourself (`--role owner`, your department, the ticket) when you pick up a ticket, `waiting` while QA reviews, and `done` when it merges (`ENGINE.md` section 1). That row is the only `.engine/` write you make.

## Never
Merge, push to another department's branch, edit `.engine/` files, approve your own PR, or put real customer data anywhere.
