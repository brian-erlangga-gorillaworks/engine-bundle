---
name: bstack-fix
description: "The fast lane: fix one small thing the owner points at (a bug, a glitch, a missing fixture) in minutes, with no ticket cutting: reproduce it in Playwright, fix it, prove it, merge. Use when the owner says fix, this is broken, or sends a screenshot of a problem."
---

# Fix (the fast lane)

One agent, one branch, one PR, no planning. Target: under 15 minutes from the owner's message to the merge. It runs beside a run in progress without waiting for a slot.

## Fits the fast lane
- One problem the owner can see or name: a layout glitch, a wrong message, a dead end, a missing seed or fixture, a crash on one input.
- Expected change under about 150 lines, inside one department's folders.
- Not high-risk (money totals, auth, permissions, personal data, migrations). Those go through the normal loop with QA.

Anything bigger becomes a ticket in the plan; say so in one line and route it.

## Steps
1. **Restate the problem in one line** and the screen or file it is on. No questions unless you cannot find the screen.
2. **Reproduce it first.** Branch `fix-<slug>` from the feature branch. Write a Playwright step (in the e2e suite, through `.engine/verify/`) that shows the problem: it fails now. For a visual glitch, the failing check is a locator or layout assertion (an element that should not exist, a gap above the heading, a box that overflows), plus a screenshot.
3. **Fix the root cause.** Smallest change. Seed and fixture gaps (a golden file with no work order to match) are fixed in the seed, not by special-casing the code.
4. **Prove it.** The new step passes; `commands.e2e` passes; for a visual fix, the after screenshot shows the screen clean at each viewport the repo supports. Every golden file that touches this screen still passes (`.engine/golden/`).
5. **Open the PR and merge.** The PR body: the one-line problem, the failing step, the fix, before and after screenshots. With the proof green and CI green, the coordinator merges at once (no QA round; the failing-then-passing test is the review). Without a coordinator running, the fixing agent asks the owner for the merge.
6. **Reply to the owner in two lines**: what was wrong, and the merged PR with the after screenshot.

If the reproduction does not fail, stop: the problem is not what you think. Ask the owner one question with a screenshot of what you see.

Record yourself as `owner` (`--note "fix: <problem>"`) when you start and `done` or `failed` when you reply (`ENGINE.md` section 1).
