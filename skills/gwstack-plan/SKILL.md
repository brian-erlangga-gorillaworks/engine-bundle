---
name: gwstack-plan
description: "Plan a gwstack run: a walking-skeleton milestone first, then tickets for real work only, each owned by one builder and shipped as small PRs, written to Linear or .engine/plan.md. Also adopts an existing Linear project and re-plans after a spec change."
user-invocable: false
---

# Plan

For an existing project, a repeat /ticket or /ticket recut follows **Recut from approved inputs** in `skills/ticket/SKILL.md` first. This read-only comparison takes precedence over setup, adoption, harness construction, tracker writes and the execution steps below. Reuse evidence or mark verification pending. Preserve prior approvals and outstanding holds.

Runs on the planner's model (`python3 scripts/gwstack.py dispatch planner`). Reads `.engine/project.md`, `.engine/departments.yaml`, the spec and the code the feature touches. Writes the plan once.

## 0. Reality check (always first, before any plan)
Drive every file in `.engine/golden/golden.yaml` through its whole path in the real UI with Playwright through `.engine/verify/` (build the harness first if it is missing or broken), with its seeds created. Screenshot every step. For each file write one line per step: passed, failed (what the screen shows) or blocked (what is missing, such as a seed). Then read every screenshot for visual problems as in `skills/gwstack-qa` Bug hunt step 2. Every problem found is a bug with its step and screenshot.

The plan is built from this list, not from ticket states. **The planner waits for it.** Reading and sorting tickets (Adopt steps 2 and 3) may run while QA walks the files, but no plan is put together, and nothing goes to the owner for a yes, until QA reports the reality check complete for every golden file. Then every bug becomes a ticket (or joins the real ticket it belongs to), and each "done in fact" ticket is checked against what QA saw: a ticket whose behaviour QA saw fail is real again. The owner sees the result (one line per golden file, the bug list, and the screenshots) in the same message as the plan.

## 1. Milestone 0: the walking skeleton
The thinnest path from the user's first action to the final saved result, working in the real app, with one end-to-end test that drives it. Rough is fine; fake parts are fine if they are marked. Example for "import timesheets from a PDF": upload a synthetic PDF, see the hours it read, accept them, see them saved. One reader rule, one screen, no edge cases.

Milestone 0's end-to-end test drives every file in `.engine/golden/golden.yaml` through the whole path with its seeds. Keep it small. Its independently testable pieces can run together. Only split out a missing harness (`skills/verify-harness`) if it has a separate, usable contract. All later milestones wait for the working skeleton. Preserve an already proven skeleton when adopting an existing product.

## 2. Later milestones: outcomes a user could try
Cut milestones by feature, never by department. "Review screen flags low-confidence fields" is a milestone; "all the backend" is not. Each milestone ends with its step added to the end-to-end suite.

## 3. Tickets: a tree, so each agent reads only its branch
With Linear the plan is a tree, and the tree is the agents' context:

```
project        the goal and "Done means" (under 300 words)
  milestone    an outcome a user could try
    feature    one issue per user-visible outcome: Goal, Acceptance, Proof at the user's level
      part     optional independently verifiable prerequisite with a blocking relation
      bug      bugs and owner feedback land as sub-issues of the feature they belong to
```

An agent loads only its slice (`ENGINE.md` section 6): its issue, the parent feature, its siblings' titles and states, and its blockers with their last comment. Keep issues few and well written: a reader of one slice should need nothing else.

- A ticket is real work only: a user-visible change, a contract, a bug, or the verify harness. Never a follow-up, a proof chase, a checkpoint, an audit or a "split" of another ticket. There is no cap on how many real tickets the plan has.
- One builder owns each outcome through implementation and tests, using the relevant playbooks. Keep frontend and backend together where permitted. Split for an independent contract, dependency or access boundary. Always use a fresh reviewer.
- Size a ticket by meaning: one user-visible change or one contract. Its owner ships it as small commits (sprint flow) or small PRs (strict flow, `limits.pr_lines`); that split is the owner's job while building, not the planner's, and never creates tickets.
- Use the outcome template and risk checks in `docs/tickets.md`. Keep the source links, explicit dependencies, proof and file boundaries. Do not create, require or rewrite department tags.

Before writing, compare candidate cuts using [the ticket procedure](../../docs/ticket-cuts.md) and `scripts/gwstack_cut.py`. This also applies to Adopt and Re-plan. Plan order, parentage and test authorship do not establish dependencies. Preserve existing tracker constraints until a change is approved. Show which prerequisite, shared resource or cost prevents overlap.

## 4. Write it
- **Linear**. After explicit publishing approval, write the scoped outcomes and real blocking relations in the selected team and project. Keep the project goal short.
- **No Linear**: `.engine/plan.md` from the template; its milestone sections hold the same parts, and a feature is the run of rows that share a title prefix.
- Validate with `python -B scripts/gwstack.py --repo . check`. Keep a local plan with explicit tracker IDs for connected North Star work.

## 5. The one gate
For new work, adoption and replanning, perform the [automatic verification handoff](../ticket/SKILL.md#automatic-verification-handoff) before approval and repeat it after authorized changes. Use the existing decision for this proposal.
Present outcomes by milestone with evidence, dependencies, eligibility and up to three open questions with recommendations. Plan approval, publishing and starting a run are separate decisions. Use `docs/approved-run.md` for automatic readiness only inside an authorized feature run.

## Adopt: a project already under way (Linear tickets, merged code, open PRs)
1. **Find what already works**: the reality check (section 0) on the feature branch. Its bug list, not the ticket states, is the starting point.
2. **Read every open ticket and open PR**: title, state, labels, parent, blocking relations. Read closed tickets only by title.
3. **Sort the open tickets** into **real** (a user-visible change or a contract the feature still needs, as step 1 showed), **done in fact** (the behaviour already works on the branch), **process** (follow-ups, proof chasing, checkpoints, audits, duplicate slices of one change) and **parked** (needs the owner, an external dependency).
4. **Plan from verified gaps.** Prioritize the end-to-end path in milestone 0. Reuse issues and PRs, link prerequisites, and flag missing acceptance evidence for fresh review. Preserve existing labels.
5. **Show the owner** what works, the four lists with reasons, and the proposed plan. Identify human-only status decisions separately.
6. **After explicit publishing approval**, apply only approved edits. Never bulk retag or auto-start work. Respect owner-only completion rules in `docs/tickets.md`.

## Show on the dashboard
Record yourself as `planner` when you start and `done` when the plan is sent (`ENGINE.md` section 1, every agent shows on the dashboard). A reality check records itself as `qa`.

## Re-plan
Only when the owner changes the spec or a milestone cannot be reached as planned. Change the fewest tickets that make the plan true again. Send the owner the diff (added, changed, cancelled) for a yes.
