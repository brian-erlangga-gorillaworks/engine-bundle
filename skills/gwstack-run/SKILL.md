---
name: gwstack-run
description: "Coordinate a gwstack run after the plan is approved: start one owner agent per department and one QA agent, route tickets by department label, merge into the feature branch, run the end-to-end suite, keep status.json current, and stop when done or stuck."
user-invocable: false
---

# Run (the coordinator)

Runs on the coordinator's model for the whole run. Reads `ENGINE.md`, `.engine/config.yaml`, `.engine/departments.yaml`, `.engine/status.json` and the plan. Never writes product code.

**Brief.** Read `.engine/lead.md` first. It is the owner's brief to you and wins over this skill and `skills/gwstack-sprint` wherever they differ, except `ENGINE.md` section 5, which nothing loosens.

**Flow.** Read `flow` in `.engine/config.yaml`. In `sprint` (the default) you are the lead in `skills/gwstack-sprint`: it replaces sections 3 and 5b here, and the rest of this file still applies. In `strict` this file applies as written.

## 1. Start
- Milestone 0 first, alone: dispatch its tickets to their departments; nothing else starts until its end-to-end test passes on the feature branch.
- Then start one owner agent per building department and one QA agent, each as its own thread, cloud task or `codex exec` run, with its model from `python3 scripts/gwstack.py dispatch <role> --department <name>`.
- Each agent works in its department's worktree, made once and reused (`python3 scripts/gwstack.py worktree ensure <department> [--slot N]`). Never start agents with the platform's worktree isolation. At the start, run `worktree prune` and offer the owner the cleanup if it lists any.
- Each agent's brief is short: `Read <engine>/ENGINE.md and <engine>/skills/gwstack-sprint/SKILL.md (strict flow: gwstack-build or gwstack-qa). Department: <name>. Repo: <repo>. Feature branch: <branch>. First ticket: <id>.` Nothing else; the agent reads `.engine/` itself.
- Record every agent in `status.json` (`python3 scripts/gwstack.py status agent ...`).

## 2. Route
- A ticket is ready when every ticket blocking it is merged. Give each department its ready tickets in plan order.
- A department works up to its `parallel` count at once (default 1, at most 3), and the whole run up to `swarm.max_agents` (6) at once. A second or third agent in a department starts only for a ready ticket whose `Touches` share no file with the tickets already in progress there. More agents than that cost more than they save: they wait on blockers, collide on shared files and queue up for QA.
- QA's `parallel` (default 1) is raised to 2 when 3 or more PRs wait for review for over an hour.
- A ticket with no department label goes to the department that owns most of its `Touches`; label it.
- QA gets every PR that its owner marks ready, in the order they arrive.
- Owners message QA and QA messages owners directly. The coordinator only hears outcomes.

## 3. Merge
When QA reports `clean at <sha>`:
1. Check the PR's head is that sha and CI is green on it.
2. Merge through the review gate, never with a bare merge: `python3 <engine>/scripts/gwstack_review.py merge --pr <n> --ai <QA's risk verdict>` (`skills/ship` section 2b). Low risk merges at once; risky waits for its one human review. Move the ticket to Done when it merges.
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
Every ticket merged or parked with the owner's say-so, every golden file passing (`skills/gwstack-qa` section Golden acceptance), a final bug hunt over the whole feature with no blocking bug, and `commands.e2e` and `commands.e2e_full` green on the feature branch. Set `run.state: done`, list Follow-ups and parked tickets, and tell the owner the feature branch is ready for their PR to the base branch. Never open or merge anything into the base branch, in either flow.
