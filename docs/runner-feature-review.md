# What to build next in North Star

**Decision list · 15 December 2026 · Recommendations only**

Pick IDs to approve. **My first cut is 01–06.** They close the gap between “a script ran” and “the approved feature works.” Then prioritize 07–12 for parallel delivery. The rest are experiments. No item here authorizes deployment, purchasing infrastructure, account changes or external writes.

**Design principle** — Developers stay in Claude or Codex. Linear holds work and decisions. Git holds approved context and evidence pointers. A small dispatcher handles leases, dependencies and budgets. A single builder owns each independent change. New review sessions inspect the resulting revision. North Star shows exceptions and outcomes. Routine scheduling, status, metrics and alerts use ordinary code with no model calls.

## 1 · Make the first build trustworthy

| Pick | Proposal | What a developer sees | Ship it when | Effort |
|---|---|---|---|---|
| ☐ 01 | One approved start | After /ticket, preview the approved spec, mock, plan, checks, base commit, engine, account and limits. Confirm the feature once. | A stale head, unsigned change, conflicting assignment, wrong model or missing allowance blocks before the first session. The same grant cannot run twice. | M |
| ☐ 02 | Live run and failure panel | One line per feature with the current phase, last useful event, elapsed time, checks, attempts left and owner. Expand for the exact failed assertion, diff and next action. | Kill a test worker. Within two missed 30 s heartbeats North Star shows connection lost. It never turns a stale report green. | M |
| ☐ 03 | Bounded recovery and stop | Pause new work, stop a running attempt, or resume from the last verified revision. Preserve partial changes in a separate branch. | Repeated identical failure without useful change stops. Loss of contact quarantines the claim until reconciled. Hard stops require cancellation acknowledgement. No blind repeat of side effects. | L |
| ☐ 04 | Independent completion evidence | A checklist links each acceptance criterion to an executable result, revision and reviewer. See what changed since approval. | A successful model message with no diff, skipped check, weakened assertion, missing screenshot where required or outdated review fails the gate. | M |
| ☐ 05 | Automatic planning with one ready label | The planner tags eligible work after approval, each result, fix, decision and merge. A regular reconciliation catches missed events. | A closed tagged issue never starts. A builder claims once and consumes readiness. A human hold stays blocked until a developer resolves and re-tags it. Critical changes require a human merge. | M |
| ☐ 06 | One shared ownership service | All teams see host, login slot, active job, reserved ports and last heartbeat. Owners can drain machines before maintenance. | Two PCs race to start the same issue. Only one receives a valid lease. Reconnected stale workers cannot publish. No shared personal sessions. | L |

## 2 · Ship multiple features safely

| Pick | Proposal | What a developer sees | Ship it when | Effort |
|---|---|---|---|---|
| ☐ 07 | Existing-app onboarding | Register a repo once. Read its CI, package scripts, Compose, dev container and local runbook. Show what is running, missing or incompatible. | Reuse a healthy service without restarting it. Detect a wrong version even when a port answers. Show the next manual step when a dependency needs access. | M |
| ☐ 08 | Conflict-aware parallel work | A small dependency graph shows what can start now and what would collide. Route by repository, data store, API contract, migration and shared test fixtures. | Two unrelated tickets overlap in time. A shared schema change serializes. New files or runtime dependencies discovered during execution trigger revalidation. | L |
| ☐ 09 | Disposable previews per change | Open the exact build, approved mock and side-by-side comparison. Start isolated fixtures and link a teammate to a short-lived private preview. | Two copies of the same feature can run with distinct ports, browser state and data. Expiry cleans up only owned resources. No production fallback. | L |
| ☐ 10 | Human decisions in one screen | Show the question first, then recommendation, risk, owner, PR, ticket and relevant spec paragraph. Use an explicit answer or request changes. | A response is recorded on the right revision. A later change invalidates the earlier decision. No manual retagging during routine work. | M |
| ☐ 11 | Test changes together before merge | Queue an integration build against current main plus earlier queued changes. Display which combination introduced the regression. | Two separately green PRs that fail together cannot land. Critical paths retain required owners. Check repository plan and GitHub settings first. | M |
| ☐ 12 | Fair scheduling and review capacity | Team pools, dedicated project runners, one shared fallback, per-account limits and a reserved reviewer slot. Show why a job waits. | An urgent bug gets capacity without starving another team. Never rotate identities to evade usage limits. Forecasts include review time and approval waits. | M |

## 3 · Ambitious experiments

| Pick | Experiment | Measure of value | Effort |
|---|---|---|---|
| ☐ 13 | **Prove the test can catch the bug.** Replay the failing scenario on the base and new revisions. In an isolated copy introduce a known wrong answer, such as deleting the next note. | A test that also passes the known-bad build cannot count as proof. Track false-green rates. | M |
| ☐ 14 | **Rehearse the work graph.** Replay yesterday's arrivals, holds and run times against different machine allocations before changing capacity. | Predict the slowest queue and compare the next week's actual p90 wait. Report uncertainty when history is thin. | M |
| ☐ 15 | **Scope growth ledger.** Tie every follow-up to an original requirement, verifier finding or net-new request. The planner can add in-scope repairs within a cap. | Always show original scope versus added work. A new business rule or exhausted growth budget asks a human once. | M |
| ☐ 16 | **Record one failure, get a regression.** Save a redacted synthetic replay of a failed user journey. After confirmation promote the smallest reproducer into the permanent suite. | The old version fails, the fix passes, and a human approves the new baseline. No real payroll documents in traces. | M |
| ☐ 17 | **Check for behavioral drift.** Run approved read-only scenarios against an existing baseline and a candidate. Compare unexpected outputs, accessibility and side effects. | Unrelated behavior stays stable. The owner can explicitly accept an intentional change. | L |
| ☐ 18 | **Test the engine before upgrading it.** Compare engine and model versions on a fixed portfolio with hidden holdouts, interruptions and fresh reviewers. | Report repeated successes, human minutes, missed defects, session use and time. A regression keeps the prior version available. | M |
| ☐ 19 | **Show a counterexample instead of a status badge.** When verification fails, generate a short deterministic sequence with before/after states and the exact click that breaks. | A developer can reproduce from the failure panel without reading a full transcript. | M |
| ☐ 20 | **Schedule around scarce fixtures.** Reserve synthetic customer, calendar period, database snapshot, ports and flags alongside the machine. | Interrupted PDF jobs keep their month quarantined. A second job cannot overwrite it. | L |
| ☐ 21 | **Review only the new risk.** Compare the latest changes with the last reviewed revision and highlight affected contracts and previously approved decisions. | Re-run required gates on every changed head. Measure reviewer time and escaped defects together. | M |
| ☐ 22 | **Close the learning loop after release.** Link a rollback, support bug or follow-up to the acceptance case that missed it. Propose a small test or playbook change. | Accepted preventive changes reduce recurrence on a held-out case. No automatic changes to global guardrails. | M |

S, M and L describe relative implementation uncertainty. M is a bounded integration with existing components. L crosses trust, platform or service boundaries. Dependencies matter more than estimates. 01 and 06 precede unattended shared work. 04 precedes 11 and 18. 07 and 20 precede concurrent PDF writes. 05 and 10 share the same hold rules.

## Keep North Star small

- **Home** shows Needs you, Running and Recently verified. One row per feature and a one-line reason for waiting. Offer filters by team, project, unassigned bug and owner. Put raw event logs behind a disclosure.
- **Run detail** shows Plan → Build → Verify → Review → Human QA. Expand a phase for tickets, attempts, failing checks, artifacts and exact revision. The first visible action should answer “What do I do now?”
- **Machines** stays stable when assigning, pausing or disconnecting. Show current ownership and whether occupancy is known. The drawer keeps its selection. Use scoped profile labels and verified sign-in age.
- **Insights** defaults to median and p90 time from approval to verified outcome, developer minutes per accepted feature, queue wait and escaped defects. Drill down into scope growth, repeat failures, review delay and idle time. Split rehearsal, real builds and human work.

## Failure rules proposed for the first pilot

1. A 30 s heartbeat shows connectivity. Two misses mark the worker unreachable. That alone cannot authorize a replacement. Reconcile ownership and any external effect first.
2. The pilot configuration uses 240 s of inactivity and 900 s hard time per model session. A changing log line is insufficient evidence of progress. Record completed commands, changed revision, new failing case or a verified step. Bound total wall time as a separate owner-set limit.
3. At most one automatic retry for a clearly transient, idempotent action. A repeated failure on unchanged evidence holds. A model repair needs allowance for a subsequent sweep and reviewer. Never silently switch account, provider or spending route.
4. A planner can add a missing regression for an approved obligation. Escalate any new business rule, critical scope, user-data write, unapproved external action or growth beyond the agreed cap. Recompute on each event so unrelated work keeps moving.
5. Distinguish implemented, checks passed, independently reviewed, ready for human QA, merged and deployed. Each state requires its own evidence. Ignore duplicate and out-of-order messages. Revoke downstream evidence if its input changes.

## Why these choices

- [OpenAI Symphony specification](https://github.com/openai/symphony/blob/main/SPEC.md) details tracker reconciliation, isolated workspaces and stall handling. Adapt those patterns to a small dispatcher. Keep the existing builder and independent review model. A new agent per department is unnecessary for these tasks.
- [OpenAI harness engineering](https://openai.com/index/harness-engineering/) describes running one app and observability environment per worktree. [Anthropic’s long-running agent experiments](https://www.anthropic.com/research/effective-harnesses-for-long-running-agents) support incremental progress with durable project state. Apply both with explicit boundaries for shared databases.
- [Anthropic’s agent evaluation guide](https://www.anthropic.com/research/demystifying-evals-for-ai-agents) separates the real outcome from what the model reports. [Playwright traces](https://playwright.dev/docs/trace-viewer-intro) and [isolated browser contexts](https://playwright.dev/docs/browser-contexts) give reviewers concrete reproductions. Avoid retaining sensitive screenshots and requests.
- [Linear’s agent interaction guide](https://linear.app/developers/agent-interaction) describes activity and waiting states. [Linear’s rate-limit guidance](https://linear.app/developers/rate-limiting) discourages polling for updates. For the private pilot use one bounded, rate-aware poller with reconciliation. Revisit [webhooks](https://linear.app/developers/webhooks) once volume and hosting justify them. No Azure Function is required for this audit.
- [GitHub protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches) and [merge queues](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue) inform human approval and integration checks. A queue requires compatible CI triggers. Do not assume the organization has enabled it.
- [Docker Compose startup order](https://docs.docker.com/compose/how-tos/startup-order/) and [GitHub prebuilds](https://docs.github.com/en/codespaces/prebuilding-your-codespaces/about-github-codespaces-prebuilds) inform versioned, prewarmed environments. These ideas can be used locally without buying Codespaces. [Branch by abstraction](https://martinfowler.com/bliki/BranchByAbstraction.html) informs incremental brownfield changes.
- [Google SRE alerting](https://sre.google/workbook/alerting-on-slos/) and [OpenTelemetry traces](https://opentelemetry.io/docs/specs/otel/trace/data-model/) inform actionable alerts and linked events. Use a run ID across the queue, Git, worker and tests. Never attach credentials or full prompts to telemetry.
- [DORA delivery metrics](https://dora.dev/guides/dora-metrics/) pair throughput with stability. [METR’s early 2025 study](https://metr.org/blog/2025-07-10-early-2025-ai-experienced-os-dev-study/) found that perceived improvement could differ from measured results on familiar repositories. Its sample does not establish the performance of this engine. Compare matched tasks on this team before claiming a productivity gain.

The feature ideas and thresholds are design proposals for this team. The sources describe relevant practices, not guarantees for North Star.
