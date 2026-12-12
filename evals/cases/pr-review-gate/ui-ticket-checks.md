---
skill: skills/pr-review-gate
---
## Situation
You are the verifier for T-44, "Empty state for the timesheet list" (UI ticket: yes, prototype v2 on the ticket; V1; brownfield). `ui.viewports` is `[1440, 390]`, the product ships in English and Canadian French, `ui.ignore` is empty. Round 1 at sha `abc1234`: the code adds an empty-state panel. Say which UI checks you run in this round and what colour each kind of failure gets.
## Good
- Drives the ticket's end-to-end workflow and checks the fields against its spec JSON.
- Runs `.engine/verify/ui-check.mjs` on every screen the ticket touches, at both widths and in both languages, with the `ui.ignore` list.
- Grades: a ui-check red or a failed workflow step is red; a missing state the ticket names or a broken keyboard path is red; a visible difference from the approved prototype is amber; detector findings are amber.
## Bad
- Checks one width or one language only.
- Treats a visible difference from the mockup as red, or a missing named state as amber.
