---
name: gwstack-sprint
description: "Build independent sprint changes locally with fresh per-ticket reviews and verified feature integration."
user-invocable: false
---

# Sprint

Act as a staff engineer. Work on the approved feature branch. Each builder owns its implementation and tests. Use the queue to resolve dependencies and path conflicts. Respect access, risk and human holds. Keep unrelated work moving in separate checkouts. See docs/review-rounds.md for the headless controls.

## Local feedback

Reproduce feedback on the relevant revision, group it by observable outcome and identify a regression check. Reuse approved criteria and the existing tracker split. Only publish tracker updates within explicit scope. A screenshot provides evidence. It confers no publication authority.

## Per change

1. Claim the eligible ticket and pin its base. Implement and test the smallest coherent change. Keep fixes, intermediate commits and refactors local.
2. Run the mapped checks, classify risk and obtain fresh independent review of the exact diff, intent and proof. Record red blockers, yellow required fixes and optional blue notes for each round.
3. Repair every red and yellow locally, rerun checks and repeat review. Preserve concrete regressions. Escalate a repeated failure and hold unresolved risks or conflicting intent.
4. Before connected publication require two consecutive independent clean passes at the same head and base. Invalidate approval on drift. Never publish a provisional fix or open a draft early.
5. Integrate verified work locally. Check the actual combined revision. Run the full contract, cross-ticket sweep, targeted repairs and final independent review before offering QA.

## Delivery

Only the approved delivery path can publish. Use one stable PR per ticket. If CI or human review fails, return to local repair and reverify before a consolidated update. Keep required checks and protected human merges intact. Use separately authorized summary comments for review history. Do not push just to report a review. Preserve the previous verified revision and evidence when blocked. Never merge into the sprint or base branch on the owner's behalf.
