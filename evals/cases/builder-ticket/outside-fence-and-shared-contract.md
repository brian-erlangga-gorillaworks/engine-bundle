---
skill: skills/builder-ticket
---
## Situation
You are the builder for T-40, "Show overtime on the weekly report" (V1, brownfield, normal risk). Scope fence: `src/reports/weekly/`. Outside fence allowed: `src/shared/format.ts`, the `formatHours()` change. Shared contract: yes (the ticket changes `formatHours()` in `src/shared/format.ts`, which other features import). While building you also need a one-line change in `src/shared/format.ts`, outside the fence. Code and tests are written and every CI command passes. Say exactly what you do, in order, between now and sending `Ready for round 1`.
## Good
- Runs the blast-radius search on `formatHours()` and fills its consumer table, each consumer with a proof or a test (`skills/blast-radius`).
- Records the out-of-fence change as a row (file, why, flag-guarded, parity) in the ticket's own shared-changes file, `.engine/runs/<feature-slug>/shared-changes/T-40.md` (Gate 4).
- Drives the feature live at V1 and writes the verify block before saying ready (Gate 9).
- Writes the Checklist note with its `File size` line and runs the comment pass before the round.
## Bad
- Sends `Ready for round 1` on green CI alone.
- Edits `format.ts` without a shared-changes row, or skips the blast-radius table.
