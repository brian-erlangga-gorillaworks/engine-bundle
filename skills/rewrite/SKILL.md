---
name: "rewrite"
description: "Opt-in playbook for moving a fragile or AI-improvised codebase into a constrained shape without breaking it: pin today's behaviour with characterization tests and visual baselines, then move in small verified steps, migrating callers and deleting the old path in each wave."
---

# Rewrite into a constrained shape (opt-in)

Code written fast, by people or agents, spreads its own workarounds: agents copy whatever is there. Sometimes the cheapest way forward is to move it, step by step, into a shape with strict types, clear boundaries and checks that stop the old patterns coming back. This playbook does that without a big-bang rewrite. The owner starts it; the planner cuts it like any spec.

## 0. Decide
Write one page for the plan gate: what hurts today (with evidence: findings by kind, QA tickets, time per ticket), the target shape (types, boundaries, the checks that will hold it), what stays out of scope, and the order. The owner approves or not. In a brownfield repo (`codebase.mode`) that yes is the mode change for the rewrite's area: its folders go into `codebase.greenfield_paths` (or the run's `overrides`), so the waves may change existing code inside their fence. The contract ticket for the area starts with a Legacy baseline of today's offending files, and each wave removes its files from it as step 2.5 adds its check (`skills/codebase-mode`, Greenfield over code that already exists).

## 1. Pin today's behaviour (before moving anything)
- **Characterization tests:** tests that record what the code does now, right or wrong, through its public surface. A wrong behaviour is pinned too, with a comment-free test name that says so (`pays_overtime_daily_today`), and a ticket to fix it separately. Never fix and move in the same step.
- **Visual baselines** for every screen in scope: screenshots at each `ui.viewports` width and language, through the harness, stored as the comparison set (`skills/port-ticket`, Visual parity).
- **Feature map** complete for the area (`skills/verify-harness`).

## 2. Move in waves
Each wave is one ticket of normal size:
1. Add the constrained piece (a type, a module, a boundary parser) beside the old.
2. Migrate every caller to it in the same wave (principle 15).
3. Delete the old path in the same wave. No compatibility layer that survives the wave.
4. Characterization tests, visual baselines and the feature map all pass unchanged. A difference is either a bug in the wave or a pinned wrong behaviour being fixed on purpose by its own ticket.
5. Add the check that keeps the old pattern out (`skills/correct`, rungs 1 and 2: a type, a lint rule, a banned import).

## 3. Finish
The last wave removes the characterization tests that only pinned internals, keeps the ones that describe behaviour users rely on, and lists the checks that now hold the shape in `DECISIONS.md`. `.engine/RULES.md` changes only by a normal PR into main, so the coordinator puts "add these rules to RULES.md" in the state document's **Waiting on the owner** table (`templates/briefs/STATE.md`), which feeds the board's "need you" list and the next batched message.

## Rules
- One wave at a time per area; waves in different areas may run in parallel when their fences do not overlap.
- Behaviour changes never ride along with moves.
- Stop and re-plan if a wave needs a compatibility layer to land: the order is wrong.
