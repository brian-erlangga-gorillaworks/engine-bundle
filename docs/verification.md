# Verification before QA

## In a Codex project

Use `$gwstack-chat sweep --report-only` to learn what works. A diagnostic can run with missing fixtures or an uncommitted fix. Keep those limitations in the report. Use `$gwstack-chat ship` for a complete run after the plan, test data and intended feature branch are settled. Codex handles the commands. Changes to Git, Linear and releases still follow the project's permissions.

For an existing bug, start with one named journey. Ask for the failing behavior, the expected outcome, the regression test and the same journey passing after the fix. For an interface change, check the actual control at the affected viewport and locale. For a persisted change, reload and check the saved result.

## What must pass

1. The clean feature checkout, queue and golden expectations must be ready. The final sweep is tied to the full commit and a fingerprint of the commands, acceptance files, declared inputs and optional pipeline baseline.
2. The sweep must finish cleanly. The runner then executes configured static checks, lint, build, tests, smoke and full end-to-end commands, each golden case and the configured pipeline scorer. A failed proof stops the run before another model session. A standalone sweep or build cannot grant readiness.
3. A fresh reviewer checks the diff and whether the executed assertions actually establish the requested behavior. In chat, the verifier also exercises the changed journey independently. In headless mode, the script runs the app harness and the reviewer has read-only access. The reviewer must block weak or missing coverage.
4. Before announcing QA readiness, check the branch, commit, clean product tree, fingerprint and queue again. A different revision needs new proof. A passing result never authorizes a release.

The runner records IDs, exit codes, durations, direct Playwright pass counts and a fingerprint under `verification` in the successful local `.engine/report.json`. It discards command output. Rerun the named failing check locally with synthetic data to diagnose it. Keep sensitive inputs and traces out of Git, tickets and messages.

## Project setup

Declare single executable commands in `.engine/config.yaml`. Use forward slashes, quote paths containing spaces and put shell pipelines in a reviewed script. The gate never starts the app or installs dependencies. At least one of `e2e` and `e2e_full` must run. A shared driver can handle golden entries without a dedicated `run`. It receives a one-based ID such as `files.1` or `checks.2`. It must reject unknown IDs, exercise the named path and assert the expected result.

```yaml
commands:
  lint: "npm run lint"
  test: "npm test"
  e2e: "node node_modules/@playwright/test/cli.js test tests/smoke.spec.ts"
  golden: "node tests/drive-case.js {case}"
```

Direct `node .../@playwright/test/cli.js test` and `node .../playwright/cli.js test` commands use a fresh JSON report. Empty, skipped, expected-failure, flaky and failed selections block the gate. Select the required suite explicitly. Generic tools and npm wrappers must return a failing exit code for missing coverage. The engine cannot infer which tests an arbitrary wrapper ran.

For a named regression in `.engine/golden/golden.yaml`, use the same test against the broken fixture and the current implementation. The control must return **42 only when the specific old failure is reproduced**. An ordinary test error, startup failure or a control that passes blocks verification. Require zero on the fixed application.

```yaml
checks:
  - check: retry saves one row after a lost response
    kind: regression
    broken_run: "node tests/save-once.js --broken-fixture"
    run: "node tests/save-once.js"
```

Keep golden inputs in `.engine/golden/`. Every file and scenario needs a confirmed expectation. Empty strings and unknown values block readiness. Zero and false are valid. If `.engine/evals/pipeline.yaml` exists, its scorer must run with known answers. It never updates the baseline during verification.

## Execution boundaries

The interactive skill calls `python -B <engine>/scripts/gwstack_proof.py --repo <checkout> --branch <feature> --head <full-sha>`. Without `--run` it only describes the plan. Preserve the returned fingerprint as `--expect <inputs>` for the run and the final read-only recheck. A fingerprint identifies inputs. It cannot certify execution by itself.

Use only trusted test commands and isolated test data. Chat runs commands within the current tool permissions. Headless Codex runs commands in the Codex workspace sandbox, with no unsandboxed fallback. On Windows start the runner with a Python interpreter accessible inside the sandbox. The Claude Code runner requires `trusted_verification: true` in its external config because its test processes execute directly on the host. The per-command timeout defaults to 900 seconds. The checkout must be free of competing writers.

## Phase 2 corrections and galleries

Phase 2 adds [recurring defect prevention](../skills/correct/SKILL.md). A full headless ship collects confirmed causes from red sweeps and review findings in `.engine/sweep/.corrections/`. Preserve this local history between runs. A new checkout inherits the tracked checks and their case IDs. It does not automatically inherit outstanding local observations. The proof script blocks repeated causes without coverage, exercises each negative control and verifies current behavior before final review. The builder and verifier remain responsible for classifying causes and designing meaningful tests.

Visual sweeps also produce a self-contained, local HTML gallery from [the sweep tables](../skills/sweep/SKILL.md). It embeds the explicitly indexed captures. Keep it local alongside the report.

## Verification audit

The December 8 verification proposal prioritizes repeatable checks and an independent verifier (pp. 1–6, 16–21). The current boundaries are below.

| Layer | Enforced now | Still requires project work or judgment |
|---|---|---|
| Code structure | Existing strict-path and change-size routing | Design boundaries, remove duplicate paths and encode domain states |
| Static analysis | Configured static, lint and build commands must succeed | Supply the project's rules and compiler settings |
| Behavioral tests | Configured tests, named cases, regression controls and pipeline scoring run independently | Supply trusted fixtures and meaningful assertions. Identify bug fixes that need regression controls |
| Formal methods | A configured command can run a model checker | Choose invariants for high-risk ordering and retry behavior |
| Runtime | End-to-end command required, direct Playwright results inspected | Prove the running build matches the commit, provide local dependencies, real journeys and safe artifacts |
| Feedback | Uncovered recurring causes, stale inputs, failed checks and absent review stop readiness | Confirm root causes, design meaningful controls and track escaped defects |
| Judgment | A clean review on the same commit is required by the full runner | Interactive chat relies on the skill following its instructions. Confirm product intent and high-risk approvals |

This gate covers final QA readiness. The PR merge script, deployment, Linear synchronization and production monitoring have separate lifecycles.
