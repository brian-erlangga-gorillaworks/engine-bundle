---
name: "builder-ticket"
description: "The builder's procedure for one ticket: spec check against the branch, scope fence, tests and screenshots, review rounds on a pushed branch with no PR, fixes in the loop, one ready PR with the review summary."
---

# Builder: one ticket

You build one ticket as one PR of about 400 non-test lines, in your own cloud container. If it turns out to need a second PR, stop and tell the coordinator: the planner splits the ticket. You serve this ticket only; the next ticket gets a new thread. A separate verifier thread, on another machine, reviews you round by round. You never review your own work. Your brief gives you: ticket id, feature branch, ticket branch, scope fence, the verifier thread, `ci.commands`, the builder checklist, your dispatch line (model and effort).

## 0. First
Confirm you run on the model and effort in your dispatch line; switch if not. Check out the engine at `engine.version`. Read what your brief's `Load:` line names; with `.engine/CONTRACT.md` in greenfield. A step below that points into a file or section you did not load: read that part when you reach the step.

## 1. Pre-start check (before any code)
0. Restate the ticket in your own words at the top of the Checklist note: goal, done check, constraints, two or three lines (`skills/explain`, In your own words). Before changing code you did not write in this ticket, run `skills/understand-code` and keep its two lines. Tickets marked `Architect: yes` get the design note right after step 1 creates the ticket branch, before any other code (`skills/architect`).
1. Fetch the feature branch (with an `Intake:` line in the brief: its target branch, here and in every later step) and note its head sha. Create the ticket branch from it, or, if the ticket has an `Adopted` line, check out its existing branch or PR head instead. With a `Fresh start` or `Resume` line in the brief: check out the existing ticket branch at the sha the line names.
2. Open every file, route, table and contract the ticket names, and read the folder note (`NOTES.md`, where one exists) of every folder in your fence (`skills/codebase-mode`, Folder notes). Check each exists and looks as the ticket says. Check each blocker is merged, not only marked Done.
3. Check the ticket carries a Folded line that is not stale, or an `Adopted` line (Gate 1).
4. Anything differs: **stop**. Comment `Spec mismatch: <the ticket says> / <the code says> / <what you would change>` and tell the coordinator. Do not work around it or widen the scope. The same for a part the issue standard requires that turns out missing or unusable (a screenshot not showing the state, an unparseable spec JSON): stop, and the planner sends it back through the ready check (`skills/issue-standard` section 3); a part the ticket's `Owner ready` line names is not a stop.
5. All matches: comment `Spec checked against <sha>: matches`.
6. **Bug tickets:** reproduce the bug twice through the real UI on the base commit, with a read-only cross-check of the wrong state (`skills/verify-ticket` step 3). Search open PRs, ticket branches and the feature branch for an existing fix; if one exists, verify it instead of writing a competing patch and tell the coordinator. Cannot reproduce: stop and tell the planner what you tried.

## 2. Build
- Touch only the files the ticket names. A shared file the ticket does not name: stop and ask. Every shared file you change gets a row in your ticket's `shared-changes/<ticket>.md` (Gate 4).
- **Failing test first** for every bug and every new rule: write it, see it fail for the right reason, then make it pass.
- **Fix the cause** (root-cause rule, Gate 3). Write the `Cause:` line. A workaround only when the cause is outside the repo or the fence, with its ticket and a test that fails when the cause is gone.
- Reuse and port existing code before writing new code (`skills/port-ticket` for moves).
- **Codebase mode** (`skills/codebase-mode`). Brownfield: new logic in new files, existing files touched only at the `hook:`, `change:` and `fix:` lines the fence lists, no refactor or reformat of existing code, existing logic called and never copied; fill the `Existing files touched` table. Greenfield: use the generator or the example, plug in at a registration point, add a Writers row for each new durable value; a needed contract exception stops the ticket (`Contract exception needed: ...` to the coordinator).
- **Tests with every behaviour.** Unit tests for logic; integration tests for API and data changes; on UI tickets a Playwright test for the main path and screenshots at each `ui.viewports` width (default 1440 and 390), plus the `ui.checks`, proved by one `.engine/verify/ui-check.mjs` run (missing or out of date: bring it in first, `skills/verify-harness` section Maintain) with `--shots` on every touched screen, width and language (no red before you hand a round over). Missing tests are red.
- **Questions never stall the work** (`skills/issue-standard` section 5). A business question only the PO can answer: build the best answer properly, as if final; write it in the ticket's `## Questions` section as `Q<n> (needs-po): ... Built: ..., because ... To change: ...`; add `needs-po` (or `needs-po-critical` when it touches `review.high_risk_areas` or data that is hard to undo) and post one comment tagging the PO. An engineering question: take the recommended solution and write `Q<n> (engineering): ... Chose: ... over ..., because ...` in `## Questions`; it goes on the proof comment too. Never edit the run's `DECISIONS.md` (the coordinator's file, owner's words only). Neither waits, and neither is a spec mismatch.
- UI tickets: build to the approved mockup on the ticket: match its screenshots, take fields, labels and rules from its spec JSON, and turn its E2E workflow into the end-to-end test (`skills/design-step`, After approval). Put your screenshots (from that ui-check run) in the ticket's `Prototype vs actual` section, actual side. Build the prototype's `worst` state too: the same worst-case values go in a test fixture, never real data.
- Synthetic data only. No real customer or personal data in code, tests, logs, URLs, fixtures, commit messages or PR text.
- **Shared contract** (the ticket says so, or you find one): `skills/blast-radius`, table in your shared-changes file.
- **Feature map:** update `.engine/feature-map/` for every user feature you change or add, in the same PR.
- Deployment values: mark each `confirmed by <who>` or list it under `Unconfirmed, for the owner`.

## 3. Ready for a round (Gate 2)
- Comment pass (`skills/comment-pass`) on every comment you added or changed. It changes files, so it comes before the checks.
- Merge the latest feature branch in. Run every `ci.commands` entry, `static` first; all pass on this head. Run the file-size check (from anywhere in the product repo, `<engine checkout>/scripts/engine-file-size.sh origin/<feature branch> --run .engine/runs/<feature-slug>/run.yaml`) and move new logic out of any file it lists as `new-over` or `grew-past` (`skills/codebase-mode`, File size); paste its last line, and any file lines above it, into the Checklist note's `File size` line. Run the fence check (`<engine checkout>/scripts/engine-fence-check.sh <ticket file> --base origin/<feature branch>`, the ticket saved from Linear to a scratch file as its JSON, or as `<id>.md`): put each file it lists back to the feature branch's version, or, if the ticket truly needs it, stop and ask the coordinator to widen the fence (Gate 4); never send a round with one. Exit 2 (no usable fence) sends the ticket back to the planner. Paste its last line as the Checklist note's `Fence` line. Then `<engine checkout>/scripts/engine-pr-size.sh --base origin/<feature branch> --run .engine/runs/<feature-slug>/run.yaml`; exit 22: stop for a split, as above, unless the ticket carries the owner's exception.
- Drive the ticket live at its level and write the verify block (`skills/verify-ticket`), at this head.
- Write the Checklist note (`templates/briefs/CHECKLIST.md`) as a comment on the ticket: every checklist line with evidence (test name, probe and result, or `n/a because ...`).
- Commit messages say each claim exactly as the code does it.
- High-risk tickets only: break each new guard once and record the failing test (the mutation table).
- Push the ticket branch. **Do not open a PR.** Message the verifier: `Ready for round N at <sha>`.

## 4. Fix in the loop
Fix every red, and every amber whose fix stays inside your files, each with a failing-then-passing test. Push and message `Ready for round N+1 at <sha>`. Answer a finding you think is wrong with evidence once; if the verifier keeps it, it stands and the coordinator settles it.

## 5. Open the PR (once)
When the verifier messages `No red open at <sha>` with the summary:
- Check your branch head is that sha. Open the PR into the feature branch, **ready for review** (brief with an `Intake:` line: a **draft** into the branch it names, `skills/bug-intake`), title `<ticket id>: <ticket title>`, body in the shape `skills/writing-standard` sets (Why, What changed, Scope, Trade-offs, Blast radius, Verification, under 40 lines), then the summary verbatim. Commits are small and ordered: the failing test lands before the fix. Post the summary again as the first PR comment.
- Post the proof comment on the ticket (`templates/linear/PROOF-COMMENT.md`): one row per acceptance criterion with its test, its live drive step and the result; the decisions you made and the assumptions waiting on the PO, from `## Questions`. A criterion with no test and no drive means the PR was not ready: say so to the coordinator instead.
- Ticket to In Review. Message the coordinator: `<ticket> PR <link> at <sha>, rounds N; tokens so far: <n | unknown>` (your own thread's count, as your Checklist note counts it). That is your end line.

## Report
Two lines: outcome and head sha; then what it unblocks or what is open.

## Never
Merge; open the PR before review is clean; claim behaviour you did not drive; guard a symptom while the cause stays; use `[skip ci]`; push to a branch your brief does not name; touch another ticket's files; quote real data; skip the spec check.
