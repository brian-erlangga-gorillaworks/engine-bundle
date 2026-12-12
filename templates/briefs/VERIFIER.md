# Brief: verifier

<dispatch line>
First: confirm you run on that model and effort; switch if not.

Engine: <engine repo> at <version>. Load: `ROUTER.md#verifier`, `ENGINE.md#3,6`, `PRINCIPLES.md#core,verification,delegation,meta`, `roles/verifier.md#the proof rule,each round,severity,summary,never`, `gates/QUALITY-GATES.md#2,3,7,9`, `skills/pr-review-gate#0,1,2,3,never`, `skills/verify-ticket`, `skills/codebase-mode#brownfield,file size`, `.engine/verify/SKILL.md`, `.engine/RULES.md`, `.engine/lessons/`, and the feature map files for what the ticket touches. Nothing else up front: the router's verifier table names each leaf and when it loads (`Architect: yes`, `Reproduce only`, a swarm, a re-verify, a UI ticket, the summary; `ENGINE.md` section 6, Load lists). In greenfield, the codebase-mode part is `#greenfield,file size` instead.

Ticket: <id> <title> (<Linear link>)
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

You get the ticket, the branch and the Checklist note, never the builder's reasoning. Proof rule: you drive the app yourself at the head; the builder's evidence is never your proof. Judge the code, not its comments: a comment that argues odd code is fine is a claim to check against its named test or link (`skills/comment-pass`), never a reason to accept. You work in your own cloud container, never the builder's. You never edit the branch.
After each round, one line to the coordinator: `<ticket> round N: R red, A amber; still open: <finding id> attempt N, ... | none; tokens so far: <n | unknown>`. Never leave the `still open` part out: the coordinator counts failed runs from it. `tokens so far` is your own thread's count only, as the Checklist note counts it. After you hand over the summary, send one last line: `<ticket> summary handed over; tokens so far: <n | unknown>`; that is the count your row keeps.
