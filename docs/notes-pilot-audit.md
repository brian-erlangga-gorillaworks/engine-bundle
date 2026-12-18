# Runner Desk readiness audit

**15 December 2026 · Mars · Local Desk and two Linux Arc workers**

## Verification environment update

The [current Notes pilot](http://127.0.0.1:8797/#notes-build) uses engine `1a948c6`. Run `952e5377` stopped before QA when the UI verifier could not resolve `axe-core/axe.min.js`. The worker preserved its three uncommitted edits. The failed attempt remains closed.

After the benchmark, Desk restored axe-core 4.10.3 in the isolated pilot runtime and verified its tools without a model. On a disposable copy of the exact edits, the seven acceptance checks passed. The UI verifier returned zero blocking findings and zero warnings at 390 and 1440 px. These later observations are separate from the original benchmark. No sweep or independent reviewer ran.

## Earlier build controls update

The [Notes build view](http://127.0.0.1:8794/#notes-build) now uses the staged engine at `1daf07e`. One prior operator run stopped after a 335-second builder session, leaving three files uncommitted. All seven recovery checks passed against a disposable copy. The sweep and independent review are outstanding. A disposable clone also passed the human checkpoint and startup checks. No new live model run was launched during this update.

Use the [current walkthrough](notes-live-demo.md) for the new controls. Earlier observations below describe the setup before this build.

## Earlier sandbox audit

**The minisforum2 sandbox passed. The Notes build is paused before model use.** The worker's Primary ChatGPT sign-in passed the native CLI check and the sandbox health check. The login claim has been released. The operator could not confirm all subscription limits. No spending attestation or run grant was issued. No model sessions, product changes, tracker writes or deployments occurred during the sandbox fix.

### Sign-in status update

Both dashboard instances reported the sign-in lock released. The updated [Desk](http://127.0.0.1:8795/) showed no active login. The native status command and the staged runner returned a ChatGPT login and a passing sandbox. Subscription controls remained unverified. Both pauses were still in place. The build, sweep, review and session counters remained zero. All 35 Desk tests passed after the sign-in fixes.

## Five minutes with Desk

1. Refresh [Desk](http://127.0.0.1:8795/). Select **Mars → Notes search → Verification → Check runner**. This reads the current state on minisforum2 over Arc. It displays the checkout, engine, recorded phase, counts and blockers. It makes no model call. A missing connection means unknown. A timestamp is a snapshot.
2. Choose **Rehearse handoff** to show the context transfer. The sender includes a prepared answer for comparison. Its passing receipt measures transfer and known tests only. For a fresh run the staged checkout is separate and contains just the starter history.
3. **Test prepared app** runs the known solution on minisforum4. **Work → Run locally** opens that prepared version on this PC. Try ` mIlK `, add a nonmatching note, clear the filter, and confirm only the intended note disappears on deletion. Use **Practice review** to exercise the simulated human hold.
4. In **Machines → minisforum2 → Notes search → Codex → Primary**, choose **Sign in** and finish the device flow personally. Check sign-in again. Leave builds paused. The running Desk does not start a fresh agent from Save assignment. No one should paste a code, API key or login file into chat.
5. After the blockers below are resolved, use one explicit approved dispatch for the Notes feature. The full loop must be authorized separately from a single Linear issue. The coordinator's gated worker entry is still separate from this Desk checkout. Do not present a rehearsal or a local preview as a fresh build.

## What ran

| Evidence | Result on this run | What it establishes |
|---|---|---|
| [Notes project](https://linear.app/teamgw/project/engine-dry-run-notes-app-a4e597e494f6) | Nine Todo rows, three parent stories, six executable issues. None tagged ready | No live claim occurred. MAR-1094 is the first planned issue |
| minisforum2 transfer `dd656de3` | 9.359 s. Six work items. Two failing search assertions on starter, zero on reference | Approved inputs reached this host and the checks discriminate |
| minisforum4 starter `2ec0e1ef` | 19.15 s. Linear identity, registration, handoff, unit and mock checks passed | The frozen starter is reproducible |
| minisforum4 prepared app `299033c0` | 19.45 s. Unit, search, mutations, recovery and layout passed across 390 and 1440 pixels | The known solution satisfies this driver |
| minisforum2 clean feature checkout | One starting unit test passed. Milk and zebra queries failed as expected. Chromium 143 launched outside Codex | There is genuine work left. The solution was excluded from this checkout |
| Independent Codex sandbox probe | Both Git reads, reviewer write protection, private TCP loopback, proxy rejection and Chromium page load passed on minisforum2. The unit test passed in verification. | The browser test reached the missing Search titles field. Both API assertions still failed as expected on the starter. Other hosts were unchanged. |
| [PDF Timesheet](https://linear.app/teamgw/project/pdf-timesheet-import-2a9e63068661/issues) | Native `-Check` passed. Desk now passes five service and two route checks. 36 bilingual mock journeys, 138 selected .NET tests and 18 isolated recovery cases passed | Existing local stack and synthetic checks work. No authenticated full import, live model or end-to-end submission proved |

The timings above cover fixed tasks. They cannot predict fresh implementation time. Measure first-run latency separately from warmed runs. Preserve both failures and successes.

## Staged Notes environment and release conditions

The private pilot lives on **minisforum2** in `~/.local/share/runner-desk/notes-pilot-1daf07e/`. It has Node, Playwright 1.57, Chromium, the runtime dependencies, a pinned engine export, private runner configuration, local Git identity, no Git remote and a paused state directory. The native Codex CLI is 0.178.0. The Desk profile is Primary. Its sign-in was verified on 15 December at 20:16 Toronto time. Use **Primary** for this staged path. The candidate export is from local branch `codex/notes-loopback` based on `7f9dcff`, separate from the older Desk branch. It excludes uncommitted coordinator changes.

| Condition | Finding and owner |
|---|---|
| Runtime isolation | Ubuntu 24.04.5 on minisforum2 now has the distribution's Bubblewrap profile loaded. The host user namespace restriction remains enabled. The runner uses an opt-in Linux permission profile for local browser tests, with no external domains allowed. See the checks below. |
| Subscription | Primary returned a verified ChatGPT login. A designated operator must confirm included-only hard limits, no credit fallback and the actual permitted model/effort pairs. The engine expects an external machine/profile attestation valid for 24 hours. Missing today. Login does not prove the credit policy. See [Codex authentication](https://developers.openai.com/codex/auth/) and [plan usage](https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan). |
| Engine and starter | Engine `1daf07e76a11c47cf8bfc8f8c24c41b94f9caff5`. Corrected starter `d1aac33bcf013d5abcbe137b767da8ea0385d243` directly above original `f6f8dbe`. Base `315cb1a0b17ede9cf7fa45e58536f0ef4f7937a9`. Branch `codex/notes-search`. Desk and the worker independently matched export fingerprint `743573a6f9a171a8935fdcaf4855e25254b48409b4cd3b15875fe9210fa16ddc`. The two earlier stages were left untouched. |
| Plan dependency | The earlier smoke check depended on a later deletion fix. The updated driver and integrated local outcome group all six obligations while leaving the original server, product tests, PRD and golden contract unchanged. A disposable forecast confirmed one batch and sufficient session capacity. Live Linear issues have not been rewritten. |
| Limits | Proposed test configuration only. One builder at a time, Sol High for implementation and Astra High for fresh review by bundle default, 240 s inactivity, 900 s per model session, 180 s per verification command, two build cycles, six sessions per run and day. One integrated build, sweep and review leaves three sessions for one repair cycle. Both holds remain in place. No auto-recovery, publishing, merging or deployment. |
| Actual dispatch | The [Desk adapter](../runner/runner_desk.py) checks health and rehearses. The staged engine has the full-feature worker and Arc transport. Its own inspection verified the clean checkout, profile, project and revision without a grant. Connect explicit operator approval, a matching active assignment and confirmed remote pause or revocation before live use. The current registry deliberately rejects active model rows with preferences. Keep machine ownership centralized before adding another developer. A label or saved preference alone cannot grant this. |

### Sandbox evidence on minisforum2

The original failure was `bwrap: loopback: Failed RTM_NEWADDR: Operation not permitted`. Ubuntu's `bwrap-userns-restrict` profile was absent. The operator installed only this profile from the verified Ubuntu apparmor-profiles package and loaded it without a reboot, following the [Codex prerequisites](https://learn.chatgpt.com/docs/sandboxing#prerequisites). The profile SHA-256 is `11d39094f044f0cda0febb3ad517b830301da6b2ce929664af09ee9e4dd264f9`. Both default sandbox modes then read the exact starter head. The default workspace profile still denied Node listen and Chromium shutdown.

Engine `1daf07e` uses [Codex permission profiles](https://learn.chatgpt.com/docs/permissions) for this pilot. The browser and server share a private loopback interface. A request for the reserved test.invalid domain returned HTTP 403 with blocked-by-allowlist. Neither role could write Git metadata or the login directory. The browser read the expected page from a fresh local server in the verification environment. A disposable copy forecast one batch with sufficient allowance for a repair. Both live pauses remained in place. The clean checkout contains no Git remote. The six linked Linear tasks still showed Todo.

From the headless-arc-pilot checkout run `python -B runner/desk_notes_health.py` for a current, model-free check. The Desk process must load this revision of the adapter to show engine `1daf07e`. Let any open sign-in terminal finish before restarting Desk. Check the Primary login and spending controls again before any feature grant. No account setting was changed by the sandbox repair.

### What to do if /ship stalls

| Signal | Action |
|---|---|
| No phase record, or host unreachable | Check Arc and the worker assignment. Keep ownership unresolved until the previous process is accounted for. Never start a duplicate to find out. |
| Phase timestamp old | Refresh the probe. A phase timestamp is not a heartbeat. Correlate with the runner monitor before declaring a stall. The pilot's inactivity cutoff is four minutes and the per-session ceiling is 15 minutes. |
| Repeated failing case, exhausted allowance, or nonzero exit | Stop dispatch. Keep the branch and failing case. Compare last good head, changed files and test output. Resume at a bounded repair only after the cause is understood. |
| Approval needed | Show the single question, evidence, affected PR and exact revision. Record the answer. Reapply `agent-ready` only after resolving the hold. Critical PRs also require confirmed human merge. Other independent tickets can continue. |
| Agent reports success | Independently rerun the original protected checks against the resulting revision. Compare the scope and test inventory. Require sweep, separate review and manual product QA on that head. A later push invalidates stale evidence. |

**Today** the runner writes phase state under `pilot/state/ship.json` and a run ledger under the state directory. The new Desk check reads a bounded summary on demand. The staged configuration is paused, with zero fresh sessions. Desk cannot yet proactively alert you, interrupt an active CLI, or resume an abandoned live claim across PCs. Its assignment pause acts on routing. For a live pilot an operator must own the process and confirm termination before release. These gaps are priorities 01–04 in the [review list](runner-feature-review.md).

### First fresh test acceptance

Use the starter, never the prepared solution, in a dedicated checkout. Verify the baseline searches fail for the right reason, dependency plan is current, and tools work in the **same** sandbox as the builder. Record model version, engine digest, plan digest, seed, branch and run ID. Test the saved mock, literal title matching, stale responses, preserved filters, exact deletion, retry safety, keyboard access and both viewport widths. Validate a new head, clean scope, all seven configured command slots, independent review on that head and preserved evidence. Demonstrate a failed test, simulated disconnect and human hold on disposable fixtures. Verify one attempt owns the job after recovery. Only then measure the first successful feature and expand to a second unrelated feature.

## Existing application audit

[PDF Timesheet Import](https://linear.app/teamgw/project/pdf-timesheet-import-2a9e63068661/issues) had **439 issues** in the snapshot. 267 were done, 49 canceled, 23 duplicates and 100 open. Nine open issues matched Desk's human-action rules. **63 closed issues still had agent-ready**. A label-only dispatcher would be unsafe. No labels were changed. Of 205 completed issues with valid start and finish times, median cycle time was 1 h 23 min and p90 was 21 h 20 min. These describe historical Linear transitions with mixed human and machine work. They are not agent benchmarks or production deployment lead time.

The PDF workspace was already mid-change on `codex/mar-1012-review-mapping`. The same count of 14 working-tree entries remained afterward. No edits to product source, branch switch, credential handling or full upload were requested from the test harness. The full `-Week` flow can persist draft time even when interrupted. Reserve a restored database and an unused synthetic period with the product owner first. A local emulator by itself does not isolate every Phoenix write. Keep the legacy Windows services and browser driver on a compatible worker. The Linux runner can handle separately verified portable components. No macOS execution was verified.

**Brownfield decision** — Register a repository once with a maintainer-reviewed environment description and test adapters. Each feature references its base revision plus a small override for fixtures, flags and checks. Discover existing scripts, CI, dev containers and setup docs before proposing a recipe. Start by checking healthy services and their versions. Launch only missing, explicitly trusted components. Track ownership, port allocations and disposable data separately per run. Stop only what the run created. This should happen before the builder gets a ticket. Standard npm detection remains a convenience for small single-service repositories.

## Engineering checks

The loopback repair passed 110 offline tests across the Codex adapter (9), worker (7), verification (13), ship loop (49) and Desk (32). The pre-login Arc inspection matched the engine digest, starter and base with the six-session cap. It reported sandbox passed, login absent, spending controls unverified and worker paused. The scope digest was `661be3478418c44845b3ab0ab4eb0a66e4f2db49b28d093707812c716a191037`. The CLI and model boundary in the offline worker tests is simulated. No live builder, sweep or review was launched.

### Earlier rehearsal

The local Desk suite passed 32 tests. Eight coordinator suites passed 87 tests when invoked separately. A first combined invocation produced Git fixture setup failures, so the individual results do not certify that the combined harness is stable. A first run against the developing worker held the revoked job after two simulated calls instead of reaching the expected third. The later seven-case worker suite passed twice using Desk's real claims module and simulated model responses, including once against a frozen copy. Both runs recorded the same engine fingerprint prefix `7e4e2eb02023` before and after the suite. The engine and tests were changing during this work, and the cause of the earlier timing difference is unconfirmed. Pin the final revision and rerun before live approval. These offline tests are separate from the latest pinned engine inspection. The new stage passed a second clean-tree check, Chromium launch outside the sandbox, baseline unit test, seven-command plan validation and queue forecast. Both expected search assertions still failed. The publishing helper test also passed after replacing its example email with a neutral local Git identity.

The [interactive shortlist](http://127.0.0.1:8794/review) stores only proposal numbers in this browser. The [project portfolio](runner-test-projects.md) gives scenarios, failure drills and acceptance checks.

## Audit boundaries

The dashboard is served locally. Machine claims and reservations live in this Desk's SQLite database. Other developers' PCs and ad hoc SSH users can still collide. The optional shared folder publishes a nickname and timestamp only. Linear project links, published images and the pinned team demo can be shared through viewer access. A local screenshot or a local preview is not a shared environment. Desk reads Linear and preserves a separate synthetic rehearsal. Live planning, automatic label updates, merge attestations and alert delivery were not exercised. This is a workflow and readiness audit of the checked paths, not a certification of every application, account, machine or team.
