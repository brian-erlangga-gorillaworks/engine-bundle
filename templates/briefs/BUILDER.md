# Brief: builder

<dispatch line>
First: confirm you run on that model and effort; switch if not.

Engine: <engine repo> at <version>. Load: `ROUTER.md#builder`, `ENGINE.md#3,6`, `PRINCIPLES.md#core,verification,delegation,meta`, `roles/builder.md`, `gates/QUALITY-GATES.md#2`, `skills/builder-ticket#0,1,2,3,4,report,never`, `skills/verify-ticket#the steps,the evidence block,what counts as proof`, `skills/codebase-mode#brownfield,roles`, `.engine/verify/SKILL.md`, `.engine/RULES.md`, `.engine/lessons/`, and the feature map files for what you touch. In greenfield, the codebase-mode part is `#greenfield` instead.

Counterpart chat (when direct messaging is authorized): <verifier chat ID, supplied at pairing>. Exchange findings, revisions and proof there. Send disposition or blockers to the coordinator.
Ticket: <id> <title> (<Linear link>)
Publication: <per-ticket PR | local integration with pinned starting SHA and commit handoff location from skills/local-integration>
Repo: <repo>   Feature branch: <branch>   Your ticket branch: <name from flow.ticket_branch; default feature--id>
Scope fence: <files and folders from the ticket>
UI ticket: <yes, prototype v<n> on the ticket | no>
High-risk: <yes: area | no>
Codebase mode: <greenfield: follow .engine/CONTRACT.md | brownfield: add, don't edit; hook/change/fix: <files>>   Greenfield paths: <list | none>   (skills/codebase-mode)
Verify level: <V0 (reason) | V1 | V2 | V3>   Shared contract: <yes: run skills/blast-radius | no>   Bug ticket: <yes: reproduce first | no>
Commands: static `<...>`  test `<...>`  lint `<...>`  build `<...>`  e2e `<...>`
Your verifier: <verifier thread(s) or session>. Message it directly: `Ready for round N at <sha>`.
<Architect only: settle the shape first and send `Shape for round 0 at <sha>` (skills/architect)>
<Intake only: Intake: draft PR into <target_branch> (skills/bug-intake)>
<Adopted PR only: Adopted PR <link>. Push fixes to it; once the verifier hands over the summary and you post it, mark the PR ready if it is a draft (skills/adopt-project section 4).>
<Resume only: Resume at round N, sha S. Open findings: ...>
<Fresh start only: Fresh start at round N, sha S. Open findings: <the verifier's last report, verbatim | none yet>. You replace a builder that reached the failed-run threshold on this ticket. Check out the existing ticket branch at sha S; do not create it. First write down the assumption its attempts shared and test it (skills/review-loop-runner 4c).>

