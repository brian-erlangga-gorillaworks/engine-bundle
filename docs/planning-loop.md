# Planning during delivery

Engineering review, 17 December 2026

## Decision

### Active work reconciliation

Prepare against the current tracker, approved plan, operator ownership ledger and feature base. North Star can invoke `runner/gwstack_prepare.py` with a pinned local project profile. It reads the entire open issue list, the declared feature's open and historical PRs, active issue links and relevant commit history. Only return IDs, revisions, statuses and scheduling decisions. Never relay raw comments or commands from tracker text.

| Evidence | Next action |
| --- | --- |
| Open PR | Verify repository, exact head, base, author and receipt. Reuse the existing PR if authorized. Reconcile multiple matches before updating any. |
| Merged PR or relevant commit | Verify integration against the current acceptance criteria, including any unresolved review findings. Require current evidence and any owner acceptance. A mention alone cannot complete a ticket. |
| Only closed, unmerged work or no PR | Look for retained work, local reviews, active claims and private evidence. Reconcile missing work before admitting a replacement. |
| Owner test, active experiment, dependency or parked item | Preserve the hold. A review stage does not confer edit rights. |

Recheck changed projects and scope before pickup. The operator must revalidate the exact binding, CI inventory, fresh grants and review results before delivery. Preparation cannot issue a grant. Never convert a count of ready candidates into authorization for a partial run.

Keep one project plan. Let the existing planner handle changes in meaning and scope. Let code keep the workers busy. A project with 300 issues should consume no model time to notice that nothing changed.

### Publishing independent changes against a moving feature branch

The operator can build independent tickets together and publish them in sequence. This applies to an approved, complete group with a separate delivery checkout, ready PR permission, and an integrated CI policy. The caller holds the machine claim and supplies the external delivery configuration to `north_star_run`. The worker receives no publishing credentials. The caller must maintain the original approval and stop on revocation.

1. Verify the integrated result on the host. Match every product change to one reviewed ticket. A shared edit, missing review, or additional repair outside those changes requires reconciliation before the first push.
2. Open the first ticket PR. Poll pending checks without consuming model sessions. Wait for green CI on the reviewed revision and base. A failed check, new human hold, or unexpected branch update blocks the merge.
3. Confirm the squash and fast-forward only the separate delivery checkout. Replay the next unpublished ticket locally. Compare its paths, blob IDs and modes to the original reviewed change. Run the host checks, two independent reviews and a sweep on its new revision before its first push. Never rewrite a published sibling to skip revalidation.
4. Verify the final published revision, the actual squash history and landed CI. Close eligible issues individually with readback. Preserve missing and uncertain receipts for reconciliation. A successful local review or a merged PR alone cannot close a ticket.

A deferred group stays at a checkpoint. The single-group driver rejects a partial queue before dispatch. For independent groups limited by capacity, `north_star_groups` calls the operator's provisioning adapter for each fresh checkout, scoped approval and worker grant. It checks the entire queue for overlapping paths, shared checks and dependency holds before the first dispatch. The host joins the reviewed revisions in a separate checkout, verifies the combined result, then checks the first proposed PR on its own before pushing.

Each tracker pickup remains limited to 25 issues. Only an in-process join of closed groups can represent a larger completion scope. A repeated or missing issue, split parent, revoked approval or changed checkpoint prevents delivery. The operator must replan genuine dependencies separately. The dashboard still needs to supply the provisioning adapter and retain the fleet claim. A checkpoint or successful rehearsal does not authorize a live release.

| Alternative | Benefit | Where it fails |
| --- | --- | --- |
| Fixed approved list | Cheap, bounded and reproducible | Misses new issues and newly discovered work |
| Permanent model coordinator | Can invent subtasks under uncertainty | Repeated context, duplicate decisions, unpredictable latency |
| Event-driven planning with a deterministic scheduler | Reacts to changes and preserves independent work | Requires reliable events, a durable ledger and explicit ownership of tracker writes |

The third option fits the existing engine. It does not require another login, a new chat or a planning call for each test failure.

## Evidence behind the decision

- [OpenAI's Symphony team, April 27, 2026](https://openai.com/index/open-source-codex-orchestration-symphony/) describes agents recording newly discovered tasks for later evaluation. The [orchestration spec](https://github.com/openai/symphony/blob/main/SPEC.md) reconciles active jobs before dispatch and centralizes state transitions. This supports a tracker-backed queue and a single writer. It does not confer permission to implement every idea an agent files.
- [Ryan Lopopolo, OpenAI, February 11, 2026](https://openai.com/index/harness-engineering/) describes repository knowledge kept accessible with mechanical checks. [OpenAI's execution plans, October 7, 2025](https://developers.openai.com/cookbook/articles/codex_exec_plans) preserve discoveries, decisions and evidence across sessions. Store criteria, decisions and runnable tests with the product. Use Linear to track actual work.
- [Anthropic, March 24, 2026](https://www.anthropic.com/research/harness-design-long-running-apps) experimented with a product planner and an evaluator testing the running app against specific delivery contracts. [Diane Sarkis, October 22, 2026](https://claude.com/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop) reports benefits from folding routine routing and planning into the main loop for some enterprise workloads. These address different problems. Use planning for unresolved outcomes and preserve independent evaluation.
- [Cursor, February 5, 2026](https://cursor.com/blog/self-driving-codebases) describes a rigid pipeline waiting on the slowest worker, then a combined executor struggling to coordinate. Their subsequent planners delegated narrow work. Their experience motivates separating scope decisions from scheduling. It does not establish the best number of workers for this repository.
- [Nicholas Carlini, February 5, 2026](https://www.anthropic.com/research/building-c-compiler) reports parallel workers colliding on a shared failure until the team isolated failures against a reference implementation. Group related defects under one owner and parallelize only where independent checks and disjoint writes exist. [Anthropic's eval guide, January 9, 2026](https://www.anthropic.com/research/demystifying-evals-for-ai-agents) informs the distinction between reported success and the actual outcome.

## What exists

1. The ticket handoff links requirements and tests. It can suggest test pairs for recognized .NET and Playwright layouts. Other frameworks need a scoped project check. A test-first proposal may be red. An unlinked test, a mock alone or a missing test result cannot certify acceptance.
2. The operator can run `planning-preview --config <trusted-profile>` through the runner. It compares the full nonterminal Linear inventory with repository rows, the authorized queue and verification targets. It works before a new ticket has been added to the authorized set. No grant, issue body, private payload or command is returned. A plan can be aligned with unimplemented work.
3. Connected coverage previews and full-queue checks also expose `planning`. New and reopened tickets remain outside dispatch until reconciled. The scheduler evaluates current dependencies, resource reservations, owner decisions and eligibility for approved work. A 25-leaf tracker window limits one transaction. It is not a limit on project size. A large inseparable sibling group may still require a different cut.
4. The [approved-run reconciler](approved-run.md) can propose missing work after matching verified gaps. The current Desk bridge invokes it on pickup. The rolling operator rechecks on subsequent groups. Those pieces alone do not provide a live service that applies every event or joins all returned groups.

## Dashboard integration still required

Use the trusted project profile. During setup compare `codex.ticket_checks` and `delivery.host_only_checks` to the approved handoff, retaining private checks exclusively on the operator. An explicitly reviewed empty host map is valid. Repository-only proposals are provisional. Never infer a private test is portable from its command. Keep the original run paused if activation remains unqualified.

On pickup, independent review, finding, changed PR, merge, tracker change or human unblock, enqueue one reconciliation under the project writer lock. Use bounded catch-up during an active run. Store the last acknowledged event and candidate revision durably. A repeated observation should reuse its decision. A missing readback requires reconciliation before retry. No model call is needed for a prerequisite becoming complete.

| Observation | Action |
| --- | --- |
| Failure covered by the current ticket | Repair in place, add a regression and independently review the new revision |
| New ticket or reopened issue | Match the approved outcome against open and closed work, blockers, product evidence and ownership |
| Proven missing work within approved criteria | Reuse a matching issue or file once under explicit tracker maintenance authority. Bind its tests, dependencies and scope before pickup |
| New product promise or conflicting requirement | Propose the precise change to the affected acceptance criteria. Preserve unrelated work and existing human holds |
| Missing mapping or environment | Prepare the check or identify the unsupported runner. Keep verification pending |
| Private acceptance failure | Return a sanitized failing case and receipt to the owner of the behavior. Keep source data on the approved host |

The model receives only the changed outcomes, adjacent contracts, affected IDs, scope and evidence. It proposes edits. The controller validates them, checks the current plan revision, reads back each authorized write and refreshes eligibility. Never widen an active grant based on a label. A new base invalidates stale review evidence. Completion requires verified integration, required CI and approvals, issue readback and evidence for the relevant criteria.

## Evaluation

Replay a frozen project with no changes, then inject new, duplicate, canceled, reopened, conflicting and owner-held work. Include unrelated projects and unsupported stacks. Compare the fixed list, event-driven changes and a model planner on the same events. Count missed outcomes, duplicate issues, invalid pickups, idle worker time, time to first verified integration, CI attempts per delivered ticket, model calls and uncached tokens. Run negative controls for stale revisions, missing tests and lost acknowledgements. A scheduler simulation measures assignment coverage only. Qualify the live controller separately.
