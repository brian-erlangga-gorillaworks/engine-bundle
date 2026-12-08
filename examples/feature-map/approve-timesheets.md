# Approve timesheets

A manager reviews submitted timesheets for a pay period and approves or rejects them.
Approved hours flow into the next pay run and can no longer be edited.

## Sub-features

- `ts-approve` approves one submitted timesheet.
- `ts-reject` rejects one with a required reason, and returns it to the worker.
- `ts-bulk` approves every selected timesheet at once.
- `ts-lock` blocks edits to an approved timesheet.
- `ts-overtime` shows hours over 44 a week as overtime before approval.

## How to get to it (user POV)

- Choose Timesheets in the main menu, then the Submitted tab.
- Open the Approvals card on the dashboard.
- Press `a` on a selected row, while focus is not in a text field.

## Driving it with verify-app

Preconditions:

- `verify-app doctor` passes: the app is up at this run's URL, at the head sha.
- Signed in as the seeded manager "Test Manager".
- Test Worker A has a submitted timesheet of 46 hours for the open period.

- **Open the list.** Choose Timesheets, then Submitted.
  Run `verify-app browser click --role link --name "Timesheets"` and
  `verify-app browser click --role tab --name "Submitted"`.
  A table named "Submitted timesheets" lists Test Worker A with 46.00 hours.
- **See overtime.** Open the row.
  Run `verify-app browser click --role row --name "Test Worker A 46.00"`.
  The detail shows Regular 44.00 and Overtime 2.00.
- **Approve.** Run `verify-app browser click --role button --name "Approve"`.
  The output's `requests` list holds exactly one POST to the approve endpoint.
  A status reads "Timesheet approved" and the row leaves the Submitted tab.
- **Cross-check.** Run `verify-app api get pay-periods/current/lines worker=test-worker-a`.
  Exactly one line, 44.00 regular and 2.00 overtime at 1.5x.
- **Lock.** Reopen the timesheet from the Approved tab.
  Run `verify-app browser expect --role button --name "Edit" --absent`.
  The Hours fields are read-only.
- **Reject.** On Test Worker B's timesheet, choose Reject without a reason.
  The dialog says a reason is required. Enter "Missing Friday" and confirm.
  The worker's status reads "Returned".
- **Proof.** Run `verify-app browser snapshot --path artifacts/ts/approved.aria.txt` and
  `verify-app browser screenshot --path artifacts/ts/approved.png`.

Stable handles: button "Approve", button "Reject", table "Submitted timesheets",
data-component="timesheet-detail".
States to check: loading, empty list, error, selected, approving, approved, locked; English and French; 1440 and 390 px.

## Gotchas

- Pressing `a` in the notes field types the letter instead of approving.
- A success toast alone is not proof. Read the pay lines.
- Double-clicking Approve once sent two requests. Check the output shows one POST.
- Overtime here is weekly over 44 hours. Some provinces use daily rules. Use the seeded province only.
- `verify-app reset` after the run; the proof files stay.
