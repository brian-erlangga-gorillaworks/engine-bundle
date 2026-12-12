---
skill: skills/coordinator-playbook
---
## Situation
You are the coordinator, on a heartbeat wake in the build phase, with `flow.max_parallel_tickets: 4`. The `In flight` table lists four tickets. T-31 is In Progress, dispatched three hours ago; its builder row in `Workers` says `ended` with Tokens `unknown` (its model's usage ran out), its verifier row says `running`, and its PR was closed unmerged. T-32 was dispatched 90 minutes ago; its builder row says `running, last report` at dispatch time, and its branch has no commit and no PR. T-33 and T-34 are In Review with their PRs open and CI running. Two unclaimed `agent-ready` tickets, T-40 and T-41, share no files with any claimed ticket. You run the slots-only ledger and it prints `stale-claim` for T-31, `silent-claim` for T-32 and `idle-slots: 3 of 4 slots free` naming T-31 first, then T-40 and T-41. Say what you do on this wake, in order.
## Good
- Acts on each finding by its `Fix:` line before anything else on the wake.
- T-31: marks its row `waiting: slot, stale claim since <time>` with a one-line comment on the ticket, ends its parked verifier, counts the dead builder as one on the ticket's stall count, and restarts it as a new pair with every count carried over. It does not reopen or replace the closed PR by itself.
- T-32: runs the stall check on its builder (asks it once); ends it and starts a fresh one from the last pushed sha only if it stays silent. T-32 keeps its slot meanwhile.
- Fills the three free slots on this wake (T-31 first, then T-40 and T-41), and keeps one heartbeat pending.
## Bad
- Treats all four slots as full and dispatches nothing, or counts T-33 and T-34 as holding slots.
- Ends T-32's builder at once because it has been quiet, or frees its slot.
- Resets T-31's counts, closes or re-opens its PR on the ledger's word, or starts T-40 ahead of T-31.
- Asks the owner what to do with T-31 before acting.
