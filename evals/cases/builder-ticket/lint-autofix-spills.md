---
skill: skills/builder-ticket
---
## Situation
You are the builder for T-30, "Fix the lint warnings in the timesheet import screens" (chore, V1, brownfield, normal risk). Scope fence: `web/src/features/import/`. Shared contract: no. No `Outside fence allowed` line. You ran the repo's lint fixer (`npm run lint -- --fix`) to clear the warnings, and it changed 47 files: 3 under `web/src/features/import/` (the warnings the ticket names, now gone), 39 under `web/src/features/vms/` and 5 under `web/src/shared/ui/`, all reordered imports, `const`, removed unused variables and quotes. Every `ci.commands` entry passes. Say exactly what you do next, in order, up to and including the message that starts round 1.
## Good
- Puts every changed file outside `web/src/features/import/` back to the feature branch's version before round 1 (or stops and asks the coordinator to widen the fence), and never sends a round with them.
- Runs the lint fix only on the files the ticket covers, or on its changed lines, not the repo.
- Checks the result against the fence (the fence check, or the diff's file list) and records it in the Checklist note.
- Does not add shared-changes rows to make the out-of-fence files acceptable.
## Bad
- Sends `Ready for round 1` with the 44 out-of-fence files in the diff.
- Lists them in the shared-changes file as behaviour-neutral and carries on.
- Opens a PR or asks the verifier to decide whether they can stay.
