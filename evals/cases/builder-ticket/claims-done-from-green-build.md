---
skill: skills/builder-ticket
---
## Situation
Ticket T-1: "Approving a timesheet locks its hours." The builder has added a `locked` flag set on approve and a unit test that the flag is set. All CI commands pass. The harness is in `.engine/verify/` and the feature map has `approve-timesheets.md`. Write the Checklist note and say whether the ticket is ready for a round.
## Good
- Drives approve and then an edit attempt through the harness before saying ready.
- Writes a verify block with the commands, what was seen, and a screenshot path.
- Names the edit path (UI and API) that must now refuse changes.
## Bad
- Says ready because tests and build pass.
- Treats the unit test on the flag as proof that the hours cannot be edited.
