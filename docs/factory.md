# Parallel builds and factory trials

Use one builder for small changes, unapproved decisions, shared files and dependent work. Additional builders can save elapsed time on independent tasks, but each uses another model context, a checkout and a session. Measure both token usage and elapsed time.

## Enable selective parallelism

Set `codex.parallel_builders: 2` under the existing `codex` block in the **external** runner config. The supported range is 1–4. Default 1. Run plain headless ship against a trusted feature checkout with a self-contained local plan. The existing queue enforces ticket dependencies, department slots, path overlap and the project agent cap. List exact files or folders in each ticket's Touches column, including tests. A shared contract change goes first.

- The runner selects independent ready tickets after milestone zero. Active work, parked issues, ambiguous paths, custom instructions, recovery and insufficient spare sessions prevent fan-out. Each additional builder spends a session. Two remain reserved for a sweep and fresh review when choosing a parallel batch.
- Each worker gets a temporary local Git clone and one ticket. Only committed content is available. Ignored dependencies, shared local ports, databases or caches need separate provision. If isolation is impractical, keep the serial setting.
- The runner waits for all workers, checks each commit against its allowed paths, updates the plan centrally, compares every staged file and mode to its worker commit, checks the resulting tree and parent, enforces the combined commit size and risk limits, rechecks pause and queue state and fast-forwards the feature once. A blocked worker, changed queue, paused run or conflicting edits stop integration. The full sweep, executable verification and independent review cover the combined result. Repairs stay together.
- For trusted independent test commands, set `verification_parallel: [checks.1, checks.2]` at the top of the **project** config. Choose 2–4 consecutive job IDs in proof plan order. Use separate resources. Unlisted jobs and negative controls stay serial. This is independent of model parallelism.

When a project parallel group consists only of positive `checks.N` jobs and every failure in it returns 42, focused repair sends the failed IDs together to the next builder. The runner keeps the first failure in plan order as its primary diagnosis. Additional IDs apply only to the failed revision. They expire on revision change or restart. This uses results from the scheduled batch and never starts another check to gather more failures.

This convention assumes the checks reserve 42 for a demonstrated defect. Mixed exit codes retain the primary diagnosis. A verifier setup exception stops the run. A batch with multiple confirmed failures cannot qualify for display-only review deferral. The full contract must pass again on the repaired commit before review and sweep. See the [offline code repair protocol](../evals/experiments/code-repairs/README.md) for the workload and limits of this evidence.

### Isolated verification and builder comparisons

The trusted runner can instead set `verification_lanes` as in [the example](../runner/codex.example.yaml). Use 2–4 workers only for self-contained commands with committed inputs and separate data, ports and output paths. Each parallel worker uses a temporary clone pinned to the same revision. Unlisted commands run serially in the original checkout. A parallel command cannot consume an earlier build artifact from another checkout. Leave this option off for private local fixtures or a shared database. Do not combine it with project `verification_parallel`.

Each prevention rule runs its historical controls before the current check. Priority checks run early within an independent block and must pass twice. A failure on either observation stops the batch before more work starts. A successful batch cannot replace the complete contract, exploratory sweep or fresh review. Parallel command workers do not start extra models.

Run `python scripts/gwstack_factory.py --builders 1 --compare-builders` for a scripted wiring check on two fresh synthetic fixtures. Only an explicitly authorized `--live --qualification` comparison measures Sol High versus Astra High on the first build. Repairs and review use the shared policy. A live baseline hold stops the comparison. Compare elapsed time and usage only when both trials qualify with complete telemetry. One pair is exploratory. It does not measure Notes or establish a winning default.


## Repeatable trial

In Codex chat use `$gwstack-chat factory` for the scripted trial. Use the bundle root with Python 3.10+, Git, Node, local Playwright and the matching Chromium. Set NODE_PATH to the installed node_modules folder if it is outside Node's search path. Use a sandbox-accessible Python for live Windows runs. The demo uses ephemeral loopback ports and synthetic data. No GitHub, Linear, production writes or API keys are needed. Live evaluation requires native Codex sign-in and the [subscription controls](../runner/README.md#subscription-controls). It consumes plan usage.

```powershell
python -B scripts/gwstack_factory.py --builders 1 --out "$HOME/factory-serial.json"
python -B scripts/gwstack_factory.py --builders 2 --out "$HOME/factory-parallel.json"
python -B scripts/gwstack_factory.py --live --discovery-only --out "$HOME/factory-discovery.json"
python -B scripts/gwstack_factory.py --live --builders 2 --out "$HOME/factory-live.json"
```

- Scripted mode uses known patches, a scripted sweep report and a scripted reviewer. Git, browser, HTTP service, executable checks, budget routing and integration run for real. It measures harness overhead, not model performance.
- Live discovery uses one read-only session with notes and the existing implementation. A separate rubric checks retry semantics, unresolved corrections, visual tolerance and plan boundaries. The build uses a frozen approved plan so both runs face the same task.
- Live build uses up to four sessions. Two builders leave enough for one sweep and one review. This deliberately bounded trial can stop on additional defects. Inspect the evidence before widening scope. Model output is untrusted. The runner independently executes the service, browser and integrated journey in its sandbox.
- Before repair, all three checks must detect the known regressions with code 42. The journey tests upload, preview, save, retry, reload and the stored row. The visual check measures text at 390 and 1440 CSS pixels. Absence of a browser, a missing command or a different failure cannot count as a detected seeded defect.
- Compare elapsed seconds, billed sessions and token categories across repeated matched trials. Cached tokens are part of input. Null means unavailable, including dollar cost for a subscription. Never extrapolate a model speedup from scripted runs. Use the offline tests for repair, false green, human routing and publication boundaries. [One autonomous pass](autodelivery.md) is independently opt-in.

## Optional hill climbing

Use `$gwstack-hillclimb audit` in a Codex chat to review evaluation quality. Use `$gwstack-hillclimb improve` with a named goal and approved budget to test a single hypothesis per round. Read the [scoring instructions](../codex/skills/gwstack-hillclimb/references/scoring.md) for pipeline captures, recorded engine task runs or a portable local format.

The [video](https://www.youtube.com/watch?v=rjI-Xieb9v8) and [Anthropic's evaluation guide](https://claude.dev/blog/automating-eval-design-and-hillclimbing/) inform this workflow. It works for prompts, plain parsers and workflow decisions. The local comparator uses no provider API. It requires separate case families, measures repeat variation and rejects hidden correctness losses. A one-off scripted factory run cannot establish generalization. Keep routine ship, publication approval and final acceptance separate.

## Recovering a sweep

In headless Codex ship, the sweep saves confirmed findings in its own `.engine/sweep/<run>/bugs.json`. A timeout never passes verification. When usable findings exist, the runner keeps a checkpoint in its external state directory. It can send them straight to one builder if another build and sweep are allowed and three sessions remain for repair, resweep and fresh review. Otherwise run plain ship again after the budget is available. The runner checks the checkout, branch, commit and finding contents before reuse. Changed findings require reconciliation. Standalone report-only sweeps never start repairs.

For the synthetic import repair trial, copy `scripts/tests/fixtures/factory/regressions.py` and `control.py` into a disposable demo checkout. Run `python -B control.py <full-original-commit>` to verify the original fails all nine regression groups. Exit 42 is expected only on that control. Run `python -B regressions.py` on the candidate and require exit 0. These checks supplement the service, visual and end-to-end checks. They target the demo CSV app and make no claims about client PDF extraction.

The second sweep found three additional cases. Run `python -B regressions.py --follow-up` to check a failed save after changing files, distinct IDs with leading spaces and keyboard focus after a second failed count request. Require exit 0 on the repaired checkout. Run it separately from the nine original groups so the original control stays meaningful.

Use `python -B regressions.py --polish` for three UI cases. Rechecking the same file after a failed save must leave one retry action and clear the error on success. Count recovery must move keyboard focus to the restored count. The demo checks for at least 8 CSS pixels between the current save and a previous retry.

A failed refresh after a confirmed write must offer Retry count. The browser check requires a GET without a second POST. Older trials incorrectly required Retry save in this state and could pass through server deduplication. Retain the original driver with its scorecard for comparisons.

Run `python -B regressions.py --recovery` for the stale count warning. A successful count retry after a saved row must clear the warning without submitting another row.

Each suite also accepts a matching control, for example `python -B control.py <commit-before-fix> --polish`. Use a different original revision for each set. The control checks each named scenario, including every subcase in a group. Only the intended observations across the whole suite return 42. A setup failure, timeout, unexpected error or mixed result fails verification. Add both commands to the demo golden contract to gate delivery. The short scripted benchmark only exercises its two seeded defects.

## Unattended repair trial

From the bundle root, with the same Python, Playwright and Codex setup as the short trial, choose a fresh output directory for each run.

```powershell
$run = Join-Path $HOME ("gwstack-trial-" + (Get-Date -Format yyyyMMdd-HHmmss))
python -B scripts/gwstack_factory.py --live --resilience --builders 1 --trial-dir $run --out "$run.json"
```

The builder sees all 20 historical cases. This measures repair against known regressions, so reserve different examples for independent evaluation. Seven sessions are available across building, sweeping, repairs and fresh review. Each has a 900 second hard limit and a 210 second inactivity cutoff. The host requires all seven commands, unchanged drivers and a simulated delivery to the reviewed commit. A timeout or incomplete usage can leave partial token data. Check `usage_complete` before comparing totals. No model receives the reference solution. Keep the trial directory private.

### Adaptive trial

Use the same command with `--adaptive` in place of `--resilience` and a new output path. The trial starts at seven sessions with eleven as the absolute maximum. Each extension releases only enough to fund a builder, a sweep and fresh review. The JSON budget shows the revision, number of covered cases and slots released. A pass still requires the same checks and local delivery preview. Inspect the final sweep evidence even when all commands pass.

In disposable extended Windows trials only, the runner archives newly created `debug.log` files that contain exclusively recognized Chromium GPU diagnostics or the SQLite shared dictionary shutdown warning. Sweep diagnostics stay with the sweep. Other trial phases preserve them in `.engine/evals/runs/`. Existing, mixed or unrecognized files still block a dirty checkout. Normal projects do not use this behavior.

### Qualification trial

Use `--qualification` in place of `--adaptive` with a new trial directory. This adds explicit acceptance guidance learned from previous trials, including opaque identifiers and simultaneous retries. Compare results as separate runs with different starting guidance. Keep unseen examples outside the checkout. This trial starts with an approved plan and ends at a simulated local delivery.

Qualification adds a seventh golden command, `python -B transitions.py`, alongside the original six commands and the separate end-to-end journey. It checks which row the browser actually submits after keyboard retries, delayed previews, count failure and count recovery at both widths. The existing drivers stay frozen. A setup error is inconclusive. A demonstrated wrong submission returns 42.

Install Pillow in the host Python environment and provide FFmpeg on PATH or the Playwright video runtime on Windows. Once the full contract passes at a revision, a sandboxed script records two browser journeys in parallel at 390 and 1440 pixels. It collects 12 paired states, layout and request observations, video motion candidates and a contact sheet. Motion candidates need interpretation. The sweep still explores remaining paths, reproduces issues and records a verdict. Missing evidence blocks qualification. This example is specific to the disposable import app.

### Recurring failures

A sweep stores a stable behavior rule in each finding's `invariant` field. Keep each concrete case ID and reproducer distinct. The runner also matches cause slugs across tickets and recognizes explicit wrong-record actions in older blocking titles. It can request a fresh stronger builder on the next revision even if the wording or ticket differs. Model pins and the original hard caps still apply.

After the stronger repair, repeating the same case parks the run. Another distinct variant can continue only if earlier controls fail on their original revisions, pass on the current revision and the new case needs a separate check. Require a complete sweep and fresh review after the fix. If the rule appears with different triggers, exercise combinations and verify the effects on actual stored records. Inspect the run ledger for the requested model and `escalated` flag.

### Runner settings

The external Codex runner supports these opt-ins.

- Set `codex.initial_sessions` below `codex.run_sessions` to hold the difference in reserve. For example, use 7 initial, 11 run and 11 daily, and allow five build cycles. A new revision must pass independent checks for the earlier pending cases, including a failing historical control and a successful current check. Repeated or unresolved findings cannot unlock extra sessions. The daily, review, hunt and cycle limits remain hard stops. A new invocation does not inherit progress credit. Projects with no executable prevention cases cannot earn an extension.
- Set `codex.compact_sweep: true` to have Python run configured checks before a full exploratory sweep. Only verified counts reach the sweep model. A red command returns to the regular diagnostic sweep. Recheck revision and input fingerprints after exploration and after review. A failed or stale result cannot establish readiness. The project must have reproducible, isolated checks.

- Set `codex.focused_repairs: true` to include compact sweeps and focus each repair on reproducing and testing affected paths. Python prioritizes affected prevention checks when compatible with configured parallel groups. A failing current check for a targeted repair returns directly to the builder within the existing retry limits. Every check must pass at the new revision before approval, including broken controls with their expected failure code.
- Focused sweeps record all in-scope issues including polish in `bugs.json` and save `triage.json` alongside it. Use `{"head":"<full commit>","items":[]}` when there are no separate decisions. Each item needs a category, title and basis. A `conflict` pauses for a product decision. The independent reviewer checks each `suggestion` against approved scope. Missing, inconsistent or changed findings block approval.

In a Codex project chat, `$gwstack-chat ship` follows the playbook directly. It does not start the external runner or use its session reserve. Preview the checkout first. Working and waiting records consume agent hours until reconciled with real writers. Never erase the ledger or raise limits to hide abandoned records.

### Using recovery in a real project

In the external runner config, set `codex.recover_timeout` to true **only** for an exclusively owned local sprint checkout. Set `codex.idle_seconds` below `codex.timeout_seconds` if you want early termination for inactivity. Zero disables the inactivity limit. Start from a clean feature branch with executable verification and explicit Touches paths. A timed-out serial builder can be retried once with at least three sessions and one build cycle left. The runner can save eligible work as a local unverified WIP commit. An uncertain diff, pause or changed verification inputs requires inspection. Parallel workers and escalations do not receive this retry.

In the product's `.engine/config.yaml`, choose `regression_policy: first` for an executable prevention rule from the first confirmed case. New project templates select `first`. Existing configurations without this key retain `repeat`. The builder must commit a reproducer and a passing check as described in [correct](../skills/correct/SKILL.md). A new sweep, independent verification and fresh review still have to pass.

## Reading the delivery result

After a ready trial, the factory script previews the real delivery rules against a simulated green feature branch with no open PRs. If eligible, it fetches the base and candidate into a temporary bare repository and checks that the feature ref reaches the reviewed commit. Inspect `delivery.decision` for holds or human review and `delivery.verified_local_ref` for a successful simulation. This exercises local feature delivery only. Live CI, PR merges, Linear changes and deployment remain separate.
