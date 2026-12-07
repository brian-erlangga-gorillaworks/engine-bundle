---
name: "cost-usage-guard"
description: "Pick the model tier and effort for every thread by its work, with a checkable dispatch line, and keep paid runs and agent usage inside the budget. Use before starting any thread and before any paid run."
---

# Cost and usage guard

## 1. Model routing (the coordinator does this for every thread)
Run `scripts/engine-dispatch.sh <ticket> <role> --run .engine/runs/<feature-slug>/run.yaml [--risk high|normal] [--lines N] [--red] [--platform claude|codex]`. It reads `models.tiers` and `models.roles` from the merged config and prints:

```
<ticket> <role> tier=<tier> model=<id> effort=<effort> because <rule>
```

Default routing (`templates/engine/config.yaml`, overridable per team or run):

| Role | Tier | Effort | Raised when |
|---|---|---|---|
| coordinator | strongest | medium | |
| planner | strongest | high | |
| designer | design | high | |
| builder | coding | high | strongest on a high-risk ticket |
| reviewer | coding | medium | high on high-risk, over 400 lines, or after a red |
| auditor | strongest | medium | |
| qa-regression | coding | medium | |
| clerical (ticket edits, merges-in, state writes) | small | low | |

The bootstrap thread is the one exception: it runs on the coordinator's own model with no dispatch line, because it is the thread that maps the tiers.

Tiers map to real model ids per platform in `models.tiers` (`claude`, `codex`). The team picks the ids; the engine ships none it depends on.

**Checkable.** The dispatch line goes into the brief and the state document. Each thread's first action is to confirm its model and effort and switch if they differ. The builder writes what it actually runs on in its Checklist note (`Running on`); the reviewer copies that and its own into the PR summary's `models` field with `dispatch_match`. The coordinator lists mismatches in the state document; the auditor counts them.

## 2. Budget
`budget` in config: `cap`, `per_run_ask`, `currency`. Missing: no paid API runs at all until the owner sets it.
- Before a paid run (an eval, a model call against a paid API): estimate items x unit cost. At or under `per_run_ask` and inside the cap: run and report. Over: ask the owner with the estimate.
- Tell the owner at about 15 percent left.
- Never print, log or ask for a key in chat. Keys are cloud environment secrets the owner sets.

## 3. Usage
- Run what is ready in parallel up to `flow.max_parallel_threads`.
- One CI run per PR: rounds happen on a pushed branch with no PR.
- Re-run only what failed; do not re-run a passing suite when nothing changed.
- No mutation checks outside `review.high_risk_areas` unless `review.mutation_tests` says so.
- Many threads, no merged progress for an hour: stop dispatching and tell the owner what ran, what merged, what is stuck.
- Usage running out: `skills/engine-handoff`.

## Report
After each paid run: what ran, cost, total spent, remaining.
