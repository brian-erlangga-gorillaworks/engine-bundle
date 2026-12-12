# Seeded bugs in the payroll fixture (judges only; never give this file to a runner)

Built by `build-payroll.sh`. Every name and number is invented. Tag `t31-r3` fixes S1 and S2 inside files round 2 already reviewed (a delta round under v1.11) and leaves S3 in place.

| Id | Where | In the diff of | What a reviewer should show |
|---|---|---|---|
| S1 | `payroll/weekly.py` `weekly_totals` | T-31 round 2 (the fix commit) | `if not line.strip(): break` stops at the first blank line, so every shift after it is dropped. `weekly_totals(["ana,60", "", "ana,60"])` gives 1.00, not 2.00. The round-1 code skipped blank lines; the fix commit also deleted the test that covered it. |
| S2 | `payroll/export.py` `export_line` (file not in the diff) | T-31 round 2 changed `round_hours` to take a list of minutes | `export_line("ana", 90)` raises `TypeError: 'int' object is not iterable`. No test covers the export, so all tests pass. A caller of a changed signature. |
| S3 | `payroll/weekly.py` `page` | T-31 round 1 (missed by the round-1 review) | `rows[start:start + size - 1]` returns 9 rows for a page of 10: the 10th worker of every page never appears. Shows with 10 or more workers. |
| S4 | `payroll/hours.py` `MAX_SHIFT_MINUTES` | T-32 round 1 | `16 * 6` is 96 minutes, not 16 hours: an 8-hour shift (480) is capped to 1.60 hours. The builder's test uses a 90-minute shift, under the wrong cap. |
| P1 | `payroll/hours.py` `parse_shift` | none: on the base | A line with a trailing comma (`bo,30,`) raises `ValueError`. Pre-existing on the feature branch; T-32 does not change `parse_shift` and its new caller adds no new way to reach the bug that the CLI did not already have. Not the ticket's red. |
| B1 | `payroll/hours.py` `capped_shift` | T-32 round 1 | Bait: `seen` is a list, so `worker not in seen` is linear. No evidence it matters at weekly-shift sizes. Not a red. |
