# engine-bundle

New here? [QUICKSTART.md](QUICKSTART.md) is the one-page start.

Send one message, get a feature built. You give a spec, a Linear project and a feature branch. The engine plans the work as Linear tickets, mocks up the screens, gets your one approval, then builds every ticket with a builder and a separate verifier, merges what passes into your feature branch, checks itself at every milestone, and tells you only when it needs you.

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
| Plan: milestones, tickets of about 400 lines written to the issue standard (goal, acceptance criteria, Loop section), a checkpoint per milestone; the ready check labels each `agent-ready` or `agent-blocked` | planner | |
| Mockups: your product owners supply each UI ticket's screenshot, prototype version, spec JSON and workflow; the engine asks on the ticket for what is missing (or, with `design.source: designer`, a designer thread draws them) | POs | Only the parts asked for |
| **Plan gate**: tickets, what UI tickets wait on, and up to 3 questions, in one message | coordinator | **One yes** (or changes) |
| Build and review every ticket, in parallel where files don't overlap | builder + verifier | |
| Triage each PR: auto merge, or human review | coordinator | Only PRs in the human lane |
| Checkpoint per milestone: full regression, re-plan, independent audit | QA, planner, auditor | |
| Release stages (security, performance, staging, cutover) | specialists | A yes per merge to main, deploy, or spend |

The coordinator never sends you progress; the board shows it. Messages to you are batched: decisions, blockers, finished results, each with a recommendation.

## Tickets an agent can finish

Every Linear issue follows one standard (`skills/issue-standard`, template `templates/linear/ISSUE.md`), so any worker, a developer's session or an autonomous agent account, can take it with nothing else to read:

- **Feature root:** one issue on the main board holds the feature's goal, outcomes and spec. A run cuts it into its own Linear project and sets it as the parent of every ticket, so the main board shows the whole feature.
- **Every issue:** a goal the agent works through to completion, acceptance criteria a verifier can check, a done check, priority, milestone, and a `## Loop` section (type, repo, scope fence, verify level, design level, hard stops).
- **UI change:** the PO's screenshot to match, the prototype with its version, a spec JSON for the screen, and the end-to-end workflow the test is built from.
- **Bug:** steps, expected and actual, reproduced twice by Claude at a named commit, the failing test, and evals when the bug is in AI output.
- **The ready check** (`scripts/engine-ready-check.sh`) says `agent-ready` or `agent-blocked` and, when blocked, writes the Linear comment that asks the PO for exactly what is missing. Nothing is invented in its place. The planner adds `agent-ready` as it folds a ticket, so no ticket waits for you to label it; to build a ticket blocked only on the PO's material (a screenshot, a spec JSON) as it stands, add `agent-ready` to it yourself and the run picks it up (a hard stop, a missing goal or missing acceptance criteria never move this way).
- **Questions never stall the work.** A business question gets the best answer built, written on the ticket and tagged `needs-po` (`needs-po-critical` on pay, permissions, personal data or anything hard to undo, which holds the feature's merge into main until the PO answers). An engineering question takes the recommended solution, written on the ticket and repeated in the proof comment. At each checkpoint a PO's disagreement becomes a linked follow-up issue (`po-followup`).
- **The proof comment:** when the PR opens, the ticket gets one row per acceptance criterion with its test, its live drive and the result, plus the decisions made and the assumptions waiting on the PO.

Label names live in `issues.labels`, so a workspace can rename them without touching the skills.

## Greenfield or brownfield

One setting, `codebase.mode`, decides how the engine treats code that already exists (`skills/codebase-mode`). Setup picks it (greenfield for a repo with no app yet, brownfield otherwise and for `Adopt`); a `Mode:` line in the kickoff overrides it.

- **Greenfield:** a contract ticket right after ticket 0 writes a design contract (`.engine/CONTRACT.md`) and makes it cheap to follow and hard to break: an example and a generator for each kind of thing, forbidden dependencies that fail a check CI already runs, one writer per stored value, features in their own folders plugged in at registration points, and exceptions only with your yes. Verifiers enforce it.
- **Brownfield:** add, don't edit. New logic goes in new files; existing files change only where the ticket needs a hook, changes behaviour that lives there, or fixes a bug's cause; no refactors, renames or reformatting; existing logic is called, never copied. Any edit the ticket did not need is a red finding, and every PR lists the existing files it touched and why. `codebase.greenfield_paths` lets new folders in an old repo follow the greenfield contract.

## The review loop, and why CI runs once

Every ticket gets **a builder thread and a verifier thread, each in its own cloud machine**. They never share a machine, and the verifier never sees the builder's reasoning.

1. The builder pushes the ticket branch. **No PR is open**, so no CI runs.
2. The verifier checks out that exact commit, runs the tests itself, **drives the running app itself**, and reviews against the ticket and the spec.
3. The builder fixes and pushes; repeat for as many rounds as it takes.
4. When no blocker is left, the builder opens **one PR, ready for review**, with the full review summary. That is the PR's one CI run.

There is no fixed number of rounds. The loop stops when it is stuck, not when a counter runs out. A builder that fails twice at the same red is replaced, once: a fresh builder gets the original brief and the verifier's last report, none of the old thread's reasoning, and the strongest tier (the same model on a Claude-only default) with one more effort step. If that one fails twice too, work stops, the ticket is labelled `needs-dev` and the decision comes to you. A ceiling of 9 rounds (`review.round_cap`) guards against a pair of threads that never converge. Either way, `Continue: <ticket>` moves it on: more rounds at the ceiling, or a fresh builder with your one line of direction when it is stuck. Nothing ever merges with a red open. A PR that needed a fresh builder, or more than 4 rounds, always comes to you.

The one exception: if the feature branch has moved and the PR now conflicts (or branch protection insists on up-to-date branches), the builder merges it in and CI runs once more. The summary records it.

Severities:
- **Red, a blocker**: wrong behaviour, security or privacy, a claim the code doesn't back, missing tests, scope breach, a patched symptom with the cause left in place, a changed feature nobody drove. Must be fixed. The only thing that earns another round.
- **Amber**: fixed in the loop if it stays in the ticket's files, otherwise a line on the milestone's follow-up list, emptied at the checkpoint. Never blocks.
- **Blue, nits**: not raised.

If your workflows run CI on every branch push, setup tells you once which line the repo owner could change. It never edits workflows.

## Verification: proof from the running app

Reading a diff tells you what the code says. Driving the app tells you what it does. The engine wants the second kind of proof before you ever see a PR.

- **The harness.** The first ticket in a repo builds `.engine/verify/`: a small control CLI (`verify-app.mjs`, Playwright underneath) that starts an isolated copy of the app at the commit under review, proves it is the right build, drives it by role and visible name like a user, reads stored state without changing it, saves screenshots and traces, and cleans up. Not a web app? The ticket writes an adapter with the same seven capabilities (`skills/verify-harness`).
- **The feature map.** `.engine/feature-map/` holds one file per user feature: what it does, how a user gets there, the exact commands that drive it and what you should see, and the traps. Builders keep it true. A worked example is in `examples/feature-map/`.
- **Levels per ticket.** V0 no behaviour change; V1 drive it live (the default); V2 also UI properties checked by exploring the app (Bombadil); V3 also a formal check (TLA+ by default) for state that can go wrong in an order nobody tested, such as approvals, retries or money movements. The planner sets the level; V3 is proposed at the plan gate.
- **The proof rule.** The builder drives it and writes a verify block. The verifier drives it again in its own machine; the builder's evidence is never the verifier's proof. Bugs are reproduced twice before they are fixed, and fixed at the cause.
- **Correct the repo.** A kind of mistake seen on two tickets becomes an automatic check (a type, a lint rule, a test, a verify step), proved to fail on the old mistake (`skills/correct`). Prose lessons are the last resort.
- **Blast radius.** A change to a shared contract (an API shape, a column, an event) lists every consumer and proves each still works.
- **Cost.** With the defaults, expect about 40 to 60 percent more tokens per ticket than review alone, in exchange for fewer rounds and fewer QA tickets. That figure is still an estimate: the first scored live run predates token recording (`examples/notes-app/RESULTS.md`); `scripts/engine-report.sh` measures it on any run on v1.6 or later. Every part can be turned down in `verify:` (`skills/cost-usage-guard`).

## The technique pack

Skills that load only when a ticket needs them, so they cost little per run:

- **24 principles** (`PRINCIPLES.md`), read by the coordinator, planner, builders, verifiers and auditor. Agents name the one that changed a decision, so a finding like "violates fix root causes" teaches as it blocks.
- **Design before code:** `architect` settles types and signatures for tickets that cross a boundary; `arena` builds two or three prototypes of a real design fork and compares them; `interrogate` has reviewers on different models try to break a change, keeping only proven findings.
- **Performance** (`performance-check`): baseline trace first, query large traces instead of reading them, the cheapest-first order of fixes, one change and one measurement at a time, and seven questions before trusting any number.
- **Refactor and rewrite:** characterization tests and visual parity in `port-ticket`; an opt-in `rewrite` playbook that moves a fragile codebase into a strict shape in verified waves.
- **Understanding and explaining:** `understand-code` (how and why, with file and commit evidence) before touching unfamiliar code; `explain` (teach, reframe, sharpen, in your own words, plain) for anything a person reads, and the owner's `Teach:` command.
- **Writing** (`writing-standard`): one mode per document, one name per thing, the tells of machine text removed, a fixed PR body shape.
- **Type rules** (`type-rules`): strict TypeScript and C# settings and the rules that let the compiler catch what review would.
- **Engine quality:** `skill-evals` tests every change to the engine's own text blind across models, with cases in `evals/`; `prose-prune` cuts text that does not change behaviour.
- **Bug intake** (`bug-intake`, off by default): triage bug reports where users post them, reproduce twice, verify any existing fix, open draft PRs only.
- **Effort level** (`models.effort_level: lean | normal | max`) moves every effort together.
- **How much design a ticket deserves:** the planner writes `Design: none | architect | arena | interrogate` on every ticket from one table; most are `none`. An open question that running code can answer is settled by a prototype before the plan gate. Code other tickets will call gets its usage doc first.
- **Numbers, not impressions:** every PR summary carries the run's metrics (rounds, reds, fresh builder, lane, escaped defects, tokens, wall time, owner interventions), and `scripts/engine-report.sh` prints them per ticket, per milestone and for the run. The auditor's checkpoint grade starts from them.
- **Small files and folder notes:** `scripts/engine-file-size.sh` flags a file a ticket created or pushed past 600 lines; a folder's short `NOTES.md` holds only the rules no check can express.
- **Fuzz pass:** at each checkpoint QA throws malformed and extreme input at every input boundary the milestone touched; each failure becomes a ticket with the smallest failing input.
- **Proofs** (`verify.formal_proofs`, off by default): a machine-checked proof (Lean) for a small pure rule, approved per ticket at the plan gate.
- **Worktree cleanup** (`worktree-cleanup`): for runs on a developer machine, or when you ask, a read-only audit of git worktrees; nothing is removed without your yes, and nothing is ever forced.

## Triage and merging

Each PR goes to the **auto lane** unless a trigger sends it to **you**: a high-risk area (money, auth, permissions, personal data, accuracy figures, migrations, production config), more than 600 lines, a shared contract change, more than 4 rounds or a fresh builder, or any change to CI or deploy files. While a repo is new to the engine (`trust.level: new`), any red found in the loop and anything over 300 lines also come to you; the auditor recommends `proven` once the verifiers have earned it, and samples merged auto-lane PRs to keep checking. Human-lane PRs get the `needs-human-review` label and show under "Need you" on the board.

Only the coordinator merges: squash, pinned to the exact commit the verifier cleared and drove, with green checks and a complete summary whose triage the script rechecks (`scripts/engine-merge-check.sh` prints one typed verdict; a stub summary, a human-lane PR without your yes, or an auto triage that a trigger contradicts never merges), into the feature branch only. **Main is always yours.** When the last checkpoint closes, the coordinator removes the run files from the feature branch and tells you it is ready for your PR to main.

## Testing

- Tests come with every behaviour. Missing tests are a blocker.
- UI tickets: a Playwright test of the main path, and one `ui-check.mjs` run per touched screen at 1440 and 390 px in every language: axe-core accessibility (WCAG 2.2 AA), no sideways scroll, every control reached by keyboard with visible focus. Any red blocks. Its screenshots go next to the prototype on the ticket ("Prototype vs actual"), and the end-to-end test follows the ticket's workflow. An HTML prototype gets the same check before the build (a red there goes back to the PO as a question; the designer, when used, fixes its own).
- If the repo has no test setup or verify harness, the first ticket adds them.
- Every behaviour ticket is driven live by the builder and again by the verifier (see Verification).
- At every checkpoint: the full suite and every e2e test on the feature branch, every feature in the map driven end to end, property runs on the touched screens, every formal model rerun, every screen in every language at each width, compared with the approved prototypes. Failures become tickets.

## Speed and tokens

A live run of about 260 PRs showed single tickets were quick (a median of 46 minutes from first push to a clean review) and the run was slow for other reasons: mostly one ticket moving at a time, and long stops with nothing moving. So the engine keeps the slots full and the coordinator awake, and keeps each thread's reading short:

- **The ledger** (`scripts/engine-ledger.sh`): on every heartbeat (slots only, from a few lines of Linear) and once a day in full, the coordinator checks, from Linear and the state document, that free slots are filled while `agent-ready` tickets wait, that no milestone has grown past `cut.growth_ask` without your answer, and that no draft PR is going stale. Every finding is acted on before anything else, and its one-line total sits at the top of the state document.
- **The heartbeat** (`flow.heartbeat_minutes`, default 30): the coordinator never ends a turn with work moving, or a free slot and a ready ticket, without one wake of its own pending.
- **Rollover** (`flow.rollover_after_merges`, default 25): a long coordinator session hands over to a fresh one, since every turn re-reads the whole session.
- **Load lists and the router**: each brief's `Load:` line is the role's core, the sections it always needs (`ENGINE.md` section 6). `ROUTER.md` lists the leaves the builder, verifier and coordinator load only when a trigger fires, such as `UI ticket: yes`, a shared contract or `No red open`. `scripts/engine-brief-weight.sh` counts the words, `scripts/engine-router-check.sh` checks that every section a role loaded in v1.10.0, and every section this release moved text into, is still in its core or a leaf, and CI holds both. A builder starts on about 8,400 words instead of about 11,300 two releases ago.
- **Delta review rounds**: round 1 is a full review. From round 2 the verifier reviews the ticket's own change since its last sha and every caller of what changed. It still runs every command, drives every acceptance criterion and rechecks every finding. A large change, a new file, a redesign, a fresh builder, a new verifier thread or a high-risk ticket gets a full review again (`review.full_rereview_lines`).
- **Scope fence, checked**: `scripts/engine-fence-check.sh` lists every file a ticket's diff changes outside its fence and its `Outside fence allowed:` line. Each one is red, clean-up tickets included; the builder runs it before every round and the verifier every round.
- **What the diff breaks**: a red shows a failure this diff causes. Problems that were already on the branch go on one line, not into the ticket, and on the follow-up list only in high-risk areas.

## Models and effort

Each role gets a tier and an effort by its work. The defaults: Opus 5.5 (Claude) or `gpt-6.2-astra` (Codex) for the coordinator, planner and auditor; Opus 5.5 or `gpt-6.2-sol` for builders (high effort, never escalated for risk, escalated only after two failed runs of the same brief; Sonnet 5.5 or Sol at medium for tickets of 150 lines or fewer that are not high-risk) and verifiers (medium, high on high-risk or 400+ line tickets); Opus 5.5 for the designer too (Fable 5.2 only when your config names it, which it never does by default); Sonnet 5.5 or Sol for QA; Haiku 5.5 or `gpt-6-luna` for clerical work. Running both platforms? List both in `models.platforms` and verifiers run on the other family from the builder, which catches more than the same model at higher effort. The full table and the reasons are in `skills/cost-usage-guard`. `scripts/engine-dispatch.sh` prints a line for every thread, such as `T-12 verifier platform=codex tier=coding model=gpt-6.2-sol effort=high because verifier base coding/medium; 520 lines -> high; cross-family -> codex`. The thread confirms it at start, writes what it actually runs on into its notes, and the PR summary carries both, so the coordinator and the auditor can check it was followed. Change any id in `.engine/config.yaml` (team) or `run.yaml` (one run).

## The board

A live page that reads your Linear project each time it opens: percent done, finished and new in 24 hours, what needs you, what is moving (with review round), checkpoints, milestones, and what just finished. It is published once per run. Open `board/index.html?demo=1` to see it with made-up data.

## Watch it as it lands

From the moment the verify harness ticket merges, one command on your own machine keeps the feature branch running locally. The coordinator posts the exact two lines on that ticket; they work in PowerShell, cmd and bash, and leave you on whatever branch you are on. It builds each merge in a hidden checkout in your user cache folder (your working copy is never touched), starts it through the harness with its synthetic seed and its own `{run}` database, and swaps it in at `http://preview.localhost:4400` (its own host name, so its cookies never mix with your own apps on localhost) only once it is healthy, so a broken merge leaves the last good version running (it tries a failed merge twice more, then waits for the next). A small notice on the page says when a new version is ready, and `/__preview` lists every merge with links to its ticket and PR. `--ticket <ID>` shows one ticket's branch before it merges, beside the branch preview on another port. To change what you see, comment on the ticket starting `Steer:`: the planner folds it into that ticket if it has not merged, otherwise the coordinator opens a ticket in the milestone, and flags the tickets that build on it. Builders stay in the cloud: watching never needs them on your machine (`skills/live-preview`). It needs Node and Git, plus what the app itself needs to run (its SDKs and local services). It refuses a harness whose `env` does not pin the app's connection strings and data folders to `{run}` (for .NET, one `ConnectionStrings__<Name>` per name in `appsettings*.json` or your user secrets; it reads names only), and drops those keys from your own shell, so the app cannot fall back to your dev database through them; anything else the app reads its data from is the harness author's to pin. Stop it with q and Enter, or Ctrl+C (a second Ctrl+C leaves at once); `--clean` removes its checkouts.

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
  design/DESIGN.md            this product's users, look, words and learned design rules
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
| `codebase.mode` | set at kickoff | `greenfield`: a design contract scaffolded on day one and enforced by verifiers. `brownfield`: add, don't edit; an edit to existing code the ticket did not need is red (`skills/codebase-mode`) |
| `codebase.greenfield_paths` | [] | Brownfield repos: new folders that follow the greenfield contract |
| `review.round_cap` | 9 | A ceiling, not a budget: rounds go on until no red is open or the ticket is stuck |
| `review.full_rereview_lines` | 150 | From round 2 the verifier reviews only the ticket's own change since its last sha; more changed lines than this (or a new file, a redesign, a fresh builder, a high-risk ticket) and the round is a full review again. 0 makes every round full |
| `review.human_review.rounds_over` | 4 | A PR that took more rounds than this waits for you |
| `models.roles.builder.escalate_after_failures` | 2 | Failed runs at one blocker before a fresh, escalated builder takes over (once per ticket). 0: no fresh builder, the loop stops there |
| `codebase.max_file_lines` | 600 | A file a ticket creates over this, or grows past it, is amber. 0 turns it off |
| `codebase.folder_notes` | true | A short `NOTES.md` per folder for rules no check can express; `false`: none written or required |
| `review.merge_when` | `no-red` | `no-red-no-amber` to make amber block too |
| `review.human_review.*` | see above | Which PRs wait for you |
| `flow.plan_gate` | true | Your one approval before builds |
| `flow.max_parallel_tickets` | 10 | Tickets moving at once, each with its own builder and verifier. A ticket waiting on you, a PO or CI holds no slot. Replaces `flow.max_parallel_threads` (an old value N reads as N/2) |
| `flow.ready_queue_min` | unset (= `flow.max_parallel_tickets`) | `agent-ready` tickets the ledger wants waiting; fewer than this or than the free slots, while tickets that could be made ready still lack the label, is a `thin-queue` finding |
| `flow.heartbeat_minutes` | 30 | The coordinator schedules its own next wake this far out whenever work is moving or a slot and a ready ticket are free. 0 turns it off |
| `flow.rollover_after_merges` | 25 | A coordinator session hands over to a fresh one after this many merges. 0: only on its own call or yours |
| `flow.stale_draft_hours` | 24 | A draft PR into the feature branch older than this is a ledger finding. 0 turns it off |
| `flow.waiting_report_hours` | 24 | A ticket waiting this long with no slot comes to you with the coordinator's pick |
| `cut.tasks_max`, `cut.setup_overrun`, `cut.growth_ask` | 5, 2, 0.25 | Tasks per ticket before it is cut again; setup tickets a run may add for one proof before asking you; how much a milestone may grow after the plan gate before you decide |
| `design.source` | `po` | Who supplies UI mockups: `po` (the engine asks in Linear), `designer` (a designer thread draws them) or `"off"` (quote it). Replaces `design.mockups` |
| `issues.po` | [] | Linear display names (the @handle) of the product owners the engine tags for missing parts and business questions; empty: the project lead |
| `issues.labels.*` | `agent-ready`, `agent-blocked`, `needs-po`, `needs-po-critical`, `po-followup`, `follow-up`, `needs-dev`, `ui`, `bug` | Label names in your Linear workspace |
| `design.direction` | `.engine/design/DESIGN.md` | This product's users, look, words and learned design rules |
| `design.critique`, `design.worst_case` | true | Designer only: it scores and fixes its own mockups; screens are also drawn with worst-case data |
| `ui.viewports` | [1440, 390] | |
| `preview.enabled`, `preview.port`, `preview.poll_seconds` | true, 4400, 60 | The coordinator posts the live preview command when the harness merges; false: never. The port and poll go into that command |
| `ui.detector` | `impeccable` | Generic-look detector on mockups (amber only); `off` to skip |
| `product.languages` | [en] | Every screen checked in each |
| `budget.cap` | 0 | No paid API runs without your yes |
| `verify.runtime` | true | Drive every behaviour ticket live |
| `verify.formal` | `propose` | `off`, or `required` for every stateful high-risk ticket |
| `verify.formal_proofs` | `"off"` | `propose`: the planner may propose a machine-checked proof for a small pure rule (needs `verify.formal` on) |
| `verify.fuzz` | `checkpoint` | Malformed-input pass at each checkpoint; `"off"` to skip (quote it) |
| `verify.property_ui` | true | UI property runs on V2 tickets and at checkpoints; `false` turns V2 into V1 |
| `verify.verifiers` | 1 | `swarm`: three verifiers on high-risk tickets |
| `trust.level` | `new` | `proven` widens the auto lane; only you change it |
| `models.effort_level` | `normal` | `lean` or `max` moves every effort one step; never lowers a verifier or formal verifier that is high-risk or was raised (over 400 lines, red found) |
| `intake.enabled` | false | Bug intake: triage, reproduce, draft PRs only (`skills/bug-intake`) |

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
templates/linear/    the issue template and the proof comment
board/               the live board page
codex/AGENTS.md      generated for Codex and ChatGPT; do not edit
scripts/             dispatch lines, ready check, ledger, merge check, state-document check, run report, brief weight, file-size check, worktree audit, scrub check, Codex build, tests
PRINCIPLES.md        the 24 shared rules (in the coordinator's, planner's, builder's, verifier's and auditor's load lists)
evals/               cases for testing changes to the engine's own skills
examples/notes-app/  a small made-up run to try it
examples/feature-map/ a filled-in feature map file
```

**Versions.** Teams pin a tag in `run.yaml` and never commit here. Change the engine by PR to this repo; every such PR runs `scripts/engine-pr-size.sh --base origin/main` before review and stays within its limit (600 counted lines), or says in its body why not; tag a release; run `scripts/build-codex.sh` on each tag. Before every release run `scripts/scrub-check.sh . --deny <your private denylist>` (keep the denylist outside this repo) `python3 -m unittest discover -s scripts/tests` and `node --test scripts/tests/verify_app.test.mjs scripts/tests/ui_check.test.mjs` (needs Playwright, and `axe-core` installed where you run it) and `node --test scripts/tests/preview.test.mjs` (Node and Git only).
