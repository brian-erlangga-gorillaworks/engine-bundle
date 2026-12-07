---
name: "qa-findings-loop"
description: "QA at each checkpoint (full suite, e2e, viewports, languages and mockup comparison on the feature branch, in the cloud) and on staging before release: every failure becomes a ticket, fixed through the normal loop, until clean and the owner signs off."
---

# QA findings loop

CI proves each PR. This proves the product works for the user once the pieces are together.

## A. Checkpoint regression (every milestone, automatic)
The coordinator starts a QA thread (`roles/qa-regression.md`, coding tier, medium) on the feature branch head when a milestone's last ticket merges.
1. In your own cloud container: run every `ci.commands` entry, the full test suite and every e2e test.
2. UI: Playwright through each acceptance state on the milestone's `ui` tickets, at each `ui.viewports` width, every language in `product.languages`, keyboard only, plus the `ui.checks`. Synthetic data only.
3. Compare each screen with the approved prototype on its ticket (Prototype vs actual). A visible difference is amber; a missing state or broken path is red.
4. Each failure: one Linear ticket in the milestone with steps, expected, actual, the failing test or screenshot, and severity (red or amber). Group duplicates. Never fix in place.
5. Report to the coordinator: what ran, pass and fail counts, the new tickets. The checkpoint stays open while a red QA ticket is open; the fixes go through `skills/review-loop-runner` like any ticket.

## B. Staging QA (release stage, owner approves the deploy)
1. Only after the owner's own yes for the staging deploy. Never production here.
2. Record the build, commit and config version.
3. Run part A's list against staging, plus permission cases (each role, a wrong-account attempt) and real-device checks the profile names. Steps only a person can do (store builds, device playtests, real accounts) are a checklist for the owner, collected in one batch.
4. Findings become tickets as in A. Re-deploy and re-test only what changed plus a short regression pass, each deploy with its own yes.
5. Exit: no red and no amber open, or ambers accepted by the owner. The owner signs off in their own words; the coordinator records it in `DECISIONS.md`.

## Rules
- A "finding" that is really a new feature goes to the planner, not into a fix.
- Stop after sign-off. No polishing.
