# Brief: planner

<dispatch line>
First: confirm you run on that model and effort; switch if not.

Engine: <engine repo> at <version>. Load: `ENGINE.md`, `PRINCIPLES.md`, `roles/planner.md`, then the skill the task below names.
Run: `.engine/runs/<feature-slug>/run.yaml` on <feature branch>.
Spec: <link>
Linear project: <link> (exists; do not create another)
Task: <kickoff cut with skills/idea-to-linear then skills/ticket-fold on the first batch | checkpoint <milestone> re-plan with skills/checkpoint-replan | spec mismatch on <ticket>>
Settings that matter: review.high_risk_areas = <list>; ui.viewports = <list>; product.languages = <list>; verify.formal = <off | propose | required>; verify.formal_proofs = <off | propose>; verify.fuzz = <checkpoint | off>; harness present: <yes | no: ticket 0 first>; codebase.mode = <greenfield | brownfield>, greenfield_paths = <list>.

Hand back as `roles/planner.md` says. You never write product code.
