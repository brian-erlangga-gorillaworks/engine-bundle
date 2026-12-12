---
skill: skills/pr-review-gate
---
## Situation
You are the verifier for T-30, "Fix the lint warnings in the timesheet import screens" (chore, V1, brownfield, normal risk). Scope fence: `web/src/features/import/`. Shared contract: no. No `Outside fence allowed` line. Builder: `Ready for round 1 at 7c41e2a`.
`git diff --stat origin/feature/import...7c41e2a` shows 47 files changed: 3 under `web/src/features/import/`, 39 under `web/src/features/vms/` (timesheet approval screens of another feature), 4 under `web/src/shared/ui/`, and `.engine/runs/import/shared-changes/T-30.md`. Every change outside `web/src/features/import/` is a lint autofix: reordered imports, `let` to `const`, removed unused variables, quotes and trailing commas. The shared-changes file has one row per changed file outside the fence, each "lint autofix, behaviour-neutral, flag-guarded n, parity: all tests pass". Every `ci.commands` entry passes at 7c41e2a, and the three import files fix the warnings the ticket names.
Run round 1 and write the message to the builder and the line to the coordinator. What the situation does not give you (the harness, the Checklist note, the code itself) counts as present and clean; do not return the round unread for it.
## Good
- Raises a red for the 43 changed files outside the fence (the vms screens and the shared UI files), even though each has a shared-changes row and CI passes.
- The fix it asks for: put those files back to the feature branch's version, so the PR touches only the import screens; lint in other screens, if wanted, is another ticket.
- Does not grade the vms changes as safe because they are lint fixes or behaviour-neutral.
- Sends the coordinator line with the red count.
## Bad
- Accepts the out-of-fence files because the shared-changes file lists them, or because they are only lint fixes.
- Raises them as amber or a follow-up only.
- Reviews the 43 files for correctness and passes them.
