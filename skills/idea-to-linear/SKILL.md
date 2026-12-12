---
name: "idea-to-linear"
description: "The planner's cut: turn a spec into a ready-to-build Linear project with milestones as checkpoints, PR-sized tickets written to the issue standard (goal, acceptance criteria, Loop section, PO mockups on UI tickets, verified repro on bugs), real blockers, the ready check's agent-ready or agent-blocked label, and the engine's standing rules in the description."
---

# Idea to Linear

The planner runs this at kickoff, on the strongest tier at high effort. Input: the spec from `run.yaml` and the Linear project from the kickoff (it exists, or setup created it from the feature's root issue; never create another). Linear is required. With a root issue, every ticket you cut sets the root as its parent issue (`skills/issue-standard` section 7).

## 1. Understand before ticketing
- Read the whole spec. It wins over chat.
- Read the feature branch: what exists, what can be reused, the stack, the commands. Note existing code worth porting.
- Questions only when the answer changes the plan (who the users are, a hard rule, a repo). At most 3, each with your recommendation; they go into the plan gate message, and you plan on your recommendation meanwhile.

## 2. Structure
- **Milestones:** 3 to 6 vertical slices, each something a user can see or test. Each milestone ends in a `checkpoint` ticket (no code; labelled `checkpoint`; closed by the coordinator when QA, re-plan and the audit pass). It is blocked by every ticket in its milestone and blocks the first tickets of the next.
- **Tickets:** one ticket is one PR in one repo of about 400 non-test lines (over 600 is split), cut by the rules in section 2c, written to the issue standard (`skills/issue-standard`, template `templates/linear/ISSUE.md`): Goal, Acceptance criteria, Done check, Out of scope, Questions and the `## Loop` section, plus `## Prototype vs actual` on UI tickets and `## Reproduction` on bugs. Each has:
  - a plain-language goal and the user it serves, one the builder can work through to completion;
  - acceptance criteria a verifier can check, and a **done check**: a command, test or drive that passes or fails ("work on it for a day" is not one);
  - **Proof boxes:** `[ ] unit` `[ ] live` (the harness drive, always for behaviour), and `[ ] perf` where speed matters, each naming the number or behaviour wanted. Tests alone never tick live;
  - **Design:** how much design the ticket deserves, with a one-clause reason, from the table in section 2b: `none`, `architect`, `arena` or `interrogate`. Most tickets are `none`. `Prototype first: <question>` is added when running code can settle an open question before the plan gate;
  - `Architect: yes` on every ticket whose `Design:` is not `none` (`skills/architect`), with `Doc first: yes` when it adds code other tickets will call; a real design fork goes to `skills/arena` before the plan gate;
  - **Tests:** what proves it (unit, integration, Playwright path for UI);
  - **Verify:** `V0` (with the reason), `V1`, `V2` or `V3` (`skills/verify-ticket`). V2 and V3 list their properties as plain sentences. V3 (only when `verify.formal` is not `off`) names the one-sentence question the formal check answers; under `propose` it is marked "V3 proposed" for the plan gate;
  - **Shared contract:** yes or no (`skills/blast-radius`); with yes, every contract file outside the scope fence goes on the Loop's `Outside fence allowed:` line, in backticks with why; **Bug:** yes when it fixes a bug (the builder reproduces first);
  - **Scope fence:** the exact files or folders it may touch, in backticks, including the test and e2e files it adds; a path inside them it must not touch as `!path`. The first UI ticket, when the repo's `.engine/verify/ui-check.mjs` is missing or differs from the engine's, also gets `.engine/verify/` and the package manifest and lockfile on its `Outside fence allowed:` line, for `axe-core`; so does a ticket that touches start-up, seed or sign-in, for the harness (`skills/verify-harness` section Maintain). Brownfield: the new files to create, and each existing file as `hook:`, `change:` or `fix: <file>, <what>`; greenfield: the feature folder, its registration point and `.engine/CONTRACT.md` (Writers or Layout rows, append only) (`skills/codebase-mode`);
  - blockers as real blocked-by links;
  - a Linear priority (it sets the queue order) and its milestone;
  - `ui` label when it changes a screen (the PO's screenshot, prototype version, spec JSON and e2e workflow go in its `Prototype vs actual` section; `skills/design-step` section A); `bug` label on a bug (`Reproduction` section, reproduced twice by a verifier thread before it is ready); `high-risk` label when it touches `review.high_risk_areas`;
  - `Hard stops: none` in the Loop section, or the hard stop that keeps it for a person (`skills/issue-standard` section 2);
  - "port from <commit>: <files>" when code is reused;
  - an `Agent notes` collapsible section at the end for implementation detail.
- **Ticket 0** when the repo has no test runner, lint, static check, or e2e setup, or no `.engine/verify/`: set them up, fill `ci.commands` (including `static`) in `.engine/config.yaml`, and build the verify harness and the first feature map files (`skills/verify-harness`, nine-step check). In a repo with no app yet, ticket 0 also builds the walking skeleton the harness drives (`skills/verify-harness` step 0). It blocks every behaviour ticket. In brownfield ticket 0 sets up only what is missing, with build-file edits listed as hooks and any new lint or static rule run on new files and changed lines only; it adds no architecture rules, folder moves or formatting to existing code.
- **Contract ticket** in greenfield (or when `codebase.greenfield_paths` is set) while `.engine/CONTRACT.md` is missing, still the template, or does not yet cover a greenfield folder: right after ticket 0, `Architect: yes`, blocking every feature ticket in its scope. It writes the contract and sets up what it promises (`skills/codebase-mode`).
- **Brownfield:** no refactor tickets. A feature that cannot be added without restructuring existing code goes to the owner as a plan-gate question with your recommendation. Greenfield: a shared-root change, a new legacy adapter or a contract exception is its own ticket, `Architect: yes`.
- **`needs owner` tickets** for anything only a person can do or decide: real data, accounts, tokens for private package feeds in the cloud environment, external services, legal copy. Synthetic data is the default for everything else.
- **Cross-repo work:** one ticket per repo, linked, the contract ticket first.
- Check for duplicates before creating anything.

## 2b. How much design a ticket deserves
Most changes need no design step at all. Write the level on the ticket as `Design: <level>, <why>`. When more than one row fits, the lowest row in the table wins. Spending a level the ticket did not need is as much a planning mistake as skipping one it did.

| The ticket | Design | What happens |
|---|---|---|
| A change inside one module with an obvious shape: a label, a rule, a field, a bug at its cause | `none` | Build and review. The verifier's gate is the design check. |
| Crosses a module boundary, adds a type others use, changes a shared contract, or you cannot name its files with confidence | `architect` | Types and signatures first, round 0 with the verifier (`skills/architect`) |
| A real fork: two or three shapes all defensible, and the choice is costly to undo | `arena` | Two or three small prototypes compared before the plan gate (`skills/arena`); the ticket that builds the winner is built as `architect` |
| High-risk and hard to test by example: money, permissions, state that many orders can reach | `interrogate` | Built as `architect`, then reviewers on other models try to break it (`skills/interrogate`). Under `verify.verifiers: swarm` the swarm does this on its own. Under the default of one verifier, nothing extra is dispatched: put it in the plan gate as a proposal ("run Interrogate on <ticket> once its PR is open"), and the owner's yes there is their `Interrogate:` command |

`Design:` says how much and why; `Architect: yes` is the flag threads act on (round 0). The two never disagree: `none` carries `Architect: no`, and every other level carries `Architect: yes`. A ticket cut before this line existed reads as `none`, or as `architect` where it carries `Architect: yes`.

**Prototype first** is separate from the level and can go with any of them. An open question that running code can answer (is it fast enough, does the library do this, does the screen work with real lengths) is answered before the plan gate, not asked: add the line `Prototype first: <the question>` to the ticket. It runs by the rules of `skills/arena` with one entry: a separate builder thread the coordinator starts, on a throwaway branch that is never merged and never opened as a PR, synthetic data only. A screen question goes to the PO as a question on the UI ticket (or to the designer's prototype under `design.source: designer`). The planner never writes it. Bring the owner the result, not the question.

A coverage job (the same check over many files, a migration of every caller) is not a design question: cut it as tickets of one pattern each and let `skills/correct` hold the pattern.

## 2c. Cutting rules
A run is slow when its plan keeps growing, not when its tickets are slow. Cut so the plan holds:
- **One requirement, one ticket.** The same change in many places (a touch-target size on every control, one guard on every reader step) is one ticket, split only when it passes about 600 lines, and then by size, never by place. One ticket per screen, control group or file is the wrong cut.
- **Fits in tasks.** A builder works a ticket as at most `cut.tasks_max` (default 5) tests-first tasks. A ticket that needs more is cut again now, not split mid-run.
- **Proof is planned, not discovered.** For every ticket, name what its done check and live proof run on: the harness ticket 0 builds, an existing environment, or another ticket in the plan. Setup a proof needs that does not exist yet (a harness, a service, an isolated environment, an operating system) is its own sized ticket in the right milestone before the plan gate, blocking the tickets whose proof needs it. A proof whose setup costs more than the feature work it proves goes to the plan gate as a question with a cheaper proof as your pick. Mid-run, setup is capped (`cut.setup_overrun`, `skills/coordinator-playbook` section 4).
- **Findings stay with their ticket.** Review findings are fixed in the ticket that raised them when they stay in its files; the rest go on the milestone's follow-up list, never one ticket each (`skills/review-loop-runner` step 4).
- **Every ticket has a home.** A parent (the ticket it came from, else the root issue when the run has one, else none) and a milestone, always, except `Intake:` tickets and the follow-up list tickets, which stay out of every milestone. Tickets created after the plan gate also carry `Origin:` (`skills/coordinator-playbook` section 4), so the checkpoint can count how much the run grew its own plan.

## 3. The project description
Add an `Engine` section (keep what the owner wrote above it): the feature branch link, the board link, the line `Plan gate: open. No ticket here is claimed, agent-ready or not, until this says yes.` (the coordinator changes it to `Plan gate: yes <date>` at the owner's yes; with `flow.plan_gate: false`, write that from the start), and these rules in plain words:
1. Each ticket is built by one builder and reviewed by a separate verifier on another machine, for as many rounds as it takes (a builder stuck repeatedly on one blocker, by default twice, is replaced once; `review.round_cap` is a far ceiling). Only blockers (red) earn a round. One PR per ticket, opened when review is clean.
2. The builder checks the ticket against the code before starting and stops on a mismatch.
2b. One requirement is one ticket. Review findings outside a ticket's files go on the milestone's follow-up list, not into new tickets. Every new ticket has a parent, a milestone and an `Origin:` line, and the owner decides when a milestone grows past `cut.growth_ask` (default a quarter) of its planned tickets.
3. A PR touches only its ticket's files. Shared changes are listed and reviewed.
4. Rulings rewrite the ticket text; they never pile up as comments.
5. Tests come with every behaviour. Missing tests block.
5b. Every behaviour is proved by driving the running app, by the builder and again by the verifier. Bugs are reproduced before they are fixed, and fixed at the cause.
5c. Questions never stall the work. A business question gets the best answer built and a `needs-po` tag for the PO; an engineering question takes the recommended solution, written on the ticket. Only `agent-ready` tickets are built; `agent-blocked` says what is missing.
6. No real data anywhere.
7. The codebase mode (greenfield or brownfield) and what it means for this repo, in one line (`skills/codebase-mode`).

## 4. Order
Make the dependency chain explicit with blockers. Tickets that share no files run in parallel; contract changes run alone. Then run `skills/ticket-fold` on the first batch (the tickets that can start now); the fold runs the ready check: `agent-blocked` with its comment, or a pass written in the Folded line with `agent-ready` added by you (once its blockers have merged; `skills/ticket-fold` 7a). No ticket waits for a person to label it.

A bug ticket without a reproduction gets one before it is ready: the coordinator dispatches a verifier thread for `skills/verify-ticket` step 3, which fills the `Reproduced:` line. A UI ticket without the PO's material gets the ready check's comment, tagging the PO; it is not drawn by the engine (`skills/design-step` section A).

## 5. Hand back
To the coordinator: the project link; milestones with ticket counts; UI tickets grouped by screen or flow, each with what the PO still has to supply (or, under `design.source: designer`, for the designer); the first batch folded, each `agent-ready` or `agent-blocked` with its missing parts; `needs owner` tickets; questions with recommendations. Do not copy the plan anywhere else.
