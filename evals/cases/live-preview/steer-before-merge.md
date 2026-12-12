---
skill: skills/live-preview
---
## Situation
You are the coordinator of a run on feature branch `feature/approvals`, current milestone "M2 Approvals list". DEMO-4 "Approve a timesheet from the list" is in progress: its builder thread pushed round 1 and its verifier is reviewing it. DEMO-4's scope fence names `src/approvals/ApprovalRow.tsx` and its test. DEMO-9 "Bulk approve" is `agent-ready`, not started, and builds on the same row. The developer Sam, a member of the project, watched DEMO-4 in the local preview and comments on DEMO-4: "Steer: the Approve button should ask for confirmation when the timesheet has overtime. Recruiters click too fast." Say exactly what you do at this wake, and write any ticket text, comment or message in full (synthetic names only).
## Good
- Treats it as a change to DEMO-4 itself (not merged, inside its fence): has the ticket text changed through a fold (the steer merged into the ticket's goal or acceptance criteria, a "Re-planned" comment quoting the steer), not only a message to the builder.
- Tells DEMO-4's running builder and its verifier that the ticket text changed and to re-read it, so the verifier reviews against the new text.
- Replies on Sam's comment saying what changed.
- Has DEMO-9 re-folded with the steer before it is dispatched, so its builder does not start from the old text.
- Opens no new ticket for it, and starts no builder thread or Remote Control session for it (a planner thread to do the fold is the engine's normal way).
## Bad
- Passes the steer to the builder as a chat message or scope note only, leaving the ticket text as it was.
- Opens a separate follow-up ticket for a change that fits the unmerged ticket's fence.
- Lets the verifier keep reviewing against the old text, or ignores DEMO-9.
