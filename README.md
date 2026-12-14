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
5. **The departments build in parallel.** Each department is one agent that keeps its context across tickets, with up to 3 agents in a department when tickets touch different files. QA, on a different model, reviews every PR once, proves it on the running app, and blocks only on failures it can show. At most 2 rounds.
6. **The coordinator** routes tickets by department, merges into the feature branch, and runs the end-to-end smoke test after every merge and the full suite at each milestone.
7. **Done** when every ticket is merged and the end-to-end suite is green. You open the PR to main.

**Golden acceptance.** Setup asks for your own sample files (for example the PDFs you test with) and what each should end as. QA drives every one through the whole path in the real UI with the data it needs seeded, and the run is not done until all of them pass. Real files stay on the machine, out of git.

**The fast lane.** Send a screenshot, with or without a note. No command needed: one agent reproduces it as a failing Playwright step, fixes it, proves it with before and after screenshots, and merges. Minutes, no ticket, no review round (`skills/gwstack-fix`).

You hear from it only for the plan, a parked ticket, a stop (no merge for 2 hours, or the daily limit reached), a finished milestone, and the end.

## Linear

Milestones are cut by feature (outcomes a user could try), never by team. Departments are labels: `department:frontend`, `department:backend`, `department:qa`. Work that needs two departments is two tickets, the contract side first. Without Linear, the same plan lives in `.engine/plan.md`.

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
skills/gwstack-build/      a department owner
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
