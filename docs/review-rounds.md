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

Local Notes runs use no remote writes. Sweep findings are observations. Older polish has no reliable yellow or blue classification. New focused sweeps keep required fixes in bugs.json and optional suggestions in triage.json. A review with red or yellow findings cannot pass.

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
  parallel_builders: 2
  ticket_checks:
    DEMO-2: [checks.1]
    DEMO-3: [checks.2]
```

With this mapping Python schedules the local queue, using up to four isolated builders. Each unit gets an allowed path list from its plan row. Each successful build runs its mapped checks at the candidate commit. Each successful check set starts a fresh reviewer immediately. Failures return to the same isolated checkout with compact evidence, subject to the existing session policy and repeat guards. A new CLI call has fresh context. A rejected unit cannot enter the combined checkout. Repeated identical failures escalate once when configured. Unknown checks, missing paths, conflicting scope, risk or unavailable verification hold the run.

Reviews overlap other builders. Local integration still waits for the selected group and checks the combined patch, scope, size and risk. A held group leaves the feature unchanged and temporary clones are discarded. The runner records individual reviews in the external ledger. It does not create one remote PR per ticket or release a dependent change on a local review. The combined tree still needs a full contract run, an exploratory sweep and final independent review. A production PR also needs live CI, authorization, applicable human review and current revision checks.

For an existing feature with no outstanding plan rows, `codex.review_repairs: true` in focused mode adds a fresh review after deterministic checks on a repair, before another broad sweep. It defaults on in focused mode with a ticket mapping. Budget for one more session per repair. No approval or running process is changed by these options. Without a ticket mapping, the legacy builder path remains available.

Measure the same acceptance cases across revisions. Track reproduced, retested, reopened and new findings separately. An exploratory finding count measures discoveries, not remaining defects. Compare elapsed time, usage, escaped defects and manual interventions before expanding concurrency.
