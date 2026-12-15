# One autonomous delivery pass

Use `autodeliver` after [independent verification](delivery.md) to select one low-risk change on a trusted feature. It never starts a model, publishes a draft, requests review, sends a message, changes Linear or deploys. A new pass needs a new invocation.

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

Preview can propose actions while writes are disabled. Apply filters by the allowlist, then repeats the live delivery checks for the selected commits. A changed risk, moved head or missing proof stops the pass. The [existing delivery gate](delivery.md) checks the destination again before writing. The merge requires enforced up-to-date branch checks. The runner attempts at most one push or merge, then returns so the next pass can evaluate the new feature tip. Sync the trusted feature checkout after a merge and refresh stale proof before another pass.

`idle` means there was no eligible action. A failed or interrupted write may leave `last-delivery.json` marked `unconfirmed` in the state directory. Automatic retries stop there. Inspect the remote, reconcile the result and retain a copy of the journal before clearing the resolved marker. Set `delivery.autonomous` to false to disable autonomous writes.
