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

A terminal `held` result needs inspection of the local `ship.json`, current Git checkout and findings. A terminal `qa-ready` result binds to the reviewed head and verification digest. Require the corresponding local evidence, sweep and fresh independent review on that same head before owner acceptance. This path provides no publication, merge, deployment or live tracker changes. A repaired candidate requires another sweep and independent review.
