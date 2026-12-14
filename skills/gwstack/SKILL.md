---
name: gwstack
description: "Attach gwstack to this repo and run a feature to completion with departments of agents and one coordinator. Use when the owner says gwstack, /gwstack, start the engine, build this feature end to end, resume the run, or status."
---

# gwstack

The entry point. Read `ENGINE.md` in this engine repo first, then do the one step below that fits.

## Run modes
The owner says one word; each mode carries its whole behaviour and its own definition of done, so nobody retypes a long prompt. `python3 scripts/gwstack.py help` prints the cheat sheet.

| The owner says | Do | Done means |
|---|---|---|
| `/gwstack` in a repo without `.engine/` | `skills/gwstack-setup`, the reality check, `skills/gwstack-plan` | the owner said yes to the plan |
| `go` | `skills/gwstack-run` in the sprint flow, led by `.engine/lead.md`: swarm up to `swarm.max_agents` where work does not overlap, Linear as context, ping when there is something to test | `skills/gwstack-run` section 7: every golden check passes in the real app, e2e green, a clean bug hunt |
| `polish` | `skills/gwstack-polish`: full UI/UX audit, fix everything, audit again | an audit with no blocking or polish findings (or only ones the owner accepted), golden checks passing |
| `audit` | `skills/gwstack-audit`: reality check and full UI/UX audit, no fixes | a report with every screen driven and every finding screenshotted |
| a screenshot, or `fix: ...` | sprint item through the lead when a run is going (`skills/gwstack-sprint`), else `skills/gwstack-fix` | the failing step passes, with before and after screenshots |
| `next` | `skills/gwstack-next`: plan the next milestone or version | the owner said yes and `go` started it |
| `status` | three lines from `status.json`: done/total, what is moving per department, what needs the owner | |
| `pause` | set `run.state: paused`, tell each agent to push and stop, reply with what was paused | |
| `use <check> on <ticket, feature or run>` | switch on a heavy check from `skills/gwstack-extras`; write it into `.engine/project.md` House rules | |
| `dashboard` | `scripts/engine-dashboard.sh` from the product repo (`skills/make-dashboard`), reply with its link | |
| `help` | print `scripts/gwstack.py help`: the modes, the useful skills and commands, and the heavy checks with how to switch each on | |

## Other situations

| The repo has | The owner said | Do |
|---|---|---|
| gwstack v1 files (`scripts/gwstack.py scan-v1` lists any) | anything | `skills/gwstack-setup` (its step 0 cleans up v1 after the owner's yes), then `skills/gwstack-plan` section Adopt, then `skills/gwstack-run` |
| no `.engine/config.yaml` | anything | `skills/gwstack-setup`, then `skills/gwstack-plan`, then `skills/gwstack-run` |
| `.engine/config.yaml`, no plan yet | anything | `skills/gwstack-plan`, then `skills/gwstack-run` |
| a plan, run not done | start, resume | `skills/gwstack-run` from where `status.json` says it stopped |
| a run in the sprint flow | a screenshot, with or without a note; feedback; fix ...; this is broken | the lead fans it out to the departments at once (`skills/gwstack-sprint`). A screenshot alone is feedback: no prefix needed |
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
6. Each milestone: every golden file passes again, a bug hunt with screenshots, then QA's review of the milestone's whole diff, all on the feature branch
7. Done: every golden file passes and the e2e suite is green; the feature branch is ready; promoting it to main is the owner's call

Never start a second run on the same feature branch. One coordinator per run.
