---
name: gwstack-polish
description: "gwstack polish mode: run the full UI/UX audit, fix every finding with the departments in sprint flow, prove each fix with before and after screenshots, and audit again until it comes back clean. Use when the owner says polish, or wants the UI finished."
user-invocable: false
---

# Polish (audit, fix everything, audit again)

The lead runs it (`.engine/lead.md`, `skills/gwstack-sprint`). **Done means** a full audit (`skills/gwstack-audit`) comes back with no blocking and no polish findings, or only those the owner accepted by name, and every golden check passes.

1. **Audit.** Run `skills/gwstack-audit` in full.
2. **Fan out.** Each finding becomes a sprint item for the department that owns the screen, grouped by screen so one agent fixes one screen at a time. Up to `swarm.max_agents` agents at once, never two on the same files.
3. **Fix with proof.** For each item: the failing Playwright step where it can be asserted, the fix through the repo's design system (tokens and components, not one-off styles), and before and after screenshots at every viewport and language. Commit to the feature branch; QA keeps it green as in the sprint flow.
4. **Ping the owner** after each batch of screens: `Ready to test: <screens>`, with the after screenshots.
5. **Audit again**, the whole app, not just the touched screens. Fixes can break neighbours. Up to `limits.hunt_passes` (3) passes. What is left after the last pass goes to the owner as one list, each with a recommendation: fix now, or accept.

Owner feedback during polish joins the queue as items, as in the sprint flow.
