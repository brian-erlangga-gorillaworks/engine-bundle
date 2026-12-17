# One autonomous delivery pass

Use `autodeliver` after [independent verification](delivery.md) to select one low-risk change on a trusted feature. It never starts a model, publishes a draft, requests review, sends a message or deploys. Linear completion requires a separate scope and permission below. A new pass needs a new invocation.

Start with a preview. Use the same external Codex runner config and state directory used for verification. Pin the repository and feature as described in [controlled delivery](delivery.md). For linked Linear projects also pin the project name, ID and team. The command reads GitHub and relevant Linear issues live. It accepts no offline snapshot.

```powershell
$runner = ".\runner\gwstack_runner.py"
$cfg = "$HOME\notes-search.yaml"
python -B $runner autodeliver --config $cfg
```

Read `decisions` for each PR and unpublished local change. An eligible push needs a clean, verified sprint candidate with green published CI. A merge needs the feature checkout at the published commit, current independent PR proof, green checks and a clear merge decision. The lowest eligible PR number wins. The selected action and head appear at the top level. Other eligible rows remain proposals. A risky change stays with a human even after an approval. Missing evidence, stale commits and ambiguous issue links hold delivery. More than 25 linked issues exceeds the live lookup limit.

## Enable a delegated action

Only an owner who has authorized autonomous changes to this feature should enable the following settings in the external runner config. Limit `allow` to the delegated actions. The example permits feature merges only. Add `push` only for authorized direct feature pushes.

```yaml
delivery:
  repository: org/notes-search
  feature: feature/search
  enabled: true
  autonomous: true
  allow: [merge]
```

```powershell
python -B $runner autodeliver --config $cfg --apply
```

Preview can propose actions while writes are disabled. Apply filters by the allowlist, then repeats the live delivery checks for the selected commits. A changed risk, moved head or missing proof stops the pass. The [delivery gate](delivery.md) checks the destination again before writing. The default requires enforced up-to-date branch checks. Ticket publishers can opt into [engine-enforced checks](delivery.md#engine-enforced-checks-for-ticket-prs) for a specific feature. The runner attempts at most one push, merge or approved completion, then returns so the next pass can evaluate the new feature tip. Sync the trusted feature checkout after a merge and refresh stale proof before another pass.

`idle` means there was no eligible action. A failed or interrupted write may leave `last-delivery.json` marked `unconfirmed` in the state directory. Automatic retries stop there. Inspect the remote, reconcile the result and retain a copy of the journal before clearing the resolved marker. Set `delivery.autonomous` to false to disable autonomous writes.

## Optional Linear completion

In the separate trusted delivery checkout, add the following fields under the existing pinned `delivery` configuration. Keep `enabled` and `autonomous` false until the owner delegates these actions. Preview with `autodeliver` first.

```yaml
  allow: [move]
  linear_team: DEMO
  linear_project: Sample
  linear_project_id: sample-project-id
  linear_completion:
    issues: [DEMO-1, DEMO-2]
    parents:
      DEMO-3: [DEMO-1, DEMO-2]
```

A pass considers one In Review issue after any eligible push or merge. Completion needs a clean checkout matching the published feature, green CI, a current low-risk independent QA receipt, a landed ticket reference in the last 100 commit subjects and a golden case with the corresponding `accepts_ticket`. The Desk batch mapping alone cannot supply proof. Open linked PRs, owner-only flows, holds and unfinished prerequisites prevent completion. List every immediate parent and its full child set. A parent needs all its children completed and covered by the same proof. Re-run the pass for each transition. No feature run enables this automatically.

### Projects with separate plan IDs and Linear IDs

Keep the local ID in the check mapping. For example, a plan row with ID `T7` and Linear ID `DEMO-42` uses `T7` for `codex.ticket_checks` and `accepts_ticket`. Use `DEMO-42` in `delivery.tickets` and `delivery.linear_completion.issues`. With ticket publication enabled, these two external lists must cover the same leaves. Each child belongs to at most one immediate parent. A boolean cannot specify the completion scope.

The host reads the committed plan and rejects ambiguous IDs or changed assignments. It records the host check IDs for each Linear issue in `qa-delivery.json` only after the complete suite returns the expected exits, including negative controls. A portable worker can renumber its checks. Its receipts cannot replace host evidence. Reverify after a mapping change or a change to the published head.

### Reviewed returns from a separate worker

The Python operator can pass a closed session and its verified receipt through `gwstack_return.OperatorBatch` to `gwstack_runner.loop(..., returned=batch, authorize_phase=...)`. Keep the session on the trusted host. The worker config, model prompts and CLI arguments must never contain it. The operator supplies a clean isolated checkout at the published feature base. It checks the returned grant identity, current ticket eligibility and ownership in `check_live` and validates distinct host authority on every phase. A worker grant cannot authorize the host.

The selected work, return and explicit publication scope must match. Each imported candidate enters a disposable checkout with zero builder calls. The normal checks and two independent reviews still run. A rejected candidate consumes the ordinary repair allowance. For ticket publication the runner combines the repaired tree into one commit on the original base inside the disposable checkout before repeating checks and reviews. It preserves the proof requirement for the integrated revision. If more tickets remain, the operator must reconcile the next batch before feature QA.

When ticket publication is enabled, the merge selector also requires a confirmed publication receipt for that issue, PR number, branch, head and base. A missing or moved receipt holds the PR. After merging, sync the trusted checkout and verify the published squash. The Linear completion path checks the landed workflow attempts again before changing state and reads back the issue identity and completed status. A lost acknowledgement leaves the journal unconfirmed and prevents automatic replay.

This operator interface does not install a dashboard adapter, promote a draft to Ready, schedule the next batch or create a grant. Keep those responsibilities with the authorized controller.
