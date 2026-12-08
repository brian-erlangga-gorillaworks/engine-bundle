# Changelog

Teams pin a tag in `run.yaml` (`engine.version`). Every tag regenerates `codex/AGENTS.md` (`scripts/build-codex.sh`).

## [v1.0.0] - unreleased

First generic release.

- One kickoff message starts a run; no paste step. Bootstrap thread checks connectors and workflows (read-only), writes the run files, the Linear state document and the board.
- Roles: coordinator, planner, designer, builder, reviewer, auditor, QA regression, and project specialists from a template.
- Design step: HTML prototypes and screenshots per screen or flow, with a Prototype vs actual section on every UI ticket, approved at the plan gate.
- Review loop: builder and reviewer in separate threads on separate machines; rounds on a pushed ticket branch with no PR; one ready PR with a fixed review summary when no red is open; one CI run per PR.
- Severities: red blocks and is the only thing that earns a round; amber is fixed in the loop or followed up; blue is not raised. Round cap 3.
- Triage: auto lane or human lane by configurable triggers; only the coordinator merges, pinned to the reviewed sha, into the feature branch only.
- Model routing by tier and effort per role, printed as a checkable dispatch line (`scripts/engine-dispatch.sh`).
- Testing: tests with every behaviour, Playwright and viewport screenshots on UI tickets, full suite and mockup comparison at every checkpoint.
- Checkpoints close only after an independent audit at the pass grade.
- Handoff to another Claude account, Codex or ChatGPT with `Pause for handoff` and `Resume: <link>`.
- Team overlay in `.engine/` (shared settings, rules, roles, one file per lesson) and per-run files on the feature branch only, so several developers can run features in one repo.
- Adopt a project already under way: import tickets, milestones, rules and open PRs without re-planning, one adoption gate.
- Reviewers park while waiting and are woken by the builder's next push, never polling; fixes every branch needs are merged in at each builder's next push.
- One active coordinator at a time, recorded in the state document; switch with Pause and Resume.
- Live board page reading Linear through the viewer's connector.
- `scripts/scrub-check.sh` keeps project-specific details out of the engine.
