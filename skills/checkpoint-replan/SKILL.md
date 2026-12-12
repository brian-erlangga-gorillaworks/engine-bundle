---
name: "checkpoint-replan"
description: "At a milestone checkpoint, refresh the next batch of Linear tickets against the code that really exists: find drift, rewrite ticket text, add missing tickets, and report what changed. Use when a checkpoint ticket comes up or a ticket stops on a spec mismatch."
---

# Checkpoint re-plan (drift refresh)

Plans drift from code. This skill stops that at every milestone and whenever a builder stops on "Spec mismatch". The planner (or the coordinator acting as planner) runs it. It writes tickets, not code.

## When
- A checkpoint ticket reaches the top of the queue (it blocks the first ticket that consumes the finished milestone's output).
- A builder comments "Spec mismatch: ...".
- The owner asks "are we drifting?".

## Steps
1. **Fix the reference.** Fetch the target branch and note its commit. Read the checkpoint ticket, the project description and the next batch (default: the next milestone's tickets, or the next 10 not started).
2. **Check every ticket in the batch against the code.** For each file, class, route, table, contract field and blocker the ticket names: does it exist, does it look as the ticket says, is the blocker really merged (not only marked Done)? Check the ticket branches on GitHub before calling a ticket "not started".
3. **Look for what is missing.** Contracts with no ticket on one side (a producer with no consumer, a write path with no read path), a transport nobody chose, code that landed in shared areas that should be isolated, shapes that differ between two tickets.
4. **Rewrite, never pile up.** Fix each ticket's text in place, and leave one line "Re-planned <date>: why". Fold any older stacked rulings into the text before the ticket is dispatched; diff the old rulings against the new text so none is dropped.
5. **Re-split and re-order.** Tickets that will pass about 600 non-test lines are split by `skills/ticket-fold` step 4 (parts `split <ticket>`, parent Canceled). New tickets get scope fences and blockers. Tickets that share no files can run in parallel; contract-changing tickets run one after another.
5b. **Empty the follow-up list** (`Follow-ups: <milestone>`). Each line, in this order: dropped with a one-line reason when the spec does not need it (a dropped line is an amber the owner has not accepted: it goes in the report for the owner's yes, `skills/release-readiness`); folded into a not-started ticket whose fence already holds that file (re-fold it); grouped with lines of the same pattern into one ticket (`skills/idea-to-linear` section 2c: one requirement, one ticket). In brownfield (`codebase.mode`), a line about existing code outside `codebase.greenfield_paths` becomes a plan-gate proposal for the owner, as in step 6, never a ticket. Only what is left becomes new tickets, each with `Origin: review <ticket> F<n>[, <ticket> F<n> ...]` naming every line it holds, in the next milestone unless its fix belongs to the one being closed (at the last milestone: in it, or into the release brief as an amber for the owner's yes), and each counts toward `cut.growth_ask`. Close the list ticket when every line is folded, grouped or dropped. Dropped lines stay on the closed list ticket, each marked `dropped: <reason>, owner yes <link | pending>`, and a pending one is a row in the state document's `Waiting on the owner`.
5c. **Count the growth.** Planned at the gate, added since, by `Origin:`. Past `cut.growth_ask` for a milestone, the owner decides before more tickets go in (`skills/coordinator-playbook` section 4).
6. **Garden.** Agents copy whatever patterns exist, so workarounds spread. List the patterns in the code the milestone touched that the rules now forbid (old APIs with callers left, guards that hide causes, duplicated helpers, narrating comments) plus any file the milestone touched that `scripts/engine-file-size.sh` lists as `already-over` in new code, and add one cleanup ticket per pattern to the next batch, each with its `skills/correct` check so it cannot come back. In brownfield (`codebase.mode`) garden only new code and `codebase.greenfield_paths`; patterns in existing code become plan-gate proposals for the owner, not tickets (`skills/codebase-mode`).
6b. **PO answers** (`skills/issue-standard` section 8). Read every `needs-po` and `needs-po-critical` ticket in the finished milestone. The PO agreed: remove the label (if the PO has not). The PO answered differently: open a follow-up ticket to the issue standard (it goes through the ready check like any other), link it, and swap the label for `po-followup`; a critical question's follow-up carries `needs-po-critical` until it merges. No answer yet: list it in the report; `needs-po-critical` ones also go on the board's "need you" list.
7. **Decisions for the owner.** Anything that is a product or architecture choice goes to the owner as one plain-language question with your recommendation, never as a ticket comment they have to find.
8. **Report in one message:** the commit checked, tickets changed (id and one line each), tickets added (each with its `Origin:`), the growth count from 5c, follow-up lines folded, and dropped lines waiting for the owner's yes, tickets parked, PO questions still open, decisions needed. Durable rulings go into the run's `DECISIONS.md` through the coordinator, one dated line each.

## Rules
- Only the planner moves a ticket backwards (Todo, Backlog, Canceled).
- Linear is the source of truth. Do not copy the plan into memory or docs.
- A planner ruling can never approve a shared-code change the owner has not approved.
- Keep it cheap: read the batch, not the whole plan.
