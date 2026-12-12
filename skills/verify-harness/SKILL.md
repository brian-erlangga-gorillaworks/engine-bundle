---
name: "verify-harness"
description: "Create or maintain a product repo's verify harness: one skill that launches the app, checks it is the right build, drives it like a user, keeps evidence and cleans up, plus the feature map that says how to reach every feature."
---

# Verify harness

Every behaviour ticket is proved by driving the real app (Gate 9). That needs two things in the product repo, and this skill makes and maintains both:

- **The harness** in `.engine/verify/` (`verify.harness`): a page called `SKILL.md` with six fixed sections, the control CLI `verify-app.mjs`, and its `verify.config.json`.
- **The feature map** in `.engine/feature-map/` (`verify.feature_map`): one file per user feature saying where it lives, how to reach it, what it should do and how to prove it.

A verifier who has both can check any ticket in minutes without asking anyone how the app starts.

## When it runs
- **Create:** ticket 0 of the first run in a repo that has no `.engine/verify/`. The planner adds it at kickoff (`skills/idea-to-linear`) as the first ticket, blocking every behaviour ticket. Adopted projects get it as the first ticket after adoption.
- **Maintain:** the builder, on any ticket that changes how the app starts, seeds, signs in or is reached; the QA thread at each checkpoint (section Maintain).

## Create (ticket 0)

### 0. A repo with no app yet (greenfield)
The nine steps need something to drive. In a new repo ticket 0 also builds a **walking skeleton**: the app's start command, a health route that serves the build's revision, one screen with the app's name as its marker, and one tiny round trip (a form that saves one value and shows it back, and a read-only API route that returns it). Steps 4 to 6 run against that round trip, and it becomes the first feature map file. The first real feature ticket replaces it; in greenfield the contract ticket's example feature replaces it and stays as the pattern to copy (`skills/codebase-mode`). Keep it under 150 lines; it is scaffolding, not a feature.

### 1. Copy the templates
From the engine: `templates/engine/verify/verify-app.mjs`, `ui-check.mjs` (UI products), `preview.mjs` (the developers' live local run, section 7), `verify.config.example.json` and `.gitignore` to `.engine/verify/`, and `templates/engine/feature-map/` to `.engine/feature-map/`. Rename the example config to `verify.config.json` and fill it from the repo: start commands, health URL, the field that carries the build revision, the `install` command a fresh checkout needs before it starts (restore, `npm ci`; leave it out when start does it; never a migration or seed: it runs without the harness `env`), seed and reset commands, artifacts folder, cleanup folders.

Rules for the config:
- Placeholders: `{run}` (the run id), `{port}` (a free port the CLI picks at `up`), `{head}` (the commit checked out at `up`). Use `{port}` for every port and `{run}` for every database name or data folder, so parallel runs never share state. Put every connection string and data folder the app reads in `env`, with `{run}` in it (for .NET, `ConnectionStrings__<Name>`; for Node, the variable the app reads): `env` overrides a developer's own user secrets and `.env.local`, so a run on their machine never opens their dev database; under `dotnet run` a launch profile's `environmentVariables` beat it, so when a profile sets a connection string, the start command adds `--no-launch-profile`. A connection that holds no person's data (a local cache, a storage emulator) may stay shared: list its name in `previewSharedConnections`, which review checks. The live preview refuses a harness whose `env` sets no connection string (`ConnectionStrings__*`, `DATABASE_URL`) or data folder (`*_DATA_DIR`), sets one whose database name or path lacks `{run}`, or misses a `ConnectionStrings__<Name>` for a name the app's `appsettings*.json` or the developer's user secrets declare (names only; a settings file it cannot parse stops it); it drops those keys, and the `*CONNSTR_` forms, from the developer's own shell. It cannot see every way an app finds its data (a `.env.local`, a hard-coded path): pinning those is the harness author's job, checked at review.
- `cleanup.remove` entries are removed only when written with `{run}` and only when the final folder name holds the run id. Anything else is ignored, so a run can never delete a folder other runs share.
- **The revision must come from the build itself**: embedded at build time or read from git by the app, and served on the health URL. Never pass it in through `env` from the harness, or a stale build would pass `doctor`. Set `health.expectRevision` to `{head}`.
- Add the `artifacts/` folder (verify runs and property runs write there) to the repo's `.gitignore`. Evidence never goes into a commit (see `skills/verify-ticket`, Evidence).
- `seed` loads synthetic data only. Never a copy of production, never a real person's name, pay or tax figure.
- Secrets come from the cloud environment's variables, never the file. If a needed secret is missing, the ticket stops with a `needs owner` line naming the variable, not the value.

### 2. Write the control adapter
The CLI is the default adapter for web apps (Playwright underneath). A repo that is not a web app (a desktop app, a mobile app, a CLI, a service with no UI) writes its own adapter with the same contract: seven capabilities, one JSON line out, exit codes 0 ok, 1 failed, 2 bad input, 3 no session.

| Capability | What it means | `verify-app.mjs` |
|---|---|---|
| Bring up | Start an isolated copy for this run, wait until healthy, seed it | `up --run <id>` |
| Prove identity | Show it is this repo at this commit, not some other server on the port | `doctor` |
| Drive the UI | Act as a user: by role and name, label, text, component, test id | `browser click/fill/...` |
| Drive mapped states | Reach the states the feature map names (signed in as a role, empty list, error) | `browser` plus `reset` and seed variants |
| Inspect, read only | Look at what the app stored or returned, without changing it | `api get` (GET only) |
| Evidence | Screenshot, accessibility snapshot, trace or recording | `browser screenshot/snapshot`, `trace start/stop`, `up --video` |
| Clean up | Stop everything it started, remove run data, keep the evidence | `down` |

Several runs in one checkout: pass `--run <id>` to every command (or set `VERIFY_APP_RUN`). With one run up, commands find it on their own.

Fail closed: if a capability cannot be done, the adapter exits non-zero with the reason. It never falls back to a shared server, a production URL, or skipping the step.

### 2b. The browser
The CLI needs Playwright (`@playwright/test` or `playwright` as a pinned dev dependency; `ui-check.mjs` also needs `axe-core`, pinned) and a Chromium it can launch, in the builder's container and in every verifier's: `npx playwright install chromium` (on Linux containers add `--with-deps` if system libraries are missing). Where the network blocks the download, point `browserPath` in `verify.config.json` at a Chromium already in the image; if there is none, stop with a `needs owner` line naming the missing browser. Put the install step in the Launch section.

### 3. The nine-step setup check
Ticket 0 is done when all nine pass in the builder's container and again in the verifier's. Each step's output goes in the Checklist note.

1. `up --run t0a` exits 0 and prints the base URL.
2. `doctor` shows the expected revision (the head sha, served by the build itself) and the app's identity marker.
3. A second `up --run t0b` in parallel also works, on different ports and data; from here, every command names its run with `--run`.
4. One feature from the map is driven end to end with `browser` commands only.
5. The same action's network calls are visible in the command output (`requests`).
6. `api get` confirms the stored result without changing it.
7. A screenshot, a snapshot and a trace land in the artifacts folder.
8. `down --run t0a` and `down --run t0b` exit 0; no process from either run is left; run data is gone; evidence is kept.
9. A deliberately wrong check (expect text that is not there) exits 1 with a reason a person can read.

### 4. Write the harness page
`.engine/verify/SKILL.md`, these six sections, in this order, each short and exact:

```
# Verify <app>
## Launch      install steps (dependencies; `npx playwright install chromium`), the one up command, what "ready" looks like, how long it takes
## Doctor      the doctor command and what each field must say
## Drive       how to reach each role and state; the locator habits that work in this app
## Evidence    what to capture for UI, API and background work; where it lands
## Cleanup     the down command; what it removes and what it keeps
## Helpers     seeds, resets, fake sign-in, clock control, anything else a verifier needs
```

### 5. Property runs (web UIs, when `verify.property_ui` is true)
Add Bombadil as a pinned dev dependency and a first `.engine/verify/properties.ts` with the defaults and one property, and run it once against the app for 60 seconds (`skills/qa-findings-loop` section Properties). V2 tickets add to this file; QA runs it at checkpoints.

### 6. Seed the feature map
One file per user feature the spec or the app already has, in the shape `templates/engine/feature-map/feature.md` sets. Start with the features the first batch of tickets touches; every later ticket adds or updates its own (builder checklist).

### 7. The live preview
`preview.mjs` is how a developer watches the run on their own machine, from the moment this ticket merges: `node .engine/verify/preview.mjs --branch <feature branch>`. It builds each new head of the branch in a hidden checkout in the user's cache folder (never inside the repo), starts it with `verify-app up --no-browser` (so the same ports, `{run}` data and synthetic seed), and serves the last healthy one at `http://preview.localhost:<preview.port>` (its own host name, so its cookies never mix with the developer's own apps on localhost), with the list of merges at `/__preview`. It refuses a harness whose `baseUrl` or `health.url` lacks `{port}`. Prove it once in the builder's container: start it on the ticket's branch, see the page through it, and stop it with Ctrl+C (no run left up). Add one line to the Launch section: the preview command, and that it needs Node and Git beside what the app itself needs to run.

## Maintain
Run it whenever a ticket touches start-up, seed, sign-in or routing, and at each checkpoint. Re-run the nine steps.

`.engine/verify/preview.mjs` and `verify-app.mjs` must match `templates/engine/verify/` at the run's engine version, compared and copied like `ui-check.mjs` below (a **Changed** verdict; no new dependency). After an engine upgrade, a `harness` ticket copies them before the preview is announced.

UI products: `.engine/verify/ui-check.mjs` must match `templates/engine/verify/ui-check.mjs` at the run's engine version (a harness built under an older engine has none). The first UI ticket of a run, and QA at each checkpoint, compare the two; if it is missing or differs, copy it in, add `axe-core` as a pinned dev dependency, and prove it with one run on a screen the app already has (exit 0 or 1 with JSON lines, never 3). That is the **Changed** verdict below. Then write one of three verdicts on the ticket or the QA report:

- **Clean:** all nine pass; nothing changed.
- **Changed:** the harness or a map file was updated in this ticket; list the files.
- **Blocked:** a step fails and the fix is outside this ticket. Open a ticket for it, mark it blocking every behaviour ticket it affects, and tell the coordinator. Behaviour tickets do not merge on a broken harness.

## Never
- Point the harness at production or a shared environment.
- Store real data, secrets or screenshots of real records in the repo or artifacts.
- Let a verifier pass a ticket without driving it because "the harness is flaky". Fix the harness first.
