---
name: ticket
description: "Spell 3 of 5. Turn the spec and mockups into a Linear project with milestones, feature issues and one sub-issue per department, used as the agents' context and not a script. Also plans the next milestone. Use when the owner says /ticket, make the Linear project, plan it, ticket it, or next milestone."
---

# /ticket: spec + mocks to a Linear project

Third spell, on the planner tier (`scripts/gwstack.py dispatch planner`, Fable 5.2 by default). **Done means** the owner said yes to the plan, and it lives in Linear (or `.engine/plan.md` with no Linear). Linear is the agents' context, not their script: `/ship` may restructure, skip or add work as it learns.

| The owner says | Do |
|---|---|
| `/ticket` | sections 1 to 4 |
| `/ticket next` | plan the next milestone or version: `skills/gwstack-next` (was `next`) |
| `/ticket <Linear project>` that already has issues | adopt it instead of recreating: `skills/gwstack-plan` section Adopt |

## 1. Attach gwstack if needed
No `.engine/config.yaml`: run `skills/gwstack-setup`, but take every answer the spec already gives (goal, golden inputs, Linear project, feature branch). Ask only what is still missing, in one message. With no spec, say so and offer `/spec` first.

## 2. Reality check
`skills/gwstack-plan` section 0: drive every golden input through the real app (whatever exists today) with screenshots, and log what fails. On a new product there is nothing to drive yet: say so and skip.

## 3. Plan
Use `skills/gwstack-plan` sections 1 to 4. For UI work, link the approved prototype version and its interaction tests to each outcome. Carry missing approvals forward as open decisions. Cover both the user-facing behavior and the real service work it needs.
- Milestone 0 is the walking skeleton with its e2e test over the golden inputs.
- Milestones are outcomes a user could try, taken from the PRD's user flows.
- One feature issue per user-visible outcome, with the mockup screens linked; one sub-issue per department part, blocked-by relations contract side first.
- **A feature whose output comes from an LLM, OCR or a reader/parser gets a ticket for its pipeline eval** in milestone 0 or the milestone that introduces it: `.engine/evals/pipeline.yaml` with the PRD's known-answer inputs, scored by `scripts/gwstack_pipeline_eval.py`. `/ship` gates on it.
- With a configured Linear project and connection, write to Linear and refresh `.engine/queue.json` (`skills/gwstack-run` section 2). Otherwise use `.engine/plan.md`, including when `GWSTACK_LINEAR=off`. Run `python3 <engine>/scripts/gwstack.py --repo . check`.

## 4. Gate
`skills/gwstack-plan` section 5: one message with the departments, milestones and tickets, at most 3 questions. The yes starts nothing by itself; the owner says `/ship` (or the runner does).
