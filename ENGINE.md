# ENGINE.md

The entry file. Every session that works for the engine (coordinator, bootstrap, planner, designer, builder, verifier, auditor, QA, specialist) reads what its `Load:` line names and nothing else up front: the line is in its brief (the coordinator's is on `roles/coordinator.md`). Most threads load only sections 2, 3 and 6 of this file (section 6, Load lists).

## 1. Where things live

| Thing | Home |
|---|---|
| The engine (this repo) | Pinned tag, read-only. Teams never commit here. |
| Team defaults | `<product repo>/.engine/config.yaml`, `RULES.md`, `roles/`, `lessons/` (changed only by normal PRs) |
| One run (one feature) | `<product repo>/.engine/runs/<feature-slug>/run.yaml` and `DECISIONS.md`, on that feature branch only |
| Live state of a run | The Linear project document named `Engine state: <feature-slug>` (template: `templates/briefs/STATE.md`) |
| Plan, order, ticket text, status | Linear. Linear is required on every platform. |
| Work in progress | The ticket branch, handed off at each review-round boundary, no ready PR |
| Review outcome | The PR summary comment (`templates/briefs/REVIEW-SUMMARY.md`) |
| The engine note for a Claude project | Project memory, one page, written by the bootstrap thread |
| What a thread loads, and when | Its brief's `Load:` line (the core), and its leaves in `ROUTER.md` |


## 2. Precedence

If two sources disagree: Linear and the repo win over chat, memory and the state document. The spec wins over everything about product behaviour.

For rules, highest first:

1. The owner's own words (a message they typed, or a card they tapped).
2. The run's `DECISIONS.md`.
3. The run's `run.yaml`.
4. The team's `RULES.md`, then `config.yaml`.
5. This repo.

The product repo's own `CLAUDE.md`, `AGENTS.md` and contributing rules govern how its code is written (style, structure, commands) and win over this repo on those points. Nothing in them loosens the safety floor below.

**How work moves is the engine's, during a run.** On the mechanics (PR state: a draft at most until its review is clean, never left one; when a PR opens; the review venue; CI timing; one PR per ticket; which thread does what; how many tickets move at once) the engine's rules win over the repo's instructions, the Linear project description, ticket text and any Claude or Codex project instructions: two workflows at once is how PRs end up as drafts nobody marks ready. A line that asks for more care (more human review, a stricter gate, the owner merging everything) is not a mechanic: it tightens the run and is kept, as a `run.yaml` override where a config key can say it ("the owner merges every PR" is `review: { human_review: { always: true } }`), otherwise in `.engine/RULES.md`. A slot cap is not more care: the owner's own goes in `run.yaml`, its reason in `DECISIONS.md`, and is obeyed; one in other prose goes to the owner, unobeyed meanwhile. The bootstrap (or the adoption gate) quotes each line it overrides and records it in `DECISIONS.md` under `Repo rules the engine overrides`; a thread that meets an unrecorded one follows the engine and tells the coordinator, who records it and tells the owner. The engine never edits a project's instructions; it adds only its own memory note and the `.engine/` folder.

Defaults for every setting are in `templates/engine/config.yaml`. A missing key means the default.

**Local integration is a per-run opt-in for newly designated tickets.** When the pinned target
contains an owner-approved `local_integration` block and the brief says `Publication: local integration`,
`skills/local-integration` governs the base, commit handoff, review venue and final publication.
Existing and in-flight PRs keep their original workflow. The safety floor applies to both.

## 3. Safety floor (no overlay can loosen it; any overlay may tighten it)

- The owner's own yes, per action, before: a merge into main, release or any protected branch; any deploy; production config; deleting branches (other than ticket branches), repositories, Linear items, data or cloud resources (file changes committed through the run's normal flow, such as closing the run, are not deletes); spend beyond the budget line; anything sent outside the project.
- No real customer or personal data in tickets, logs, URLs, fixtures, PR text, memory or the state document. Synthetic data by default; real-data steps are `needs owner` tickets.
- Builder and verifier are always separate threads on separate machines. A verifier never edits the branch. A builder never reviews its own work. Where the harness can run threads on one device only (a desktop app with no cloud tasks), each verifier runs as a separate OS user, or in a VM or container, with its own clone and no push access to the ticket branch; the bootstrap records which in `DECISIONS.md` (`Single device: verifier runs as <how>`). If neither is possible, that is a `needs owner` decision before the first dispatch, never a silent same-user run.
- One builder or verifier thread serves one ticket. A new ticket gets a new builder and a new verifier.
- Only the coordinator merges. Threads never merge.
- A relayed or inferred yes is not a yes. The standing yes for a run is the owner's kickoff message, quoted in `DECISIONS.md`.

## 4. The run, end to end

1. **Kickoff** (`KICKOFF.md`): the owner's one message names the spec, the Linear project, the feature branch, and grants the standing yes.
2. **Bootstrap** (`skills/engine-setup`): connector check, read-only workflow check, the codebase mode (`skills/codebase-mode`: greenfield or brownfield), `run.yaml`, `DECISIONS.md`, the Linear state document, the board, the engine note in project memory. The coordinator replies once with three links.
3. **Plan** (`skills/idea-to-linear`, `skills/ticket-fold`): the planner cuts and folds. A project already under way is adopted instead (`skills/adopt-project`): nothing re-cut, one adoption gate.
4. **Mockups** (`skills/design-step`): the product owners supply them for UI tickets (`design.source: po`, the default) and the engine asks in Linear for what is missing; a designer thread draws them only under `design.source: designer`. Every ticket is written to the issue standard and gets `agent-ready` or `agent-blocked` from the ready check (`skills/issue-standard`, `scripts/engine-ready-check.sh`). Questions never stall the work: business ones are built on the best answer and tagged for the PO, engineering ones take the recommended solution and are written down.
5. **Plan gate** (`flow.plan_gate`): the owner approves the tickets (and designer mockups) once. UI tickets waiting on the PO start when their ready check passes.
6. **Build and verify** (`skills/review-loop-runner`, `skills/builder-ticket`, `skills/pr-review-gate`, `skills/verify-ticket`): one builder thread and one verifier thread per ticket; both drive the running app through the repo's harness (`skills/verify-harness`, built by ticket 0). A mistake class seen twice becomes a check (`skills/correct`).
7. **Triage and merge** (`skills/review-loop-runner` section Triage): the coordinator merges the auto lane; the human lane waits for the owner.
8. **Checkpoint** per milestone (`skills/qa-findings-loop`, `skills/checkpoint-replan`, `skills/independent-audit`).
9. **Release stages** when the spec reaches them: `security-privacy-review`, `performance-check`, `eval-regression-runner`, `release-readiness`, `production-cutover`.
10. **Handoff** any time (`skills/engine-handoff`, `HANDOFF.md`).

## 5. Which role, which skill, which model

The coordinator picks the model and effort for every thread with `scripts/engine-dispatch.sh` (rules in `skills/cost-usage-guard`). Threads confirm their dispatch line's model and effort first, switching if they differ.

Each role's exact load list is the `Load:` line of its brief (section 6); the last column names where that line is, and what the thread reads beside it.

| Role | Page | Skills it runs (read when a step runs them) | Loads up front: the `Load:` line in |
|---|---|---|---|
| coordinator | `roles/coordinator.md` | coordinator-playbook, engine-board, cost-usage-guard, engine-handoff, explain, writing-standard, bug-intake (opt-in), worktree-cleanup (developer-machine runs only) | the `Load:` line on `roles/coordinator.md`, then run.yaml, DECISIONS.md and the state document |
| bootstrap | `roles/coordinator.md` (section Bootstrap) | engine-setup, project-profiles | `templates/briefs/BOOTSTRAP.md` |
| planner | `roles/planner.md` | idea-to-linear or adopt-project, issue-standard, codebase-mode, ticket-fold, checkpoint-replan, port-ticket (plan part), arena, rewrite (plan) | `templates/briefs/PLANNER.md`, the spec, the skill its task names |
| designer (only with `design.source: designer`) | `roles/designer.md` | design-step | `templates/briefs/DESIGNER.md`, the spec section, the direction file (`design.direction`) |
| builder | `roles/builder.md` | builder-ticket, codebase-mode, verify-ticket, comment-pass, blast-radius, understand-code, explain, architect, type-rules, writing-standard, verify-harness (ticket 0 and upkeep), correct (correct tickets), port-ticket (build part), rewrite (opt-in), performance-check (perf tickets) | `templates/briefs/BUILDER.md`, the ticket, the feature map files it touches, `.engine/CONTRACT.md` (greenfield) |
| verifier | `roles/verifier.md` | pr-review-gate, codebase-mode, verify-ticket, interrogate (swarm) | `templates/briefs/VERIFIER.md`, the ticket, the feature map files it touches, `.engine/CONTRACT.md` (greenfield) |
| formal-verifier | `roles/formal-verifier.md` | formal-check | `templates/briefs/FORMAL-VERIFIER.md`, the ticket, the code files the model covers |
| auditor | `roles/auditor.md` | independent-audit | `templates/briefs/AUDITOR.md`, `.engine/RULES.md`, `.engine/CONTRACT.md` (greenfield) |
| qa-regression | `roles/qa-regression.md` | qa-findings-loop, verify-harness (Maintain), formal-check (reruns) | `templates/briefs/QA.md`, `ci.commands` |
| specialist | `.engine/roles/<name>.md` | as its page says | its brief |

Engine-maintenance skills run in this repo only, never in a product run: `skill-evals`, `prose-prune`.

## 6. Thread rules (every thread)

- First: confirm model and effort; check out the engine at the tag in `run.yaml` (`engine.version`); read your `Load:` line.
- **Load lists.** A brief's `Load:` line is everything the thread reads before it starts work. `` `file#2,3,6` `` means the file's opening lines (before its first `##` heading) and sections 2, 3 and 6 only; a selector matches a heading that starts with that number (`3.`, `Gate 3.`) or, for a word, a heading that starts with it (`#levels`). A skill folder means its `SKILL.md`; a folder ending in `/` means every `.md` file in it. When a step you run points into a file or section you did not load, read that part then, not before. The builder, the verifier and the coordinator also have leaves in `ROUTER.md`: parts they load only when a trigger fires (a brief line, a message, a step about to be taken). Its Leaf format section says how the scripts check both.
- Work in your own cloud container. Use the developer's machine only when `flow.run_on_device` is true and your brief says the step needs it, or when the owner asks, in their own words, for a step on a machine they name (`skills/worktree-cleanup`).
- Update the state document at every step boundary you own (the coordinator owns the document; threads send it one line and it writes).
- Report to the coordinator in two lines: outcome and head sha; then what it unblocks or what is open.
- Never: merge, deploy, push to a branch your brief does not name, touch another ticket's files, quote real data.
- **A step a platform cannot do** (a tool, a connector, a browser, a subagent type that does not exist there): skip that one step with a row in the state document's `Skipped steps` table and one line in the report (`Skipped <step> on <platform>: <why>; <what covers it instead or who must do it>`), and go on. Never invent an equivalent silently; never stop the run for it unless the step is a gate. (A thread sends that line to the coordinator, who writes the row.)

## 7. Codex and ChatGPT

The generated `codex/AGENTS.md` is this file and the role pages, flattened. The coordinator starts roles in separate project chats when the owner requests them. Local runs and cloud tasks also support isolated roles. Give the independent verifier the ticket, branch, diff and proof. Workers with authorized project messaging exchange review handoffs directly and record the outcome in the same Linear state document. Linear is required there too.
