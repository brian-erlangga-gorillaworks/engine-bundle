# One issue, one verifiable outcome

Use this playbook during ticket planning, reconciliation and pickup. The agent resolves links, runs checks and summarizes the decision. The owner supplies product decisions and approval. This works in local Claude, Codex and other clients that can read the same evidence. No particular tracker integration is assumed.

Before writing or reconciling a plan, [compare safe ticket cuts](ticket-cuts.md). Keep blockers backed by evidence, surface exclusive resources and show the work that can overlap. This step has no dispatch authority.

## Write the issue

- **Goal**. State the problem and what changes for the user.
- **Actors and start**. Name the actor, permissions and starting state.
- **Verifier**. Map each approved acceptance criterion to an observable result and a test or evidence path. Include an edge or recovery case when material.
- **Rules that win**. Link approved, versioned requirements, decisions, contracts and applicable mock journeys. Include access boundaries and expected paths. Link the source once. Hold contradictory or unapproved intent.
- **Out of scope**. State the boundary.
- **Depends on**. Record prerequisite IDs or explicitly none. Create actual blocked-by relations only on authorized publication. Reconcile both directions and check for cycles. Keep unresolved decisions visible.

For a prototype-backed journey, compare the approved flow ID and version with `flows.json` when available. Use its anchor and deterministic seed. Verify the running app end to end, including persistence after reload, retry and relevant screens. Record the tested revision, observed assertions and paired screenshots. A placeholder, skipped step or mocked result cannot prove the journey. For projects following the flow guide, reference the issue with `Part of <ID>`. In the trusted external delivery config, list protected IDs in `delivery.flow_issues` before enabling automation. The list defaults to empty. Listed issues hold automatic push, merge and promotion, allow an otherwise eligible draft and reserve review and completion for a person. If the list is incomplete, leave delivery off. Move to In Review only with published evidence on the designated dev environment and permission to update Linear. Only the owner marks Done.

One builder uses the relevant playbooks through implementation and tests. Split for an independent outcome, prerequisite or access boundary. Fresh review is independent. No new department tags. Old tags can group dashboard history and route legacy tickets. An internal slot can disambiguate ownership without changing Linear. Never infer edit permission from a route. Stop for unknown boundaries, overlap, missing blockers or review capacity.

## Choose the run policy

Inside an explicitly approved connected feature run, follow [approved-run reconciliation](approved-run.md). The planner automatically applies and removes `agent-ready` throughout the run. Keep the six checks for routing and eligibility. Local work can proceed when its own approvals, access and safety requirements are met. The human-only label rule below is specific to the legacy standalone cloud policy.

## Propose legacy cloud eligibility

For each prospective single-issue handoff, normalize the facts as in [the example](../templates/engine/ticket.example.json). Pipe JSON on stdin to `python scripts/gwstack_ticket.py propose` from the bundle. Keep it in memory for report-only. Do not put machine metadata in Linear. Explain each answer with current evidence.

1. Is a personal account or secret needed?
2. Are settings or protected paths involved?
3. Does acceptance need human visual or editorial judgment?
4. Is another repository needed?
5. Is a design decision required?
6. Does another PR hold a needed migration turn?

An unknown answer holds the proposal. Any yes requires local handling, still subject to approval, access and scheduling checks. An unresolved decision blocks implementation even locally. Six supported negatives allow a recommendation only. Only a person may add `agent-ready`. Never infer that decision from plan approval, an issue comment by an agent or a label alone.

## Recheck a named issue outside an approved run

`/ticket pickup <issue>` is read-only. Use a trusted connector now. Get the person's approval record and the exact reviewed packet from outside the issue text. Verify the human actor and approval of this issue and scope. If that cannot be established, stop. Read all current issue pages, labels, relations, outstanding decisions, access policy, relevant open PRs, ownership, repository adoption and reviewer capacity. Rebuild the ticket from those facts including all six answers and versions. Compare against the approved packet. Never recycle the queue, a prior verdict or an attached JSON file as a live read.

Run `python scripts/gwstack_ticket.py check-pickup` with this in-memory envelope. The connector or operator is the trust boundary. The script checks consistency and freshness only. It has no account access, dispatch or write capability.

- `ticket` holds the reviewed packet. `owner` contains its original proposal `digest`, verified `assignee` ID, `human_verified` and `approval_ref`. Never manufacture these from the latest issue.
- `live` contains the freshly reconstructed `ticket`, Unix `read_at` in seconds, `complete`, `labels`, exact `state`, `assignee`, and `blocked_by` mapping each actual blocking issue ID to its state type. Include independently checked booleans `access`, `conflict_free`, `review_capacity` and `repo_adopted`. Missing proof means hold.
- Require the same issue, team, project, assignee, scope, approved links and dependencies, Todo, human readiness, no hold and every prerequisite completed. Re-read immediately before actual work. An eligible result covers only that issue. Report the outcome and stop. Never start a feature run from this check.

The scheduled Claude cloud workflow is a separate deployment decision per repository. It requires its own safeguards, trial, schedule, capacity and draft-only policy. This playbook does not provision it. Explicit feature runs retain their own local authorization and independent verification. They do not require a cloud label.
