# Notes Phase 1

Use a private copy of the Notes export at ef99be50. Keep the original worker readback, terminal receipt and campaign records together. Keep this folder, the grader and the mutations outside all builder inputs. Do not publish private evidence.

## Reproduce the offline comparison

Run from the engine root with Node 22, Playwright 1.57.0 and Chromium installed. Set NODE_PATH to the directory containing playwright if needed. Use a new output directory for each trial. The comparator is the local GWStack Hill Climb skill.

```powershell
$lab = "evals/experiments/notes-phase1"
$compare = "$HOME/.agents/skills/gwstack-hillclimb/scripts/hillclimb.py"
python -B "$lab/scorecard.py" $private --dispatch 2026-12-16T20:54:51Z
python -B "$lab/evidence_trial.py" "$out/evidence"
python -B $compare "$out/evidence/original.json" "$out/evidence/candidate.json"
python -B "$lab/trial.py" "$private/snapshot" "$out/browser"
python -B $compare "$out/browser/workers-1.json" "$out/browser/workers-3.json"
```

The evidence trial loads the original campaign validator from a1f2c1d and the current validator using the same local helpers. It simulates Git ancestry. It tests coverage and evidence integrity, including repeated display IDs and changed artifacts. The score describes decisions about evidence. Written observations alone cannot establish that a browser task passed. Older open campaigns missing a digest must be reconciled before upgrading. Keep the original pin available to finish an in-flight run.

The browser trial compares one and three isolated contexts in alternating order across three pairs. Each case starts a real server on a unique loopback port with fresh in-memory data. Seven development scenarios model the sweep defects. Two additional scenarios test exact selection and conflicting replay. These are related to prior integration work and should be treated as exploratory validation. Each runs on a clean and a deliberately broken copy at 390 and 1440 pixels. Each negative control must run through its assertion. A timeout or missing test aborts the comparison. The probes cover representative symptoms. Retain the original acceptance suite, exploratory sweep and fresh review.

Require at least a 15% reduction even when comparing the slowest candidate to the fastest baseline. The recorded one-worker range was 43.92–63.17 seconds. Three workers took 39.36–49.96 seconds. All 216 observations passed. Retain one worker by default. Keep shared state and dependent steps serial. The helper in evals/checks/browser-batch.mjs accepts only explicitly isolated cases for parallel runs. A batch failure includes every result in error.results.

## Next live comparison

Use the same starter, approved product contract, machine, model effort, environment and protection settings for both sides. Each comparison needs at least three fresh matched repeats. Record failures and owner interventions. The single original run provides historical context only. Compare dispatch to QA separately from QA to verified delivery. Record new defects using an independent task set that neither the builder nor the benchmark author has tuned against.

1. Compare the incumbent and candidate with Sol High building, Astra High reviewing and sweeping, and the existing escalated repair path. Require a clean final independent review, all original tasks, all prior regressions, no extra steering, no leaked processes and a confirmed shutdown. Reject missing evidence or any regression.
2. Change one model assignment at a time. The optional codex.sweep_model and codex.sweep_effort now let a trial keep Astra High on integrated sweeps while measuring Sol High reviews in isolation. Defaults still follow the reviewer for feature sweeps. Worker subscriptions and grants must cover every requested role. An Astra High builder needs an approved stronger escalation target or a separate, explicitly approved stop policy. Never silently disable escalation or change billing.
3. Report the timing range, all model calls, cached and fresh inputs, output, repair attempts, CI runs and time to first merge. Initial goals are at most 30 minutes to QA, eight million reported tokens, twelve model calls and two repair attempts. Preserve all failed trials. No model outcome follows from a routing test.

## GitHub sandbox

The local Desk worker rejects delivery. Use a separate approved operator with GitHub permissions. Do not give model workers these permissions. Keep the live demonstration archive immutable. Publication requires a separate approval for public source and the exact repository, branch, allowed paths, tracker scope and actions.

The candidate workflow notes-ci.yml assumes the complete Notes test tree, package lock and four verify/search.cjs flows. Install it on the approved feature/notes base before opening a topic PR. Use a synthetic baseline compatible with the approved checks. A ticket missing prerequisites cannot qualify for this full suite. If the release cut needs an integrated PR, identify that explicitly. Do not claim ticket-by-ticket performance for an integrated-only test.

```yaml
ci:
  required_workflows:
    - workflow: notes-ci.yml
      freshness: ready
      jobs: ["notes-verification"]
```

Require strict up-to-date checks on the feature branch before autonomous merging. The workflow skips heavy work on drafts. It runs on Ready, non-draft updates and reopen, and separately on the landed feature revision. A draft needs an authorized transition to Ready. The local-only worker cannot perform this. Preserve required approvals. Recheck the exact head and base, GitHub checks and unmodified workflow before merging. A changed base invalidates stale evidence. Refresh locally, reverify, then update the existing PR once. Do not trigger CI on review comments.

For each workflow run collect `python -B evals/experiments/notes-phase1/ci_timing.py OWNER/REPO RUN_ID`. Job wait includes any scheduling and dependencies between creation and start. Missing timestamps remain unknown. Record PR ready, latest required check completion, merge, landed CI, and confirmed tracker timestamps separately. Compute wall time across overlapping intervals only once. Count failed and superseded attempts. A separate delivery receipt must cover the published revision before closing eligible children and then parents. Never close a parent on a partial PR.

References include [GitHub events](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows), [checkout](https://github.com/actions/checkout) and [setup-node](https://github.com/actions/setup-node).

## Notes delivery operator

The Notes experiment uses a separate private operator checkout. The Desk worker keeps its local-only grant. The operator uses the authenticated GitHub CLI on the controller. It publishes only the approved synthetic paths to the Notes sandbox. Never put this directory, review receipts, issue mapping, control files or the runner state in the public repo.

1. Prepare a dedicated Git clone at `$private/delivery-checkout` with LF blobs. A repository owner first establishes the trusted feature branch, workflow and locked dependencies. Verify strict `notes-verification` checks from GitHub Actions including admins. A workflow change needs its own owner approval. Keep main unchanged.
2. The client is a standalone browser contract. Its first PR can only add the three client files to the empty baseline. The second PR adds the service and integrated tests. The full suite runs on that PR and every subsequent integrated revision. Protect the branch before either PR. Do not reuse the initial client-only exception on an existing app.
3. With one clean local commit over the current feature head, run `python -B "$lab/deliver.py" $private integration check`. Use `client` instead for the first PR. The integration check runs all eight commands from the frozen Notes plan and the 36 positive and negative controls. It writes individual logs and digests outside Git. Set NODE_PATH for the private copy of Playwright. The release probe pins the reviewed server hash in a separate byte-preserving copy. Never transcode it through the Windows default code page.
4. Record actual independent verdicts in the private `<unit>-review.json` with `head`, `base`, `cases`, and `rounds`. Each round names its reviewer, exact pair, verdict, risk, three counts and evidence. A corrected export also requires a `corrections` map of relative path to source digest, replacement digest and reason (`from`, `to`, `reason`). Re-run checks, controls and reviews after changes. The controller trusts the operator to attest reviewer identities. Only public-safe summaries belong in `history`.
5. Use `preview` before granting publication. For a fresh approved candidate `deliver --apply` pushes the reviewed SHA, opens or recovers one draft, marks it ready, polls the matching workflow, rechecks the merge decision, squash merges and verifies the resulting tree, parent and push checks. On a changed base, review the new pair first. An update also requires `previous` with the original PR number, head and base. The topic lease must still match. A timeout or unconfirmed merge calls for readback. Use `gate` on a live PR and `landed` after merge. Never replay a merge on an uncertain response.
6. Keep tracker IDs private. Only after the integrated landed receipt, check the approved task set, current labels, dependencies, children and proof. Close children in dependency order, reread each transition and roll up only complete parents. The trial uses the authorized Linear connector separately. The standard runner can require an explicit `ci.landed_workflows` inventory during its existing completion path.

This experiment measures delivery of a previously built export. It does not automate model qualification, authorize a different project or enable GitHub inside the worker.
