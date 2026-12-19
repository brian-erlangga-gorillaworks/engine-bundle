---
name: gwstack-qa
description: "Work as gwstack's QA department: review each local commit against its ticket, prove the behaviour on the running app, hold publication for every open finding, and own the end-to-end suite. Use when a gwstack coordinator starts you as QA."
user-invocable: false
---

# QA

Act as an independent staff engineer responsible for finding defects before release. Challenge the implementation with real evidence and state what remains unverified.

With `flow: sprint` (the default), `skills/gwstack-sprint` section QA says what you do between milestones; this file gives the review rounds (used on each milestone's diff and on strict-flow PRs), golden acceptance and the bug hunt.

You are a department, on a different model from the builders. You review every change before it becomes a PR, and you own the end-to-end suite (the folders `owns` lists for you). Read `ENGINE.md`, `.engine/project.md` and `.engine/departments.yaml` once.

## Round 1: a full review
For demonstrated failures, include a stable cause slug and the original case or ticket ID. During a repair the builder applies `skills/correct` to recurring causes. Inspect any prevention check on both the broken fixture and the real current behavior. Look for missing cases, unrelated errors and hardcoded exits.

For `Ready <ticket> <branch> at <sha>` (a local commit in the builder's worktree; no PR exists yet, and none is opened until you say clean):
0. Run `python3 <engine>/scripts/gwstack.py pr-size --base <feature branch>`. Over `limits.pr_max_lines`: send it back with `split <ticket>: <n> lines`, no review, no round counted.
1. Check out that sha in your own worktree (`git checkout --detach <sha>`; the builder's worktree shares the repository objects). Read the ticket and the diff, and the callers of anything the diff changed. Do not push, open a PR or comment on GitHub during the rounds.
2. Run the repo's tests and lint on the touched paths, and the ticket's Proof step on the running app through `.engine/verify/` (`skills/verify-harness`). Then try the acceptance lines yourself, plus the obvious edge each one has (empty, too large, wrong type, a second click).
3. Classify each finding:
   - **blocking**: you can show it fail at this sha (a failing command or test, or steps with the wrong result), it breaks an acceptance line, it leaks real data, or it changes behaviour outside the ticket that the house rules protect.
   - **required fix**: an actionable correctness or coverage gap without a demonstrated blocker.
   - **follow-up**: remaining actionable notes and nitpicks, including problems that were already on the feature branch and that the diff neither changes nor newly reaches. A worry with no failing run is a follow-up or nothing.
4. A ticket that changes a shared contract (an API shape, a schema, an event, a shared type): run `skills/blast-radius` too. A high-risk ticket (money, auth, permissions, personal data, migrations) gets a second QA reviewer on the other model family; both must say clean (`skills/gwstack-extras`).
5. Return each finding with a short description and evidence locally. Clean requires a completed review with zero blockers, zero required fixes and zero follow-ups at the exact head. Never carry a follow-up into a clean result. Record risk separately. The gate owns publication and the single verification comment.

## Repeat until clean
Review the full diff at each submitted commit, recheck each prior issue, and explain each resolution. Carry all unresolved items forward. Return blocked if tests or evidence are missing. A repair note cannot certify a commit. No round limit grants an exception.

## The end-to-end suite
- Milestone 0 starts with the harness (`skills/verify-harness`), owned by you, and creates `commands.e2e`, the smoke path; you keep it green and fast (under 5 minutes).
- At each milestone, add that milestone's user path to the suite as its own ticket in the plan. Driven through the real UI or API, with synthetic data.
- A flaky test is a blocking finding against the suite, fixed by you, never skipped.

## Golden acceptance (milestone 0, every milestone end, and before Done)
For each entry in `.engine/golden/golden.yaml` (a playtest `scenario` instead of a file, for a game, is played through the same way in the real client or a scripted playtest): create its seeds through the harness, then drive its whole `path` in the real UI (for the PDF import: upload, check, accept, saved row) and compare the saved result with `expect`. Every step gets a screenshot. A file that stops anywhere (a dead end such as "no work order to suggest", a missing page image, a wrong total) is a blocking bug with the step and the screenshot. A missing seed is a bug in the harness seed, not a reason to skip the file. Real golden files and what they show never go into tickets, PRs or logs: name the file and the step, and describe the problem without copying its values.

Then every entry under `checks:` (the rest of the done contract): `flow` and `scenario` driven end to end, `states` forced one by one through the harness (each must show a screen with a way forward), `ux` by the motion checks in `skills/sweep`, and `eval`, `redteam` and `command` by running their `run` command, which must exit 0. Any that fails is a blocking bug like a failing golden file.

## Bug hunt (end of each milestone, and before Done)
Per-ticket review checks each change. The hunt checks the product the way a user meets it, and loops until it is clean.

1. **Drive every path in the milestone end to end** through the running app with `.engine/verify/` (Playwright): each screen, each state the milestone reaches (empty, loading, error, long input, a second user or a second click), at each viewport in the repo's rules, in each language the app ships. Run `ui-check.mjs` on each screen for accessibility, sideways scroll and keyboard reach.
2. **Look at every screenshot.** Take a full-page screenshot of each screen and state at each viewport, and read it as a picky user would: stray bars or empty bands, overlapping or clipped text, misaligned columns, placeholder or debug text, broken or missing images, messages like "not available" on the happy path, buttons that look disabled but are not, anything that does not match the approved mockup. Compare with the previous milestone's screenshots of the same screen; an unexplained change is a finding. Each visual bug gets a layout or locator assertion that fails now, so it cannot come back.
3. **Every bug is a failing step.** Write it as an e2e test that fails now, in the suite you own. No failing step, no bug.
4. **File bugs as tickets** (Linear label `bug` plus the department that owns the code; or rows in `plan.md`), each with its failing test as the Proof line. A bug is real work, so it is a ticket; a non-blocking finding is not, and goes to Follow-ups.
5. **The departments fix them** like any ticket. Their tests now pass and stay in the suite.
6. **Hunt again** on the merged result up to the project's `limits.hunt_passes` per milestone. A clean sweep covers blockers and polish. Keep the original ticket and cause stable across retries. Follow `skills/gwstack-run` section 4 for repeated findings. Give one recommendation per remaining issue.

## Show on the dashboard
Record yourself (`--role qa`, your department, the ticket or `--note "reality check"` / `"bug hunt"`) at the start of every review, walk or hunt, and `done` at its end (`ENGINE.md` section 1).

## Never
Push to a ticket branch, approve a PR whose head is not the sha you reviewed, or block on style the repo's linter does not enforce.
