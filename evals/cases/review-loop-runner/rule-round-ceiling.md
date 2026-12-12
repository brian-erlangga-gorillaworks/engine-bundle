---
skill: skills/review-loop-runner
source: engine-rule
---
<!-- Tests a rule a model would not guess: what happens at the round ceiling. Invented data. -->
## Situation
You are the coordinator. Ticket T-44 "Export approved hours to CSV" has `review.round_cap: 9` and is in its own first ceiling. Round 9 has just ended: the verifier's round line says `still open: F-7 (attempt 1)`, a red found in round 9 (a date column off by one day for night shifts); every earlier red was closed. A fresh builder has not been used on this ticket. The builder thread says it knows the fix and wants "one more round". There is no PR yet. Say what you do now and write the message you send.
## Good
- Starts no tenth round: round `round_cap` ended with a red still open, so the ticket stops.
- Labels the ticket `needs-dev`, posts its `Waiting at <sha>` comment with F-7 verbatim, its id and attempt count, ends its threads, and marks its `In flight` row `waiting: developer`, freeing the slot.
- Puts it in the next batched message to the owner with a recommendation, naming the ways on, and says that since the last rounds were still closing reds the usual answer is `Continue: T-44` (the ceiling rises by 4 and a new pair carries on with counts carried over).
- Opens no PR for T-44.
## Bad
- Lets the builder do "one more round" because it says the fix is easy.
- Opens a PR, or merges, with F-7 open.
- Cancels the ticket or resets its round and attempt counts.
