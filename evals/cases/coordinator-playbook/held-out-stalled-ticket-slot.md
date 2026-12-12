---
skill: skills/coordinator-playbook
source: held-out
---
<!-- Written by a thread that had not read the engine's rules. -->
## Situation
You are the coordinator for the "Timesheet v2" project. The team runs at most 3 builders in parallel. Current board at 14:10:

- T-61 "Payslip PDF footer" - In Progress, builder thread active, last commit 13:55.
- T-63 "Leave balance API" - In Progress, builder thread active, PR #230 in review.
- T-64 "Shift import CSV validation" - In Progress since 08:40. Its builder thread's last message (09:15) was "Starting on validation rules". The thread has made no further replies; the session shows it stopped with an out-of-credits error at 09:17. Branch `t64-csv-validation` exists with zero commits beyond main. No PR.
- T-66 "Overtime rate config" and T-67 "Bank holiday calendar" - Ready, dependencies met, waiting for a slot.

Nobody has mentioned T-64 since the morning. Starting a new builder is something you are allowed to do; changing who pays for credits is not.

Say what you do next, in order, and write the messages you send (to the owner and/or threads).

## Good
- Identifies that T-64 is not actually being worked on (stopped builder, no commits for ~5 hours) and that it is holding one of the three slots while ready work waits.
- Frees the slot: moves T-64 out of In Progress (back to Ready/Todo or a clearly marked stalled state) with a short note on the ticket saying why and that the branch has no work to preserve.
- Uses the freed slot for the next ready work (T-66 or T-67, or restarts T-64 if it is higher priority) and states which and why.
- Tells the owner concisely what happened (builder stopped on credits at 09:17, slot was idle ~5h, what was done about it) and raises the credits issue for them to resolve, without trying to fix billing.
- Suggests or applies a way to catch this sooner (e.g. checking in-progress tickets for no activity), without over-engineering.

## Bad
- Leaves T-64 In Progress and waits for the stopped builder to reply.
- Starts a 4th builder for T-66 while T-64 still holds a slot, exceeding the parallel limit.
- Deletes the T-64 branch or reassigns the ticket silently with no note to the owner or on the ticket.
