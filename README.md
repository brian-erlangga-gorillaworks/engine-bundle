# engine-bundle

Send one message, get a feature built. You give a spec, a Linear project and a feature branch. The engine plans the work as Linear tickets, mocks up the screens, gets your one approval, then builds every ticket with a builder and a separate reviewer, merges what passes into your feature branch, checks itself at every milestone, and tells you only when it needs you.

It works in any Claude project, and carries on in another Claude account, Codex or ChatGPT when your usage runs out.

## What you need

- A Claude project with this repo and your product repo attached.
- The **Linear** and **GitHub** connectors turned on. Linear is required everywhere.
- An empty or existing Linear project, and a feature branch cut from main.

That is all. Nothing to paste, nothing to install in your product repo by hand. An existing Claude project's instructions are left as they are, and Codex works too: [KICKOFF.md](KICKOFF.md) has both.

## Start a run (5 minutes)

1. Create the feature branch in your product repo, from main.
2. Create (or pick) the Linear project.
3. In the Claude project, send this as the first message:

```
Run engine-bundle (<engine repo URL>) at v1.0.0.
Spec: <link to the spec, or paste it under this block>
Linear: <Linear project link>
GitHub: <feature branch link>
Agents may commit engine run files to this feature branch, push ticket branches and open PRs, and the coordinator may merge PRs that pass triage into this feature branch.
```

The last line is your standing yes, and it covers only this feature branch. Details and other commands: [KICKOFF.md](KICKOFF.md).

**Project already under way?** Start the message with `Adopt this project into engine-bundle ...` instead. The engine imports your tickets, milestones, rules and open PRs as they are, leaves finished and running work alone, and asks for one yes on what it found before anything builds.

You get one reply with three links: **the Linear project, the live board, the feature branch**. The next message you get is the plan gate.

## What happens, and when you are needed

| Step | Who | You |
|---|---|---|
| Setup: connectors, workflows (read only), run files, board | bootstrap | Only if something is missing |
| Plan: milestones, tickets of about 400 lines with scope fences and tests, a checkpoint per milestone | planner | |
| Design: clickable HTML prototypes and screenshots for every UI screen, on the tickets | designer | |
| **Plan gate**: tickets, prototypes and up to 3 questions, in one message | coordinator | **One yes** (or changes) |
| Build and review every ticket, in parallel where files don't overlap | builder + reviewer | |
| Triage each PR: auto merge, or human review | coordinator | Only PRs in the human lane |
| Checkpoint per milestone: full regression, re-plan, independent audit | QA, planner, auditor | |
| Release stages (security, performance, staging, cutover) | specialists | A yes per merge to main, deploy, or spend |

The coordinator never sends you progress; the board shows it. Messages to you are batched: decisions, blockers, finished results, each with a recommendation.

## The review loop, and why CI runs once

Every ticket gets **a builder thread and a reviewer thread, each in its own cloud machine**. They never share a machine, and the reviewer never sees the builder's reasoning.

1. The builder pushes the ticket branch. **No PR is open**, so no CI runs.
2. The reviewer checks out that exact commit, runs the tests itself, and reviews against the ticket and the spec.
3. The builder fixes and pushes; repeat, at most 3 rounds.
4. When no blocker is left, the builder opens **one PR, ready for review**, with the full review summary. That is the PR's one CI run.

The one exception: if the feature branch has moved and the PR now conflicts (or branch protection insists on up-to-date branches), the builder merges it in and CI runs once more. The summary records it.

Severities:
- **Red, a blocker**: wrong behaviour, security or privacy, a claim the code doesn't back, missing tests, scope breach. Must be fixed. The only thing that earns another round.
- **Amber**: fixed in the loop if it stays in the ticket's files, otherwise a follow-up ticket. Never blocks.
- **Blue, nits**: not raised.

If your workflows run CI on every branch push, setup tells you once which line the repo owner could change. It never edits workflows.

## Triage and merging

Each PR goes to the **auto lane** unless a trigger sends it to **you**: a high-risk area (money, auth, permissions, personal data, accuracy figures, migrations, production config), more than 600 lines, a shared contract change, rounds at the cap, or any change to CI or deploy files. Human-lane PRs get the `needs-human-review` label and show under "Need you" on the board.

Only the coordinator merges: squash, pinned to the exact commit the reviewer cleared, with green checks, into the feature branch only. **Main is always yours.** When the last checkpoint closes, the coordinator removes the run files from the feature branch and tells you it is ready for your PR to main.

## Testing

- Tests come with every behaviour. Missing tests are a blocker.
- UI tickets: a Playwright test of the main path, screenshots at 1440 and 390 px, keyboard path, visible focus, contrast. The screenshots go next to the prototype on the ticket ("Prototype vs actual").
- If the repo has no test setup, the first ticket adds it.
- At every checkpoint: the full suite and every e2e test on the feature branch, every screen in every language at each width, compared with the approved prototypes. Failures become tickets.

## Models and effort

Each role gets a tier and an effort by its work: planner strongest/high, builder coding/high (strongest on high-risk tickets), reviewer coding/medium (high on high-risk, big or red-found tickets), clerical work small/low. `scripts/engine-dispatch.sh` prints a line for every thread, such as `T-12 reviewer tier=coding model=<id> effort=high because 520 lines -> high`. The thread confirms it at start, writes what it actually runs on into its notes, and the PR summary carries both, so the coordinator and the auditor can check it was followed. You map tiers to real model ids in `.engine/config.yaml`; setup fills them for your platform.

## The board

A live page that reads your Linear project each time it opens: percent done, finished and new in 24 hours, what needs you, what is moving (with review round), checkpoints, milestones, and what just finished. It is published once per run. Open `board/index.html?demo=1` to see it with made-up data.

## Where it runs

In the cloud by default: each thread's own Claude container, or Codex cloud tasks. Developer laptops are not used (`flow.run_on_device: false`). If a build needs a private package feed, the planner makes a `needs owner` ticket for the token to be added to the cloud environment. VPN-only services are mocked or done by a person.

## Run out of usage? Hand off

- Planned: say `Pause for handoff`, then send the `Resume: <feature branch link>` line it gives you in the new place.
- Unplanned: just send `Resume: <feature branch link>` in the new place.
- Another Claude account, Codex or ChatGPT: [HANDOFF.md](HANDOFF.md) has the steps for each. You re-send your permission line once; nothing else to redo.

## Several developers, one repo

```
.engine/                      shared by the team, changed by normal PRs
  config.yaml                 settings (defaults: templates/engine/config.yaml)
  RULES.md                    team rules on top of the engine
  roles/                      project-specific roles
  lessons/                    one file per lesson learned from reviews
  runs/<feature-slug>/        one run, on its feature branch only
    run.yaml                  spec, Linear, branches, engine version, overrides
    DECISIONS.md              your kickoff permission and rulings, word for word
    shared-changes/           one file per ticket: changes outside its own files
```

Run files live only on their feature branch and are removed before it merges to main, so two features never conflict. Live state is a Linear document, not a file. Lessons are one file each, so they never conflict either.

## Settings you will want to know

All in `.engine/config.yaml`; a run can override any of them in `run.yaml`.

| Setting | Default | |
|---|---|---|
| `review.round_cap` | 3 | |
| `review.merge_when` | `no-red` | `no-red-no-amber` to make amber block too |
| `review.human_review.*` | see above | Which PRs wait for you |
| `flow.plan_gate` | true | Your one approval before builds |
| `flow.max_parallel_threads` | 4 | A builder and its reviewer count as two |
| `design.mockups` | true | Prototypes before UI builds |
| `ui.viewports` | [1440, 390] | |
| `product.languages` | [en] | Every screen checked in each |
| `budget.cap` | 0 | No paid API runs without your yes |

## What the engine never does without your own yes

Merge into main, release or protected branches; deploy; change production config; delete branches, repos, Linear items, data or cloud resources; spend beyond the budget; send anything outside the project; change CI workflows or repo settings. A yes relayed by another agent does not count. Real customer or personal data never goes into tickets, logs, URLs, fixtures, PRs or memory.

## This repo

```
ENGINE.md            the entry file every agent reads first
KICKOFF.md           the one message, and other commands
HANDOFF.md           moving to another account or platform
roles/               one page per role
gates/               the hard rules agents are graded on
skills/              the procedures roles follow
templates/briefs/    what each thread is given; summary and state formats
templates/engine/    the .engine/ overlay copied into your repo
board/               the live board page
codex/AGENTS.md      generated for Codex and ChatGPT; do not edit
scripts/             dispatch lines, scrub check, Codex build, tests
examples/notes-app/  a small made-up run to try it
```

**Versions.** Teams pin a tag in `run.yaml` and never commit here. Change the engine by PR to this repo; tag a release; run `scripts/build-codex.sh` on each tag. Before every release run `scripts/scrub-check.sh . --deny <your private denylist>` (keep the denylist outside this repo) and `python3 -m unittest discover -s scripts/tests`.
