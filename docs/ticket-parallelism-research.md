# When parallel builders help

## Decision

Plan for **time to an integrated, verified revision**. Use one builder per independently testable outcome and a fresh reviewer when that outcome is ready. Keep scheduling, eligibility, evidence and integration in code. The [ticket procedure](ticket-cuts.md) tells the planner how to compare proposals. A second builder earns its place when its work can pass independently and the saved time outweighs added checks, review, integration and likely repairs.

## What the sources support

### Who can read, write and repair

Reviewed December 16, 2026. [OpenAI's Codex subagent guidance](https://developers.openai.com/codex/subagents/) cautions that parallel editing can cause conflicts. The [Claude Code team guidance](https://code.claude.com/docs/en/agent-teams) identifies shared files and tightly dependent work as poor fits for parallel sessions. [Cursor's published pstack swarm skill](https://github.com/cursor/plugins/blob/main/pstack/skills/swarm/SKILL.md) assigns separate writable outputs and specifies revisions for verification. None establishes an optimal universal worker count.

OpenAI's [February 11 harness report](https://openai.com/index/harness-engineering/) describes per-worktree application instances. Anthropic's [February 5 compiler experiment](https://www.anthropic.com/research/building-c-compiler) isolated failures with a trusted reference when workers kept addressing the same failure. Our interpretation is to give each independent worker the full approved checkout, a separate writable output and a way to disprove its local result. Reconcile newly integrated sibling changes before another repair. A joining builder can fix both sides only after their owners finish and within explicitly granted paths.

For example, a caller cannot distinguish a timed-out write from a successful write whose response was lost by looking for the same title. [Amazon's Builders' Library](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/) explains intent and late requests. [Stripe's idempotency reference](https://docs.stripe.com/api/idempotent_requests) documents one concrete retry protocol. For the in-memory pilot the protocol keeps one caller-generated key per logical operation and checks replay, changed arguments, deletion and distinct identical titles. There is no claim of durable protection across restarts. A persistent service needs atomic state and deduplication at its own transaction boundary.

[Anthropic's January 9 eval guidance](https://www.anthropic.com/research/demystifying-evals-for-ai-agents) distinguishes an agent's report from the resulting state. [GOV.UK's benchmarking guidance](https://www.gov.uk/service-manual/measuring-success/usability-benchmarking-a-website-or-whole-service) includes false completion and user effort. Compare actual stored identities and counts after reload. Record false success, abandoned tasks and time alongside automated checks. Browser fixtures can disprove client behavior, but real service integration and human evaluation remain separate evidence.

### Scheduling and verification evidence

| Source | Useful evidence | Application here |
|---|---|---|
| [Lauren Tan's pstack](https://github.com/cursor/plugins/blob/main/pstack/README.md), [autopilot-full](https://github.com/cursor/plugins/blob/main/pstack/skills/poteto-mode/playbooks/autopilot-full.md) and [swarm](https://github.com/cursor/plugins/blob/main/pstack/skills/swarm/SKILL.md) | The published workflow gives independent PRs their own owners, isolates writable outputs and ties verification to a specific revision. Its verification effort varies with the change. | Give workers separate checkouts, name each outcome and require evidence on the revision under review. PR counts alone do not tell us what happened inside one feature. Our approval, local review and publication gates remain intact. |
| [OpenAI on harness engineering](https://openai.com/index/harness-engineering/) and [multi-agent work](https://developers.openai.com/api/docs/guides/responses-multi-agent) | Per-worktree app instances, local review and specific additional reviews support concurrent changes. Independent work benefits most. Extra agents consume more tokens. | Verify the real service and browser in isolation. Measure aggregate tokens as well as elapsed time. Retain subscription-only execution. |
| [Anthropic agent teams](https://code.claude.com/docs/en/agent-teams) and [compiler engineering report](https://www.anthropic.com/research/building-c-compiler) | Shared files, serial tasks and many dependencies limit gains. Compiler workers converged on the same failure until a reference compiler allowed failures to be isolated. | Partition by independently detectable failures and stable contracts. Keep one writer when workers would converge on one mutable component. |
| [Google Research scaling study](https://research.google/blog/towards-a-science-of-scaling-agent-systems-when-and-why-agent-systems-work/) | Across 180 configurations, parallelizable and sequential problems responded very differently to coordination. | Compare against serial execution. This general study cannot estimate Notes throughput. |
| [OpenCilk work and span](https://www.opencilk.org/doc/reference/cilkscale/) | Total work and the longest dependency path answer different questions. Coordination costs matter. | Report both. Add serialized integration and final verification to the forecast. Treat the critical path as a lower bound. |
| [Repository construction preprint](https://arxiv.org/abs/2611.33893), [NP-Bench](https://arxiv.org/abs/2610.07261) and [AsynCodeBench](https://arxiv.org/abs/2609.32662) | Exploratory coding studies highlight the difference between local task success and integrated correctness. In the first study the typical gain on random tasks was only 1–5 percentage points at up to 3.8 times the cost. | Keep a combined acceptance gate and report failed integration, conflicts and rework. These are research results on other workloads, not a prediction for this bundle. |

## Notes diagnosis

The existing plan is a chain of six. Its first milestone includes both implementation and a separate browser smoke ticket. Later outcomes wait for that milestone. Three implementation tickets write the same file. All six require the same broad test job. The runner excludes overlapping check IDs as well as overlapping paths. Removing all explicit ordering edges in memory therefore still released one ticket at a time.

The old planning guidance asked for small outcomes but had no required comparison of alternate cuts. The old evaluation checked plan validity and feature wording. It could pass a plan that serialized every ticket. The revised skill asks the planner to justify each edge and compare feasible alternatives. The offline planner reads evidence and prices schedules. It cannot infer contracts that nobody supplied.

The outcome comparison derives each group from the existing milestone and parent structure. It preserves the work, paths, tests and internal order and proposes fewer handoffs. This would require fresh approval. A shared service file and the broad test job still limit it to one builder. The calculation assumes equal effort per source step. It estimates neither token savings nor real duration.

To explore genuine overlap in Notes, first test whether the existing API decision can support independently runnable client and service behavior. A client suite against an approved contract can prove client behavior. It cannot prove integration. The current browser driver imports the server and exercises live requests, so simply assigning it to another worker cannot make it pass before its prerequisites exist. Count the cost of a separate fixture, interface, wiring and integrated review before proposing that approach. For a small feature, one owner with fewer handoffs can win.

## How to measure a real run

### How many tickets should run together?

There is no fixed ratio of tickets to workers in these sources. [Google's small change guide](https://google.github.io/eng-practices/review/developer/small-cls.html) describes both parallel work behind interfaces and vertical slices of user behavior. The standard is a coherent, independently reviewable change. [Anthropic's June 13, 2025 research system](https://www.anthropic.com/engineering/built-multi-agent-research-system) explicitly warns about tasks with extensive dependencies or shared context. Its reported gains concern research. In [Anthropic's compiler experiment, February 5, 2026](https://www.anthropic.com/research/building-c-compiler), task coordination and independent tests mattered when agents converged on the same bug. [OpenAI's February 2, 2026 Codex app article](https://openai.com/index/introducing-the-codex-app/) describes concurrent isolated worktrees. Its [February 11 engineering account](https://openai.com/index/harness-engineering/) describes driving and observing the application separately for each change.

My recommendation is to compare one small change, one assignment per independent outcome and small groups for work sharing one inseparable proof. Start with the outcome option. Choose one change when coordination costs erase the benefit. Require an explicit reason to group, especially if a group would move several tracker items together. Having many reviewed changes in flight is useful only if the review and integration capacity keeps up. [Martin Fowler, January 18, 2024](https://martinfowler.com/articles/continuousIntegration.html) explains the value of frequent integrations to reduce divergence.

### Operational choices for a future connected run

These are proposed responsibilities. No change to publication or tracker policy follows from this comparison.

| Owner | Responsibility |
|---|---|
| Planner and scheduler | Maintain approved outcome links, prerequisites and available capacity. Defer conflicting generated files to one writer. Keep independent branches moving. |
| Builder | Implement one assigned change with tests in isolation. Preserve an untouched checkout when requesting a missing prerequisite. |
| Independent reviewer | Verify the exact patch and base, record findings locally and repeat on the corrected revision. Recheck changed evidence before acceptance. |
| Integrator and publisher | Revalidate the combined revision. A local integration and a remote merge are separate events. Publish a reviewed change once and retain its PR identity. Require protected reviews and CI. |
| Tracker adapter | Record claims, holds, review evidence and acceptance with acknowledgments. No blanket parent completion. Re-read uncertain effects before retrying. |
| Run controller | On pause prevent new launches, publication and integration. Display any draining work until it exits. On resume compare revisions, review evidence, authority and tracker receipts. |

The local engine already has isolated ticket checkouts, scoped review and integration in `runner/gwstack_parallel.py`. `runner/gwstack_runner.py` calls `publish_verified` at final verification. A passing local ticket is not automatically a separate remote PR at that instant. `runner/gwstack_progress.py` supports grouping leaves, with shared claims and review transitions. The Notes dashboard adapter has separate constraints. Do not assume a new mapping can be launched.

[GitHub's merge queue guide](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue) describes testing a candidate against the current base and queued changes. Confirm required merge-group jobs before enabling a queue. [Linear's GitHub guide](https://linear.app/docs/github) documents non-closing references such as `Refs` for partial work. Other configured status changes can still apply. Confirm team behavior before linking any parent. Both are living documents consulted for this comparison.

Compare one-ticket delivery against small dependency groups on matched features. Record time to first verified merge, accepted children per hour, non-test diff size, review and queue time, CI runs per merged child, conflicting files, repair rounds, time from event to confirmed GitHub and Linear updates, and any incorrect closure. A partial acceptance or unconfirmed receipt never counts as done.

Freeze the source revision, approved behavior, model and effort settings, acceptance checks, capacity and starting conditions. Vary the ticket plan only. Alternate serial-first and parallel-first order on repeated trials. Count elapsed time from pickup to integrated proof, total model input, cached input, output, agent seconds, reviews, repairs, holds and owner interventions. Report quality on the same hidden cases. Timeouts and failed runs stay in the results.

For concurrency evidence use actual start and finish intervals of distinct builder calls, with ticket IDs and revisions. A claim, a queue forecast, two concurrent checks or a builder and a reviewer do not prove two simultaneous builders. If intervals are unavailable, record overlap as unknown. Keep final acceptance, CI and release authorization separate from the planner's forecast.
