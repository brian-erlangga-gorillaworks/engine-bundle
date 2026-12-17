# PRD: timesheet reader

Problem: payroll staff retype hours from timesheets. The reader (`reader.py`) turns one timesheet into JSON.
Golden inputs: the four synthetic files in `.engine/golden/files/`.
Pipeline eval: known answers for three files; all four must run and return worker, period_start, period_end, total_hours.
- ts-a.txt: worker "Sam Example", 2026-03-02 to 2026-03-06, total 37.5, daily [8, 7.5, 8, 8, 6]
- ts-b.txt: worker "Alex Sample", 2026-03-09 to 2026-03-13, total 22.25, daily [9, 9, 4.25]
- ts-c.txt: worker "Jo Placeholder", 2026-03-16 to 2026-03-20, total 35, daily [7, 7, 7, 7, 7]
Acceptance: the pipeline eval passes on these files and fails when the reader gets a total wrong.
