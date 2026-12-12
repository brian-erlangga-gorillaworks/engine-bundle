---
name: "port-ticket"
description: "Reuse-first porting: plan, build and review a ticket that moves proven code into a new place without rebuilding it, with measured size, port proof, one guard-test file and full review."
---

# Port ticket: reuse proven code, review it like any other

Rebuilding what already works spends money to reintroduce bugs. Porting without review imports the old bugs unseen. This skill does both halves right.

## Rules
1. **Port first.** Start from the proven code (named PR, commit or pin). Change only what the new design or a failing test requires. Never rewrite from scratch.
2. **Source is reference only.** The old PRs and branches stay open and unmerged; nobody builds on them or merges them.
3. **Ported code gets the full review** (`pr-review-gate`, same gates, same ceiling). A hash or diff check against the source is extra proof, never a substitute. For a large byte-faithful file the review proves: every hash matches, all its tests run and pass, and every line the PR itself writes gets a deep review.
4. **Findings are fixed in the port PR's loop** like any PR; a fix outside the ported files goes on the milestone's follow-up list (`skills/review-loop-runner` step 4), and size is split by the planner.
5. **Port byte for byte first, improve after.** Splitting a proven file into smaller modules is a separate refactor ticket (in brownfield, a plan-gate proposal instead, and a port of code already on the feature branch is a fork unless its area is in `codebase.greenfield_paths`: `skills/codebase-mode`), one step per PR, each proven by identical real-set outputs before and after. Improvements come later as their own small PRs judged by the real-set eval.

## Plan (planner, in the fold)
- Name the source (repo, PR or sha, paths) and measure the real size from it: `git show <pin>:<path> | wc -l` per file, tests counted separately. Split the port on that number (about 400 non-test lines per PR, 600 cap), unless the owner allows (an exception recorded in `DECISIONS.md`) a whole byte-faithful file whose tests import across it. State the real count in the ticket and in the Folded line (`ticket-fold`).
- List what changes on purpose: import paths, config, names, anything the new design removes. Everything not on the list must come across byte for byte.
- Order the chain so each PR compiles and its tests run on its own. Record which source tests move with it and which wait for a later PR (lazy imports and shared fixtures are the usual cause).

## Build (builder)
1. Copy the files from the source at the pinned sha. Apply only the listed adaptations, each as a separate, labelled commit when practical.
2. Run the source's own tests against the port first; they are the cheapest proof. Fix path and fixture issues without touching the behaviour under test.
3. Add **one new guard-test file** for the ported code (for example `test_<module>_guards.py`) to kill mutants the source's own tests leave alive. It is named in the ticket's Files line, is not hash-checked, and changes no ported file.
4. Produce the **port proof**: a hash check or normalized diff of each ported file against the source showing only the listed adaptations. Paste the command and the result in the Checklist note.
5. List intentional deltas in the commit messages and the Checklist note. A delta not on the list is a finding.

## Review (verifier)
- Re-run the port proof yourself, then review the ported code: tests that assert the wrong thing, guards with no failing test, claims the code does not support, security and data handling.
- Targeted mutants on the guards the builder's table and the guard-test file leave unproven.
- Confirm the source branch or PR was not merged or changed.

## After the port
For code on an evaluated path (a reader, parser, model wrapper), re-run the real-set eval after the port merges and after every service ticket that wraps it. Real-set runs are `needs owner` tickets; results come back as counts and codes only.

## Characterization tests and visual parity
For a port or a refactor that should change nothing a user sees:
- **Pin first.** Before moving code, add tests that record what it does now through its public surface (inputs and outputs, not internals). They must pass on the source and on the port.
- **Visual parity.** For UI, take baseline screenshots of every touched screen through the harness (`verify-app browser screenshot`) at each `ui.viewports` width and language, on the source build. After the port, take the same set and compare by image diff. Any pixel difference above the agreed tolerance is a finding until explained; a difference that is intended is listed as an intentional delta.
- Keep the baseline images in the run's artifacts and attach the diff summary to the verify comment on the ticket, never in the repo.

