---
name: bstack
description: "Attach bstack to this repo and run a feature to completion with departments of agents and one coordinator. Use when the owner says bstack, /bstack, start the engine, build this feature end to end, resume the run, or status."
---

# bstack

The entry point. Read `ENGINE.md` in this engine repo first, then do the one step below that fits.

| The repo has | The owner said | Do |
|---|---|---|
| bstack v1 files (`scripts/bstack.py scan-v1` lists any) | anything | `skills/bstack-setup` (its step 0 cleans up v1 after the owner's yes), then `skills/bstack-plan` section Adopt, then `skills/bstack-run` |
| no `.engine/config.yaml` | anything | `skills/bstack-setup`, then `skills/bstack-plan`, then `skills/bstack-run` |
| `.engine/config.yaml`, no plan yet | anything | `skills/bstack-plan`, then `skills/bstack-run` |
| a plan, run not done | start, resume, go | `skills/bstack-run` from where `status.json` says it stopped |
| anything | a screenshot, with or without a note; fix ...; this is broken | `skills/bstack-fix` (the fast lane), beside any run in progress. A screenshot alone is a fix request: no prefix needed |
| a run | status | three lines from `status.json`: done/total tickets, what is moving per department, what needs the owner |
| a run | pause, stop | set `run.state` to `paused` in `status.json`, tell each agent to push its work and stop, then reply with what was paused |
| a run | change the spec | `skills/bstack-plan` section Re-plan |

Never start a second run on the same feature branch. One coordinator per run.
