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
3. Drive the whole feature map with the harness (`.engine/feature-map/`), every recipe, with evidence; re-run the harness check (`skills/verify-harness` section Maintain); run the property runs (section Properties), the fuzz pass (section Fuzz pass, when your brief says it is on) and every formal model (`skills/formal-check`).
4. Compare each screen with the approved prototype on its ticket (Prototype vs actual). A visible difference is amber; a missing state or broken path is red.
5. Each failure: one Linear ticket in the milestone, written as a bug to the issue standard (`templates/linear/ISSUE.md`: its `## Reproduction` filled from your run, `Reproduced: twice at <sha>` when you saw it twice), with the failing test or screenshot, severity (red or amber), and `Escaped from: [<ticket id | unknown>]`, always in brackets: the merged ticket whose change let the defect in (follow the failing lines back with `git log -L` or `git blame` to a squash commit, whose title names the ticket). Its fix PR copies the bracketed list as it is into the summary's `escaped_from` (`[unknown]` still counts as an escape; a bare `unknown` means the field was never filled), which is how the run counts escaped defects. Group duplicates. Never fix in place.
6. Report to the coordinator: what ran, pass and fail counts, the new tickets. The checkpoint stays open while a red QA ticket is open; the fixes go through `skills/review-loop-runner` like any ticket.

## Target-platform playtest

1. Name one driver and one current build, with the commit or revision, an artifact or launch link, and the target platform. Use the existing target session when suitable. Retain an identifiable last-known-good build when one exists.
2. Follow a short representative path from ordinary startup through a user action to its observable result. Use the actual target runtime and input. Record the build, platform, steps, and outcome with a short capture or runtime trace in the existing checkpoint or state document. Reuse an existing run only if it proves the same build, platform, and path.
3. On failure, record the first failed step, including evidence of what happened. Route a product defect through the existing QA findings loop and replay the same path on the fix. If access, a device, or the host session prevents a run, record the specific missing dependency and leave the affected proof pending. Send the designated human driver one short run recipe when their help is required. Promote the affected build or sign off the milestone's required playability proof only after that path passes.
4. Keep the project-specific launch, inputs, and device coverage in the project recipe. Mockups, simulations, and startup-only screenshots do not establish that the path is playable on the target.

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

## Fuzz pass (inputs, `verify.fuzz`)
A property run explores screens. A fuzz pass attacks inputs: it throws malformed and extreme data at every place the milestone lets data in, to find crashes and bad stored state before a user does. Runs at each checkpoint unless `verify.fuzz` is `"off"` (quote it in YAML, where a bare `off` means false).

1. **List the input boundaries the milestone touched**, from the tickets' fences and the feature map: file imports and uploads, API request bodies and query strings, form fields, parsers, webhooks, anything read from another system.
2. **Pick the generator per boundary.** Where the repo has a property-test library (`skills/formal-check` section 1), raise its run count for the checkpoint and add generators for the shapes below. Where it has none, drive the boundary through the harness with the list below, one input per command, so the failing input is in the evidence.
3. **The inputs:** empty and whitespace-only; one item, and thousands; the longest value the field allows, and one longer; wrong types (text where a number goes, a list where one value goes); negative, zero, huge and non-finite numbers; dates at month, year and time-zone edges; odd encodings, a byte-order mark, mixed line endings, right-to-left and combining characters; blank rows, a missing header, duplicated columns, a truncated file; the same request twice, and two at once. Synthetic values only.
4. **What counts as a failure:** an unhandled error or a 500; a hang past the page's own timeout; a wrong or partial value stored (read it back, read only, as in `skills/verify-ticket`); an error message that shows raw data or a stack trace; a second submission that doubles a record.
5. **Each failure becomes one ticket** with the smallest input that still fails (shrink it by hand or with the library), the command, and what was stored. `Bug: yes`, so its builder reproduces first. A crash on malformed input in a high-risk area is red and holds the checkpoint; elsewhere it is amber.
6. Only against the harness's own isolated copy of the app. Never a shared, staging or production environment, and never real files.

Unless `verify.fuzz` is `"off"`, verifiers do the short form on every ticket that adds an input boundary in a high-risk area: the list in step 3 against that one boundary, as part of the edges they drive (`skills/verify-ticket` step 6).

## Rules
- A "finding" that is really a new feature goes to the planner, not into a fix.
- Stop after sign-off. No polishing.
