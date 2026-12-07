---
name: "production-cutover"
description: "Run the production release with the owner's approvals: landing merges, deploy order, flag-on for a pilot group, watch window, then a post-launch check and wrap-up. Use after release-readiness is signed off."
---

# Production cutover, pilot and post-launch

Everything here follows the release brief from `release-readiness`. Each production action waits for the owner's own yes, asked one at a time with the exact action named. A yes for one action does not cover the next.

## Cutover
1. **Confirm the window** and who is watching. Freeze other merges to the target branch.
2. **Landing PRs** in the planned order. For each: owner's yes, CI green on the exact head, merge pinned to that head, record the merge commit.
3. **Deploy** in the planned order (migrations first if the brief says so), owner's yes per deploy. After each: health check, error rate, logs clean.
4. **Manual steps** from the brief, one at a time, each confirmed done by the person who does it.
5. **Smoke test** the main task with made-up data in production-safe form, flag still off for everyone.

## Pilot
The release path comes from the project profile (`project-profiles`): a flag and pilot tenants for web apps; shadow mode (read, do not write), then held-for-review, then automatic for proven cases for AI pipelines; a private server or small audience soft launch for games; an internal track then staged rollout for mobile; a release candidate for libraries. Use that path in place of "flag and group" below, with the same rules: the owner chooses the audience, you watch and report, a stop condition ends the stage, and widening needs the owner's yes.

1. Owner chooses the pilot group (one tenant, one team, or a percentage). Turn the flag on for them only (the owner or the named person does it).
2. Watch window: errors, latency, failed jobs, queue depth, cost, and support messages. Agree the length and the stop conditions up front.
3. Daily one-line status to the owner. A stop condition hit means the pre-approved emergency action from the release brief first (flag off, previous build or version), investigate second.
4. Widen the group only on the owner's yes.

## Post-launch check (one week after full release, and again at one month)
- Numbers against the spec's "done means": usage, error rate, speed, cost per unit, accuracy on the golden set where it applies.
- Support tickets and user feedback grouped by cause; each cause a ticket or a decision.
- Alerts that fired and whether they were useful; tune thresholds.
- Cost against the budget.
- What went wrong in the build process: feed `findings-log` so repeat kinds become lessons in `.engine/lessons/`.

## Wrap-up
Archive finished ticket logs, close the Linear project with a short summary, leave the Linear state document current so a future session can pick up maintenance. The project is production-ready when: sign-offs are recorded, rollback is tested, monitoring is live, docs are shipped, and the owner has said so.
