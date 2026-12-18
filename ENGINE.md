# ENGINE.md

gwstack attaches to a repo, asks five questions once, plans the feature, and uses a scripted queue to schedule independent work. The builder writes tests. A fresh reviewer checks the final commit. Every agent reads this file and its own skill. Nothing else up front.

## 1. Files in the product repo

Setup writes these once. Agents read them. `status.json` is the exception: see below.

| File | What it holds | Who writes it |
|---|---|---|
| `.engine/config.yaml` | The five answers, the flow, models, limits, commands | setup |
| `.engine/lead.md` | The owner's ten-line brief to the lead: what Done means, where to commit, when to ping. Wins over the skills, never over section 5 | setup, then the owner |
| `.engine/project.md` | One page: the goal, the codebase map, the commands, the house rules | setup |
| `.engine/departments.yaml` | The departments, the folders each owns, its Linear label | setup (the planner proposes, the owner confirms) |
| `.engine/plan.md` | The plan, only when the run has no Linear project | planner |
| `.engine/queue.json` | Local snapshot of Linear parts, dependencies and paths for the queue. Keep it out of Git. | lead during sync |
| `.engine/status.json` | Live run state for the dashboard | every agent its own row; the coordinator tickets and run state |
| `.engine/golden/` | The owner's sample files, the seeds each needs, and what each must end as | setup, with the owner |

**Every agent shows on the dashboard.** Each agent, from whatever worktree it runs in, records itself when it starts and when it ends, and when it starts waiting:

```
python3 <engine>/scripts/bstack.py status agent <id> --role <planner|coordinator|owner|qa> --department <name> --ticket <id> --state working --note "<what you are doing, a few words>"
python3 <engine>/scripts/bstack.py status agent <id> --role <role> --state done      # or failed, waiting
```

`<id>` is short and stable (`planner`, `qa-1`, `web-1`, `fix-1`). Setup records itself as `coordinator`, the fast lane as `owner`, a reality-check walk or bug hunt as `qa`. A long task (more than about an hour) repeats the `working` line when it moves to its next step, or the dashboard shows it offline. Only the coordinator writes tickets and `run.state`. The dashboard merges the file from every worktree.

With Linear, Linear is the plan and the agents' context: a tree of milestones, feature issues and their department sub-issues, with order (blocking relations), department (label) and status. Without it, `.engine/plan.md` holds the same fields.

## 2. Roles

| Role | Runs | Default model (lite / full) |
|---|---|---|
| planner | Spec, interaction design and ticket planning | Fable 5.2 or `gpt-6.3-astra` (both modes) |
| coordinator | Scope, conflicts and escalation when a work session needs a decision | Sonnet 5.5 / Opus 5.5 |
| department owner | Build and test each assigned slice together | Sonnet 5.5 / Opus 5.5 |
| QA | Independent checks during development and a fresh final review | Opus 5.5 / Fable 5.2 or `gpt-6.3-astra` for Codex |

Project role dispatch uses `.engine/config.yaml` and `python3 scripts/gwstack.py dispatch <role>`. The Codex chat skill and local runner share bundle action defaults from `templates/engine/config.yaml`, including on older projects. Planning, mock design, ticketing and independent review request Astra High. Ship and sweep request Sol High. Focused fixes use Sol Medium. Preserve explicit owner choices. A requested tier does not change the selected desktop model.

## 3. The run

1. **Setup** (`skills/gwstack-setup`): five questions, the departments, the `.engine/` files. About 10 minutes.
2. **Plan** (`skills/gwstack-plan`): milestone 0 is the walking skeleton, then tickets for real work only (a user-visible change, a contract, a bug), each with one department. No cap on how many.
3. **Owner's yes on the plan**: one message with the departments, the milestones and the ticket list. This is the only gate before the build.
4. **Build** (`skills/gwstack-run`): the skeleton first and alone. Then run `scripts/gwstack.py queue` as in `skills/gwstack-run` section 2. The selected departments work in parallel, each in its own reused worktree (`scripts/gwstack.py worktree ensure`). The flow is set in `config.yaml`:
   - **sprint** (default, `skills/gwstack-sprint`): the owner tests and sends feedback, the lead fans it out to the departments at once, departments commit small changes straight to the feature branch, QA keeps the branch green and reverts what breaks, Linear is synced in batches, and QA reviews each milestone's whole diff once. Everything stays on the feature branch.
   - **strict** (`skills/gwstack-build`, `skills/gwstack-qa`): a PR per change, reviewed by QA once, merged by the coordinator. Sprint runs use it too for changes to `strict_paths` and other high-risk code.
5. **Golden acceptance**: every file in `.engine/golden/golden.yaml` goes through the whole path in the real UI (for the PDF import: upload, check, accept, saved row) with its seeds created. Milestone 0 is not done, and the run is not done, until all of them pass.
6. **Bug hunt** at each milestone's end and before Done: QA drives every path, state and viewport through the running app with Playwright, writes each bug as a failing e2e test, the departments fix them, and QA hunts again, up to `limits.hunt_passes` (3) per milestone.
7. **Extras** (`skills/gwstack-extras`): a second QA reviewer on high-risk tickets, blast radius on shared contracts, and costlier layers only when the owner switches them on.
8. **Done**: every ticket merged, every golden file passing, and the end-to-end suite green on the feature branch. The coordinator tells the owner the feature branch is ready. Promoting it to main is the owner's call, outside gwstack.

**The fast lane** (`skills/gwstack-fix`): in the sprint flow, the owner's feedback goes to the lead and is fanned out at once (`skills/gwstack-sprint`). In the strict flow, or with no lead running, when the owner points at one small problem (a glitch, a dead end, a missing fixture), one builder reproduces it with a failing test, fixes it and proves the result. A fresh QA reviewer checks the change before the normal merge gate. No planning ticket is needed.

## 4. Limits that make the run end

- **Small commits** (sprint): one complete change per commit, at most `limits.commit_lines` (150) changed non-test lines (`scripts/gwstack.py commit-size`).
- **Small PRs, many of them** (strict): a PR aims at `limits.pr_lines` (300) changed non-test lines and never passes `limits.pr_max_lines` (600). The department owner splits its own ticket into a run of small PRs, each merged before the next, without new tickets or a re-plan. Small PRs are what make one review round enough.
- **No process tickets**: a ticket is a user-visible change, a contract, a bug or the harness. Never a follow-up, a proof chase, a checkpoint or an audit.
- **Review rounds**: at most `limits.review_rounds` (4 by default; this run uses 3). 🔴 blockers and 🟡 required fixes hold a change; 🔵 follow-ups are listed in the PR summary and become follow-up items. A ticket still holding 🔴 or 🟡 after the last round is parked for the owner with a one-line reason, never merged.
- **Bug hunts**: at most `limits.hunt_passes` (3) per milestone; what is left after the last pass goes to the owner as one list.
- **Follow-ups**: a finding that does not block the ticket goes into one list, `Follow-ups`, never a new ticket. It becomes a ticket only if it breaks the end-to-end suite or the owner asks.
- **Stalls and spend**: no merge for `limits.stall_hours` (2), or agent time for the day past `limits.daily_agent_hours` (counted from `status.json`), stops dispatch. The coordinator messages the owner what ran, what merged and what is stuck.
- **Same mistake twice**: a fix that fails the same check twice means the premise is wrong. The owner writes the premise down, tests it, then fixes. A third failure parks the ticket.
- **Repeated causes across tickets**: use `skills/correct` when two distinct tickets demonstrate the same cause. Turn it into the strongest practical project check, prove it catches the original failures and keep running it on future full ships. One incident seen on four viewports counts once. Diagnostic sweeps only propose candidates.

## 5. Safety floor (nothing loosens it)

- The owner's own yes, each time, before: a merge into main or any protected branch, a deploy, a production config change, deleting branches, repos, worktrees, Linear items, data or cloud resources, spending past the budget, or sending anything outside the project. The yes on the plan covers commits and merges into the feature branch only.
- A yes relayed by another agent is not a yes.
- No real customer or personal data in tickets, fixtures, logs, PRs or memory. Synthetic data only.
- A builder never approves its own PR. Before inviting the owner to test, require a fresh, independent read-only review of the exact feature head. Pass the goal, contract, branch and SHA. Keep the builder conversation out of the review. A new head invalidates the verdict. QA never pushes to a ticket branch; in the sprint flow its only pushes are reverts on the feature branch.
- At most one human reviews any change. Low-risk changes merge with none; risky ones with one (`skills/ship` section 2b). Use the external delivery gate in `docs/delivery.md` for feature merges. Hold without independent proof and delegated permission.
- In the strict flow only the coordinator merges, and only into the feature branch. In the sprint flow departments push straight to the feature branch. Nothing reaches the base branch without the owner's yes.

## 6. How every agent works

- **Read once.** `.engine/project.md`, your department's entry in `.engine/departments.yaml`, your skill, and your slice of the plan. Then the code. Do not reread engine files mid-run.
- **Your slice of the plan, not the whole plan.** With Linear the plan is a tree: project, milestone, feature issue, one sub-issue per department part, bugs and feedback as sub-issues of their feature (`skills/gwstack-plan` section 3). Load your issue, its parent feature, your siblings' titles and states, and your blockers with their last comment (what landed). Not the project's other milestones, not the whole spec.
- **Smallest change that meets the acceptance criteria.** No new layers, no speculative options.
- **Prove it on the real thing.** Drive the change in the running app through `.engine/verify/` (`skills/verify-harness`), or run the test that exercises it. "It compiles" is not proof.
- **Fix the root cause.** Trace a failure to where it first went wrong and fix it there. A guard is a fix only when the state it handles is legitimate.
- **Block only on what you can show.** A failing command, a failing test, or a step-by-step run that gives the wrong result. A worry with no failing run is a follow-up, not a block.
- **Report in two lines** to the coordinator: the outcome and the head sha, then what it unblocks or what is open.
- **Sign what you post.** Agents post with the owner's GitHub and Linear accounts, so every PR body, PR or issue comment, review and Linear comment an agent writes ends with a line `---` and then `_Generated with [Claude Code](https://claude.ai/code)_` (or `Generated with Codex` for Codex). Readers must never mistake an agent's post for the owner's own words.
- **Unavailable steps** go into the report. Missing required evidence or a missing reviewer blocks readiness. Continue other independent work.
- The product repo's own `CLAUDE.md`, `AGENTS.md` and contributing rules decide code style and commands. They win over this file there, and never over section 5.

## 7. Headless runs (the runner on a Mac mini)
`runner/gwstack_runner.py` fires the same spells with the Claude Agent SDK, with `GWSTACK_HEADLESS=1` set (and `GWSTACK_LINEAR=off` when it has no Linear key). Headless, nobody answers questions: take your recommended answer, write the question and the answer into the report, and go on. Section 5 still holds; the runner also denies pushes to protected branches, merges, branch deletes and deploys in code.

The runner starts work only for the current phase. `GWSTACK_PHASE=ship` means one build pass. Reconcile Git, refresh the queue, build, test and report. Use `progress` for unfinished work and `done` for a finished build pass. `GWSTACK_PHASE=sweep` means one full sweep including golden, e2e, polish and any pipeline eval. File findings locally and report even when checks fail. Let Python choose fixes and retries. End the session without waiting, launching another phase or pinging the owner. A separate read-only SDK query reviews the pinned diff after a clean sweep. The runner alone can announce readiness.

Before a headless spell ends, it writes `.engine/report.json` (not committed), which the runner posts to Linear or the PR and uses to decide what runs next:

```
{"spell": "ship", "outcome": "done | progress | blocked | needs_owner",
 "summary": "<three lines for the owner>", "branch": "<feature branch>", "head": "<sha>",
 "golden": {"pass": 6, "total": 6},
 "pipeline_eval": {"passed": true, "summary": "6/6 known-answer files, 25/25 smoke, field accuracy 100%"},
 "e2e_passed": true, "sweep_clean": true, "open_bugs": 0, "needs_owner": "<the decision or yes needed, or empty>",
 "questions": [{"q": "<what you would have asked>", "a": "<the answer you took>"}]}
```

Use the actual spell name, full commit SHA and branch. For a sweep, count every `files` and `checks` entry once. Report explicit booleans and the number of unresolved bugs including polish. Omit `pipeline_eval` only when the project has none. The runner validates the current checkout, contract totals and queue before accepting the reported results. It sends only the short finding and revision into a repair pass.
