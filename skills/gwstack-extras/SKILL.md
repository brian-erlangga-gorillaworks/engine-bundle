---
name: gwstack-extras
description: "Optional verification layers for a gwstack run, off by default: verifier swarm, blast radius, interrogate, formal checks, mutation tests, sampling, independent audit, comment pass, design critique. Use when the owner switches one on for a ticket or a run, or a ticket is high-risk."
user-invocable: false
---

# Extras

The core run proves every ticket on the running app, has QA review it once on another model, and runs the end-to-end smoke path after each merge. These layers add cost per ticket. Each one runs only where this page says, or where the owner names it for a ticket or a run (recorded in `.engine/project.md` under House rules).

| Layer | Default | Switch on for | How |
|---|---|---|---|
| Second QA reviewer on the other model family | high-risk tickets only (money, auth, permissions, personal data, migrations) | any ticket the owner names | The coordinator starts a second QA agent (`dispatch qa --platform <the other one>`). Both must say clean. Still 2 rounds at most. This is a second AI reviewer, never a second human: a change has at most one human reviewer (`skills/ship` section 2b). |
| Blast radius | tickets that change a shared contract (an API shape, a schema, an event, a shared type) | | QA runs `skills/blast-radius` |
| Interrogate | off | a contested design before it is built | `skills/interrogate` |
| Formal check | off | a rule that tests rarely reach (money totals, state machines, concurrency) | `skills/formal-check` |
| Mutation tests | off | high-risk logic the owner names | QA runs the repo's mutation tool on the touched files; a surviving mutant on an acceptance line is blocking |
| Sampling | off | a run whose escaped bugs worry the owner | At each milestone, QA re-drives 1 in 5 merged tickets on the feature branch |
| Independent audit | off | the end of a run the owner wants graded | `skills/independent-audit`; its findings go to Follow-ups, never new gates |
| Comment pass | off | repos whose rules ask for it | `skills/comment-pass` before QA |
| Design critique | UI tickets in a run with a design department | | `skills/design-step` and its `craft.md` |

None of these layers creates tickets. What they find goes into the round's findings (blocking only with a failing run) or into Follow-ups.

`blast-radius`, `interrogate`, `formal-check`, `independent-audit`, `comment-pass` and `design-step` were written for gwstack v1. Follow their method. Where they name v1 files, read `.engine/config.yaml` for `run.yaml` and `config.yaml`, `.engine/status.json` and the coordinator for the state document, and QA for the verifier.
