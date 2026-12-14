# engine-bundle

New here? [QUICKSTART.md](QUICKSTART.md) is the one-page start.

Send one message, get a feature built. You give a spec, a Linear project and a feature branch. The engine plans the work as Linear tickets, mocks up the screens, gets your one approval, then builds every ticket with a builder and a separate verifier, merges what passes into your feature branch, checks itself at every milestone, and tells you only when it needs you.

It works in any Claude project, and carries on in another Claude account, Codex or ChatGPT when your usage runs out.

## Who it is for

The team lead who owns a feature: you write or link the spec, answer one plan gate, and keep main. Your product owners supply mockups and answer business questions on the tickets. Developers can pick up any ticket, since every ticket carries everything needed to finish it. Several developers and several runs can share one repo.

## What you need

- A Claude project with this repo and your product repo attached.
- The **Linear** and **GitHub** connectors turned on. Linear is required everywhere.
- An empty or existing Linear project, and a feature branch cut from main.

That is all. Nothing to paste, nothing to install in your product repo by hand. An existing Claude project's instructions are left as they are, and Codex works too: [KICKOFF.md](KICKOFF.md) has both.

## Start here

**Step one is [QUICKSTART.md](QUICKSTART.md)**: one page, seven steps, from the kickoff message to the plan gate. The message itself, the `Adopt` form for a project already under way, and every other command are in [KICKOFF.md](KICKOFF.md). The message's last line is your standing yes, and it covers only that feature branch.

## What happens, and when you are needed

| Step | Who | You |
|---|---|---|
| Setup: connectors, workflows (read only), run files, board | bootstrap | Only if something is missing |
| Plan: milestones, tickets of about 400 lines written to the issue standard (goal, acceptance criteria, Loop section), a checkpoint per milestone; the ready check labels each `agent-ready` or `agent-blocked` | planner | |
| Mockups: your product owners supply each UI ticket's screenshot, prototype version, spec JSON and workflow; the engine asks on the ticket for what is missing (or, with `design.source: designer`, a designer thread draws them) | POs | Only the parts asked for |
| **Plan gate**: tickets, what UI tickets wait on, and up to 3 questions, in one message | coordinator | **One yes** (or changes) |
| Build and review every ticket, in parallel where files don't overlap | builder + verifier | |
| Triage each PR: auto merge, or human review | coordinator | Only PRs in the human lane |
| Checkpoint per milestone: full regression, re-plan, independent audit | QA, planner, auditor | |
| Release stages (security, performance, staging, cutover) | specialists | A yes per merge to main, deploy, or spend |

The coordinator never sends you progress; the board shows it. Messages to you are batched: decisions, blockers, finished results, each with a recommendation.

Beyond the table, you are asked, among other things (see `skills/coordinator-playbook` section 6):

- **For a PR in the human lane**: a high-risk area (money, auth, permissions, personal data, accuracy figures, migrations, production config), more than 600 lines, a shared contract change, more than 4 rounds or a fresh builder, or any change to CI or deploy files; while `trust.level` is `new`, also any red found in the loop and anything over 300 lines. It gets the `needs-human-review` label and shows under "Need you" on the board.
- **For a stuck ticket**: a ticket the review loop could not finish is labelled `needs-dev`, and `Continue: <ticket>` moves it on.
- **When a milestone grows** past `cut.growth_ask` after the plan gate.
- **At the end**: when the last checkpoint closes, the coordinator removes the run files and tells you the feature branch is ready for your PR to main.

## What the engine never does without your own yes

Merge into main, release or protected branches; deploy; change production config; delete branches, repos, Linear items, data or cloud resources; spend beyond the budget; send anything outside the project; change CI workflows or repo settings. A yes relayed by another agent does not count. Real customer or personal data never goes into tickets, logs, URLs, fixtures, PRs or memory.

ENGINE.md section 3 (the safety floor) is the rule agents follow; no team or run setting can loosen it.

## How it works, in more depth

Each line points to where the detail lives.

- **Tickets an agent can finish**: [docs/GUIDE.md](docs/GUIDE.md#tickets-an-agent-can-finish), `skills/issue-standard`.
- **Greenfield or brownfield** (`codebase.mode`): `skills/codebase-mode`.
- **The review loop, and why CI runs once**: [docs/GUIDE.md](docs/GUIDE.md#the-review-loop-and-why-ci-runs-once), `skills/review-loop-runner`.
- **Verification: proof from the running app**: [docs/GUIDE.md](docs/GUIDE.md#verification-proof-from-the-running-app), `skills/verify-ticket`.
- **The technique pack** (skills that load only when a ticket needs them): [docs/GUIDE.md](docs/GUIDE.md#the-technique-pack).
- **Triage and merging**: [docs/GUIDE.md](docs/GUIDE.md#triage-and-merging).
- **Testing**: [docs/GUIDE.md](docs/GUIDE.md#testing).
- **Speed and tokens**: [docs/GUIDE.md](docs/GUIDE.md#speed-and-tokens).
- **Models and effort**: `skills/cost-usage-guard` has the table and the reasons; `scripts/engine-dispatch.sh` prints each thread's line.
- **Feature Studio HQ**: say `make dashboard` (`skills/make-dashboard`, `scripts/engine-dashboard.sh`) from any attached repo, [open the studio floor](board/studio.html) offline, or [attach a feature run and see the department pilot](docs/FEATURE-STUDIO.md).
- **The board**: `skills/engine-board`. Open `board/index.html?demo=1` to see it with made-up data.
- **Where it runs**: [docs/GUIDE.md](docs/GUIDE.md#where-it-runs).
- **Run out of usage? Hand off**: [HANDOFF.md](HANDOFF.md).
- **Several developers, one repo**: [docs/GUIDE.md](docs/GUIDE.md#several-developers-one-repo).

## Settings you will want to know

All in `.engine/config.yaml`; a run can override any of them in `run.yaml` under `overrides:`. The three to tune first are in QUICKSTART step 5. The full table is in [docs/GUIDE.md](docs/GUIDE.md#settings-you-will-want-to-know), and `templates/engine/config.yaml` comments every key with its default.

## Where things live

```
ENGINE.md            the entry file every agent reads first
ROUTER.md            the sections each role loads only when a trigger fires
KICKOFF.md           the one message, and other commands
HANDOFF.md           moving to another account or platform
QUICKSTART.md        the one-page start
CHANGELOG.md         what changed in each release
docs/GUIDE.md        how a run works, part by part, and the settings table
roles/               one page per role
gates/               the hard rules agents are graded on
skills/              the procedures roles follow
templates/briefs/    what each thread is given; summary and state formats
templates/engine/    the .engine/ overlay copied into your repo
templates/linear/    the issue template and the proof comment
board/               the live board page
codex/AGENTS.md      generated for Codex and ChatGPT; do not edit
scripts/             dispatch lines, ready check, ledger, merge check, state-document check, run report, brief weight, file-size check, worktree audit, scrub check, Codex build, tests
PRINCIPLES.md        the 24 shared rules (in the coordinator's, planner's, builder's, verifier's and auditor's load lists)
evals/               cases for testing changes to the engine's own skills
examples/notes-app/  a small made-up run to try it
examples/feature-map/ a filled-in feature map file
```

## Pin a version

Pin a release tag that passes the check at the top of [QUICKSTART.md](QUICKSTART.md) (none yet: ask the engine's owner): name it in the kickoff message (`at <tag>`, [KICKOFF.md](KICKOFF.md)), and setup writes it to `run.yaml` as `engine.version`, the tag every thread checks out, so the engine cannot change mid-run. Moving a run to a newer tag: `skills/coordinator-playbook` section 11 (Engine upgrades). [CHANGELOG.md](CHANGELOG.md) says what each tag changed.

## This repo

**Versions.** Teams pin a tag in `run.yaml` and never commit here. Change the engine by PR to this repo; every such PR runs `scripts/engine-pr-size.sh --base origin/main` before review and stays within its limit (600 counted lines), or says in its body why not; tag a release; run `scripts/build-codex.sh` on each tag. Before every release run `scripts/scrub-check.sh . --deny <your private denylist>` (keep the denylist outside this repo) `python3 -m unittest discover -s scripts/tests` and `node --test scripts/tests/verify_app.test.mjs scripts/tests/ui_check.test.mjs` (needs Playwright, and `axe-core` installed where you run it).
