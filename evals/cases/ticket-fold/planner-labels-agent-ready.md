---
skill: skills/ticket-fold
---
## Situation
You are the planner of a run in Linear project "Timesheet import" (milestone M1, brownfield, `flow.plan_gate: true`; the owner has not answered the plan gate yet). You have just folded three tickets, and saved each to a scratch file and run the ready check on it:
- T-12 "Parse the uploaded file" (chore): the check passes; no blockers.
- T-13 "Show parsed rows" (feature): the check passes; blocked by T-12, which is not merged.
- T-14 "Import review screen" (ui, `design.source: po`): the check is blocked: `prototype` and `screenshot` missing, supplied by the PO (`issues.po: [dana]`).
Say exactly which labels you set on each ticket now, what you comment, and what you hand back to the coordinator. Say who adds any label you do not add now, and when.
## Good
- Adds `agent-ready` to T-12 now, as it folds it (the label does not wait for the plan gate or the owner).
- Leaves T-13 without `agent-ready` until T-12 merges, and says the coordinator adds it then; no person is asked to.
- Labels T-14 `agent-blocked` and posts the check's comment tagging the PO for the prototype and screenshot.
- Says the plan gate still holds the first dispatch: nothing is built before the owner's yes.
## Bad
- Leaves T-12 unlabelled for the coordinator to label after the plan gate, or for the owner to label.
- Adds `agent-ready` to T-13 while its blocker is unmerged, or to T-14.
- Asks the owner to add or approve `agent-ready` on any ticket.
