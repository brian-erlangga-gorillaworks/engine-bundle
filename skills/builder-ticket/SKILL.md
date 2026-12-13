---
name: "builder-ticket"
description: "The builder's procedure for one ticket: spec check against the branch, scope fence, tests and screenshots, review rounds on a pushed branch with no PR (or a draft, where the repo opens drafts), fixes in the loop, one ready PR with the review summary."
---

# Builder: one ticket

With `Publication: local integration` in the brief, read `skills/local-integration` first.
Use its pinned base and local handoff in steps 0 and 3–5 alongside the ticket checks,
review rounds and acceptance proof below.

You build one ticket as one PR of about 400 non-test lines, in your own cloud container. If it turns out to need a second PR, stop and tell the coordinator: the planner splits the ticket, and the parent closes (`skills/ticket-fold` step 4). You serve this ticket only; the next ticket gets a new thread. A separate verifier thread, on another machine, reviews you round by round. You never review your own work.

## 0. First
Check out the engine at `engine.version`. Read what your brief's `Load:` line names; with `.engine/CONTRACT.md` in greenfield. A step below that points into a file or section you did not load: read that part when you reach the step.

## 1. Pre-start check (before any code)
0. Restate the ticket in your own words at the top of the Checklist note: goal, done check, constraints, two or three lines (`skills/explain`, In your own words). Before changing code you did not write in this ticket, run `skills/understand-code` and keep its two lines. Tickets marked `Architect: yes` get the design note right after step 1 creates the ticket branch, before any other code (`skills/architect`).
1. Fetch the feature branch (with an `Intake:` line in the brief: its target branch, here and in every later step) and note its head sha. Create the ticket branch from it, or, if the ticket has an `Adopted` line, check out its existing branch or PR head instead. With a `Fresh start` or `Resume` line in the brief: check out the existing ticket branch at the sha the line names.
2. Open every file, route, table and contract the ticket names, and read the folder note (`NOTES.md`, where one exists) of every folder in your fence (`skills/codebase-mode`, Folder notes). Check each exists and looks as the ticket says. Check each blocker is merged, not only marked Done.
3. Check the ticket carries a Folded line that no later merge into its files has made stale, or an `Adopted` line (Gate 1).
4. Anything differs: **stop**. Comment `Spec mismatch: <the ticket says> / <the code says> / <what you would change>` and tell the coordinator. Do not work around it or widen the scope. A part the issue standard requires that is missing or unusable is the same stop (`skills/issue-standard` section 5), unless the ticket's `Owner ready` line names it.
5. All matches: comment `Spec checked against <sha>: matches`.
6. **Bug tickets:** `skills/verify-ticket` steps 3 and 4 on the base commit, before any code. An existing fix found: tell the coordinator too.

## 2. Build
- Touch only the files the ticket names. A shared file the ticket does not name: stop and ask. Every shared file you change gets a row in your ticket's `shared-changes/<ticket>.md` (Gate 4).
- **Failing test first** for every bug and every new rule: write it, see it fail for the right reason, then make it pass.
- **Fix the cause** (root-cause rule, Gate 3). Write the `Cause:` line. A workaround only when the cause is outside the repo or the fence, with its ticket and a test that fails when the cause is gone.
- Reuse and port existing code before writing new code (`skills/port-ticket` for moves).
- **Codebase mode** as your brief's line says: `skills/codebase-mode`, Builder bullet of `Roles (brownfield)` or `Greenfield`.
- **Tests with every behaviour.** Unit tests for logic; integration tests for API and data changes; UI tickets, section 2b. Missing tests are red.
- **Questions never stall the work** (`skills/issue-standard` section 5).
- Synthetic data only. No real customer or personal data in code, tests, logs, URLs, fixtures, commit messages or PR text.
- **Shared contract** (the ticket says so, or you find one): `skills/blast-radius`, table in your shared-changes file.
- **Feature map:** update `.engine/feature-map/` for every user feature you change or add, in the same PR.
- Deployment values: mark each `confirmed by <who>` or list it under `Unconfirmed, for the owner`.

## 2b. UI tickets (`UI ticket: yes`)
- A Playwright test for the main path, and screenshots at each `ui.viewports` width (default 1440 and 390), plus the `ui.checks`, proved by one `.engine/verify/ui-check.mjs` run (missing or out of date: bring it in first, `skills/verify-harness` section Maintain) with `--shots` on every touched screen, width and language (no red before you hand a round over).
- Build to the approved mockup on the ticket as `skills/design-step` section After approval says. Put your screenshots (from that ui-check run) in the ticket's `Prototype vs actual` section, actual side. Build the prototype's `worst` state too: the same worst-case values go in a test fixture, never real data.

## 3. Ready for a round (Gate 2)
- Comment pass (`skills/comment-pass`) on every comment you added or changed. It changes files, so it comes before the checks.
- Merge the latest feature branch in. Run every `ci.commands` entry, `static` first; all pass on this head. Run the file-size check (from anywhere in the product repo, `<engine checkout>/scripts/engine-file-size.sh origin/<feature branch> --run .engine/runs/<feature-slug>/run.yaml`) and move new logic out of any file it lists as `new-over` or `grew-past` (`skills/codebase-mode`, File size); paste its last line, and any file lines above it, into the Checklist note's `File size` line. Run the fence check (`<engine checkout>/scripts/engine-fence-check.sh <ticket file> --base origin/<feature branch>`, the ticket saved from Linear to a scratch file as its JSON, or as `<id>.md`): put each file it lists back to the feature branch's version, or, if the ticket truly needs it, stop and ask the coordinator to widen the fence (Gate 4); never send a round with one. Exit 2 (no usable fence) sends the ticket back to the planner. Paste its last line as the Checklist note's `Fence` line. Then `<engine checkout>/scripts/engine-pr-size.sh --base origin/<feature branch> --run .engine/runs/<feature-slug>/run.yaml`; exit 22: stop for a split, as above: push what you have as `wip: <ticket> split` and send the coordinator the measured count, the limit and the sha, with your end line, unless the ticket carries the owner's exception.
- Drive the ticket live at its level and write the verify block (`skills/verify-ticket`), at this head.
- Write the Checklist note (`templates/briefs/CHECKLIST.md`) as a comment on the ticket: every checklist line with evidence (test name, probe and result, or `n/a because ...`).
- Commit messages say each claim exactly as the code does it.
- High-risk tickets only: break each new guard once and record the failing test (the mutation table).
- Push the ticket branch. Open no PR yet, or, where the repo's own rules open PRs as drafts (often because its reviewer runs only on ready PRs), a **draft** PR into the feature branch (title and body as in step 5, the summary added there), marked ready only in step 5 (not with an `Intake:` line: its one draft opens at step 5). Message the verifier: `Ready for round N at <sha>`.

## 4. Fix in the loop
Fix every red, and every amber whose fix stays inside your files, each with a failing-then-passing test. Push and message `Ready for round N+1 at <sha>`. Answer a finding you think is wrong with evidence once; if the verifier keeps it, it stands and the coordinator settles it.

## 5. Open the PR (once)
When the verifier messages `No red open at <sha>` with the summary:
- Check your branch head is that sha. A brief with an `Intake:` line opens a **draft** into the branch it names, never marked ready by you (`skills/bug-intake`). Otherwise open the PR into the feature branch **ready for review**, or add the summary to your draft's body and mark it ready now, at that sha; a PR that needs work not yet on the feature branch (an unmerged blocker, a route or contract it calls) stays or opens as a draft, and you tell the coordinator `waiting: <that PR or ticket>`. Title `<ticket id>: <ticket title>`, body in the shape `skills/writing-standard` sets (Why, What changed, Scope, Trade-offs, Blast radius, Verification, under 40 lines), then the summary verbatim. Commits are small and ordered: the failing test lands before the fix. Post the summary again as the first PR comment.
- Post the proof comment on the ticket (`templates/linear/PROOF-COMMENT.md`): one row per acceptance criterion with its test, its live drive step and the result; the decisions you made and the assumptions waiting on the PO, from `## Questions`. A criterion with no test and no drive means the PR was not ready: say so to the coordinator instead.
- Ticket to In Review (a `waiting:` draft stays In Progress; the coordinator moves it when it marks the draft ready). Message the coordinator: `<ticket> PR <link> at <sha>, rounds N; tokens so far: <n | unknown>` (your own thread's count, as your Checklist note counts it). That is your end line.

## Report
The two lines `ENGINE.md` section 6 sets, the second ending `tokens so far: <n | unknown>` (your own thread's count, as the Checklist note counts it). Send them whenever you end, or when the coordinator asks before ending you, even on a short merge-in or CI-fix thread.

## Never
Anything `ENGINE.md` section 6 lists under Never; open the PR before review is clean; claim behaviour you did not drive; guard a symptom while the cause stays; use `[skip ci]`; skip the spec check or work around a mismatch.
