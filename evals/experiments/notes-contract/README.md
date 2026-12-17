# Notes contract experiment

This is an offline feasibility test for two independent changes against the same approved starter. It uses scripted patches and actual Git, Node, HTTP and Playwright checks. It does not call a model, allocate a machine, create a worktree, write to Linear, stage a release or modify the starter. Source patches and the complete solution here are evaluation data. Do not provide them to live builders or count the replay as an autonomous run.

## Reproduce on Windows

Append `--sweep-regressions` to the integrated probe below for revised builds after the first two sweeps. It checks blank inputs (including U+2800), distinct accessible controls for titles with different internal spacing, confirmation and cancellation at both widths. The original reference predates these fixes and should fail this option.

For the separate post-run test, run `node evals/experiments/notes-contract/test-integrated.cjs <snapshot>` with a trusted private export of the integrated app. It copies only `server.mjs` and `notes.html` to a temporary directory, logs both SHA-256 values and starts a fresh loopback HTTP server on an ephemeral port. The test sends concurrent writes and a mismatched replay, then drives Chromium at 390 and 1440 pixels. A real save completes before the browser loses its reply. A second client creates a note with the same title. In half the trials the original is deleted before retry. Check the response, stored IDs, reloaded rows and filtered counts. This probe is outside the builder inputs and does not submit tracker events.

Use an existing Node 22 installation, Playwright 1.57 with Chromium, Git, Python 3.10 or later and the bundle's Python dependencies. The script verifies starter revision `e34b3ca5aa5d02c57ba9e6c6f3d9e46fdc58925e` in each temporary clone.

```powershell
$env:NODE_PATH = "$HOME/.codex/worktrees/notes-supervised/notes-search-pilot/node_modules"
python -B evals/experiments/notes-contract/replay.py --starter "$HOME/.gwstack-runner/evaluations/notes-feature-v2/notes" --mode paired --pairs 2
```

Use `--mode parallel` for a single overlap proof. The paired comparison alternates which mode runs first. It emits JSON on stdout. Progress goes to stderr. Test timings depend on browser startup and machine load. All timings are seconds from a monotonic clock. Overlap means simultaneous test subprocess intervals in different disposable checkouts. It does not establish simultaneous model calls.

## Separation

To check the **planning path**, run `python -B evals/experiments/notes-contract/measure.py "$HOME/.gwstack-runner/evaluations/notes-feature-v2/notes"` after setting NODE_PATH as above. It feeds the observed file and test boundaries into the recut helper. It supplies no Linear assignments, order or ticket count. The experiment compares a common owner with separate producers and wiring. The current estimates assume meaningful implementation effort. Higher handoff or review costs can favor one owner.

The real selector admitted both independent units on the temporary copy. Completing only one left wiring unavailable. Finishing the second released wiring. Both supplemental checks ran, the worker's verification scope stayed stable, and all nine commands passed after integration. This is a queue and verification experiment with prewritten patches. No live review or model call was involved. The older local checkout at f6f8dbe uses a different delete interception pattern. Its recovery check timed out waiting for Retry, so it is unsuitable as a release substitute without reconciliation.

Both sides use the approved Notes API decision. The service preserves the existing page while implementing literal title filtering, stable IDs and mutation semantics. The client reuses the approved v1 visual shell and replaces its simulation with actual HTTP behavior. The client check intercepts every browser request on loopback using fixed example responses. It never imports the app service. The optional request key for idempotent retry is a candidate implementation detail, outside the basic ADR. Review that choice before adopting it.

| Scope | Exact files | Isolated checks |
|---|---|---|
| Service | `server.mjs`, `test/api.test.mjs` | `node --test test/api.test.mjs` and the original API check |
| Client | `client/index.html`, `test/client.test.cjs` | `node --test test/client.test.cjs` |
| Integration | `server.mjs` | Replace the inline legacy page with the client file. Run every existing job including the real app browser checks. |

The experiment requires two independent failure controls before either schedule can run. The HTTP test must reject the original wrong-neighbor deletion bug. The browser test must reject missing search highlights. Each implementation is then applied separately in a clean clone. The script imports both patches into a third clone and wires the page only after both checks pass. It requires seven frozen jobs, including the repeated search command. The original test, driver, contract, spec, approval, mock and tracker profile stay untouched. The combined app must pass at 390 and 1440 pixels. Both schedules must produce the identical integrated Git tree.

## Paired observations

[Raw measurements](measurements.json) show both seeded faults were detected and all 28 integrated jobs passed across four replays. Each replay produced tree `fe5ee025af4fd42f56819f6faf5a80198fbbf3ae`. Times below are in seconds.

| Run order | Schedule | Isolated work | Overlap of independent tests | Seven frozen checks | Total |
|---|---|---:|---:|---:|---:|
| 1 | Serial | 10.203 | 0 | 80.656 | 92.359 |
| 2 | Parallel | 7.516 | 0.593 | 51.391 | 60.000 |
| 3 | Parallel | 6.156 | 0.500 | 50.609 | 57.953 |
| 4 | Serial | 9.843 | 0 | 51.078 | 62.156 |

Mean isolated work took 10.023 seconds serially and 6.836 seconds in parallel. The first serial run spent almost 30 extra seconds in frozen checks that follow both schedules. The sample demonstrates safe overlap for this split. It cannot predict end-to-end gains for live agents.

## Limits

The split requires an approved change to the source boundary, the local check map and any adapter path allowlist before real dispatch. The existing dashboard release does not accept the new paths. Model inference, reviewer judgment, staging and cloning are excluded from the loop timing. Integration checks are deliberately kept serial for both modes. Treat the estimate as a feasibility signal. A live comparison would need equal budgets and workload, an independently prepared acceptance suite and measured ticket-specific model intervals.
