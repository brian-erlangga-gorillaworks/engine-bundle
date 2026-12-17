---
name: gwstack
description: "The gwstack hub: routes to the five spells (/spec, /mock, /ticket, /ship, /sweep) and handles status, pause, dashboard and help for a run. Use when the owner says gwstack, /gwstack, status, pause, dashboard, help, resume the run, or one of the old words (go, audit, polish, next, fix)."
---

# gwstack

The hub. Read `ENGINE.md` in this engine repo first, then do the one step below that fits. Building is `/ship`; everything here routes to a spell or answers about a run.

## The five spells, and the few words left here
The owner's whole surface is five spells plus three small words. Each spell is its own skill and carries its own behaviour and Done, so nobody retypes a long prompt. `python3 scripts/gwstack.py help` prints the cheat sheet.

| The owner says | Do |
|---|---|
| `/spec <idea>` | `skills/spec`: idea to ADR + PRD |
| `/reconcile` | `skills/reconcile` compares requirements, designs, tickets and evidence. Read-only on its own or between phases. |
| `/mock` | `skills/mock`: PRD to approved mockups |
| `/ticket` (`/ticket next` for the next milestone) | `skills/ticket`: the Linear project, or adopt one; attaches gwstack (`skills/gwstack-setup`) when needed |
| `/ship` | `skills/ship`: the queue selects work, builders test their changes, QA sweeps, then a fresh reviewer checks the final head before manual QA |
| `/sweep` (`--report-only`, `--fix`) | `skills/sweep`: every page and flow, every bug filed in Linear with screenshots |
| `/gwstack status` | three lines from `status.json`: done/total, what is moving per department, what needs the owner |
| `/gwstack pause` | set `run.state: paused`, tell each agent to push and stop, reply with what was paused |
| `/gwstack dashboard` | `scripts/engine-dashboard.sh` from the product repo (`skills/make-dashboard`), reply with its link |
| `/gwstack help` | print `scripts/gwstack.py help` |

**Old words still work** and map onto the spells: `go` is `/ship`; `audit` is `/sweep --report-only`; `polish` is `/sweep --fix`; a screenshot or `fix: ...` is `/ship fix: ...`; `next` is `/ticket next`; `use <check> on <x>` is `/ship use <check> on <x>`. `/evals` (`skills/evals`) is for this engine repo, not the product.

## Other situations

| The repo has | The owner said | Do |
|---|---|---|
| gwstack v1 files (`scripts/gwstack.py scan-v1` lists any) | anything | `skills/gwstack-setup` (its step 0 cleans up v1 after the owner's yes), then `skills/gwstack-plan` section Adopt, then `skills/gwstack-run` |
| no `.engine/config.yaml` | build it, start | `/ticket` (it attaches gwstack and plans), then `/ship` |
| `.engine/config.yaml`, no plan yet | anything | `/ticket`, then `/ship` |
| a plan, run not done | start, resume | `/ship`, which resumes from where `status.json` says it stopped |
| a run in the sprint flow | a screenshot, with or without a note; feedback; fix ...; this is broken | the builder groups feedback by outcome (`skills/gwstack-sprint`). A screenshot alone is feedback: no prefix needed |
| anything else | a screenshot, with or without a note; fix ...; this is broken | `skills/gwstack-fix` (the fast lane), beside any run in progress |
| a run | sprint, strict | set `flow` in `.engine/config.yaml`; agents switch at their next item |
| a repo with many worktrees | clean up worktrees | `scripts/gwstack.py worktree prune`, show the count, `--apply` on the owner's yes |
| a run | status | three lines from `status.json`: done/total tickets, what is moving per department, what needs the owner |
| a run | pause, stop | set `run.state` to `paused` in `status.json`, tell each agent to push its work and stop, then reply with what was paused |
| a run | change the spec | `skills/gwstack-plan` section Re-plan |

## The checklist the owner sees
Every run shows these steps, in this order, on the platform's progress list (or as the first message where there is none), and keeps them current:

1. Setup: five questions and, for a v1 repo, the cleanup (waiting on the owner)
2. Write the `.engine/` files on the feature branch
3. **Reality check: drive every golden file through the real UI with Playwright, screenshot every step, and log every bug** (`skills/gwstack-plan` section 0)
4. Plan (adopt the Linear project when there is one) from what the reality check found, for the owner's yes. Ticket sorting may run alongside step 3; the plan waits for step 3 to finish
5. Run the departments: in the sprint flow, each change proven and pushed to the feature branch while QA keeps it green; the owner's feedback fanned out at once
6. Each milestone: every golden file and the pipeline eval (when the feature has one) pass again, a bug hunt with screenshots, then QA's review of the milestone's whole diff, all on the feature branch
7. The loop to manual QA (`skills/ship` section 3): sweep, fix what it filed, polish, sweep again until clean
8. Ready for the owner's QA pass: every golden file and the pipeline eval pass, the e2e suite is green, the sweep is clean; promoting the feature branch to main is the owner's call

Never start a second run on the same feature branch. One coordinator per run.
