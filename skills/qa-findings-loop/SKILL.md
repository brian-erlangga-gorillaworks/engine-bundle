---
name: "qa-findings-loop"
description: "QA at each checkpoint (full suite, e2e, viewports, languages and mockup comparison on the feature branch, in the cloud) and on staging before release: every failure becomes a ticket, fixed through the normal loop, until clean and the owner signs off."
---

# QA findings loop

CI proves each PR. This proves the product works for the user once the pieces are together.

## A. Checkpoint regression (every milestone, automatic)
The coordinator starts a QA thread (`roles/qa-regression.md`, dispatched with `scripts/engine-dispatch.sh`: fast tier, medium by default) on the feature branch head when a milestone's last ticket merges.
1. In your own cloud container: run every `ci.commands` entry, the full test suite and every e2e test.
2. UI: Playwright through each acceptance state on the milestone's `ui` tickets, at each `ui.viewports` width, every language in `product.languages`, keyboard only, plus the `ui.checks` (`.engine/verify/ui-check.mjs` on every touched screen; each red is a red ticket). Synthetic data only.
3. Drive the whole feature map with the harness (`.engine/feature-map/`), every recipe, with evidence; re-run the harness check (`skills/verify-harness` section Maintain); run the property runs (section Properties) and every formal model (`skills/formal-check`).
4. Compare each screen with the approved prototype on its ticket (Prototype vs actual). A visible difference is amber; a missing state or broken path is red.
5. Each failure: one Linear ticket in the milestone with steps, expected, actual, the failing test or screenshot, and severity (red or amber). Group duplicates. Never fix in place.
6. Report to the coordinator: what ran, pass and fail counts, the new tickets. The checkpoint stays open while a red QA ticket is open; the fixes go through `skills/review-loop-runner` like any ticket.

## B. Staging QA (release stage, owner approves the deploy)
1. Only after the owner's own yes for the staging deploy. Never production here.
2. Record the build, commit and config version.
3. Run part A's list against staging, plus permission cases (each role, a wrong-account attempt) and real-device checks the profile names. Steps only a person can do (store builds, device playtests, real accounts) are a checklist for the owner, collected in one batch.
4. Findings become tickets as in A. Re-deploy and re-test only what changed plus a short regression pass, each deploy with its own yes.
5. Exit: no red and no amber open, or ambers accepted by the owner. The owner signs off in their own words; the coordinator records it in `DECISIONS.md`.

## Properties (web UIs, `verify.property_ui`)
A test checks the path someone wrote. A property run explores the UI on its own (random clicks, typing, navigation) and checks rules that must hold on every screen it reaches. The engine uses Bombadil (Antithesis, open source) for web UIs.

1. Ticket 0 (`skills/verify-harness`) adds Bombadil as a pinned dev dependency (`npm install --save-dev @antithesishq/bombadil`) and a first `.engine/verify/properties.ts`. Each V2 ticket adds its own properties to that file. QA only runs it; a missing or broken file is a QA finding, not something QA fixes in place.
2. The properties in `.engine/verify/properties.ts`, one per plain sentence from the tickets. Always include the defaults. Bombadil is young: check the shape below against its manual for the version you install, and pin that version.
```ts
import { extract, always, eventually } from "@antithesishq/bombadil";
export * from "@antithesishq/bombadil/defaults";   // the built-in properties (uncaught errors and the like)

const alertText = extract((state) => state.document.querySelector('[role="alert"]')?.textContent ?? "");
const loading = extract((state) => state.document.querySelector('[aria-busy="true"]') !== null);

// "An error message is always words a person can read, never raw data."
export const readableErrors = always(() => !alertText.current.trim().startsWith("{"));
// "The page finishes loading within five seconds."
export const finishesLoading = eventually(() => !loading.current).within(5, "seconds");
```
3. Run it against the harness's app, bounded by time, because it explores until stopped:
`timeout 600 npx bombadil test <url from verify-app up> .engine/verify/properties.ts --headless --exit-on-violation --output-path artifacts/properties/<checkpoint>`
4. Read violations: `jq -r 'select(.violations != []) | .url' artifacts/properties/<checkpoint>/trace.jsonl`. Each one becomes a ticket with the trace attached. Exit codes are not documented; trust the trace file, not the exit code.
5. V2 tickets run the same on their own screens, builder and verifier, as part of their proof (`skills/verify-ticket`); QA runs it at the checkpoint on every screen the milestone touched. `verify.property_ui: false` turns both off (V2 tickets are then proved at V1, and the ticket says so). Native and desktop apps skip it and say so.

## Rules
- A "finding" that is really a new feature goes to the planner, not into a fix.
- Stop after sign-off. No polishing.
