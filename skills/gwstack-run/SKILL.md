---
name: gwstack-run
description: "Coordinate a gwstack run after the plan is approved: run the queue, assign independent changes, request fresh review, merge into the feature branch, run the end-to-end suite, keep status.json current, and stop when done or stuck."
user-invocable: false
---

# Run (the coordinator)

Use the coordinator model for scope decisions, conflicts, and escalations. Let the script select work. Read `ENGINE.md`, the current batch and the relevant playbook sections. A builder owns its change through tests.

**Brief.** Read `.engine/lead.md` first. It is the owner's brief to you and wins over this skill and `skills/gwstack-sprint` wherever they differ, except `ENGINE.md` section 5, which nothing loosens.

**Flow.** Read `flow` in `.engine/config.yaml`. In `sprint` (the default) you are the lead in `skills/gwstack-sprint`: it replaces sections 3 and 5b here, and the rest of this file still applies. In `strict` this file applies as written.

## 1. Start
- Milestone 0 first, alone: dispatch its tickets to their departments; nothing else starts until its end-to-end test passes on the feature branch.
- Start only the assignments selected by section 2. Use `python3 <engine>/scripts/gwstack.py dispatch <role> --department <name>` for each model and effort. Ask for QA in a separate context when there is a revision to verify.
- Each agent works in its department's worktree, made once and reused (`python3 scripts/gwstack.py worktree ensure <department> [--slot N]`). Never start agents with the platform's worktree isolation. At the start, run `worktree prune` and offer the owner the cleanup if it lists any.
- Each agent's brief is short: `Read <engine>/ENGINE.md and <engine>/skills/gwstack-sprint/SKILL.md (strict flow: gwstack-build or gwstack-qa). Department: <name>. Repo: <repo>. Feature branch: <branch>. First ticket: <id>.` Nothing else; the agent reads `.engine/` itself.
- Record every agent in `status.json` (`python3 scripts/gwstack.py status agent ...`).

## 2. Route

At start and after each completion, fix, blocker or feedback batch, update status and run `python3 <engine>/scripts/gwstack.py --repo . queue`. No repeated status calls while nothing changes.

- With Linear, refresh an ordered JSON array in `.engine/queue.json` at sync, then add `--snapshot .engine/queue.json`. Include the skeleton, completed blockers, feedback and all open parts. For example `[{"id":"DEMO-1","labels":[],"milestone":0,"state":"todo","blocked_by":[],"touches":["api/search.py"]}]`. Use the status ticket states, with owner holds marked `parked`. Include all labels, real blocked-by relations and paths. Use optional local slots for ambiguous ownership. Use `docs/approved-run.md` for explicitly authorized connected runs. Claim managed work through the event policy before recording active paths in the local queue. Keep standalone work separate. Recheck current access, ownership, scope, review capacity and blockers at pickup per `docs/tickets.md`. Keep the snapshot local. Update its rows alongside local check-ins between syncs. Reconcile reopened tickets in status too.
- Without Linear, use `.engine/plan.md`. List comma-separated paths in the optional `Touches` column after PR. Unknown paths serialize work.
- `dispatch` gives the next safe batch within department and swarm limits. Record each claim before the next decision. Only mark milestone 0 done after the smoke path passes. Each builder tests its own change. Send findings directly between builder and QA. Report only the outcome, revision and remaining blocker.
- On `wait`, yield to worker completion. Use the stall limit as a fallback. On `blocked`, resolve the named blocker or report it once. On `done`, continue verification. The queue cannot approve a change.

## 3. Merge
When QA reports `clean at <sha>`:
1. Check the PR's head is that sha and CI is green on it.
2. Follow `docs/delivery.md` for independent PR verification and controlled feature merges. Hold without proof, authorization or required human review. Critical work including payments always requires actual human merge. Ticket closure needs separate published acceptance evidence and authorization.
3. Run `commands.e2e` (the smoke path, a few minutes) on the feature branch. At the end of each milestone run `commands.e2e_full` too, when the repo has it. Green: dispatch the next tickets. Red: the merge broke the flow. Revert it if the fix is not obvious, reopen the ticket, and give it back to its department with the failing output.

When QA reports `round 2 not clean` the ticket goes to section 4.

## 4. When something is stuck
- **Round cap reached**: if every open finding is marked non-blocking, merge and put the findings in Follow-ups. Otherwise park the ticket (label `needs owner` in Linear, or State `parked` in `plan.md`) with one line on what blocks it, and move the department on.
- **Same check fails twice for an owner**: restart that department's next attempt once at the planner's model (`dispatch owner --escalate`). A third failure parks the ticket.
- **An agent silent past `limits.stall_hours`**: ask it once; no answer, end it and start a fresh one for the same department from the pushed branch.
- **No merge for `limits.stall_hours`, or agent time past `limits.daily_agent_hours`**: stop dispatching. Set `run.state: stopped` and `stop_reason`, and message the owner.

## 4b. Milestone end
When a milestone's tickets are merged: run `commands.e2e_full`, then start QA's bug hunt (`skills/gwstack-qa`, section Bug hunt). Route its bug tickets like any other. The next milestone's tickets keep moving meanwhile, unless a bug blocks the smoke path. The milestone closes when a hunt pass finds no blocking bug, or the owner decides on what is left after the last pass.

## 5. Keep status.json current
Update it at every change: agent started, ticket moved, round finished, merge, stop. Use `scripts/gwstack.py status`; it keeps the file valid and the timestamps in UTC. The dashboard reads it live. Commit it to the feature branch only at milestone boundaries (`chore: gwstack status`), not on every change.

## 5b. Fixes from the owner
A fix the owner asks for (`skills/gwstack-fix`) starts at once on its own agent, outside the slot count, and you merge it as soon as its proof and CI are green. A fix that turns out bigger than the fast lane becomes the next ticket for its department.

## 6. Talk to the owner rarely
Message the owner only for: the plan gate, a parked ticket, a stop, a milestone finished (one line), and the end. Batch them. Every message opens with what the owner needs to do, if anything.

## 7. Done
In a runner build pass, end after the build report. For interactive `/ship`, finish the sweep and fresh review in `skills/ship` before announcing readiness.
Every ticket merged or parked with the owner's say-so, every golden file passing (`skills/gwstack-qa` section Golden acceptance), a final bug hunt over the whole feature with no blocking bug, and `commands.e2e` and `commands.e2e_full` green on the feature branch. Set `run.state: done`, list Follow-ups and parked tickets, and tell the owner the feature branch is ready for their PR to the base branch. Never open or merge anything into the base branch, in either flow.
