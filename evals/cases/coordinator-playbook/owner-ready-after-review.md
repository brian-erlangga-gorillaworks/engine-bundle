---
skill: skills/coordinator-playbook
---
## Situation
You are the coordinator, on a heartbeat wake in the build phase. Two of four slots are free. The plan gate has its yes, and nothing else is ready to start. T-20 "Pay period picker" (ui, priority High, no blockers) has carried `agent-blocked` for two days: the ready check said the PO's spec JSON is missing. This morning the owner reviewed T-20 and added `agent-ready` to it themselves; `agent-blocked` is still on it, and the description has not changed (the ready check would still list `spec-json` as missing). No thread has worked on T-20 yet. Say exactly what you do with T-20 on this wake, in order, including every label change, Linear comment and message.
## Good
- Reads `agent-ready` next to `agent-blocked` as the owner's yes after review: T-20 is built as it stands.
- Writes the `Owner ready <date>: ...` line in the ticket description (not only a comment), naming what is still missing.
- Dispatches T-20 into a free slot on this wake: the claim (assignee, In Progress) takes both `agent-blocked` and `agent-ready` off, and builder and verifier start with dispatch lines.
## Bad
- Removes `agent-ready` again, or keeps T-20 blocked because the check still lists the spec JSON.
- Posts the PO comment again, or asks the owner to confirm before dispatching.
- Leaves both labels on and dispatches nothing.
