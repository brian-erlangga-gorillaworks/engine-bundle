# gwstack (engine-bundle)

Formerly bstack; `/bstack` still works as an alias.

Attach gwstack to any repo, answer five questions, approve one plan, and a small software company of agents ships the feature end to end: a planner, a coordinator, one long-lived agent per department, and a QA department that checks every PR on the running app.

## Install

Claude Code (CLI or desktop):

```
/plugin marketplace add brian-erlangga-gorillaworks/engine-bundle
/plugin install gwstack@engine-bundle
```

Then, in the repo you want to build in, run `/gwstack`. Codex and ChatGPT: put `codex/AGENTS.md` in the repo as `AGENTS.md` and say "start gwstack".

## What happens

1. **Setup** asks five questions in one message: what are we building, which Linear project (or none), lite or full, which feature branch, and how many agent-hours a day. It reads the repo for its commands and writes `.engine/` (one commit).
2. **Reality check.** Before any plan, it drives every one of your sample files through the real UI with Playwright, screenshots every step, and logs every bug. The plan is built from that list.
3. **The planner** (Fable 5.2 or Astra) proposes the departments for this repo, such as frontend, backend and QA for a web app, and plans the feature from what the reality check found: milestone 0 is the walking skeleton (the thinnest working path from start to finish, with an end-to-end test), then tickets for real work only, each owned by one department and shipped as small PRs of about 300 lines.
4. **You approve once.** One message with departments, milestones and tickets.
5. **The departments build in parallel** (sprint flow, the default; `skills/gwstack-sprint`). Each department is one agent in its own reused worktree that keeps its context across tickets. You test the app and send feedback or screenshots; the lead splits it into items and hands them to the departments at once; each department commits small, proven changes straight to the feature branch. QA, on a different model, keeps the branch green: after each push it runs the smoke test, every golden file and a screenshot pass, and reverts any commit that breaks them. No PR, CI wait or review round between a change and your next test.
6. **Once per milestone** QA reviews the milestone's whole diff (at most 2 rounds) and runs the bug hunt, and the lead brings Linear up to date. Linear is synced in batches every 2 hours, never a gate.
7. **Done** when every ticket is done, every golden file passes and the end-to-end suite is green, all on the feature branch. Promoting it to main is your call, outside gwstack.

**Strict flow.** `flow: strict` in `.engine/config.yaml` goes back to a PR per change, reviewed by QA before the coordinator merges it. Sprint runs use it anyway for paths listed in `strict_paths` (auth, money, migrations, shared contracts).

**Worktrees.** One per department, reused all run (`scripts/gwstack.py worktree ensure <department>`). `worktree prune` lists the spare ones; `--apply` removes those that are clean and pushed, after your yes. Branches are never deleted.

**Golden acceptance.** Setup asks for your own sample files (for example the PDFs you test with) and what each should end as. QA drives every one through the whole path in the real UI with the data it needs seeded, and the run is not done until all of them pass. Real files stay on the machine, out of git.

**The fast lane.** Send a screenshot, with or without a note. No command needed. In a sprint run the lead fans it out to the departments. Otherwise one agent reproduces it as a failing Playwright step, fixes it, proves it with before and after screenshots, and merges. Minutes, no ticket, no review round (`skills/gwstack-fix`).

You hear from it only for the plan, a parked ticket, a stop (no merge for 2 hours, or the daily limit reached), a finished milestone, and the end.

## Run modes

<!-- modes:start -->
One word each. Every mode knows its own behaviour and when it is done.

| Say | What happens | Done when |
|---|---|---|
| `/gwstack` | Setup, once per repo: five questions, the departments, the reality check, the plan | you say yes to the plan |
| `go` | Build to done in the sprint flow. The lead follows `.engine/lead.md`, swarms up to `swarm.max_agents` (6) where work does not overlap, treats Linear as context, and pings you when something is ready to test | every golden check passes in the real app, e2e green, a clean bug hunt |
| `polish` | Full UI/UX audit (every screen, state, viewport and language; design system, accessibility, keyboard, copy), then fix every finding with before and after screenshots, then audit again | an audit with no findings left, except ones you accepted |
| `audit` | The reality check and the full UI/UX audit, no fixes: one report and one bug list | every screen driven and every finding screenshotted |
| a screenshot, or `fix: ...` | The fast lane: reproduced, fixed and proven in minutes | the failing step passes, before and after screenshots |
| `next` | Plans the next milestone or version from Linear, follow-ups and the last audit | you say yes, and `go` starts it |
| `status` | Three lines: done/total, what each department is on, what needs you | |
| `pause` | Every agent pushes its work and stops | |
| `dashboard` | Opens the live department floor | |
| `help` | Prints this page: the modes, the useful skills, the heavy checks | |

Edit `.engine/lead.md` to change how the lead works on one project, and `swarm.max_agents` in `.engine/config.yaml` to change the swarm size.

### Useful skills and commands

| Purpose | Use | When |
|---|---|---|
| Prove it works | `skills/verify-harness` | give a repo a scripted way to drive its real app; milestone 0 sets it up |
| | `node .engine/verify/ui-check.mjs <url>` | accessibility, sideways scroll and keyboard reach on one screen |
| Review | delta rounds (`skills/gwstack-qa`) | built in: round 1 full, round 2 only the fix, no round 3 |
| | `skills/blast-radius` | on by itself when a shared contract changes (API, schema, event, shared type) |
| Keep it moving | `scripts/gwstack.py worktree prune` | too many worktrees; dry run, `--apply` after your yes |
| | `scripts/gwstack.py worktree ensure <department>` | one reused worktree per department |
| | `scripts/gwstack.py commit-size` / `pr-size --base <branch>` | is this change small enough |
| | `scripts/gwstack.py hours` | agent hours used today against the daily limit |
| | `scripts/gwstack.py check` | is `.engine/` valid |
| See it | `dashboard` (`skills/make-dashboard`) | the live department floor |
| | `skills/engine-board` | the shareable board read live from Linear |
| Switch flow | `flow: strict` in `.engine/config.yaml` | a PR and a QA round per change, for risky code; `strict_paths` does it per folder |

**Heavy checks, off by default** (`skills/gwstack-extras`). Switch one on by saying `use <check> on <ticket, feature or run>`; the lead writes it into `.engine/project.md` House rules.

| Check | Worth it for |
|---|---|
| second QA reviewer, other model family | anything you name (already on for money, auth, permissions, personal data, migrations) |
| `skills/interrogate` | a contested design, before it is built |
| `skills/formal-check` | money totals, state machines, retries, concurrency |
| mutation tests | high-risk logic |
| sampling | re-drive 1 in 5 merged tickets each milestone |
| `skills/independent-audit` | grading a finished run |
| `skills/comment-pass` | repos whose rules ask for it |
| `skills/design-step` | UI work with a design department or mockups |
<!-- modes:end -->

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
ENGINE.md                 the rules every agent reads first (one page)
skills/gwstack/            the entry point (/gwstack): setup, run, status, pause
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
codex/AGENTS.md           generated for Codex and ChatGPT
```

`python3 scripts/gwstack.py check --repo <product repo>` validates a repo's `.engine/` files. [MIGRATING.md](MIGRATING.md) moves a v1 run to v2. [CHANGELOG.md](CHANGELOG.md) says what changed.

## This repo

Change it by PR. Before a release run `python3 -m unittest discover -s scripts/tests`, `node --test scripts/tests/verify_app.test.mjs scripts/tests/ui_check.test.mjs` (needs Playwright and `axe-core`), `scripts/build-codex.sh --check` and `scripts/scrub-check.sh .`.
