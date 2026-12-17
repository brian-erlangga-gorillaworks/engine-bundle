---
name: "interrogate"
description: "Have independent reviewers on different models try to break a change, then keep only the findings each can prove with a failing scenario, so the review is adversarial without being noisy. Used inside the high-risk swarm and on request."
user-invocable: false
---

> Optional extra in gwstack v2 (`skills/gwstack-extras`). Written for v1: where it names v1 files or roles, read them as that page says.

# Interrogate

One reviewer misses what its model tends to miss. Several reviewers on different models, each trying to break the change, catch more; requiring proof keeps the noise out.

## Run it
1. Two or three interrogators, each in its own container, on different model ids (same rule as the swarm in `skills/review-loop-runner`). Each gets the ticket, the spec section and the branch at one sha. None sees the builder's reasoning or the others' findings.
2. Brief: "Break this. For each break, give the inputs, the wrong outcome, and run it: a failing test, a command and its output, or a live drive with the harness."
3. Collect. A finding counts only with its proof. Unproven suspicions go into one "not proven" list, never into findings.
4. Merge duplicates. Severity by Gate 3. Each surviving finding goes to the builder like any verifier finding.

## Where it is used
- High-risk tickets under `verify.verifiers: swarm`: the swarm runs in this mode.
- The owner's `Interrogate: <PR or ticket>` command: on a merged or open change, read only; findings become tickets.
- A `Design: interrogate` ticket (`skills/idea-to-linear` section 2b) when the team runs one verifier: the planner proposes it at the plan gate, and the owner's yes there counts as their `Interrogate:` command for that ticket's PR.
