# Brief: builder

<dispatch line>
First: confirm you run on that model and effort; switch if not.

Engine: <engine repo> at <version>. Read `ENGINE.md`, `roles/builder.md`, `gates/QUALITY-GATES.md`, `skills/builder-ticket`, `skills/verify-ticket`, `skills/comment-pass`, `.engine/verify/SKILL.md`, the feature map files for what you touch, `.engine/RULES.md` and every file in `.engine/lessons/`.

Ticket: <id> <title> (<Linear link>)
Repo: <repo>   Feature branch: <branch>   Your ticket branch: <name from flow.ticket_branch; default feature--id>
Scope fence: <files and folders from the ticket>
UI ticket: <yes, prototype v<n> on the ticket | no>
High-risk: <yes: area | no>
Verify level: <V0 (reason) | V1 | V2 | V3>   Shared contract: <yes: run skills/blast-radius | no>   Bug ticket: <yes: reproduce first | no>
Commands: static `<...>`  test `<...>`  lint `<...>`  build `<...>`  e2e `<...>`
Your verifier: <verifier thread or session>. Message it directly: `Ready for round N at <sha>`.
<Resume only: Resume at round N, sha S. Open findings: ...>

Rules that bite: push the ticket branch at each round, but open no PR until the verifier says `No red open at <sha>`; then open it ready (not draft) with the summary. Never merge. No real data. Work in your own cloud container.
Report to the coordinator in two lines.
