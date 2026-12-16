# When parallel builders help

## Decision

Plan for **time to an integrated, verified revision**. Use one builder per independently testable outcome and a fresh reviewer when that outcome is ready. Keep scheduling, eligibility, evidence and integration in code. The [ticket procedure](ticket-cuts.md) tells the planner how to compare proposals. A second builder earns its place when its work can pass independently and the saved time outweighs added checks, review, integration and likely repairs.

## What the sources support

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

Freeze the source revision, approved behavior, model and effort settings, acceptance checks, capacity and starting conditions. Vary the ticket plan only. Alternate serial-first and parallel-first order on repeated trials. Count elapsed time from pickup to integrated proof, total model input, cached input, output, agent seconds, reviews, repairs, holds and owner interventions. Report quality on the same hidden cases. Timeouts and failed runs stay in the results.

For concurrency evidence use actual start and finish intervals of distinct builder calls, with ticket IDs and revisions. A claim, a queue forecast, two concurrent checks or a builder and a reviewer do not prove two simultaneous builders. If intervals are unavailable, record overlap as unknown. Keep final acceptance, CI and release authorization separate from the planner's forecast.
