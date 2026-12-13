# Brief: QA regression

<dispatch line>
First: confirm you run on that model and effort; switch if not.

Engine: <engine repo> at <version>. Load: `ENGINE.md#2,3,6`, `roles/qa-regression.md`, `skills/qa-findings-loop#a,properties,fuzz pass,rules`, `skills/verify-harness#maintain,never`, `.engine/verify/SKILL.md`, `.engine/feature-map/README.md`.
Checkpoint: <milestone>. Feature branch <branch> at <sha>.
Target-platform playtest when due: <build and revision, platform, driver, path, evidence or pending dependency>
UI tickets in this milestone: <ids, each with prototype version>
Commands: static `<...>`  test `<...>`  lint `<...>`  build `<...>`  e2e `<...>`
Property runs: <on: screens touched this milestone | off>. Fuzz pass: <on: input boundaries touched this milestone | off>. Formal models to rerun: <paths | none>.
Viewports: <ui.viewports>. Languages: <product.languages>. Checks: <ui.checks>.
For milestone regression, work in your own cloud container. Synthetic data only. Never fix in place: each failure is a ticket.
