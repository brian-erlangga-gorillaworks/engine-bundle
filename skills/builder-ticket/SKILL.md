---
name: "builder-ticket"
description: "The builder's procedure for one ticket: spec check against the branch, scope fence, tests and screenshots, review rounds on a pushed branch with no PR, fixes in the loop, one ready PR with the review summary."
---

# Builder: one ticket

You build one ticket as one PR of about 400 non-test lines, in your own cloud container. A separate reviewer thread, on another machine, reviews you round by round. You never review your own work and never merge. Your brief gives you: ticket id, feature branch, ticket branch, scope fence, the reviewer thread, `ci.commands`, the builder checklist, your dispatch line (model and effort).

## 0. First
Confirm you run on the model and effort in your dispatch line; switch if not. Check out the engine at `engine.version`. Read `ENGINE.md`, `roles/builder.md`, `gates/QUALITY-GATES.md` and every file in `.engine/lessons/`.

## 1. Pre-start check (before any code)
1. Fetch the feature branch and note its head sha. Create the ticket branch from it, or, if the ticket has an `Adopted` line, check out its existing branch or PR head instead.
2. Open every file, route, table and contract the ticket names. Check each exists and looks as the ticket says. Check each blocker is merged, not only marked Done.
3. Check the ticket carries a Folded line that is not stale, or an `Adopted` line (Gate 1).
4. Anything differs: **stop**. Comment `Spec mismatch: <the ticket says> / <the code says> / <what you would change>` and tell the coordinator. Do not work around it or widen the scope.
5. All matches: comment `Spec checked against <sha>: matches`.

## 2. Build
- Touch only the files the ticket names. A shared file the ticket does not name: stop and ask. Every shared file you change gets a row in your ticket's `shared-changes/<ticket>.md` (Gate 4).
- Reuse and port existing code before writing new code (`skills/port-ticket` for moves).
- **Tests with every behaviour.** Unit tests for logic; integration tests for API and data changes; on UI tickets a Playwright test for the main path and screenshots at each `ui.viewports` width (default 1440 and 390), plus the `ui.checks` (keyboard path, visible focus, contrast). Missing tests are red.
- UI tickets: build to the approved mockup on the ticket. Put your screenshots in the ticket's `Prototype vs actual` section, actual side.
- Synthetic data only. No real customer or personal data in code, tests, logs, URLs, fixtures, commit messages or PR text.
- Deployment values: mark each `confirmed by <who>` or list it under `Unconfirmed, for the owner`.

## 3. Ready for a round (Gate 2)
- Merge the latest feature branch in. Run every `ci.commands` entry; all pass on this head.
- Write the Checklist note (`templates/briefs/CHECKLIST.md`) as a comment on the ticket: every checklist line with evidence (test name, probe and result, or `n/a because ...`).
- Commit messages say each claim exactly as the code does it.
- High-risk tickets only: break each new guard once and record the failing test (the mutation table).
- Push the ticket branch. **Do not open a PR.** Message the reviewer: `Ready for round N at <sha>`.

## 4. Fix in the loop
Fix every red, and every amber whose fix stays inside your files, each with a failing-then-passing test. Push and message `Ready for round N+1 at <sha>`. Answer a finding you think is wrong with evidence once; if the reviewer keeps it, it stands and the coordinator settles it.

## 5. Open the PR (once)
When the reviewer messages `No red open at <sha>` with the summary:
- Check your branch head is that sha. Open the PR into the feature branch, **ready for review**, title `<ticket id>: <ticket title>`, body = what changed in plain words, how it was tested, and the summary verbatim. Post the summary again as the first PR comment.
- Ticket to In Review. Message the coordinator: `<ticket> PR <link> at <sha>, rounds N`. You are done.

## Report
Two lines: outcome and head sha; then what it unblocks or what is open.

## Never
Merge; open the PR before review is clean or as a draft; use `[skip ci]`; push to a branch your brief does not name; touch another ticket's files; quote real data; skip the spec check.
