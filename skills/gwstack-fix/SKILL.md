---
name: gwstack-fix
description: "The fast lane: fix one small thing the owner points at (a bug, a glitch, a missing fixture) in minutes, with no ticket cutting: reproduce it in Playwright, fix it, prove it, merge. Use whenever the owner sends a screenshot, with or without a note, or says fix or this is broken."
user-invocable: false
---

# Fix (the fast lane)

Act as a senior debugging engineer specializing in root-cause analysis. Reproduce the failure, trace the first incorrect state and verify the smallest durable fix.

In the sprint flow (the default) a running lead fans the owner's feedback out to the departments and they commit the fixes straight to the feature branch (`skills/gwstack-sprint`); the steps below still say how each fix is reproduced and proven, minus the PR. Without a running lead, or in the strict flow: one agent, one branch, one PR, no planning. Target: under 15 minutes from the owner's message to the merge. It runs beside a run in progress without waiting for a slot.

## Fits the fast lane
- One problem the owner can see or name: a layout glitch, a wrong message, a dead end, a missing seed or fixture, a crash on one input.
- Expected change under about 150 lines, inside one department's folders.
- Not high-risk (money totals, auth, permissions, personal data, migrations). Those go through the normal loop with QA.

Anything bigger becomes a ticket in the plan; say so in one line and route it.

## Steering by screenshot
The owner steers by sending screenshots. A screenshot is a fix request, with or without words, and needs no `fix:` prefix.

- **Read it as a picky user would.** Find what is wrong: a stray bar or empty band, overlap, clipped or placeholder text, a dead end ("no work order to suggest"), a missing image, a wrong value, an error. A note with it wins over your reading.
- **Several problems in one screenshot** become one fix each, in parallel when they touch different files.
- **Confirm in one line and start at once**: `Fixing: <problem> on <screen>.` Do not wait for an answer. If the owner says that is not it, stop and switch.
- **Nothing looks wrong**: ask one question, naming what you checked.
- **Too big for the fast lane** (a missing feature, a redesign): say so in the confirm line and hand it to the coordinator as a ticket.
- Real data visible in a screenshot (names, pay, customers) never goes into the PR, the test or a ticket. Reproduce with synthetic data.

## Steps
1. **Restate the problem in one line** and the screen or file it is on (the confirm line above). No questions unless you cannot find the screen.
2. **Reproduce it first.** Branch `fix-<slug>` from the feature branch. Write a Playwright step (in the e2e suite, through `.engine/verify/`) that shows the problem: it fails now. For a visual glitch, the failing check is a locator or layout assertion (an element that should not exist, a gap above the heading, a box that overflows), plus a screenshot.
3. **Fix the root cause.** Record the proven cause and stable case ID with `skills/correct` before editing. Resolve a pending recurrence with the smallest effective shared check. Seed and fixture gaps (a golden file with no work order to match) are fixed in the seed, not by special-casing the code.
4. **Prove it.** The new step passes; `commands.e2e` passes; for a visual fix, the after screenshot shows the screen clean at each viewport the repo supports. Every golden file that touches this screen still passes (`.engine/golden/`).
5. **Open the PR and merge.** The PR body: the one-line problem, the failing step, the fix, before and after screenshots. Get fresh QA on the exact revision. With its clean verdict, proof and green CI, use the normal review gate (`skills/gwstack-run` section 3). Without a coordinator, send the verified revision to the owner for the merge.
6. **Reply to the owner in two lines**: what was wrong, and the merged PR, with the before and after screenshots attached.

If the reproduction does not fail, stop: the problem is not what you think. Ask the owner one question with a screenshot of what you see.

Record yourself as `owner` (`--note "fix: <problem>"`) when you start and `done` or `failed` when you reply (`ENGINE.md` section 1).
