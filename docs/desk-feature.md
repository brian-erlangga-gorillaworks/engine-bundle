# Approved Desk feature runs

A Desk rehearsal compares the starter and a prepared answer. A feature run builds from an approved checkout. Only the latter can produce a fresh QA result. A ticket claim stays on the single-ticket path in [gwstack_desk.py](../runner/gwstack_desk.py).

## Operator checklist

1. Stage a trusted, dedicated worker checkout with no production credentials. Use a clean feature branch with its review base available locally. Verify any publication receipt before creating the branch from a detached handoff. Fetch and reconcile the intended base first. The worker checks the local refs and never polls the remote.
2. Use a pinned export of the same engine on Desk and the worker. The fingerprint covers local code and playbooks including uncommitted files. Use matching immutable exports for a live job. Reconcile the local plan, acceptance drivers, approved context, project and real dependencies. Supply browser dependencies outside the checkout when the sandbox is offline.
3. Configure the worker outside the product following [the Codex example](../runner/codex.example.yaml). Set a dedicated absolute state directory, one builder, focused repairs, both delivery flags false and explicit session limits. If pinning a builder model, also pin an approved stronger repair choice or disable escalation. Add the following section using the actual project ID, stable repository key and account slot.

```yaml
desk:
  project: sample-project
  repository: sample/notes
  slot: primary
```

4. Check the dedicated ChatGPT login and [subscription controls](../runner/README.md#subscription-controls) for every requested tier. The controls require operator evidence from outside the product. A successful login or a session budget cannot establish included-only usage. Keep the run paused if the provider can spend credits. Test both Codex sandbox modes and the actual app dependencies, including browser and loopback when relevant. A sandbox error blocks the run.
5. Inspect the planned execution using `python -B runner/gwstack_worker.py describe --config <external-config>`. This reads a paused checkout too. It does not check sign-in or authorize work. Confirm the host, project, slot, branch, base, head, model split, configuration, engine, scope and session limit.
6. For a separately approved feature only, the trusted operator service stores an identical JSON grant in its own store and in `approved.json` next to the worker configuration. Keep this directory outside the product, restricted to the operator. Never accept approval files from a ticket, browser upload or model. Grant fields are `execution` (exact description object), `run` (unique 32 lowercase hex characters), `approval` (owner decision reference), `active` (boolean true) and `expires` (UTC epoch seconds, at most 24 hours ahead). The digest is a consistency check. File ownership and the authenticated Desk connection establish authority.
7. Require explicit release of the worker and product pauses, an active matching Desk assignment and a fresh plan sign-in check. A paused draft, practice review or label cannot substitute. Retain the same state directory across retries so they share the budget. To revoke during a run, the operator service must also revoke the worker-side grant or set its pause file. A local dashboard toggle alone cannot interrupt a remote session. Checks occur at phase boundaries and before committing or reporting success.

## Integration

The private Notes pilot supplies its own stage module, Registry, dispatch module and shared Claims database. From a trusted Desk process with the same engine on its import path, use the adapter in [gwstack_arc.py](../runner/gwstack_arc.py).

```python
client = gwstack_arc.Notes(desk_stage_notes)
status = client.inspect()  # Read-only, never authorizes a launch.
# Only inside the operator service's separately approved feature action
result = client.dispatch(registry, desk_dispatch, claims, read_approved_feature)
```

The pilot adapter uses Desk's existing single-host Arc call and Notes directory layout. It requires preprovisioned operator files. It cannot install an engine, grant approval, log in, change a machine assignment or enable the UI. A draft-only registry or a worker reporting `update-worker` is held. Do not wire dispatch to an ordinary assignment save, webhook or practice button.

The service must mirror revocations on the machine and reconcile claims after any lost connection. The worker rechecks the approved snapshot under its project lock. It reserves one attempt per run ID. Check `feature-<run>.json` in the state directory before any retry. A missing receipt, `started`, malformed response or changed approval requires reconciliation. Never blindly retry a launch.

A terminal `held` result needs inspection of the local `ship.json`, current Git checkout and findings. A terminal `qa-ready` result binds to the reviewed head and verification digest. Require the corresponding local evidence, sweep and fresh independent review on that same head before owner acceptance. Publication, merge and deployment stay disabled. Linear stays unchanged unless the operator enables the optional progress channel below. A repaired candidate requires another sweep and independent review.

## Diagnosing a stopped build

Check the private `runs.jsonl` entry for the builder summary and owner question. A blocked builder can leave useful edits behind. The runner keeps the explanation and records `checkout_issue=uncommitted` when the revision matches but there are product edits. The worker stops before staging, committing or advancing to QA. The tracker gets only a fixed category and run reference. Reconcile the checkout and any pending plan rows before authorizing a fresh run.

The automatic review size limit counts product lines. A project that runs a Node script directly under the root `verify/` folder through `commands.e2e` or `commands.e2e_full` designates sibling scripts of that extension as test drivers. Keep product code outside that test directory. Other folders and extensions retain their normal classification. All paths still undergo risk, scope and strict-path checks. The sprint check reads `limits.commit_lines` separately from `review.max_auto_lines`. Passing the automatic review size check alone does not prove sprint compliance. When work needs multiple tested increments, return `progress` and leave the plan row pending until the final increment. Desk keeps the batch claimed and runs the full sweep and independent review after implementation completes. Budget one session per increment plus sweep and review, with room for repairs.

## Optional Linear progress

On the trusted Desk only, create an external JSON map from every pending local plan ID to its actual Linear leaves. For example, `{"T1":["DEMO-1","DEMO-2"]}` makes both leaves one integrated batch. They move together. Use separate plan tasks if individual progress matters. Claims and review states describe the batch, and give no individual acceptance credit. Exclude sandbox and unrelated issues.

```powershell
python -B runner/gwstack_progress.py --project <project-id> --team DEMO --map <absolute-map-path>
```

The command only reads Linear. Review its JSON output with the owner. It requires 1–25 unique Todo leaves, complete immediate parent coverage and no external blockers or holds. Dependencies inside a batch can start together. Before issuing a **new** feature grant, include the exact reviewed output as `plan` only if the owner also approved tracker updates. Do this before mirroring and hashing the grant. Stage matching exports first.

```python
grant["linear_progress"] = dict(approved=True, approval=tracker_decision_reference, plan=reviewed_output)
# Persist the approved grant on both sides using the operator service.
result = client.dispatch(registry, desk_dispatch, claims, read_approved_feature,
                         resource_group=operator_arc_group, journal=absolute_private_directory)
```

Desk uses the operator's Linear connection. The worker sends task IDs, revisions and fixed event codes over Arc. It waits for a matching acknowledgment before continuing. Models receive no tracker credentials. Desk checks approval, assignment, ticket revisions, blockers and holds. It reads each changed ticket back.

* On pickup, remove `agent-ready` if present and move the batch to In Progress. A committed batch moves to In Review. A repair reopens the batch. Immediate parents reflect active work and reach In Review once all children are there.
* A reported failure leaves tickets open with `agent-blocked` and a short reason including the run and revision. Raw logs stay private. A disconnect or revoked grant can prevent these updates. Inspect the private `linear-<run>.json` journal, Desk reservation, worker receipt and actual issues before retrying. Writes across issues are sequential and can partially succeed. Reconcile manually and prepare a fresh eligible scope. Never auto-clear a human hold.
* QA-ready leaves work In Review. Only [separately authorized delivery](autodelivery.md#optional-linear-completion) can move verified work to Done. Milestones reflect their issues. This channel never edits milestone settings, creates tickets or launches another feature.
