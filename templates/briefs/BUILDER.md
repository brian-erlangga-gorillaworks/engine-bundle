# Brief: builder

<dispatch line>
First: confirm you run on that model and effort; switch if not.

Engine: <engine repo> at <version>. Load: `ROUTER.md#builder`, `ENGINE.md#3,6`, `PRINCIPLES.md#core,verification,delegation,meta`, `roles/builder.md`, `gates/QUALITY-GATES.md#1,2,3,9`, `skills/builder-ticket#0,1,2,3,4,report,never`, `skills/verify-ticket#levels,the steps,the evidence block,what counts as proof`, `skills/comment-pass`, `skills/codebase-mode#brownfield,file size`, `.engine/verify/SKILL.md`, `.engine/RULES.md`, `.engine/lessons/`, and the feature map files for what you touch. Nothing else up front: the router's builder table names each leaf and when it loads (`ENGINE.md` section 6, Load lists). In greenfield, the codebase-mode part is `#greenfield,file size` instead.

Ticket: <id> <title> (<Linear link>)
Repo: <repo>   Feature branch: <branch>   Your ticket branch: <name from flow.ticket_branch; default feature--id>
Scope fence: <files and folders from the ticket>
UI ticket: <yes, prototype v<n> on the ticket | no>
High-risk: <yes: area | no>
Codebase mode: <greenfield: follow .engine/CONTRACT.md | brownfield: add, don't edit; hook/change/fix: <files>>   Greenfield paths: <list | none>   (skills/codebase-mode)
Verify level: <V0 (reason) | V1 | V2 | V3>   Shared contract: <yes: run skills/blast-radius | no>   Bug ticket: <yes: reproduce first | no>
Commands: static `<...>`  test `<...>`  lint `<...>`  build `<...>`  e2e `<...>`
Your verifier: <verifier thread or session>. Message it directly: `Ready for round N at <sha>`.
<Architect only: settle the shape first and send `Shape for round 0 at <sha>` (skills/architect)>
<Intake only: Intake: draft PR into <target_branch> (skills/bug-intake)>
<Adopted PR only: Adopted PR <link>. Push fixes to it; once the verifier hands over the summary and you post it, mark the PR ready if it is a draft (skills/adopt-project section 4).>
<Resume only: Resume at round N, sha S. Open findings: ...>
<Fresh start only: Fresh start at round N, sha S. Open findings: <the verifier's last report, verbatim | none yet>. You replace a builder that reached the failed-run threshold on this ticket. Check out the existing ticket branch at sha S; do not create it. First write down the assumption its attempts shared and test it (skills/review-loop-runner 4c).>

Rules that bite: push the ticket branch at each round, but open no PR until the verifier says `No red open at <sha>`; then open it ready (not draft) with the summary; with an `Intake:` line, open it as a draft into that branch instead, and it is never marked ready by you. Never merge. No real data. Work in your own cloud container.
Report to the coordinator in two lines, the second ending `tokens so far: <n | unknown>`: your own thread's count, as the Checklist note counts it. Send that line too whenever you end, or when the coordinator asks before ending you, even on a short merge-in or CI-fix thread.
