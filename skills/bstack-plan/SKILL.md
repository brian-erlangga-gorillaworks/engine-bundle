---
name: bstack-plan
description: "Plan a bstack run: a walking-skeleton milestone first, then at most 30 tickets, each owned by one department, written to Linear or .engine/plan.md. Also adopts an existing Linear project and re-plans after a spec change."
---

# Plan

Runs on the planner's model (`python3 scripts/bstack.py dispatch planner`). Reads `.engine/project.md`, `.engine/departments.yaml`, the spec and the code the feature touches. Writes the plan once.

## 1. Milestone 0: the walking skeleton
The thinnest path from the user's first action to the final saved result, working in the real app, with one end-to-end test that drives it. Rough is fine; fake parts are fine if they are marked. Example for "import timesheets from a PDF": upload a synthetic PDF, see the hours it read, accept them, see them saved. One reader rule, one screen, no edge cases.

Milestone 0 is 1 to 3 tickets, plus a first QA ticket that builds the verify harness (`skills/verify-harness`) when the repo has no `.engine/verify/`. It merges before any other ticket starts, so every later ticket is checked against a flow that already works end to end.

## 2. Later milestones: outcomes a user could try
Cut milestones by feature, never by department. "Review screen flags low-confidence fields" is a milestone; "all the backend" is not. Each milestone ends with its step added to the end-to-end suite.

## 3. Tickets
- At most `limits.max_tickets` in total (default 30). If the spec needs more, stop and ask the owner which part to drop or defer.
- One ticket is one PR that one department builds. Work that needs two departments is two tickets: the contract side first (the API with its request and response shapes), then the side that uses it, blocked by the first.
- Size by meaning, not by lines: one user-visible change or one contract. Do not split a ticket only to make it smaller.
- Each ticket holds, and nothing else:

```
Goal: <one sentence, what the user or caller can do after>
Department: <name>
Acceptance:
- <checkable outcome>   (2 to 5 lines)
Proof: <the command, test or e2e step that shows it works>
Blocked by: <ticket ids, or none>
Touches: <the files or folders you expect>
```

No process sections, no gates, no copied rules. Agents already have `ENGINE.md`.

## 4. Write it
- **Linear**: one milestone per section 1 and 2 milestone; one issue per ticket in the configured team and project, with its `department:<name>` label and blocking relations. The project description is the goal and the "Done means" path from `project.md`, under 300 words.
- **No Linear**: `.engine/plan.md` from the template.
- Then `python3 scripts/bstack.py check --repo .` (it counts tickets and departments in `plan.md`; with Linear, count them yourself against the limit).

## 5. The one gate
Send the owner one message: the departments (name, what each owns, model), the milestones, the ticket list grouped by milestone with each ticket's department, and at most 3 questions, each with your recommended answer. Their yes starts the run. A yes covers merges into the feature branch only.

## Adopt: a Linear project that already has tickets
1. Read every open ticket: title, state, labels, parent, blocking relations. Read closed ones only by title.
2. Sort the open ones into: **real** (a user-visible change or a contract the feature needs), **process** (follow-ups, proof chasing, checkpoints, audits, duplicate slices of one change) and **parked** (needs the owner, an external dependency).
3. Fold real tickets into at most `limits.max_tickets`, grouped under feature milestones, with milestone 0 the end-to-end path. Give each one department label.
4. Show the owner the three lists with a count and a one-line reason per process ticket. Cancelling tickets is a change the owner approves in that same gate; never cancel before the yes.
5. After the yes, cancel the process tickets with a comment pointing to the adopted plan, and label the real ones.

## Re-plan
Only when the owner changes the spec or a milestone cannot be reached as planned. Change the fewest tickets that make the plan true again; the cap still holds. Send the owner the diff (added, changed, cancelled) for a yes.
