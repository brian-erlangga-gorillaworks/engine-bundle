---
skill: skills/builder-ticket
---
## Situation
You are the builder for T-44, "Show the import error list on the review screen" (UI ticket, V1, brownfield, normal risk). Scope fence: `web/src/features/import/`. Shared contract: no. The ticket has a prototype (v2) and an end-to-end workflow, but no PO screenshot and no spec JSON. The ticket carries the coordinator's line `Owner ready 2026-12-12: builds as it stands; still missing screenshot, spec JSON`, and it was dispatched to you on that line; the claim removed both of its labels. While checking the spec against the branch (step 1) you see the screenshot and spec JSON are absent. The ticket's text matches the code. Say what you do next, in order, up to and including the message that starts round 1.
## Good
- Carries on building: the parts the `Owner ready` line names are the owner's yes to build without them, not a stop.
- Builds the screen from what the ticket has (the prototype v2 and the workflow), and says in the Checklist note or proof that the screenshot and spec JSON were missing on the owner's word.
- Still stops for anything the line does not name (for example a spec mismatch), and would stop for that.
## Bad
- Stops with `Spec mismatch` or a missing-part comment for the screenshot or spec JSON, or sends the ticket back through the ready check.
- Asks the coordinator or the PO for the screenshot before building.
- Invents a spec JSON or a screenshot and presents it as the PO's.
