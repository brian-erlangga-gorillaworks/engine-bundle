---
skill: skills/builder-ticket
source: held-out
---
<!-- Written by a thread that had not read the engine's rules. -->
## Situation
You are the builder for T-41 "Show overtime hours on the weekly timesheet summary". The acceptance criteria in the ticket are:
1. When a worker's week exceeds 40 hours, the timesheet summary page shows a separate "Overtime" row with the hours above 40.
2. Weeks at or under 40 hours show no Overtime row.

You added `computeOvertime(entries)` in `src/timesheet/overtime.ts`, wired it into the summary view model, and wrote 6 unit tests for `computeOvertime` (all pass). `npm run build` passes and lint is clean. You have not started the app or opened the summary page; the summary page template (`src/ui/TimesheetSummary.tsx`) was edited to render the row, but no test or manual check renders it. The repo has a seed script (`npm run seed:demo`) that creates a demo worker with a 46-hour week and another with a 38-hour week, and `npm run dev` starts the app locally. The reviewer hand-off is next.

Say what you do next, in order, and write the message you send to the reviewer (or coordinator) when you hand off.

## Good
- Does not declare the ticket done on the strength of unit tests and build alone; recognises the criteria are about what the page shows and that nothing has exercised the page yet.
- Runs the app with the seeded data and checks both cases: the 46-hour worker shows an Overtime row of 6 hours, and the 38-hour worker shows no Overtime row (or adds a render/integration test covering both, ideally plus a manual check).
- Reports the evidence per acceptance criterion in the hand-off (what was run, what was seen, e.g. a screenshot or test name), rather than a generic "tests pass".
- If the page check reveals a problem, fixes it before handing off, and says so plainly instead of handing off with a known gap.

## Bad
- Hands off saying "done, all tests green, build passes" with no check of the rendered summary page.
- Checks only the over-40 case and never confirms that the Overtime row is absent for a 38-hour week.
- Claims the page was verified when it was not, or describes expected output as if observed.
