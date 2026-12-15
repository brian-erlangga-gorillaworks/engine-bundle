# gwstack (engine-bundle)

[Start with the one-page cheat sheet](docs/gwstack-cheatsheet.md). Use the same five commands interactively or run headless with the [runner](runner/README.md). Python schedules work and checks the results. Skills guide the builder and a fresh reviewer.

[Engine regression checklist](docs/capabilities.md) · [Branch audit](docs/regression-audit.md) · [Factory trials](docs/factory.md)

| Spell | What it does | You get |
|---|---|---|
| `/spec <idea>` | idea to ADR + PRD, a focused interview with examples and follow-ups | `docs/prd/<feature>.md`, an ADR per real decision, the golden inputs |
| `/mock` | Design a working end-to-end prototype with simulated data | `.engine/mocks/<feature>/v<n>/index.html`, interaction tests and screenshots for approval |
| `/ticket` | spec + mocks to a Linear project: milestones, features, one sub-issue per department | the plan, for one yes. Linear is context, not a script |
| `/ship` | build and test on the feature branch, sweep, repair and get a fresh review on the final commit | "Ready for your QA pass" |
| `/sweep` | a QA swarm walks every page and flow end to end and files each bug in Linear with screenshots | the bug list, filed |

Then you do the human pass. What you find goes into Linear as `bug` or `feedback` and back into `/ship`.

In Claude Code the spells show as `/gwstack:spec`, `/gwstack:ship` and so on; the plugin is named gwstack. `/evals` measures gwstack itself (below). Formerly bstack; `/bstack` still works as an alias.

## Install

Claude Code (CLI or desktop):

```
/plugin marketplace add brian-erlangga-gorillaworks/engine-bundle
/plugin install gwstack@engine-bundle
```

For **headless Codex on Windows**, use the [PowerShell quick start](runner/README.md#codex-on-windows). It uses the signed-in Codex CLI, local plan and a fresh read-only review. No Claude SDK or API key is required for this mode.

For **interactive Codex**, link the [chat skill](docs/gwstack-cheatsheet.md#in-a-codex-project-chat) and type `$`, select **gwstack Chat**, then enter `preview`. Keep the project's own instructions. The combined `codex/AGENTS.md` is a reference and can exceed Codex's [default project instruction limit](https://learn.chatgpt.com/docs/agent-configuration/agents-md).

## A project already under way

Type `/ship` on the feature branch. It adopts what is there (the branch, the Linear project, `.engine/` and the golden files), runs the reality check on the branch so it starts from what actually works, and loops until it is ready for your manual QA. No extra prompt.

## What /ship verifies on its own

| Loop | When | Gate |
|---|---|---|
| unit and lint on touched paths | every commit | green or no push |
| smoke e2e | every new head | red: QA bisects and reverts |
| golden flows: your own sample files through the real UI | every new head | all pass |
| screenshots of touched screens vs the mockups | every new head | no unexplained visual change |
| **pipeline eval**, for LLM, OCR or reader features | every change to a prompt, model, reader or parser | no regression against the baseline, thresholds met |
| bug hunt and sweep | each milestone, then until clean | no open bug |

**Pipeline eval.** Golden flows prove the UI path; they do not catch a prompt tweak that turns 37.5 hours into 3.75 on two files out of twenty-five. For a feature like PDF timesheet import, `/ship` builds `.engine/evals/pipeline.yaml` (from `templates/engine/evals/pipeline.yaml`): the command that runs the reader and the LLM step on one file, the files with known answers (say 6), every other real file as a smoke case (all 25), how each field is compared, and the thresholds. `scripts/gwstack_pipeline_eval.py run` scores it and exits 1 on any regression, so a prompt or reader change that breaks a file never reaches the branch. It prints file and field names and pass/fail only, never the values.

## Review gate: most changes merge themselves, one human at most

Every change gets an AI review (real bugs only, the second round looks only at the delta) and a risk tier. **Low risk** (green checks, the done contract, a clean AI review, and nothing in `review.risky_paths`) merges into the feature branch with no human. **Risky** (auth, credentials, billing, user data, CI, anything the project adds such as an outside submission, a change over `max_auto_lines`, or a prompt or reader change that moves the pipeline eval) waits for exactly one human: you. Never two. A steward keeps waiting PRs mergeable (conflicts, failing tests) but never merges. Use [verified delivery](docs/delivery.md) for delegated feature merges. The old standalone merge command refuses writes. `scripts/gwstack_review.py` classifies risk and tracks outcomes for `stats`. The list lives in `.engine/config.yaml` under `review:`.

## Headless on Mac minis

Label a Linear issue `gw:ship` once. The watcher checks for new work without waking a model. A build, full sweep and fresh review share one run budget. Use `bug` or `feedback` to start another pass after manual QA. [Runner controls and limits](runner/README.md).

`runner/gwstack_runner.py` runs the same spells with the [Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview): one mini per project, picking up work from Linear labels (`gw:ship`, `gw:sweep`, `gw:loop` ...), a GitHub comment (`/gw ship`) or a schedule, and posting results back. A code-level guard denies pushes to main and protected branches, merges, branch deletes and deploys; spend is capped per run and per day. Setup and commands: [runner/README.md](runner/README.md).

## /evals: is gwstack getting better or worse?

`python3 scripts/gwstack_evals.py run` runs a fixed task per spell (`evals/tasks/`) on small fixture repos with hidden checks, and scores pass, bugs, minutes, tokens and cost. `compare` against `evals/baseline.json` exits 1 when a skill change made things worse. Run it after every change to a skill. See `skills/evals`.

## Commands

<!-- modes:start -->
Five spells, and three small words. Every spell knows its own behaviour and when it is done.

| Say | What happens | Done when |
|---|---|---|
| `/spec <idea>` | ADR + PRD, workflows tested against examples, open decisions resolved | you approve the spec and acceptance criteria |
| `/mock` | clickable HTML mockups for every screen and state | you approve a version |
| `/ticket` | attaches gwstack if needed, reality check, the Linear plan (or adopts the existing project) | you say yes to the plan |
| `/ticket next` | plans the next milestone or version | you say yes |
| `/ship` | the queue selects work, builders test their changes, then QA sweeps and routes fixes | golden flows and pipeline eval pass, e2e green, sweep clean, fresh review at the same commit |
| `/ship once` | build the plan to green, no sweep rounds | every loop green |
| `/ship fix: ...`, or a screenshot | the fast lane: reproduced, fixed and proven in minutes | the failing step passes, before and after screenshots |
| `/ship use <check> on <x>` | turns on a heavy check: second reviewer, interrogate, formal-check, blast-radius, mutation, sampling | |
| `/sweep` | QA swarm walks every page and flow, files each bug in Linear with screenshots | every screen and flow driven, every bug filed |
| `/sweep --report-only` | the same, report only, nothing filed | the report exists |
| `/sweep --fix` | sweep, fix every finding with before and after screenshots, sweep again | a sweep with no findings left |
| `/gwstack status` | three lines: done/total, what each department is on, what needs you | |
| `/gwstack pause` | every agent pushes its work and stops | |
| `/gwstack dashboard` | opens the live department floor | |
| `/evals` | scores gwstack itself against its baseline (this repo only) | a result and a verdict |

Old words still work: `go` = `/ship`, `audit` = `/sweep --report-only`, `polish` = `/sweep --fix`, `next` = `/ticket next`, `fix:` = `/ship fix:`.

Edit `.engine/lead.md` to change how the lead works on one project, and `swarm.max_agents` in `.engine/config.yaml` to change the swarm size.

**Heavy checks, off by default** (`skills/gwstack-extras`), switched on with `/ship use <check> on <ticket, feature or run>`:

| Check | Worth it for |
|---|---|
| second QA reviewer, other model family | anything you name (already on for money, auth, permissions, personal data, migrations) |
| `skills/interrogate` | a contested design, before it is built |
| `skills/formal-check` | money totals, state machines, retries, concurrency |
| mutation tests | high-risk logic |
| sampling | re-drive 1 in 5 merged tickets each milestone |
| `skills/independent-audit` | grading a finished run |
<!-- modes:end -->

## How a run works inside

Run `python3 <engine>/scripts/gwstack.py --repo . queue` for a read-only decision from the local plan. A connected project adds `--snapshot .engine/queue.json` after syncing Linear. [Queue inputs and decisions](skills/gwstack-run/SKILL.md#2-route) cover both modes.

The queue handles dependencies, conflicting files, department slots and pause decisions. Builders implement and test each change together. A fresh reviewer inspects the final branch without the builder conversation. The spells call the same internals as before; you never type them. `/ticket` runs setup (`skills/gwstack-setup`: the `.engine/` files, the departments) and the planner (`skills/gwstack-plan`: reality check first, a walking skeleton, then tickets for real work only). `/ship` runs the lead (`skills/gwstack-run`) in the sprint flow (`skills/gwstack-sprint`): a builder for each independent assignment in a reused worktree, small proven commits straight to the feature branch, QA on a different model keeping the branch green and reverting what breaks, and one review of each milestone's whole diff. `flow: strict` in `.engine/config.yaml` goes back to a PR and a QA round per change, and sprint runs use it anyway for `strict_paths` (auth, money, migrations, shared contracts). `/sweep` runs QA's audit and bug hunt (`skills/gwstack-audit`, `skills/gwstack-qa`); `--fix` runs `skills/gwstack-polish`.

**Worktrees.** One per department, reused all run (`scripts/gwstack.py worktree ensure <department>`). `worktree prune` lists spare ones; `--apply` removes those that are clean and pushed, after your yes. Branches are never deleted.

**Golden acceptance.** Your own sample files (for example the PDFs you test with) and what each should end as, in `.engine/golden/`. QA drives every one through the whole path in the real UI, and the run is not done until all of them pass. Real files stay on the machine, out of git.

## Linear

Linear is the plan and the agents' context, as a tree: project, milestone (an outcome a user could try, never a team), feature issue, and one sub-issue per department part, with blocked-by relations. Your feedback and the bugs QA finds land as sub-issues of their feature. Each agent loads only its slice (its issue, the parent feature, its siblings' states, its blockers and what they landed) instead of the whole spec. Departments are labels: `department:frontend`, `department:backend`, `department:qa`. In the sprint flow the lead writes Linear right after handing work out, and syncs states in one batch every 2 hours; no agent waits on it. Without Linear, the same plan lives in `.engine/plan.md`.

## Lite or full

| | lite (default) | full |
|---|---|---|
| Builders | Sonnet 5.5, medium effort | Opus 5.5, high effort |
| QA | Opus 5.5 | Fable 5.2, or Sol on Codex |
| Building departments | up to 2 | up to 5 |
| Planner | Fable 5.2 or Astra | Fable 5.2 or Astra |

## What it never does without your own yes

Merge into main or a protected branch, deploy, change production config, delete branches, repos, Linear items or data, spend past the daily limit, or send anything outside the project. No real customer data goes into tickets, fixtures, logs or PRs.

## Where things live

```
ENGINE.md                 the rules every agent reads first; section 7 is the headless report
skills/spec|mock|ticket|ship|sweep/   the five spells
skills/evals/             /evals: score gwstack itself (scripts/gwstack_evals.py, evals/)
skills/gwstack/            the hub: routes to the spells; status, pause, dashboard, help
skills/gwstack-setup/      the five questions, departments, .engine/ files
skills/gwstack-plan/       walking skeleton, the plan, adopting an existing Linear project
skills/gwstack-run/        the coordinator
skills/gwstack-audit/      audit mode: reality check plus the full UI/UX audit, no fixes
skills/gwstack-polish/     polish mode: audit, fix everything, audit again
skills/gwstack-next/       next mode: plan the next milestone or version
skills/gwstack-sprint/     the default flow: feedback fan-out, commits to the feature branch, QA guards it
skills/gwstack-build/      a department owner (strict flow)
skills/gwstack-qa/         the QA department: review, golden acceptance, bug hunt with screenshots
skills/gwstack-fix/        the fast lane for one small fix
skills/verify-harness/    drive the real app and capture proof
skills/gwstack-extras/     optional layers: second reviewer, blast radius, formal checks, audits
skills/engine-board/      the live board
skills/make-dashboard/    "make dashboard": Feature Studio HQ, the live department floor (scripts/engine-dashboard.sh, board/studio.*)
templates/engine/         the .engine/ files setup copies into a repo
scripts/gwstack.py         init, check, dispatch, status and hours
scripts/gwstack_pipeline_eval.py   score a feature's pipeline eval (.engine/evals/pipeline.yaml)
runner/                   the headless runner on the Agent SDK, for Mac minis (runner/README.md)
templates/ci/             the GitHub workflow and launchd agent for a runner machine
codex/AGENTS.md           generated for Codex and ChatGPT
```

`python3 scripts/gwstack.py check --repo <product repo>` validates a repo's `.engine/` files. [MIGRATING.md](MIGRATING.md) moves a v1 run to v2. [CHANGELOG.md](CHANGELOG.md) says what changed.

## This repo

Change it by PR. Before a release run `python3 -m unittest discover -s scripts/tests`, `python3 scripts/gwstack_evals.py run` and `compare` after any skill change, `node --test scripts/tests/verify_app.test.mjs scripts/tests/ui_check.test.mjs` (needs Playwright and `axe-core`), `scripts/build-codex.sh --check` and `scripts/scrub-check.sh .`.
