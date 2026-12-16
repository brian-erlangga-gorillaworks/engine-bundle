# Plan for the shortest path to verified work

Use this during /ticket, adoption, reconciliation and replanning. The planner does the analysis. The owner decides product questions and approves the proposed changes. Never start /ship here.

## Derive work from the product

1. Read the approved criteria, decisions, mock states, repository and frozen checks. For each behavior, name an observable result and how to disprove it. Compare that with the current implementation and evidence. Reuse existing IDs, scope, holds and history. Keep a list of covered criteria and flag any gap. Do not depend on the previous row just because it came first.
2. Start from the smallest independently useful outcomes. Give one builder implementation plus tests. Keep tightly coupled edits together. A standalone regression is useful when it has a reproducible failure and its own passing proof on the proposed base. A later app test that cannot pass yet belongs with the behavior or waits for it. A mock pass cannot replace real app evidence.
3. For every proposed blocker ask **what is missing on the starting revision?** Record the required artifact and how to check its availability. Walk the longest chain. Try removing each *proposed* ordering edge in turn. If the consumer can build, test and integrate safely today, no such edge is needed. Never erase an existing approved edge automatically. Separate true prerequisites, integration-only order and temporary resource conflicts. This runner integrates as each unit clears, so merge-only order must currently gate pickup too.
4. Look for a narrower contract already approved in the ADR, spec or repo. If a new shared contract is genuinely necessary, compare its cost and fan-out against keeping one owner. Name the producer, consumers, stable interface, executable compatibility tests and the final integration owner. A new architecture, changed product behavior or replacement of approved tests needs explicit review. Avoid extra abstractions for a demo.
5. For each candidate list exact writers including tests, mutable readers, shared ports, databases, fixtures, queues and build outputs. Include generated files and migrations. Account for access rules, review capacity and model availability. Give each writer an isolated checkout. A shared immutable spec is fine. Concurrent mutation of the same contract is unsafe even across different files. Resolve unreadable or unknown scope first.
6. Keep a working end-to-end milestone zero. Its parts may overlap. Retain evidence for any already completed skeleton. Other outcomes can overlap after that gate. One ticket finishing should release only its own eligible dependants. Never assume all workers finish together.

## Rerunning from a specification

Treat ticket paths as write ownership. Every builder and reviewer can inspect relevant files in the full approved checkout. A parallel checkout is a snapshot. For each outcome crossing a boundary, trace success, failure and recovery end to end. Put the same interface and evidence requirements on both sides before starting. For retried mutations, specify how to distinguish a lost reply, a pending write and an unrelated identical action. Specify how readers combine results from the same snapshot. Assign a regression path per writer alongside the immutable checks. Require an integration owner with permission to repair both sides after the parallel writers finish, or explicitly route failed contracts back to their owners. Keep protected paths and approvals intact. If ownership or the interface is unresolved, group or sequence the work.

For worker approval, list each frozen test driver and each builder-owned test separately. Resolve direct file arguments relative to the checkout. Check their intersection with every proposed file or directory the builder may write. For example, a command that explicitly runs a future test file will change the approved input fingerprint when the ticket creates it. Prepare that driver independently, review it before approval and exclude it from ticket writes. Keep the original checks and run them against the integrated revision. A rehearsal must exercise the worker's approval checks as well as the scheduler. An absent or mutable driver is a planning error, even if scripted changes would pass the checks later.

The owner can simply say `$gwstack-chat ticket`. On an existing project this is a read-only recut. Use the same approved sources and target branch. Preserve the original plan and approval. No new project, setup, reset or publication. Compare the old graph against genuinely different task boundaries. Merely removing dependency edges from the original tasks misses opportunities and can break integration.

1. Read the PRD, linked decisions, mock interactions and frozen checks for this slice. Identify which outputs can be built today. For example, a page and a service can work separately if both already know the request, result, identity and failure rules. Verify the service with known inputs and the client against a separate fixed response fixture. Keep mutable shared behavior in one unit or propose a prerequisite to settle it. A proposed protocol extension needs approval.
2. Work backwards from each real check. Where a broad check requires the final app, leave it mandatory at integration. For a smaller output require a distinct executable proof, including an example of a defect it rejects. Never split merely to hit a worker count. Check that a partial change preserves the existing behavior at its own base. Include shared resources, ownership changes, routing, repeated tests and review effort.
3. The planner in the current conversation identifies outcomes and boundaries from evidence. A script validates them and computes possible schedules. Never consult a saved project recipe to invent a cut. Compare outcome-based, tightly grouped and separately testable work where each is realistic. Do not assume a user interface, service, fixed number of stages, dedicated integration ticket, language or issue tracker. Include each outcome's proof even when all work is serial.
4. For every existing issue suggest keep, edit, split, consolidate, defer or investigate. Preserve each acceptance criterion, meaningful dependency, parent, existing proof and external link. Match behavior and tests to the new work. Sharing a criterion only suggests possible links. Do not infer equivalence, close duplicates, erase an in-progress assignment or overwrite a partial tracker transaction. Resolve actual tracker state before any authorized change. Do not turn provisional plan rows into live IDs.
5. Show **now** vs **after approval**. Include the initial independent work, what releases each remaining unit, critical path, estimated elapsed and total effort, effect of a slower join and review, project caps, actual owner access and the full integrated checks. State the assumptions behind estimates. If only the proposed profile permits overlap, say so. Verify in a disposable checkout before dispatch. A queue preview proves scheduling only. Actual model overlap and speed require measured live intervals.

### Derive and compare

For an existing tracker, pass the authorized read-only observation to `python -B scripts/gwstack_recut.py --repo <checkout> --tracker` on stdin as `{"project":"project-uuid","issues":[{"id":"TEAM-42","project":"project-uuid","state":"Done"}]}`. Check the selected project and pagination first. Compare local state to each match. Investigate unmatched and shared links, active owners, review and completed work before scheduling. An issue outside the plan may be historical or a parent. Preserve holds, relationships and evidence independently. Refresh before any approved write.

When verification_bound is false, declared_jobs lists obligations only. Report missing_files separately. Keep every obligation at integration and stop before pickup. Never substitute a smaller check for missing proof or expose private fixture names.

Run `python -B scripts/gwstack_recut.py --repo <checkout> --source <path>` with repeated repo-relative sources for the relevant approved text, actual code, test drivers and local references. The preview also inventories local plan, config and verification inputs. It cannot infer approval. Use the resulting source_digest to detect drift. For remote references keep versioned citations and recheck them separately. For a project with no configured acceptance jobs, propose executable checks and explicitly keep the verification hold.

Pipe a fresh JSON object to the same command using `--stdin`. Use the following fields.

When multiple independent owners require the same available artifact, classify it in `interfaces`. Use `"reference"` only for an unchanged input such as an existing immutable display asset. For a shared behavior, name the common criteria, success and recovery. Each independent participant names a `regression` file in its own writes and covers all shared criteria. One integration owner requires their outputs and owns the combined repair paths and criteria. Where joint repair cannot be approved, propose a single owner or a genuine prerequisite. The planner prefers a valid alternative even when a blocked proposal looks faster. With no valid choice, revalidate before issuing a draft.

```json
{
  "interfaces": {
    "export-receipt": {
      "criteria": ["AC07"],
      "success": "An export returns a stable receipt and the view opens that export.",
      "recovery": "A lost reply followed by retry resolves to the same export."
    },
    "brand-logo": "reference"
  }
}
```

The planner must trace behavior through source and failure examples. The script checks declared interfaces and paths. It cannot discover an omitted interaction from file names. Approval remains separate. During repair the host can bring in newly integrated sibling code in a fresh checkout only if the private diff is unchanged and disjoint. Prior review outcomes stay attached to their original bases. Checks and review run again on the repaired candidate.

- `sources`, `source_digest`, `criteria` (all approved IDs or named outcomes), `available` (stable artifact to citation), `slots` (assumed capacity), `auto` and `costs` as below. Keep gates and capacity assumptions visible.
- `proposed_checks` maps new names to executable argument lists. No command runs during planning. Preserve every frozen job. Propose checks only for plans that use them and rerun comparison with only the chosen plan's additions before approval.
- `alternatives` is a list of objects with a unique name and work list. Use the part fields below except for id, needs and merge_after. Each unit adds criteria, provides (unique output names), requires (artifact names), optional integrate_after, oracle (observable expected result), and control (example defect the test catches). For a single milestone use milestone 0. For other shapes declare real gates. The planner derives edges by matching requirements to producers or existing evidence. Reject missing, ambiguous and cyclic dependencies. See `scripts/tests/test_recut.py` for examples.
- Compare the same acceptance coverage across candidates. Check the fastest estimate against slower integration, review and handoff scenarios. Recommend the simpler plan for a fragile win and disclose when the owner prefers demonstrating concurrency. Keep actual verification, owner consent, tracker edits and execution separate.

### Owner review

Show actual issues, work assignments, reviewers and maximum simultaneous builders separately. Count new issues explicitly, including zero. Give an immediate answer to what runs together and what waits. A later assignment can reuse a free worker. A persistent agent per ticket would waste capacity. The combined review should be no harder to understand or roll back than one coherent change.

Prefer one independently provable outcome per assignment. Group only inseparable work that shares a proof boundary and can advance together. Map each child once. Explain how status updates will behave. A group that hides earlier completion or lets a small defect hold unrelated changes should be split. Do not group just to keep a big queue busy. Assign one writer to each generated output and its generator inputs. Reference parents without closing them and keep each parent open until its own acceptance evidence clears.

## Compare before writing

Use the script in this bundle. It reads one JSON document from stdin and emits JSON to stdout. Supply it in memory during report-only work. It never launches models or writes to the project. For a pending local plan with a trusted profile, the following is a read-only structural baseline. It does not observe mutable reads, fixtures, owner decisions or live eligibility.

```powershell
python -B scripts/gwstack_cut.py --repo <checkout> --profile <profile.json>
```

For new work and alternatives pipe evidence to `python -B scripts/gwstack_cut.py`. Keep titles concise. Use provisional IDs for wholly new tasks. Start from the same approved scope, checks and capacity for every comparison. For a large project compare one reviewable milestone or related group at a time, retaining all external constraints.

```json
{
  "slots": 2,
  "costs": {"review": 2, "integration": 1, "coordination": 1, "final": 5},
  "jobs": {"checks.1": "python verify.py service", "checks.2": "python verify.py visual", "e2e": "python verify.py journey"},
  "parts": [
    {"id":"T1","outcome":"Save once","goal":"Retry stores one row per ID","milestone":0,"effort":6,
     "writes":["service.py","test/save.py"],"reads":[],"resources":[],"checks":["checks.1"],"needs":{},"merge_after":{}},
    {"id":"T2","outcome":"Accessible preview","goal":"Center the action at both widths","milestone":0,"effort":4,
     "writes":["index.html","test/layout.js"],"reads":[],"resources":[],"checks":["checks.2"],"needs":{},"merge_after":{}}
  ]
}
```

- Use positive integer effort for implementation and scoped checks. Use the same time units for review, serialized integration, extra coordination per overlapping worker and final integrated checks, sweep and review. Include expected rework in estimates. Use comparable past runs where available. Otherwise label them rough units, try higher overhead and show when the recommendation changes. No time or token savings claim from estimates alone.
- Supply the **complete frozen job set** with consistent execution identities. Checks must run against the proposed base plus only that ticket's change. Aliased commands, shared negative controls and identical job IDs can serialize work. If all tickets use the same broad check, inspect whether already approved narrower positive checks cover each independently. Present a proposed remapping separately. Keep all required checks on the integrated revision. Never rename a test to evade exclusivity.
- `needs` and `merge_after` map IDs to concrete reasons. Use `resources` for exclusive fixtures and aliases, `reads` for mutable paths. A common `bundle` value allows the planner to try combining pieces of one outcome in the same milestone only when one reviewer can safely cover them. Never group across access, risk, prerequisite or required review boundaries. Keep approved IDs intact in the baseline. Compare a different split only as a proposal, with an old-to-new mapping.
- The script compares source order and longest downstream work first at serial, intermediate and available widths. It estimates completion as workers become free with one integration at a time. It prefers lower total work then fewer concurrent workers on ties. This is a heuristic with explicit estimates. It cannot infer missing dependencies or prove an optimum. The first candidate is the serial comparison. `critical_path` and `dependency_floor` describe hard order before file, resource and capacity contention. `peak` counts open units, not simultaneous model calls.
- `draft` is a queue sketch. `serialize_after` protects conflicts locally. Keep these distinct from product prerequisites in Linear. Restore approved source links, routes, evidence, existing IDs, risks and required work before proposing any real change. If the adapter cannot represent a constraint, hold or combine the work. Do not use a sketch as a dispatch file. Verify the runner actually selects the predicted work using its current queue, check bindings, milestones and capacity in an isolated replay. Respect the real pickup gate.
- Present the fastest defensible alternative, serial fallback, peak useful work, first eligible IDs, bottleneck and examples of work that can start immediately after a predecessor finishes. Show every changed edge and reason. Identify what remains unverified. If filing is later authorized, re-read current blockers and reconcile both representations before pickup. Keep approval, release and tracker permissions separate.


### North Star handoff for a tracked recut

The planner prepares three local JSON inputs for the operator. Use the same approved source revision throughout. Do not ask the owner to transcribe IDs or re-enter the graph.

1. Save the scored comparison as `{"inputs": evidence, "proposal": result}`. A score alone cannot authorize any write.
2. In the owner review include `projectId`, `revision` and `tickets`. For every selected assignment include its local `id`, the exact `issues` list, `needs` from the draft, `files` from its writes, `title`, `criteria` and `proof`. Each existing leaf belongs to exactly one assignment. Parent issues only roll up progress. If new IDs are needed, wait for an authorized reconciliation and bind the actual IDs before dispatch.
3. Read the exact leaf and parent set into an observation array with `id`, `project`, `parent` or null, `state`, `holds` and `needs` per issue. Show a proposed edge delta and preserve all holds. A new prerequisite, changed file, ambiguous mapping, incomplete job set or unsupported machine profile needs reconciliation.

Use the Desk compiler on a clean starter and verify the generated assignment mapping against the local queue and live tracker preview. Preserve the original acceptance suite. Show planned work separately from measured agent overlap. Only a pinned, reviewed release and a separate explicit grant may reach pickup.

## Verify the result

Use one fresh reviewer per change as it clears. Check the final integrated revision with all frozen checks, a cross-feature sweep and independent review. Keep required CI, human holds and delivery policy. Compare wall time through verification, agent time, tokens, actual concurrent model intervals by ticket, conflict count, repairs and regressions against the same baseline. A dashboard showing multiple assigned tickets alone proves nothing about overlap.

Run `python -B evals/checks/ticket_parallel.py` for deterministic comparisons. Add `--notes <folder containing notes/ and profile.json>` for a read-only replay of the six-child starter. Add `--trial` to run the isolated factory fixture with scripted model outputs and real Git, service and Playwright checks. It needs the installed Node Playwright module and Chromium. No tracker, publishing or model login is used.
