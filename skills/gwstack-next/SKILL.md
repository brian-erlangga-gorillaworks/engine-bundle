---
name: gwstack-next
description: "gwstack next mode: when a milestone or version is done, plan the next one from Linear, the follow-ups, the parked work and the last audit, get the owner's one yes, and start it. Use when the owner says next, next milestone, or next version."
user-invocable: false
---

# Next (the next milestone or version)

The planner (`python3 scripts/gwstack.py dispatch planner`). **Done means** the owner has said yes to the next milestone's plan and `go` has started it.

1. **Check the current one is done**: `skills/gwstack-run` section 7. If it is not, say what is left in three lines and stop; the owner can say `go` or ask for next anyway.
2. **Gather**: the Linear project's next milestone (its feature issues, as written), the Follow-ups list, parked tickets, the open findings from the latest `.engine/audit/` report, and what the owner has said since.
3. **Plan it** as `skills/gwstack-plan` sections 2 to 4: one issue per independently verifiable outcome, new golden checks for the new outcomes (asked of the owner in the gate message, with a suggestion for each). Reuse what Linear already has; restructure it where it is wrong, since Linear is context, not script.
4. Include the [automatic verification handoff](../ticket/SKILL.md#automatic-verification-handoff) for the new scope. Present the milestone, features, golden checks and deferred work for approval. Starting a run is separate.

A new version on the same repo keeps `.engine/` and the departments. A new feature branch is the owner's call: ask in the gate message, recommending a new branch per version.
