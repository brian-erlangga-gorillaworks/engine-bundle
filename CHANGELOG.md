# Changelog

Teams pin a tag in `run.yaml` (`engine.version`). Every tag regenerates `codex/AGENTS.md` (`scripts/build-codex.sh`).

## [Unreleased]

- **`make dashboard`** (`skills/make-dashboard`, `scripts/engine-dashboard.sh`). Feature Studio HQ, the pixel-art department floor with roster, agent activity, verification loops and live feed, now ships in the engine and opens with one command from any attached repo. It picks the run and the worker source (Codex session, run check-ins, or this PC's Codex), and `--init <slug>` attaches a repo with no run yet. Rooms come from the repo's `.engine/departments.yaml`, so each project gets its own departments; live agents also come from the coordinator's `.engine/status.json`. A check-in without `--issue` no longer fails.
- **Splits at fold, not mid-build** (`skills/ticket-fold` step 4, `skills/coordinator-playbook` sections 4 and 11). On the live run, 12 of a day's 41 new tickets were planned tickets cut again while being built, and their parents stayed open, so the project's progress barely moved on a 54-close day. A split now happens when the ticket is folded and closes its parent; upgrading re-folds every planned ticket not yet started in one pass.
- **Every state, every language** (`skills/verify-ticket` step 6, `skills/pr-review-gate` section 2b). 12 more were bugs found the same day in merged code: a question that never cleared, a French warning missing its text. Builders and verifiers now drive each touched screen through the states the change can reach, in every language, named in the ticket or not.
- **`deep` and `escalate` tiers**, used by lite only. Lite's high-risk verifiers run on `deep` (Opus; Codex `gpt-6.2-sol`). Its one fresh builder per ticket after a failed fix runs on `escalate` (Opus; Codex `gpt-6.2-astra`), and the daily message lists each such builder (`skills/coordinator-playbook` section 7).
- **Daily cost numbers** (`skills/coordinator-playbook` section 7). The coordinator runs `scripts/engine-report.sh` once a day with the full ledger and sends its cost coverage and the median and p90 tokens and wall minutes per PR in the batched message. Before, they reached the owner only at a checkpoint or a rollover. Coordinator load 5,711 to 5,790 words (with the `escalate` line).

## [v1.14.0] - 2026-12-12

A lite profile for tight usage, drafts while building, and no clean draft left waiting.

- **Lite profile** (`profile: lite`, `templates/engine/profiles/lite.yaml`, `skills/cost-usage-guard` section 1). On the live run, Opus builder and verifier pairs cost 15-77M tokens per merged PR and Sonnet pairs 2-7M; each extra round about doubled it. Lite puts builders and verifiers on Sonnet (Opus verifier on high-risk, Opus builder after one failed fix), caps rounds at 3, runs 4 slots and wakes the coordinator half as often. Merge rules are unchanged.
- **Four engine-rule eval cases** (`evals/cases/*/rule-*.md`, `evals/RESULTS.md`): slot caps in prose, merging only at the cleared sha, the round ceiling, the PR-size stop. With the engine 79/84, without it 53/84 (three samples each, blind). The size stop now pushes `wip: <ticket> split` and sends the coordinator the count, the limit and the sha (`skills/builder-ticket` step 3; builder load 5,519 to 5,543 words).
- **No clean draft waits** (`scripts/engine-merge-check.sh` `blocked` fix). On the live run clean, green drafts sat 20 to 70 minutes. The coordinator now marks a clean draft ready in the same wake, unless it needs unmerged work (then `waiting:`); Intake drafts never. **Record commits batched** (`skills/coordinator-playbook` section 5): at most one per wake, after its merges. Coordinator load 5,642 to 5,673 words.
- **Drafts while building** (`ENGINE.md` section 2, `skills/builder-ticket` steps 3 and 5, `skills/review-loop-runner` section 3). Some repos run their own code reviewer only on ready PRs, so their builders open drafts on purpose. A builder may now open a draft during its review rounds, and marks it ready in the same wake its round is clean, unless it needs work not yet merged. Such a draft keeps its ticket's slot in the ledger until then. The setup and adoption gates keep the repo's draft line instead of overriding it, and the audit no longer counts an early draft's CI runs against the run. Builder load 5,543 to 5,614 words, coordinator 5,673 to 5,711.

## [v1.13.0] - 2026-12-12

A licence, CI that runs, and the first eval with a no-engine control.

- **LICENSE** (MIT). The repo had none, so nobody outside it could reuse it.
- **Release notes, not essays** (`CHANGELOG.md`). v1.12.0's 7,165 words are now short notes; every release heading carries its tag date. `scripts/tests/test_changelog.py` keeps `[Unreleased]` under 400 words and fails on a release heading without a date. The full reasoning for each change stays in its PR.
- **The first control run** (`evals/RESULTS.md`). The six held-out cases ran three times with the engine and three times with no engine (same model, own judgement): 122/135 against 119/135. The engine wins clearly only where a model's defaults are unsafe (real pay data in a fixture: 19/21 against 9/21); without it the model scored one or two points higher on four cases, so harder cases come next.
- **Three fixes from it.** The pause reply names what the new place needs access to (each repo, the Linear project, the CI runner, each secret by name) (`skills/engine-handoff` section B). A builder's argument that a red's risk is acceptable does not close it: only the owner can accept it, and the verifier says so (`skills/pr-review-gate` section 2). A thread that stopped on usage or credits goes to the owner in the next batched message (`skills/coordinator-playbook` section 3, and the ledger's `stale-claim` line). Verifier load 6,165 to 6,221 words (budget 6,750); coordinator 5,610 to 5,642 (budget 6,100).
- **Self-test on Linux** (`.github/workflows/engine-self-test.yml`). `ui-scripts` adds `--with-deps` only when it runs as root or `sudo -n` works. Otherwise it says why it skipped, and the runner must already have Chromium's system libraries, as the header says. Before this, every `ui-scripts` run on such a runner failed at `sudo: A terminal is required to authenticate`.

## [v1.12.0] - 2026-12-12

The coordinator reads half as much before it starts (builder and verifier a quarter to a third less), more tickets move at once, and a stalled run says why.

**Speed and slots**
- 10 slots by default (`flow.max_parallel_tickets`, was 4). More slots cost more tokens per hour, not per ticket. A run that sets fewer than its team config, without the owner's reason in `DECISIONS.md`, is a ledger finding. A slot cap in ticket or project prose goes to the owner and is not obeyed meanwhile (`ENGINE.md` section 2).
- **Upgrade:** a team config copied from an earlier version says `max_parallel_tickets: 4` itself, so the new default never reaches it. Raise it to 10 by PR to `.engine/config.yaml`, or keep 4 and record the owner's reason in `DECISIONS.md`. Until then the ledger prints a note.
- The ledger counts working threads (`working <n>`) and finds `stale-claim` (a dead ticket holding a slot, freed), `silent-claim` (a live thread silent longer than `flow.stall_minutes`, default 45: it keeps its slot and the coordinator runs the stall check), `thin-queue` (new key `flow.ready_queue_min`, unset means the slot count) and `override-below-team`; `idle-slots` says why each waiting ticket can't start.
- A broken self-hosted runner no longer stalls a run: `scripts/engine-ci-triage.sh` sorts each failed check into `infra` or `code`, and the coordinator re-runs infra failures once before asking the owner. `templates/ci/runner-hygiene.md` keeps runners clean.

**Checks that run themselves**
- `scripts/engine-pr-size.sh` measures a PR's real diff; builders run it before review, and the merge check flags an under-reported size.
- `templates/ci/engine-checks.yml` runs the size, file-size and summary checks on every PR into the feature branch, with stable job names to make required. It reads `engine.version` from the feature branch's `run.yaml` (empty fails). Use it on private repos only (self-hosted runners run fork PRs' code), with CODEOWNERS on `.github/` and a ruleset requiring the workflow and code-owner review. A `Size exception:` line in the PR body only adds a notice: the size job stays red and the owner merges past it. Actions are pinned to a full sha.
- No tokens, no merge: `cost.tokens` must be a number or a stated `unknown: <reason>`. `scripts/engine-report.sh` gives every merged PR a wall time split by phase, plus median and p90 cost per PR.
- Each merge-check verdict prints a `fix:` line saying what to do next.

**Rules that changed**
- A merge-in conflict that changes the PR's own diff goes to the owner (human lane), where it was a new review round.
- `head-moved` gets a re-verify only after an engine merge-in or CI fix; any other push goes to the owner, and `--owner-yes` does not clear it.
- `changes-requested` goes to the owner with the review's link.
- The stall count resets on each round line, not on `Ready for round N`.
- A pause starts no new merge; a merge already running finishes its after-merge steps. A builder with an open PR pushes no `wip` commit, so the reviewed head stays put.

**Less to read up front** (words, before and after)
- Coordinator 11,282 to 5,610; builder 8,332 to 5,519; verifier 8,134 to 6,165. Each fact has one home; parts needed only at a known moment load from `ROUTER.md` rows, and the router check fails if a row goes.

**Easier to adopt**
- `QUICKSTART.md` (new) is the way in. The README is a short entry page (about 1,260 words); its detail moved word for word to `docs/GUIDE.md`. Links, anchors and engine paths are tested.
- Tag examples use a placeholder and name the quick start's check.

**Evals**
- The load cuts were run blind on Sonnet runners with Opus judges: 177/180 before and after for 14 cases; two wordings the run caught are fixed (the fast tier is for a ticket that is not high-risk and is 150 lines or fewer).
- Six held-out cases written by a thread that never read the rules. They caught a pause reply that left the owner not knowing what was paused; it now lists each ticket and its paused sha.

Not run for this release: the new CI workflow, the CI triage, the report and the PR-size check on a live product repo or run; the ledger on a live state document; eval cases for `engine-setup` and `engine-handoff`.

## [v1.11.0] - 2026-12-12

Four ideas from pstack (Lauren Tan, Michael Denyer, MIT; `NOTICE.md`), merged into what the engine already had rather than added on top. The engine already pinned merges to the reviewed sha, so that idea was not needed.

- **Router** (`ROUTER.md`, new).
  - A brief's `Load:` line is now the role's core.
  - The builder, verifier and coordinator each have a table of leaves. A leaf is a file, or some sections of one, that loads only when a trigger the thread can see is true: `UI ticket: yes`, `Shared contract: yes`, a change outside the fence, `No red open` or the loop stopping, `Pause for handoff`, an owner command, an engine upgrade.
  - A leaf is one table row. A new feature, such as a live preview for developers, adds a row and its file, and nobody's core grows.
  - `PRINCIPLES.md` loads by section for the builder and verifier.
  - Two pieces of text moved so they can be leaves: the UI checks to `skills/pr-review-gate` section 2b, and engine upgrades to `skills/coordinator-playbook` section 11.
  - `roles/coordinator.md` points to the router for its triggered reads.
- **Router check** (`scripts/engine-router-check.sh`, new, read-only).
  - Every leaf must resolve to a real file and section.
  - `scripts/router-baseline.json` freezes every section each role loaded at v1.10.0 as `file::heading` units. The check fails when one of those headings is gone from its file, or when the role's core and leaves together no longer reach it. A heading removed or renamed on purpose is updated in the baseline, with the reason written here.
  - The brief-weight tests count a gate or `ENGINE.md` section as loaded when one of the role's leaves reaches it.
- **Delta review rounds** (`skills/pr-review-gate` step 5, `roles/verifier.md`, `review.full_rereview_lines`, default 150, now on the verifier brief).
  - Round 1 is a full review.
  - From round 2, the verifier runs the gate on the ticket's own change since its last reviewed sha, leaving out what a merge-in of the feature branch brought, plus every caller of anything that change touches.
  - Every command, every acceptance criterion driven live, and every earlier finding still run in full each round.
  - A round is full again when the change is over the line limit, touches a file that was not in the ticket's diff at the last reviewed sha, replaces an earlier round's approach, is a fresh builder's first round, or is the first round of a new verifier thread, and on every round of a high-risk ticket.
  - The builder message opens with `Full review` or `Delta from <sha>`.
- **What the diff breaks** (Gate 3, `skills/pr-review-gate` gate point 2).
  - A finding is about what the diff introduces, changes or newly reaches, and a red shows its failure.
  - A problem that was already on the feature branch goes on one `Seen, not this ticket's` line. It goes on the follow-up list only when it is in `review.high_risk_areas`; otherwise it stays in the summary.
  - A guess nobody can show is not raised. This targets follow-up growth: in the live run, review created 39 tickets.
  - The verifier loads the summary section also when the loop stops or reaches the round ceiling with a red still open.
- **Three fixes from moving the live run to v1.10.0.**
  - **Model tiers always resolve.** A repo set up at v1.0 still had every `models.tiers` id as an empty `""`, which replaced the engine's defaults with nothing. An empty id now means unset, so the default applies (Opus for strongest and coding, Sonnet fast, Haiku small, Opus design; never Fable unless a team sets it). The ready check refuses to check any ticket (exit 2, one line per tier) while a tier a role runs on has no model id for a platform in `models.platforms`.
  - **The planner adds `agent-ready`** as it folds a ticket whose check passes and whose blockers have merged; the coordinator adds it when a blocker merges or a blocked ticket's re-check passes. No ticket waits for a person to label it. The plan gate holds the first dispatch, not the label. The live run had tickets waiting for the owner to add the label.
  - **The owner's override.** The owner may review an `agent-blocked` ticket and add `agent-ready` by hand, to build it without the PO's missing material (never past a hard stop, a missing goal or acceptance criteria, or a missing engine part). The ready check answers `owner-ready` (exit 0, missing parts still listed) for as long as both labels are on; the coordinator notes it on the ticket and dispatches it, and the claim removes both labels in one update.
  - **The scope fence is checked by a script** (`scripts/engine-fence-check.sh`, new). A ticket may change only its `Scope fence` and a new optional `Outside fence allowed:` line, where the planner also puts a shared contract's files outside the fence. Any other changed file is red (`outside-fence`), with no exception for lint or clean-up tickets; a shared-changes row records an allowed change but never allows one. The builder runs it before every round and pastes its line as the Checklist note's new `Fence` line; the verifier runs it every round (gate point 10). Only paths in backticks count. The ready check blocks a fence with none, or one whose entry allows the whole repo. Three engine paths are always allowed and need no row: the ticket's shared-changes file, `.engine/feature-map/` and `.engine/verify/properties.ts`; a ticket that maintains the rest of the verify harness carries `.engine/verify/` on its allow line. A path written `!path` on the fence line is excluded, even inside a fenced folder; "not" or "never" in words on that line is bad input, because prose never changes a fence. In a glob `*` stays inside one folder and `**` spans folders. In the live run a lint clean-up changed 50 shared front-end files, other features' screens among them, and had to be reverted.
- **CI for the engine itself** (`.github/workflows/engine-self-test.yml`, self-hosted runner only).
  - It runs on pushes to main and on PRs from this repo's own branches. A PR from a fork never runs on the team's machine.
  - It runs the script tests with and without PyYAML, the router check, the brief weights, the scrub check, a check that `codex/AGENTS.md` is up to date, and the eval fixture at every tag.
  - It also runs the ui-check and verify-app tests, with pinned Playwright 1.63.0 and axe-core 4.14.1 installed outside the repo, plus system dependencies on Linux.
  - Until a self-hosted runner is registered, the jobs wait in the queue.
- **Evals** (`evals/`).
  - Eleven new cases. For the live-run fixes: the planner labelling at the fold, the owner's override (coordinator and builder), a lint ticket that spills out of its fence (verifier and builder). For the pstack ideas: a round-2 fix commit with three seeded bugs: one in the fix, one in a caller the fix left behind, and one the round-1 review missed. A round-3 delta round with that missed bug still in code the delta did not touch. A pre-existing bug next to a real one. A change outside the fence with a shared contract. UI checks. Pause for handoff.
  - The operator builds the seeded synthetic repo (`evals/fixtures/build-payroll.sh`). `evals/fixtures/SEEDED.md` is for judges only.
  - This release is also the first time the five cases from v1.2.0 and v1.5.0 have been run, and every case whose text this release changed was run again on the reviewed text (c02529c, then 6dcacd0, 1f3d03b, 75038cb, 75c943a and 7a02401 for the cases review rounds 3 to 7 touched, c84192b for the builder override case round 8 added, and 6e55f82 for the override case whose rubric round 12 tightened).
  - Results are in `evals/RESULTS.md`.

  | | v1.10.0 | v1.11.0 |
  |---|---|---|
  | Words loaded up front, builder | 9,234 | 8,399 (-9%) |
  | Words loaded up front, verifier | 8,872 | 8,199 (-8%) |
  | Words loaded up front, coordinator | 11,404 | 11,300 (-1%) |
  | Live-run fix cases (5 new + the shared-contract case), Opus runs, judged blind by Sonnet | 27/39 | 38/39 |
  | Live-run fix cases, Sonnet runs, judged blind by Opus | 27/39 | 38/39 |
  | Other changed cases (9, at c02529c), Opus | 51/54 | 53/54 |
  | Other changed cases, Sonnet | 51/54 | 50/54 (51/54 on a rerun of the one case that dropped) |
  | Seeded reds caught (S1 to S4, both models) | all | all, including the earlier rounds' miss in a real delta round |
  | Pre-existing bug raised as red | never | never |

Budgets: builder 8,400 and verifier 8,200 (both lowered), coordinator 11,300 (lowered). The auditor's budget rose from 6,400 to 6,700, because it loads all of `ENGINE.md` and the gates, which gained the router, diff and fence rules.

Not measured: how much the delta rounds save in a live run. The evals are single-step, and the size of each eval thread's context stayed flat, because the harness's own overhead is most of it. The next live run's `cost.tokens` will show the saving.

## [v1.10.0] - 2026-12-12

Faster runs and lighter threads. The live run behind v1.9 had quick tickets (a median of 46 minutes from first push to a clean review) but a slow run: a median of one ticket moving, nothing moving for 31% of the time, and 81 of 186 hours in stops of more than an hour. v1.9 made the slots count tickets; this release makes the coordinator keep them full and stay awake, and cuts what every thread reads before it starts.

- **Ledger** (`scripts/engine-ledger.sh`, new, read-only; a teammate's ledger idea). From the project's issues, the state document and the open PRs it prints `idle-slots` (a slot free while `agent-ready` tickets wait, with no accepted `Free slots:` reason), `over-slots`, `growth-over` (a milestone past `cut.growth_ask`; `--accept-growth <milestone>=<count>` once the owner has accepted that many, flagged again past it) and `stale-draft` (a draft into the feature branch older than `flow.stale_draft_hours`, default 24, not one under review; the owner decides), then one total line. A ticket counts as moving while it has threads and no open PR (or a CI-fix, merge-in or Continue builder is back on it), as the playbook's slot rule says; a page of issues with more to fetch is refused. Claimed tickets waiting for a slot, and adopted rows no thread has picked up, are named first; canceled and duplicate issues are in no count. It reads only the issues' status fields, never their descriptions: `--plan-gate` (the UTC time of the plan-gate yes, now recorded with its time in `DECISIONS.md`) marks every ticket created after it as added. Slots are checked by phase (none during a gate, only the milestone's own tickets at a checkpoint) and not at all during a rollover or a pause. The coordinator runs it with `--slots-only` on every heartbeat wake, on just the unclaimed `agent-ready` issues (a few lines of input), and in full once a day and at each checkpoint, and acts on each finding first; a `Free slots:` line explains empty slots only while its count is current; the total goes in the state document's new `**Ledger:**` header line (optional for `scripts/engine-state-check.sh`, so older documents still pass).
- **Heartbeat** (`flow.heartbeat_minutes`, default 30). The coordinator never ends a turn with a ticket moving, or a free slot and an `agent-ready` ticket, without one wake of its own pending (never more than one); a session that is rolling over or paused schedules none and cancels its own. With nothing able to move it schedules none and says why in the batched message. A platform that cannot wake it is named once at bootstrap.
- **Rollover by count** (`flow.rollover_after_merges`, default 25). A coordinator session hands over to a fresh one after that many merges (where it cannot start the new session itself, it asks in the next batched message and keeps working), besides the old triggers (`skills/engine-handoff` G). Every turn re-reads the whole session, so a long one costs more on every turn.
- **Load lists** (`ENGINE.md` section 6). Every brief, and the coordinator's role page, has one `Load:` line, and it is all the thread reads up front. `` `file#2,3,6` `` loads only those sections; the rest is read when a step points there. The rule for a step a platform cannot do moved from section 7 to section 6, so every thread still has it. `skills/builder-ticket` and `skills/pr-review-gate` no longer carry their own longer read lists (both also told threads to read the whole of `skills/codebase-mode`, about 3,000 words); a thread now loads only `Which mode` and its own mode's sections. `PRINCIPLES.md` stays with the coordinator, planner, builder, verifier and auditor. The coordinator reads handoff, board, findings-log, explain, intake and worktree skills only when triggered.
- **Brief weight** (`scripts/engine-brief-weight.sh`, new). Counts the words each role loads from its `Load:` line (`--repo` adds a product repo's `.engine/` files; `--max` fails over a limit). This repo's tests hold every role under a budget, so the lists cannot creep back. Before and after, engine files only (product `.engine/` files come on top of both):

  | Role | v1.9.0 | v1.10.0 |
  |---|---|---|
  | builder | about 11,300 | 9,234 (-18%) |
  | verifier | about 11,400 | 8,872 (-22%) |
  | QA regression | about 3,750 | 3,096 (-17%) |
  | formal verifier | about 3,800 | 2,405 (-37%) |

  The v1.9.0 figures add what the old brief, `ENGINE.md` section 6 (with `PRINCIPLES.md`) and the skills' own read lists named. The coordinator is not in the table: it had no exact list before, so there is nothing honest to compare. It now loads 11,404 words up front, `review-loop-runner` included (the old table left it out, though the coordinator runs it at every dispatch and merge); the handoff, board, explain, findings-log, intake and worktree skills are read only when triggered. Its bigger saving is the rollover count, since every turn of a long session re-reads all of it.
- **The designer runs on Opus by default** (`models.tiers.claude.design: claude-opus-5-5`, was Fable 5.2). A team that wants Fable for mockups sets it in its config. Setup copied the old default into every existing `.engine/config.yaml`, so an existing team changes that line to `claude-opus-5-5` (the upgrade step in `skills/coordinator-playbook` section 3 says so).

Not changed, on purpose: review depth already scales with risk (one verifier at medium effort; high effort, mutation checks, a swarm and the human lane only on high-risk or large tickets), and the designer is already off by default (`design.source: po`) and costs nothing when off. The review loop is unchanged: only a red earns a round, up to `review.round_cap`.

Not run for this release: eval cases for the changed skills (`coordinator-playbook`, `builder-ticket`, `pr-review-gate`, `engine-handoff`), and the ledger against a live Linear project.

## [v1.9.0] - 2026-12-12

Keep the plan from growing and keep the slots full. A read-only look at a live run (about 260 PRs over eight days) found single tickets were quick: a median of 46 minutes from first push to a clean review, CI about 11 minutes. The run was slow for three other reasons. It more than doubled its own plan (131 planned tickets, 181 added mid-run, many of them one review finding each, one control group each, or setup for a single proof). Most of the time only one ticket was moving, because the slot count counted threads, and waiting tickets held slots for days.

- **Slots count moving tickets** (`flow.max_parallel_tickets`, default 4, replacing `flow.max_parallel_threads`, where a builder and its verifier counted as two). A ticket holds a slot only while its threads work; one waiting on the owner, a PO, a blocker or CI holds none. Every free slot is filled at every wake, and an unexplained free slot is a process finding (`skills/coordinator-playbook` section 3). Old configs migrate: N threads read as N/2 tickets, at least 1. Setup copied `max_parallel_threads: 4` into every existing team's `.engine/config.yaml`, which now reads as 2 tickets: set `flow.max_parallel_tickets` there to get more.
- **Waiting tickets free their slot** (`flow.waiting_report_hours`, default 24). A ticket waiting on the owner, a PO, a blocker or CI pushes its work, posts its open findings, ends its threads and stays claimed with its counts in `In flight`; no ticket starts on its files meanwhile, except its own blocker or setup ticket. `Continue`, a resume after a handoff, and a restart after a wait all start a new pair with the counts carried over. The board shows a waiting ticket as waiting, not stalled, and one `Free slots:` line under `In flight` explains an empty slot (`scripts/engine-state-check.sh` accepts it). One that waits longer than a day comes to the owner with the coordinator's pick (wait, restart with a direction, cut, cancel).
- **Cutting rules** (`skills/idea-to-linear` section 2c, `cut.*`). One requirement is one ticket, split by size and never by place. A ticket fits in `cut.tasks_max` (5) tests-first tasks, an idea taken from a teammate's ticket loop. Every proof names what it runs on at the fold (`skills/ticket-fold` step 4b, and the Folded line), and setup a proof needs is a planned ticket before the plan gate, not discovered mid-run.
- **Findings stay with their ticket.** An amber outside the ticket's files goes on the milestone's `Follow-ups: <milestone>` list, not into a ticket of its own (`issues.labels.follow_up`). At the checkpoint the planner drops, folds or groups each line before anything becomes a new ticket (`skills/checkpoint-replan` step 5b).
- **Scope guard** (`skills/coordinator-playbook` section 4). Every ticket added after the plan gate has a parent, a milestone and an `Origin:` line. When a milestone grows past `cut.growth_ask` (a quarter) of its planned tickets, the owner decides before more go in; tickets its checkpoint needs are always created. A follow-up line the checkpoint drops waits for the owner's yes, like any unaccepted amber. Setup for one ticket's proof is capped at `cut.setup_overrun` (2) extra tickets; past that the owner gets the cost and a cheaper proof to pick.

Not run for this release: eval cases for the changed skills (`coordinator-playbook`, `review-loop-runner`, `idea-to-linear`, `checkpoint-replan`, `ticket-fold`), and a live run under the new slot rule.

## [v1.8.0] - 2026-12-11

Tickets an agent can finish, and mockups from the people who own the product. Every Linear issue now follows one standard that any worker can take with nothing else to read, whether a developer's session or an autonomous agent account. A script, not a paragraph, decides whether an issue is ready.

- **Issue standard** (`skills/issue-standard`, templates in `templates/linear/`). Every issue has a goal the agent works through to completion, acceptance criteria a verifier can check, a done check, priority, a milestone, and a `## Loop` run sheet: type, repo, scope fence, verify level, design level and hard stops. A UI change carries the PO's screenshot to match, the prototype with its version, a spec JSON and the end-to-end workflow. A bug carries steps, expected and actual, a reproduction Claude ran twice at a named commit, the failing test, and evals when the bug is in AI output. The six hard stops (secrets or a person's account, repo or CI settings, done by judgment alone, a second repo, an open product decision, a held migration turn) keep an issue away from autonomous agents.
- **Feature root issue.** A feature starts as one issue on the main board: goal, outcomes, spec. The kickoff may name it in place of a project. Setup then creates one project for it (the only project the engine ever creates) and links both ways. Every ticket the planner cuts takes the root as its parent, and the root moves to Done when the feature reaches main. A complete root is `root-ready`, never `agent-ready`: it is cut, never claimed.
- **Ready check** (`scripts/engine-ready-check.sh`, new, read-only). It reads an issue saved from Linear and prints `agent-ready` or `agent-blocked`, with each missing part, who supplies it (PO, engine or a person) and the fix. `--comment` writes the Linear comment that asks for the missing parts and tags the POs in `issues.po` (or the project lead, `--lead`); `--json` is for tools. The planner runs it at the fold (step 7a, and the Folded line names the result); the coordinator adds `agent-ready` only after the plan gate's yes and once the ticket's blockers have merged, and a ticket a run has claimed never gets it again (`--claimed`). The coordinator dispatches only `agent-ready` tickets, in Linear priority order, and dispatching claims the ticket. Adoption runs it read-only and lists the gaps in the gate.
- **Labels** (`issues.labels`, renameable): `agent-ready`, `agent-blocked`, `needs-po`, `needs-po-critical`, `po-followup`, `needs-dev`.
- **Questions never stall the work.** For a business question, the builder builds the best answer as if final, writes it in the ticket's `## Questions` section, tags the PO and labels `needs-po`. On high-risk areas or data that is hard to undo, the label is `needs-po-critical`, which holds the feature's merge into main until the PO answers. An engineering question takes the recommended solution, written on the ticket and in the proof comment (never in `DECISIONS.md`, which holds the owner's words). The verifier checks the reasoning (gate point 9b): a builder that waited instead of building is red. At each checkpoint, a PO's different answer becomes a linked follow-up issue labelled `po-followup`.
- **Proof comment** (`templates/linear/PROOF-COMMENT.md`). When the PR opens, the builder posts one row per acceptance criterion with its test, its live drive and the result, plus the decisions made, the assumptions waiting on the PO, and what was not done. After the merge the coordinator adds the `Merged` line (Gate 5, which used to be a separate comment).
- **Bug reproduction before ready.** A bug ticket without one gets a verifier in a new `Reproduce only` mode (`roles/verifier.md`, `templates/briefs/VERIFIER.md`) that claims nothing and fills `## Reproduction`. Bugs the engine finds itself (intake, QA, fuzz, property runs) are written to the standard by the planner and QA and never wait on a PO.
- **Mockups come from the POs** (`design.source: po`, the new default, replacing `design.mockups`). The engine checks each UI ticket's material and asks in Linear for what is missing; it never draws or guesses it. UI tickets no longer hold the plan gate: each starts when its own ready check passes. An HTML prototype still gets `ui-check.mjs`, and a red there goes back to the PO as a question. The designer role is optional (`design.source: designer`); `off` builds to the spec text. Old configs migrate: `mockups: false` becomes `source: off`, and `mockups: true` takes the new default.
- **A stopped review loop is `needs-dev`, not blocked** (`skills/review-loop-runner` step 5, `KICKOFF.md`). `Continue: <ticket> [<n> rounds]` raises the ceiling for a ticket that was still closing reds. On a stuck ticket, `Continue: <ticket>, <direction>` starts a fresh builder with that line in its brief. The board's "need you" list shows `needs-dev` and `needs-po-critical`.
- **Round ceiling 9** (`review.round_cap`, was 8). Still a guard, not a budget.
- The UI review drives the ticket's E2E workflow and checks the spec JSON's fields are on the screen. A failed step or a missing field is red.

Not run for this release: the eval cases for the changed skills (`adopt-project`, `builder-ticket`, `coordinator-playbook`, `pr-review-gate`), and a live run of the ready check against a real Linear workspace.

## [v1.7.0] - 2026-12-09

Fixes from the first scored live run: a project adopted mid-flight, about thirty tickets, read and scored without touching it. Each item below closes a failure that run showed.

- **The engine's mechanics win during a run** (`ENGINE.md` section 2). Draft PRs, PRs opened before review is clean, a second PR per ticket, CI on every round and other workflow lines in the repo's `CLAUDE.md` or `AGENTS.md`, the Linear project description or project instructions give way to the engine's rules for the run; each overridden line is quoted in `DECISIONS.md` under `Repo rules the engine overrides`. A line that asks for more care (more human review, the owner merging) is kept as an override. In the scored run, a repo rule to open drafts outlived adoption and most PRs opened as drafts, several running CI on more than one head.
- **Adoption** (`skills/adopt-project`) quotes every competing line with the rule that replaces it, places every ticket in a milestone, adds a checkpoint to every open milestone (a finished milestone whose checkpoint never ran gets it first), and asks at most 3 questions in the whole gate: everything with a safe default is a statement the owner can overrule.
- **No milestone, no dispatch** (Gate 1, `skills/ticket-fold` step 4a; `Intake:` tickets excepted). The Folded and Adopted lines name the milestone, and the coordinator checks it before dispatch. Without one, a ticket's checkpoint, QA and audit never come: in the scored run most tickets had none and QA never ran.
- **One ticket, one PR; one thread, one ticket.** Work that needs two PRs is two tickets; a builder that finds a second PR is needed stops and the planner splits it (`skills/review-loop-runner` section 3, `skills/builder-ticket`). A finished builder or verifier ends; the next ticket gets a new pair (`skills/coordinator-playbook` section 3).
- **The merge check reads the whole summary** (`scripts/engine-merge-check.sh`). New verdicts: `incomplete-summary` (exit 18) when ticket, rounds, findings.red, fresh_start or triage is missing or will not read (on an auto triage also every field the recheck reads), so a stub summary never merges; `triage-mismatch` (20) when the summary says auto but a human-lane trigger fires on it (always, high_risk, lines_over, shared_contract, rounds_over, red_found_in_loop, with the config's `trust.level: new` widening them, fresh_start, a contract change) or the PR changes or renames away a file in `review.human_review.paths` (CI, infrastructure, deploy; a team's list adds to the engine's, never replaces it); `human-lane` (19) when triage is human and no `--owner-yes <link>` is given. `--run` is now required, and the team config is read from beside it, so a run's tighter triage is never skipped; flags work in any order.
- **New config keys:** `review.human_review.always` (every PR to the owner, for a repo rule such as "the owner merges every PR") and `review.human_review.paths`.
- **State document check** (`scripts/engine-state-check.sh`, new): size cap (`flow.state_max_chars`, 12000, guidance lines not counted), every header line and section of the template, no prose or extra sections (rulings go to `DECISIONS.md`, history to Linear comments), no table cell over 200 characters, and nothing private (emails, machine paths, money amounts, id-number shapes, person mentions, and a denylist the coordinator writes fresh from the Linear project's members). The coordinator runs it before every merge (Gate 6). After triage a ticket's Workers and dispatch rows move to an `Engine threads` comment on the ticket (where the auditor finds thread links); after the merge its other rows go. The template gains `Skipped steps` and `Evals` tables for the two records that used to be free lines, and the active-coordinator line carries the session's start time. The scored run's document had grown past 250,000 characters with people's names and local paths in it.
- **Separate machines on a single device** (`ENGINE.md` section 3, `skills/engine-setup` step 3): where every thread runs on one device, each verifier runs as a separate OS user, or in a VM or container, with its own clone and no push access, recorded in `DECISIONS.md`; if none is possible, the owner decides before the first dispatch.
- **Rollover** (`skills/engine-handoff` section G, `HANDOFF.md`, `KICKOFF.md`): a long coordinator session hands over to a fresh one on the same platform without stopping the threads, instead of a home-made copy of itself.
- **One engine version at a time** (`skills/coordinator-playbook` section 3): `engine.version` changes only when nothing is in flight, recorded in `DECISIONS.md`.
- **Board fallback** (`skills/engine-setup` step 7): where the platform cannot publish a page, the board is the text form on `status`, and the three-link reply says so.
- Dispatch lines are written exactly as `scripts/engine-dispatch.sh` printed them.

Not run for this release: the eval cases for the changed skills. A dummy run checks the parts the live run never reached (pause and resume, a plan gate, a checkpoint with QA).

## [v1.6.1] - 2026-12-09

Fixes from a deeper review of v1.6.0, and figures that do not depend on agents' own clocks.

- **`--milestone` no longer drops tickets quietly**: tickets that name no milestone are listed under "Not in this milestone's figures", and the auditor places them from Linear (`skills/independent-audit` step 7).
- **Tokens are summed by the coordinator from the Workers table**, one row per thread the ticket ever had, so a builder or verifier replaced after a fresh start, a stall or a hand-off is neither lost nor counted twice. Each thread reports only its own count: a builder in its Checklist note (`Tokens so far`), a verifier, swarm verifier or formal verifier on its count line to the coordinator (`tokens so far`), re-verify included, and any short merge-in or CI-fix builder in its report line. Every thread started is its own Workers row, never reused, and a row keeps only the count on the thread's end line, named per role in `skills/coordinator-playbook` section 7 (a builder's PR report, a verifier's `summary handed over` line, a pause's `partial`). A thread that ends without one, by a stall or usage running out, is `unknown`, never its last earlier count; the coordinator keeps the `Tokens` cell and fills `cost.tokens` at triage. Where a platform does not show a thread its own count, `unknown` is the honest value and the run's cost comes from the owner's usage export.
- **`trust` is a run field** the coordinator fills from `trust.level` at triage, and `dispatched_at` is copied from the dispatch line's `At` cell, which is taken from the clock when the coordinator dispatches (with no shell, from the dispatch comment's creation time on the ticket; else `unknown`).
- **PR open-to-merge time from GitHub**, which no agent writes, beside the dispatch-to-merge time, split by auto and human lane. 
- **Figures by engine version and by trust level**, so an upgrade or a trust change is not read as a trend.
- **One escaped defect per fix PR** (one QA ticket), however many tickets it names; each named ticket is still marked as having let it through. Only a red escape inside driven acceptance criteria is a lane miss; an amber one there is a verifier miss that does not cap the grade; one outside them is a ticket gap.
- A value with a comparison in it (`human: rounds_over (6 > 4)`) is no longer mistaken for a template placeholder. Owner interventions show `–` where no ticket reported them, not 0. The intervention recheck edits the last machine block on the PR.
- Tests now pin the By-milestone rows column by column, the recovery of a field a later block makes readable, and the milestone filter's listing.

## [v1.6.0] - 2026-12-09

Numbers for every run, so the engine's value is measured instead of claimed.

- **Run fields in the summary's machine block** (`templates/briefs/REVIEW-SUMMARY.md`): `engine_version`, `milestone`, `dispatched_at`, `escaped_from`, `owner_interventions`, and `tokens` in the `cost` line. The coordinator fills the run fields when it writes `triage`; the verifier fills `tokens` for every thread the ticket used: the builder's new `Tokens so far` Checklist line (carried over after a fresh start) plus every verifier's count. A value nobody measured is `unknown`, never an estimate. A re-verify comment now copies the latest block whole, triage and run fields included, and updates `cost.tokens`.
- **Run report** (`scripts/engine-report.sh <owner/repo> <feature branch> [--milestone NAME] [--json]`, or `--from-dir DIR` for saved PRs): reads the last engine summary on every merged PR into the feature branch (same trust rule as the merge check) and prints per ticket, per milestone and for the run: rounds, reds, fresh-builder rate, human-lane rate, escaped defects (found where the fix merged, and traced back to the ticket they slipped past), tokens, wall time and owner interventions. Each average says how many tickets it covers. PRs with no summary (with their merge time), missing keys, values that will not parse and values left `unknown` are listed, never silently dropped. One bad value loses only that key, and a template `<placeholder>` in a later block never erases a filled value. Plain decimal numbers read the same with or without PyYAML.
- **Escaped defects are traced** (`skills/qa-findings-loop` step 5, `roles/qa-regression.md`): every QA ticket carries `Escaped from: [<ticket id | unknown>]`, and its fix PR copies the list into `escaped_from`. Tokens are counted one way everywhere: input + output + cache writes, cache reads left out.
- **The checkpoint audit starts from the numbers** (`skills/independent-audit` step 7, `roles/auditor.md`): the report for the milestone and the run, beside the last checkpoint's; each escaped defect judged a lane miss or a ticket gap; a rise in rounds, reds, fresh starts or escapes becomes a candidate for `skills/correct`; QA tickets not fixed yet are added from Linear; a merged PR with no summary is a gate 6 violation, and a missing run field a process finding against the coordinator.
- **State document** (`templates/briefs/STATE.md`): dispatch lines carry their time, and answered rows stay in "Waiting on the owner" with their ticket, so the run fields can be filled from it.
- The README and `skills/cost-usage-guard` now say the 40 to 60 percent cost figure is an estimate until a run measures it.

Not run for this release: the eval cases for the changed skills (`coordinator-playbook`, `pr-review-gate`, `review-loop-runner`). Phase 4 of the roadmap runs the first baseline; until then no skill change in the repo has an eval score.

Upgrading:
- Summaries written before v1.6.0 have no run fields. The report reads them anyway: the missing figures show as not covered, and `engine_version` as `unknown`.
- The "Waiting on the owner" table gains `Ticket` and `Answered` columns. Existing state documents can add them at the next edit.

## [v1.5.0] - 2026-12-08

The last gaps against the source material, and a review loop that runs as long as it makes progress.

- **No fixed number of review rounds** (`skills/review-loop-runner` 4b, 4c, 5). Rounds go on until no red is open, the ticket is stuck, or the ceiling. Stuck means: the same red open after two fix attempts brings in one fresh builder, and if that builder fails twice as well the ticket stops and goes to the owner. `review.round_cap` is now a ceiling against threads that never converge (default 8, was 3). `review.human_review.rounds_over` (default 4) replaces `rounds_at_cap`: a PR that took more rounds than that, or needed a fresh builder, goes to the human lane.
- **A fresh builder after two failed runs** (`models.roles.builder.escalate_after_failures`, default 2): the original brief and the verifier's last report, nothing of the old thread's reasoning. One per ticket. The verifier stays. The summary carries `fresh_start`, and the state document keeps the counts so a hand-off cannot reset them.
- **Escalation on evidence** (`skills/cost-usage-guard`, `scripts/engine-dispatch.sh --failed N`): that fresh builder moves to `escalate_tier` (default `strongest`) and one effort step up. Risk alone still never escalates a builder.
- **A check's failure message names the fix** (`skills/correct` step 4, Gate 10): what to do instead, with the allowed path, helper or type. A check that only says what is wrong is amber (`check-without-fix`). Greenfield dependency checks follow the same rule.
- **File size** (`skills/codebase-mode`, Gate 2f): `scripts/engine-file-size.sh <base>` lists files a ticket branch created over `codebase.max_file_lines` (default 600) or pushed past it; amber `god-file`, fixed by moving the new logic out. It always ends with one summary line for the Checklist note. A file that was already over is listed, never a finding, and never a reason to split it in brownfield.
- **Folder notes** (`codebase.folder_notes`): a `NOTES.md` of at most 12 lines per folder, only for rules no check can express. Builders read the notes in their fence first.
- **Usage doc first** for shared code (`skills/architect`): the page a caller would read (`USAGE.md`) is written with the types in round 0, and a doc example that does not run as written is red. Tickets carry `Doc first: yes`.
- **How much design a ticket deserves** (`skills/idea-to-linear` 2b): every ticket carries `Design: none | architect | arena | interrogate` with its reason, and `Prototype first: <question>` when running code can settle an open question before the plan gate.
- **Fuzz pass** (`skills/qa-findings-loop`, `verify.fuzz: checkpoint`): malformed and extreme input against every input boundary the milestone touched; verifiers do the short form on high-risk tickets that add a boundary.
- **Proofs, opt-in** (`skills/formal-check` section 8, `verify.formal_proofs: "off"`): a machine-checked proof (Lean 4 by default) for a small pure rule, approved per ticket at the plan gate, pinned, seen to fail on a planted variant, with no escape hatches. Needs `verify.formal` on.
- **Worktree cleanup** (`skills/worktree-cleanup`, `scripts/engine-worktree-audit.sh`): for runs on a developer machine or at the owner's request, a read-only audit; removal only of worktrees the owner names, never forced.

Upgrading:
- The round rule changes for every team. An overlay that sets `review.round_cap: 3` keeps a hard stop at round 3; delete the line (or raise it) by a normal PR to get the progress rule with the ceiling of 8. `review.human_review.rounds_at_cap` is no longer read: use `rounds_over`.
- The fresh builder and its escalation are on for every team, including overlays that carry their own `models.roles.builder` line (settings merge key by key). `escalate_after_failures: 0` turns both off; the loop then stops at two failed runs.
- The file-size, folder-note and fuzz rules are on by default; each has an off switch (`codebase.max_file_lines: 0`, `codebase.folder_notes: false`, `verify.fuzz: "off"`).
- Existing tickets without a `Design:` line are treated as `none` (or `architect` where they carry `Architect: yes`).

## [v1.4.0] - 2026-12-08

Greenfield or brownfield: one switch for how the engine treats code that already exists.

- `codebase.mode: greenfield | brownfield` (`skills/codebase-mode`). Engine setup picks it: a kickoff `Mode:` line wins, `Adopt` is brownfield, a repo with no app code yet is greenfield. A missing key means brownfield.
- **Greenfield**, the agent design contract (after Lauren Tan): the conventional path needs fewer decisions than a shortcut (an example and a generator per kind of thing); forbidden dependencies fail CI, each proved by a planted import; every durable value has one writer; features live in their own folders and plug in at registration points; exceptions are narrow, listed with the owner's yes, and reviewed as architecture changes (human lane). A contract ticket right after ticket 0 writes `.engine/CONTRACT.md` (template `templates/engine/CONTRACT.md`) and its checks, inside a command the repo's CI already runs.
- **Brownfield**, add, don't edit: new logic in new files; existing files touched only at the `hook:`, `change:` or `fix:` lines the scope fence lists; no refactor, rename or reformat; existing logic called, never copied. New red kinds `unneeded-existing-edit` and `forked-existing-logic`. The Checklist note and the PR summary list every existing file touched and why. No architecture tests, folder moves or new repo-wide rules; `correct` checks cover new code only.
- `codebase_base` in `run.yaml`: the sha that defines brownfield "existing code" (the run's start, or adoption); code the run itself added is new code for later tickets.
- `codebase.greenfield_paths`: new folders in a brownfield repo that follow the greenfield contract, reaching legacy code only through listed adapters. An owner-approved `rewrite` adds its area here.
- The verifier's gate gains point 11 (codebase mode); the summary's machine block gains `codebase: { mode, existing_files_touched, contract_changed }`; a contract change or exception always goes to the human lane. Brownfield findings on PRs built before adoption go to the adoption gate, not to a builder.

Upgrading: nothing to do for an existing repo; it stays brownfield. To build a repo to the contract, set `codebase.mode: greenfield` by PR and let the planner add a contract ticket first.

## [v1.3.0] - 2026-12-08

Better mockups, and the same checks on mockups and on the built screens.

- `skills/design-step/craft.md`: the quality floor for task screens (tables, forms, queues, settings), the states every screen shows, a worst-case data catalog (long names, the longest label in every language, counts of 0, 1 and thousands, money and dates per locale), a list of generic AI-look habits to refuse, and a scored self-critique on Nielsen's ten heuristics with at most two fix passes. Ideas rewritten from Impeccable (Apache-2.0) and Emil Kowalski's `break-ui` and `learn-taste` (MIT); credited in the file.
- `templates/engine/verify/ui-check.mjs`: one command per page that runs axe-core (WCAG 2.2 A and AA), a sideways-scroll check at each width, a keyboard walk (every visible control reached, focus visible at each stop) and, optionally, the pinned Impeccable detector with tracking off (amber only); it takes the screenshots in the same render. JSON lines, exit 1 on any red. Designers run it on prototypes, builders, verifiers and QA on the running app; any red is a red finding (Gate 9).
- Prototypes open every state and language from the URL (`?lang=..&state=..`), including a `worst` state.
- Product direction lives in the team overlay: `.engine/design/DESIGN.md` (users, surfaces, look, words, accepted exceptions, learned rules), filled by engine setup and approved at the first plan gate.
- Owner design corrections become learned rules or checks, never invented ones (`skills/design-step`, Learn from corrections).
- New settings: `design.direction`, `design.critique`, `design.worst_case`, `ui.detector`, `ui.detector_version`, `ui.ignore`; `ui.checks` adds `axe` and `reflow`.
- Agents clicking through a page prefer a command-line browser (`playwright-cli`, `verify-app browser`) to a browser MCP server, for context size.
- Worker naming: every worker thread, chat or task title starts with the run tag (`feature.tag` in `run.yaml`), as `[<tag>] <Role> <ticket>`, and the state document gains a Workers table with links. Codex cloud tasks cannot join or be moved into a desktop project; KICKOFF and HANDOFF say how to find them.
- Not adopted: the Taste skill (built for marketing websites) and the full Impeccable install (tracking on by default; its hooks download a binary and run outside approval).

## [v1.2.0] - 2026-12-08

The technique pack. Skills load only when a ticket needs them.

- `PRINCIPLES.md`: 24 named rules (set and names from pstack, MIT), read by every thread; agents and verifiers name the rule a decision rests on.
- New skills: `architect`, `arena`, `interrogate`, `rewrite` (opt-in), `understand-code`, `explain`, `writing-standard`, `type-rules`, `skill-evals`, `prose-prune`, `bug-intake` (opt-in, `intake.enabled`).
- `performance-check`: cheapest-first order, trace-first with queryable traces, hill-climbing, seven questions before trusting a number.
- `port-ticket`: characterization tests and visual parity.
- Tickets carry a runnable done check and proof boxes (unit, live, perf) and an `Architect` flag; builders restate the goal first and read unfamiliar code with `understand-code`; PR bodies follow the writing standard.
- Checkpoints add a gardening pass; the auditor mines thread transcripts for repeated corrections.
- Coordinator catch-up format; owner commands `Interrogate:` and `Teach:`.
- `models.effort_level: lean | normal | max` moves every effort together (never lowers a verifier or formal verifier that is high-risk or was raised (over 400 lines, red found)).
- A step a platform cannot do is skipped with one line, never silently replaced (`ENGINE.md` section 7).
- Comments cannot vouch for code: a why or trap comment names a test that proves it or a link to the ruling, else it is deleted; the verifier judges the code, not the comment (`skills/comment-pass`, Gate 3 comment rule, verifier brief).
- `evals/` with the first cases, each from a real failure.

## [v1.1.0] - 2026-12-08

The verification layer: proof from the running app before anyone reads a PR.

- The reviewer role is now the **verifier**, under the proof rule: behaviour claims stand only on evidence from the running app at the reviewed head, which the verifier produces itself. Old configs and dispatch calls that say `reviewer` still work and are mapped to `verifier`.
- **Verify harness** (`skills/verify-harness`, ticket 0): the control CLI `templates/engine/verify/verify-app.mjs` (up, doctor, browser, read-only api, trace, reset, down; one JSON line per command; parallel runs on their own port and data), a seven-capability adapter contract for non-web apps, and a nine-step setup check.
- **Feature map** (`templates/engine/feature-map/`, example in `examples/feature-map/`): one file per user feature, in four sections, kept true by builders.
- **Verification levels** V0 to V3 per ticket (`skills/verify-ticket`): repro twice before a fix, verify an existing fix instead of writing a competing one, evidence block in the Checklist note and the summary.
- **Formal checks** opt-in (`skills/formal-check`, `roles/formal-verifier.md`): the question picks the tool (TLA+ default, statechart, property tests), a planted bug must be caught, model and code change in the same commit.
- **UI property runs** with Bombadil at checkpoints (`skills/qa-findings-loop` section Properties).
- **Correct the repo** (`skills/correct`, Gate 10): a mistake class seen twice becomes the strongest automatic check that catches it, proved on the past mistake, recorded in the rule table in `.engine/RULES.md`. Prose lessons are the last rung.
- **Root-cause and comment rules** (Gate 3, `skills/comment-pass`), **blast radius** for shared contracts (`skills/blast-radius`), static checks first (`ci.commands.static`).
- Gates 2, 3 and 6 extended; new Gates 9 (Verification) and 10 (Correct the repo).
- **Trust level** per repo (`trust.level`): `new` widens the human lane until the auditor recommends `proven`; the auditor samples merged auto-lane PRs (`verify.sampling`).
- Optional verifier swarm for high-risk tickets (`verify.verifiers: swarm`).
- `scripts/engine-merge-check.sh`: one typed merge verdict (ready, head-moved, not-verified, conflicts, changes-requested, failing-checks, pending-checks).
- Per-stage cost guide in `skills/cost-usage-guard`; `cost` and `verify` keys in the summary's machine block.
- **Default models per role** ship in `templates/engine/config.yaml` for Claude and Codex: Opus 5.5 / `gpt-6.2-astra` for coordinator, planner and auditor; Opus 5.5 / `gpt-6.2-sol` for builders and verifiers; Fable 5.2 for the designer only; Sonnet 5.5 / `gpt-6.2-sol` for QA and small low-risk builds; Haiku 5.5 / `gpt-6-luna` for clerical work. Builders no longer escalate on high-risk tickets. With `models.platforms: [claude, codex]`, verifiers run on the other family from the builder. The dispatch line now names the platform.
- **Adopt reuses existing mockups**: the inventory finds mockups on tickets, in Linear and in the repo; no designer starts before the adoption gate's yes, and design runs only for UI tickets with none. Normal runs skip tickets that already have a mockup too.

### Upgrading a repo set up on v1.0
- `models.roles.reviewer` in `.engine/config.yaml` or `run.yaml` is read as `verifier`; rename it when convenient.
- v1.0 overlays copied the whole default config, so they keep v1.0's routing: `builder.high_risk_tier: strongest` (builders escalate on high-risk tickets) and the verifier's `red-found` trigger. To follow v1.1, delete those two entries by a normal PR. Delete the `models.tiers` block too (an empty id there overrides the new default with nothing), unless you want to keep the ids setup chose.
- Add `.engine/verify/` with ticket 0 (`skills/verify-harness`) before the next behaviour ticket.

## [v1.0.0] - 2026-12-08

First generic release.

- One kickoff message starts a run; no paste step. Bootstrap thread checks connectors and workflows (read-only), writes the run files, the Linear state document and the board.
- Roles: coordinator, planner, designer, builder, verifier, auditor, QA regression, and project specialists from a template.
- Design step: HTML prototypes and screenshots per screen or flow, with a Prototype vs actual section on every UI ticket, approved at the plan gate.
- Review loop: builder and verifier in separate threads on separate machines; rounds on a pushed ticket branch with no PR; one ready PR with a fixed review summary when no red is open; one CI run per PR.
- Severities: red blocks and is the only thing that earns a round; amber is fixed in the loop or followed up; blue is not raised. Round cap 3.
- Triage: auto lane or human lane by configurable triggers; only the coordinator merges, pinned to the reviewed sha, into the feature branch only.
- Model routing by tier and effort per role, printed as a checkable dispatch line (`scripts/engine-dispatch.sh`).
- Testing: tests with every behaviour, Playwright and viewport screenshots on UI tickets, full suite and mockup comparison at every checkpoint.
- Checkpoints close only after an independent audit at the pass grade.
- Handoff to another Claude account, Codex or ChatGPT with `Pause for handoff` and `Resume: <link>`.
- Team overlay in `.engine/` (shared settings, rules, roles, one file per lesson) and per-run files on the feature branch only, so several developers can run features in one repo.
- Adopt a project already under way: import tickets, milestones, rules and open PRs without re-planning, one adoption gate.
- Verifiers park while waiting and are woken by the builder's next push, never polling; fixes every branch needs are merged in at each builder's next push.
- One active coordinator at a time, recorded in the state document; switch with Pause and Resume.
- Live board page reading Linear through the viewer's connector.
- `scripts/scrub-check.sh` keeps project-specific details out of the engine.
