# Review rounds

Keep one history per PR. Start each new revision with the full head and base SHAs. Identify the builder, sweep, independent reviewer and CI separately. Never infer agreement from another phase. A review is independent only when a fresh reviewer has checked the relevant diff, acceptance evidence and prior fixes on this revision.

| Finding | Meaning | Effect |
| --- | --- | --- |
| 🔴 Red | Broken core flow, data loss or another release blocker | Repair and recheck |
| 🟡 Yellow | Required acceptance, accessibility, regression or coverage correction | Repair and recheck |
| 🔵 Blue | Optional nitpick or enhancement | Record for consideration. Never restart solely for this |

Include all three counts, even zeros, for each completed review. Missing evidence, timeouts, partial coverage or conflicting requirements stay explicitly incomplete. Report every finding with its priority, concise title, expected versus observed behavior, location and reproduction or test. Keep stable references across revisions. Mark an earlier finding resolved only after the original reproducer passes on the new revision. Distinguish a new variant of a rule from a reopened defect. Risk, human approval, CI and merge eligibility remain independent gates.

## In chat

At the end of every round, including a rejection, retain the log locally with the PR, head, base, round number, reviewer verdict, counts, outstanding findings, retest evidence and next action. Show the differences from the last comparable round. Preserve earlier results. A repair is pending independent recheck until the reviewer confirms it.

For a connected PR with explicit authorization for review comments, use the approved GitHub connection. Recheck repository, PR, head and base live. Update only the matching engine-owned review log, preserving earlier rounds, or create a dated entry if there is none. Include the three counts, short public evidence and any coverage limits. Exclude private data and raw logs. Verify the body by reading the exact comment back. Return its permalink. If unsure whether it posted, reconcile before retrying. For read-only, paused or unapproved work, retain a draft and report the publishing hold. A comment cannot approve, merge or move tickets.

## In the runner

An explicitly approved Notes tracker run can journal Linear progress, roll up parent status and report holds. It cannot publish to GitHub or mark delivery complete. Sweep findings are observations. Older polish has no reliable yellow or blue classification. New focused sweeps keep required fixes in bugs.json and optional suggestions in triage.json. A review with red or yellow findings cannot pass.

Connected `verify-pr` saves each independent verdict under external state in `review-rounds/` for the exact PR, head and base. After a completed review, including changes requested, preview `deliver --action review-summary --pr <number> --head <sha> --base-head <base-sha>` using the same external runner config. Inspect the public text and confirm sharing is authorized. Applying requires the matching enabled repository and feature policy with `review-summary` explicitly allowed, plus `--apply --summary-digest <preview digest>`. Publish once per distinct approved summary. Confirmed retries reuse the receipt. An uncertain write holds for reconciliation. No other delivery action grants comment permission.

## Independently testable changes

A unit is a coherent change that can be tested on its own. Give it one plan ID covering the behavior and tests. Split unrelated changes. If two tickets depend on the same unfinished contract, sequence them or combine the scope in the approved plan first. Avoid spawning agents for parent rows and administrative tasks.

```mermaid
flowchart LR
    A[Approved plan] --> B[Builder A + tests]
    A --> C[Builder B + tests]
    B --> D[Checks A] --> E[Fresh review A]
    C --> F[Checks B] --> G[Fresh review B]
    E -->|Red or yellow| B
    G -->|Red or yellow| C
    E -->|Clean or blue only| H[Integrate verified changes]
    G -->|Clean or blue only| H
    H --> I[Full checks and sweep] --> J[Final independent review]
    J --> K[QA handoff]
```

In the trusted external Codex config, map each pending plan ID to an existing positive check from the approved contract. Use stable IDs from the current plan. Reconcile the mapping whenever the contract changes. Verify isolated test state, ports and paths before permitting concurrent work. Example for the synthetic factory fixture only.

```yaml
codex:
  parallel_builders: auto
  ticket_checks:
    DEMO-2: [checks.1]
    DEMO-3: [checks.2]
```

With this mapping Python schedules the local queue, using isolated builders for eligible disjoint work. Each unit gets an allowed path list from its plan row. Each successful build runs its mapped checks at the candidate commit. Each successful check set starts a fresh reviewer immediately. Failures return to the same isolated checkout with compact evidence, subject to the existing session policy and repeat guards. A new CLI call has fresh context. A rejected unit cannot enter the combined checkout. Repeated identical failures escalate once when configured. Unknown checks, missing paths, conflicting scope, risk or unavailable verification hold the run.

Reviews overlap other builders. On a mapped run, each verified change integrates locally after the host checks its exact files, scope, size, risk and approval. A free slot can pick up newly eligible work immediately. A held sibling cannot erase accepted work. Each head and base, review, and file set stays in the external state or retained Git ref. The host rechecks the complete contract on the integrated revision before the final sweep and independent review.

Set the project's swarm.max_agents and the external codex.parallel_builders to auto to remove numeric and legacy department slot ceilings for the scoped queue. Only disjoint changes with approved independent checks can run together. Configure verification_lanes.workers as auto for independent deterministic checks using the available CPUs. Explicit numeric limits still work. A dependency chain still runs in sequence.

Use loop.verification set to feature for approved context-derived mapping, or supply codex.ticket_checks. Focused mode requires bugs.json and triage.json. The first exploration and one broad confirmation are followed by targeted retests at new descendants. Each needs a retest.json pinned to current and previous commits, earlier run IDs and observed evidence. All deterministic checks and independent final review still apply. In continuous mode only the broad searches have a fixed limit. Finite mode holds after two targeted attempts. Partial coverage holds. An identical failure or stagnant required review counts trigger the escalation policy. A repeated stall after escalation needs human attention.

Publication is off by default. Connected delivery.publish_tickets requires explicit delivery.enabled and autonomous, exact repository, feature, tickets and ticket-pr in allow. It adds a second clean local review per ticket at the same SHA and base. Direct draft and push actions are held in this mode. After integration, full proof, sweep and final clean low-risk review, only a retained exact candidate whose base is still the published feature may reach its draft. A changed base, changed blobs, unconfirmed remote write or unrelated writer requires reconciliation. Dependent changes based on unpublished local work need review against the real remote base. CI, human review and merge permissions remain separate. No automatic CI repair is implied.

For a persisted owner pause use status with the exact external config. Inspect control.repo, branch, head, stop_reason, marker and project_state. An owner-authorized resume with the same config and --resume-token from that status clears this exact pause under the writer lock. A separate stop, a changed token, an active Desk grant or a human hold requires its own resolution. This does not create a delivery grant, supply required CI jobs or start a worker.

For an existing feature with no outstanding plan rows, `codex.review_repairs: true` in focused mode adds a fresh review after deterministic checks on a repair, before another broad sweep. It defaults on in focused mode with a ticket mapping. Budget for one more session per repair. No approval or running process is changed by these options. Without a ticket mapping, the legacy builder path remains available.

Measure the same acceptance cases across revisions. Track reproduced, retested, reopened and new findings separately. An exploratory finding count measures discoveries, not remaining defects. Compare elapsed time, usage, escaped defects and manual interventions before expanding concurrency.
