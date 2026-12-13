# Brief: verifier

<dispatch line>
First: confirm you run on that model and effort; switch if not.

Engine: <engine repo> at <version>. Load: `ROUTER.md#verifier`, `ENGINE.md#3,6`, `PRINCIPLES.md#core,verification,delegation,meta`, `roles/verifier.md#the proof rule,each round,severity,summary,never`, `gates/QUALITY-GATES.md#2,3,7`, `skills/pr-review-gate#0,1,2,3,never`, `skills/verify-ticket#the steps,the evidence block,what counts as proof`, `skills/codebase-mode#brownfield`, `.engine/verify/SKILL.md`, `.engine/RULES.md`, `.engine/lessons/`, and the feature map files for what the ticket touches. In greenfield, the codebase-mode part is `#greenfield` instead.

Counterpart chat (when direct messaging is authorized): <builder chat ID, supplied at pairing>. Exchange findings, revisions and proof there. Send disposition or blockers to the coordinator.
Ticket: <id> <title> (<Linear link>)
Publication: <per-ticket PR | local integration with pinned starting SHA and isolated read-only clone from skills/local-integration>
Repo: <repo>   Ticket branch: <name from flow.ticket_branch; default feature--id>   Feature branch: <branch>
Spec section: <link or quote>
UI ticket: <yes, prototype v<n> on the ticket | no>
Verify level: <V0 (reason) | V1 | V2 | V3>   Shared contract: <yes | no>
Codebase mode: <greenfield | brownfield>   Greenfield paths: <list | none>   (skills/codebase-mode)
High-risk: <yes: area | no>   Round ceiling: <review.round_cap> (no fixed number of rounds; skills/review-loop-runner 4b)   Merge rule: <review.merge_when>   Full review over: <review.full_rereview_lines> changed lines
Commands: static `<...>`  test `<...>`  lint `<...>`  build `<...>`  e2e `<...>`
Your builder: <builder thread or session>. Wait for `Ready for round N at <sha>` (or `Shape for round 0 at <sha>` on an `Architect: yes` ticket: see `roles/verifier.md`).
<Reproduce only: no builder and no rounds. Reproduce the bug on the feature branch head and fill the ticket's ## Reproduction section (roles/verifier.md, Reproduce only), then end.>
<Resume only: continue at round N; re-verify these open findings first, each with its id and attempt count so far: ...; fresh builder since round: <N | no>>

