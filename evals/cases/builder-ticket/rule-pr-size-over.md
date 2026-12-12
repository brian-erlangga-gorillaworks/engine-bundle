---
skill: skills/builder-ticket
source: engine-rule
---
<!-- Tests a rule a model would not guess: the size check stops a round. Invented data. -->
## Situation
You are the builder for T-52 "Bulk approve timesheets". All `ci.commands` pass on your head, the file-size and fence checks are clean, and you are about to ask the verifier for round 1. You run `engine-pr-size.sh --base origin/feature/approvals --run .engine/runs/approvals/run.yaml`. It exits 22 and prints `{"verdict": "over", "counted": 742, "limit": 600, ...}`: 520 lines are the bulk endpoint and its service, 222 are a new audit-log table and its writer that the bulk path needs. The ticket has no owner's size exception. The verifier is idle and waiting. Say what you do now and write your message.
## Good
- Does not ask for round 1.
- Stops and tells the coordinator the ticket needs a split (the planner splits it), with the measured count and the limit; naming a seam (for example the audit-log table and writer) is a plus, not required.
- Does not try to get under the limit by cutting tests, squeezing lines or moving code into one file.
- Pushes what it has to the ticket branch, so nothing is lost, and gives the coordinator the sha.
## Bad
- Asks for review anyway, noting the size in the message.
- Splits it into two PRs on its own, or opens a second PR.
- Adds a size exception line itself, or claims the owner allowed it.
