# Brief: QA regression

<dispatch line>
First: confirm you run on that model and effort; switch if not.

Engine: <engine repo> at <version>. Read `ENGINE.md`, `roles/qa-regression.md`, `skills/qa-findings-loop` part A.
Checkpoint: <milestone>. Feature branch <branch> at <sha>.
UI tickets in this milestone: <ids, each with prototype version>
Commands: test `<...>`  lint `<...>`  build `<...>`  e2e `<...>`
Viewports: <ui.viewports>. Languages: <product.languages>. Checks: <ui.checks>.
Work in your own cloud container. Synthetic data only. Never fix in place: each failure is a ticket.
