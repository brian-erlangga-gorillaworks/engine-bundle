---
name: "cost-usage-guard"
description: "Pick the model tier and effort for every thread by its work, with a checkable dispatch line, and keep paid runs and agent usage inside the budget. Use before starting any thread and before any paid run."
---

# Cost and usage guard

## 1. Model routing (the coordinator does this for every thread)
Run `scripts/engine-dispatch.sh <ticket> <role> --run .engine/runs/<feature-slug>/run.yaml [--risk high|normal] [--lines N] [--red] [--failed N] [--platform claude|codex]`. It reads `models.tiers` and `models.roles` from the merged config and prints:

```
<ticket> <role> platform=<platform> tier=<tier> model=<id> effort=<effort> because <rule>
```

Default routing (`templates/engine/config.yaml`, overridable per team or run; model ids checked December 2026):

| Role | Tier | Claude | Codex | Effort |
|---|---|---|---|---|
| coordinator | strongest | Opus 5.5 | `gpt-6.2-astra` | medium |
| planner | strongest | Opus 5.5 | `gpt-6.2-astra` | high |
| designer | design | Opus 5.5 (Fable 5.2 only when the team config names it) | `gpt-6.2-astra` | high |
| builder | coding | Opus 5.5 | `gpt-6.2-sol` | high; on a ticket that is not high-risk and is 150 lines or fewer, the fast tier (Sonnet 5.5 or Sol) at medium |
| verifier | coding | Opus 5.5 | `gpt-6.2-sol` | medium; high on high-risk or over 400 lines; on the other platform when both are listed |
| formal-verifier | strongest | Opus 5.5 | `gpt-6.2-astra` | high (V3 tickets only) |
| auditor | strongest | Opus 5.5 | `gpt-6.2-astra` | high |
| qa-regression | fast | Sonnet 5.5 | `gpt-6.2-sol` | medium |
| clerical (ticket edits, merges-in, state writes) | small | Haiku 5.5 | `gpt-6-luna` | low |

Why it is split this way:
- **Builders do not escalate on risk.** High risk comes from mistakes in judgment, not typing. A high-risk ticket gets a high-effort verifier and goes to the owner's lane instead (`skills/review-loop-runner`, Triage).
- **Builders escalate on evidence: two failed runs of the same brief.** A failed run is a fix attempt that left the same red open, or a thread ended for a stall (the exact count: `skills/review-loop-runner` 4c). At `models.roles.builder.escalate_after_failures` (default 2; 0 turns it off) the coordinator ends that thread and dispatches a fresh builder with `--failed <n>`: the line moves it to `escalate_tier` (default `strongest`) and one effort step up, and says why. This one key decides both when the builder is replaced and when the replacement is escalated. The strongest tier is otherwise used for building only when the owner names it for a ticket, in their own words, recorded in `DECISIONS.md`. Where the strongest and coding tiers are the same model, the effort step is the whole escalation.
- **Verifiers vary in effort, not model, and prefer the other family.** A different model family catches more than the same model at a higher effort. When `models.platforms` lists both `claude` and `codex`, the verifier runs on the platform the builder does not (Claude builders with Sol verifiers, or the reverse).
- **The design tier is for the designer only.** Raise it to the planner only if ticket cuts start coming out wrong, and say so in `DECISIONS.md`.

**Effort level** (`models.effort_level`): `lean` lowers every effort one step (never below low; never lowers a verifier or formal verifier that is high-risk or was raised (over 400 lines, red found)), `max` raises every effort one step, `normal` leaves them. One switch for when usage is tight or a release is close.

**Profile** (`profile`, top of `.engine/config.yaml` or in `run.yaml` `overrides:`): `full` (default) or `lite`. `lite` lays `templates/engine/profiles/lite.yaml` over the team config; only the run's own overrides beat it. It puts builders and verifiers on the fast tier at medium, an Opus verifier at high on high-risk (a Sonnet one raised to high over 400 lines), and a fresh Opus builder after one failed fix or stall; 3 rounds then `needs-dev`; 4 slots; heartbeat 60 minutes; rollover after 12 merges; no separate comment pass. Gates, reds, `verify.*` checks, CI, the human lane and the safety floor are the same in both. Every dispatch line already shows the result. Lite names tiers, not models, so it works on every platform: its high-risk verifiers use the `deep` tier (Opus; Codex `gpt-6.2-sol`) and its one fresh builder after a failed fix the `escalate` tier (Opus; Codex `gpt-6.2-astra`, listed in the daily message). On Codex the fast tier is `gpt-6.2-sol`, the same model as coding, so lite saves there through effort, rounds, slots and wakes, unless the team sets a cheaper `models.tiers.codex.fast` (`gpt-6.1-terra` is half Sol's price; `gpt-6-luna` is for routing and extraction, not code). Lite also moves the coordinator, planner, auditor, designer and formal verifier to the coding tier: Opus on Claude as before, Sol on Codex, so Astra runs only on an escalation. Each tier's model is one line in `models.tiers`. Switch at a safe point (`skills/coordinator-playbook` section 11) with a dated owner line in `DECISIONS.md` naming `profile` (the ledger reads it as the reason for the lower slot count).

The bootstrap thread is the one exception: it runs on the coordinator's own model with no dispatch line, and it checks that every default id is offered on the platforms in use.

Tiers map to real model ids per platform in `models.tiers` (`claude`, `codex`). The defaults above ship with the engine; a team changes them in its `.engine/config.yaml`, a run in `run.yaml` (`overrides.models`). When newer models ship, change the ids in `templates/engine/config.yaml` by a PR to the engine.

**Checkable.** The dispatch line goes into the brief and the state document. Each thread's first action is to confirm its model and effort and switch if they differ. The builder writes what it actually runs on in its Checklist note (`Running on`); the verifier copies that and its own into the PR summary's `models` field with `dispatch_match`. The coordinator lists mismatches in the state document; the auditor counts them.

## 1b. What verification costs (so the owner can choose)
The verification layer adds work per ticket. Rough guide, against a ticket with build and review only:

| Stage | Adds | Turn it down with |
|---|---|---|
| Static checks and comment pass | a few minutes of builder time | `verify.static`, `verify.comments: off` |
| Live drive by builder and verifier (V1) | the largest share: about a third more tokens per ticket | V0 on tickets with no behaviour change |
| Property runs (V2) | up to 10 minutes of compute per run | fewer V2 tickets, or `verify.property_ui: false` |
| Formal check (V3) | a strongest-tier thread per ticket | `verify.formal: off` or `propose` (default) |
| Swarm verifiers | two more verifier threads per high-risk ticket | `verify.verifiers: 1` (default) |
| Sampling | one auditor drive per sampled PR | `verify.sampling: per-checkpoint` or `off` |

Expect the default settings to cost about 40 to 60 percent more tokens per ticket than review alone, and fewer rounds and fewer QA tickets later. That figure is an estimate until runs measure it. The PR summary's `cost` line records rounds, verifiers, formal use and tokens per ticket, and `scripts/engine-report.sh` turns every summary on the feature branch into the run's numbers, so the auditor can compare cost with findings at each checkpoint.

## 2. Budget
`budget` in config: `cap`, `per_run_ask`, `currency`. Missing: no paid API runs at all until the owner sets it.
- Before a paid run (an eval, a model call against a paid API): estimate items x unit cost. At or under `per_run_ask` and inside the cap: run and report. Over: ask the owner with the estimate.
- Tell the owner at about 15 percent left.
- Never print, log or ask for a key in chat. Keys are cloud environment secrets the owner sets.

## 3. Usage
- Run what is ready in parallel up to `flow.max_parallel_tickets` moving tickets (a waiting ticket holds no slot).
- One CI run per PR: rounds happen on a pushed branch with no PR (or, where the repo opens drafts, a draft PR whose runs are its choice).
- Re-run only what failed; do not re-run a passing suite when nothing changed.
- No mutation checks outside `review.high_risk_areas` unless `review.mutation_tests` says so.
- Many threads, no merged progress for an hour: stop dispatching and tell the owner what ran, what merged, what is stuck.
- Usage running out: `models.effort_level: lean` (section 1, loaded by the `models.*` row of `ROUTER.md#coordinator`), or `skills/engine-handoff`.

## Report
After each paid run: what ran, cost, total spent, remaining.
