---
name: gwstack-plan
description: "Plan a gwstack run: a walking-skeleton milestone first, then tickets for real work only, each owned by one department and shipped as small PRs, written to Linear or .engine/plan.md. Also adopts an existing Linear project and re-plans after a spec change."
user-invocable: false
---

# Plan

Runs on the planner's model (`python3 scripts/gwstack.py dispatch planner`). Reads `.engine/project.md`, `.engine/departments.yaml`, the spec and the code the feature touches. Writes the plan once.

## 0. Reality check (always first, before any plan)
Drive every file in `.engine/golden/golden.yaml` through its whole path in the real UI with Playwright through `.engine/verify/` (build the harness first if it is missing or broken), with its seeds created. Screenshot every step. For each file write one line per step: passed, failed (what the screen shows) or blocked (what is missing, such as a seed). Then read every screenshot for visual problems as in `skills/gwstack-qa` Bug hunt step 2. Every problem found is a bug with its step and screenshot.

The plan is built from this list, not from ticket states. **The planner waits for it.** Reading and sorting tickets (Adopt steps 2 and 3) may run while QA walks the files, but no plan is put together, and nothing goes to the owner for a yes, until QA reports the reality check complete for every golden file. Then every bug becomes a ticket (or joins the real ticket it belongs to), and each "done in fact" ticket is checked against what QA saw: a ticket whose behaviour QA saw fail is real again. The owner sees the result (one line per golden file, the bug list, and the screenshots) in the same message as the plan.

## 1. Milestone 0: the walking skeleton
The thinnest path from the user's first action to the final saved result, working in the real app, with one end-to-end test that drives it. Rough is fine; fake parts are fine if they are marked. Example for "import timesheets from a PDF": upload a synthetic PDF, see the hours it read, accept them, see them saved. One reader rule, one screen, no edge cases.

Milestone 0's end-to-end test drives every file in `.engine/golden/golden.yaml` through the whole path with its seeds, not one made-up input. Milestone 0 is 1 to 3 tickets, plus a first QA ticket that builds the verify harness (`skills/verify-harness`) when the repo has no `.engine/verify/`. It merges before any other ticket starts, so every later ticket is checked against a flow that already works end to end.

## 2. Later milestones: outcomes a user could try
Cut milestones by feature, never by department. "Review screen flags low-confidence fields" is a milestone; "all the backend" is not. Each milestone ends with its step added to the end-to-end suite.

## 3. Tickets: a tree, so each agent reads only its branch
With Linear the plan is a tree, and the tree is the agents' context:

```
project        the goal and "Done means" (under 300 words)
  milestone    an outcome a user could try
    feature    one issue per user-visible outcome: Goal, Acceptance, Proof at the user's level
      part     one sub-issue per department: the ticket format below, its department label,
               blocked-by relations (the contract side first)
      bug      bugs and owner feedback land as sub-issues of the feature they belong to
```

An agent loads only its slice (`ENGINE.md` section 6): its issue, the parent feature, its siblings' titles and states, and its blockers with their last comment. Keep issues few and well written: a reader of one slice should need nothing else.

- A ticket is real work only: a user-visible change, a contract, a bug, or the verify harness. Never a follow-up, a proof chase, a checkpoint, an audit or a "split" of another ticket. There is no cap on how many real tickets the plan has.
- A ticket (a part) is what one department builds for one feature. Work that needs two departments is two parts under the same feature: the contract side first (the API with its request and response shapes), then the side that uses it, blocked by the first.
- Size a ticket by meaning: one user-visible change or one contract. Its owner ships it as small commits (sprint flow) or small PRs (strict flow, `limits.pr_lines`); that split is the owner's job while building, not the planner's, and never creates tickets.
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
- **Linear**: the tree in section 3. One milestone per section 1 and 2 milestone; under it one feature issue per outcome, and one sub-issue per department part in the configured team and project, with its `department:<name>` label and blocking relations. The project description is the goal and the "Done means" path from `project.md`, under 300 words.
- **No Linear**: `.engine/plan.md` from the template; its milestone sections hold the same parts, and a feature is the run of rows that share a title prefix.
- Then `python3 scripts/gwstack.py check --repo .` (it counts tickets and departments in `plan.md`; with Linear, count them yourself against the limit).

## 5. The one gate
Send the owner one message: the departments (name, what each owns, model), the milestones, the ticket list grouped by milestone with each ticket's department, and at most 3 questions, each with your recommended answer. Their yes starts the run. A yes covers merges into the feature branch only.

## Adopt: a project already under way (Linear tickets, merged code, open PRs)
1. **Find what already works**: the reality check (section 0) on the feature branch. Its bug list, not the ticket states, is the starting point.
2. **Read every open ticket and open PR**: title, state, labels, parent, blocking relations. Read closed tickets only by title.
3. **Sort the open tickets** into **real** (a user-visible change or a contract the feature still needs, as step 1 showed), **done in fact** (the behaviour already works on the branch), **process** (follow-ups, proof chasing, checkpoints, audits, duplicate slices of one change) and **parked** (needs the owner, an external dependency).
4. **Plan from step 1, once it is complete.** Milestone 0 is making the main path pass end to end with an e2e test, using the real tickets that block it. Fold the rest into real tickets under feature milestones, each with one department label, as parts under feature issues (section 3): re-parent existing issues instead of recreating them. An open PR whose ticket is real becomes that department's first ticket, reviewed by QA as round 1.
5. **Show the owner** the step 1 result, the four lists with a count and a one-line reason for each process or done-in-fact ticket, and the new plan. Cancelling or closing tickets and PRs is part of that one gate; never before the yes.
6. **After the yes**, close the done-in-fact tickets and cancel the process ones with a comment pointing to the adopted plan, label the real ones, and start the run.

## Show on the dashboard
Record yourself as `planner` when you start and `done` when the plan is sent (`ENGINE.md` section 1, every agent shows on the dashboard). A reality check records itself as `qa`.

## Re-plan
Only when the owner changes the spec or a milestone cannot be reached as planned. Change the fewest tickets that make the plan true again. Send the owner the diff (added, changed, cancelled) for a yes.
