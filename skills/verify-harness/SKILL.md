---
name: verify-harness
description: "Give a repo a scripted way to drive its real app (start it, click through it, read state, capture proof, clean up), so builders and QA prove every ticket on the running app. Use in gwstack milestone 0, or whenever a repo has no .engine/verify/."
user-invocable: false
---

# Verify harness

"It compiles" is not proof. Every gwstack ticket is proven on the running app, by the owner who built it and again by QA (after pstack's Prove It Works and its project verification skill; `NOTICE.md`). This skill builds the tool that makes that cheap: one command to start the app, drive it the way a user does, and capture evidence.

## When
- **Create**: the first ticket of milestone 0 in a repo with no `.engine/verify/`. The planner adds it, owned by QA, blocking the rest of milestone 0.
- **Maintain**: when a ticket changes how the app starts, signs in or seeds data, that ticket updates the harness in the same PR.

## Create
1. **Interview the repo, not the owner.** What a user touches (web UI, API, CLI), how it starts locally (prefer the repo's documented dev command and what CI runs), how an agent can drive it (an existing Playwright or Cypress setup first), what evidence it can capture, and whether two copies can run side by side. Ask the owner only what the repo cannot tell you.
2. **Make it start.** If the checkout does not build or start, fix that first or report exactly what blocks it.
3. **Copy the tools** from the engine: `templates/engine/verify/verify-app.mjs`, `ui-check.mjs` (UI products), and `verify.config.example.json` as `.engine/verify/verify.config.json`, filled for this app (start command, health URL, seed and reset, marker). Pin Playwright as a dev dependency (and `axe-core` for `ui-check.mjs`). Add the artifacts folder to `.gitignore`.
4. **Prove the harness** with these runs, each output pasted into the PR:
   1. `verify-app up` starts the app and `doctor` shows the right app at the right revision.
   2. One user path is driven end to end with `browser` commands only.
   3. `api get` reads the stored result without changing it.
   4. A screenshot and a trace land in the artifacts folder.
   5. A deliberately wrong check (expect text that is not there) exits 1 with a readable reason.
   6. `down` leaves no process and no run data behind, and keeps the evidence.
5. **Write `.engine/verify/SKILL.md`**, short and exact, for an agent reading it cold mid-task:

```
# Verify <app>
## Launch    install steps, the up command, what ready looks like, how long it takes
## Drive     how to reach each screen and state; locator habits that work in this app
## Evidence  what to capture for UI, API and background work; where it lands
## Cleanup   the down command; what it removes and what it keeps
## Helpers   seeds, resets, fake sign-in, clock control
```

6. **The end-to-end smoke path** (`commands.e2e`) reuses the same start and seed, so the coordinator's after-merge run and the agents' proofs drive the same app the same way.

## Using it on a ticket
Owners and QA run `verify-app up --run <ticket>`, drive the ticket's Proof step, keep the screenshot or response as evidence, and `down`. Evidence goes in the PR description as the commands and key output lines, never committed.

## Never
Let a ticket pass without driving it because "the harness is flaky". A flaky harness is a blocking finding against the harness, fixed first.
