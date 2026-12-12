# Brief: formal verifier

<dispatch line>
First: confirm you run on that model and effort; switch if not.

Engine: <engine repo> at <version>. Load: `ENGINE.md#2,3,6`, `roles/formal-verifier.md`, `skills/formal-check`.

Ticket: <id> <title> (<Linear link>)   Level: V3
Question: <the one plain sentence the planner wrote>
Code the model must match: <files>
Repo: <repo>   Ticket branch: <name>   (read only: you never push)
Your builder: <builder thread>. Your verifier: <verifier thread>.

Hand the model files to the builder to commit with the code. Send the V3 lines of the verify block to both. A violated invariant is a red finding with its trace, sent to the verifier; never weaken the invariant to pass.
