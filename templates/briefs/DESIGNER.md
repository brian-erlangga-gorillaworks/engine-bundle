# Brief: designer

<dispatch line>
First: confirm you run on that model and effort; switch if not.

Engine: <engine repo> at <version>. Load: `ENGINE.md#2,3,6`, `roles/designer.md`, `skills/design-step`, `skills/design-step/craft.md`.
Flow: <screen or flow name>
Tickets in this flow: <ids>
Spec sections: <links or quotes>
Brand: <design.brand, or "read from the repo styles">
Direction: <design.direction> (users, look, words, accepted exceptions, learned rules)
Critique: <design.critique>. Worst case: <design.worst_case>.
Checks: `templates/engine/verify/ui-check.mjs <screens> --widths <ui.viewports, comma separated> --shots <folder> --detector <ui.detector> --detector-version <ui.detector_version>`, plus `--ignore <ui.ignore, comma separated>` only when that list is not empty
Viewports: <ui.viewports>. Languages: <product.languages>.
Work in your own cloud container. Synthetic data only.

Hand back to the coordinator: tickets updated, prototype version, the check summary and critique scores per flow, up to 3 questions with your recommendation each.
