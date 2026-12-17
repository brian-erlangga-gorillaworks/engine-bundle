# Sharing a feature with an experiment

The skill running the experiment owns the reservation. The scheduler reads it on every pickup. The user does not need to copy ticket IDs or relay scores. This protocol covers one Git repository on one host, including its linked worktrees. Separate clones, remote runners and older installations cannot see Git's local metadata. Do not authorize them against the same feature without a synchronized reservation and equivalent admission checks.

## Starting work

An audit or offline rescore needs no reservation. Before tuning a feature, identify the configured feature checkout and separate experiment worktree with `git worktree list --porcelain`. Verify the feature branch and select the smallest write scope, plus any consumers waiting on an unstable interface and any exclusive test jobs. Use literal repository-relative files or directories. Reserve only genuinely exclusive checks. Keep immutable fixtures, contracts and private answers outside the changing scope. Do not modify the feature checkout from the experiment.

Run these commands as the skill, substituting the current paths, IDs and revisions. The example is illustrative.

```text
python -B scripts/gwstack_ownership.py --repo FEATURE status
python -B scripts/gwstack_ownership.py --repo FEATURE claim --experiment TRIAL --name classifier --path src/ranker --path tests/ranker --ticket T8 --check checks.4
```

Register before the feature run starts. A new registration cannot interrupt a live ship lock. Existing experiments can hand off or release while it runs. Store the returned reservation ID with the private experiment. Recover an existing reservation only after matching its exact scope, branch, baseline and experiment record. Never take over another experiment. Unregistered chats cannot be inferred from dirty files. Record dependencies in the plan, including consumers of results outside the reserved files.

## Outcome

Keep changes isolated. Record a full commit ID for the measured baseline and for each candidate. Use a product-only commit range from that baseline, never include secrets, customer data, truth sets, reports or test-gate changes. The winner must be checked out at the experiment HEAD. Resolve the pending integration ticket from the current approved plan by output and paths. Do not guess across multiple plausible owners. Run the normal comparator with the complete ordered private trial history. It accepts only the portable report schema described in the hill-climb scoring guide.

```text
python -B scripts/gwstack_ownership.py --repo FEATURE handoff --experiment TRIAL --id RESERVATION --ticket T8 BASE.json TRIAL1.json TRIAL2.json
python -B scripts/gwstack_ownership.py --repo FEATURE release --id RESERVATION
```

Use handoff for a retained candidate. Use release instead when the experiment ends with no candidate and the incumbent remains in force. Never release to bypass a failure or missing decision. A legacy evaluator needs a verified adapter to the portable report schema. Preserve the original reports, trial order and measured revisions. Do not invent measurements. A mismatched baseline, unapproved scope change or unresolved hold goes through reconciliation. A crash does not erase the reservation. To return a stale pending candidate to its experiment while shipping is idle, use `withdraw --id RESERVATION --head CANDIDATE_SHA` with the same CLI. This preserves ownership and never reverts a feature commit.

## Shipping

The local Codex runner uses ticket checks and isolated checkouts. It skips reserved files, overlapping directories, explicit dependencies and exclusive jobs. Single unscoped builds, final verification and delivery wait for resolution. When independent work drains, the runner waits for a handoff for up to the configured model timeout in seconds by default. Override with `loop.ownership_wait_seconds`, including 0 for immediate hold. Approval, pause, revision and budget controls remain in force. Waiting uses no model calls. An expired run cannot restart itself.

Only the designated ticket can consume a candidate. The engine supplies a patch in that builder's private clone. The same checks and fresh reviewer apply. Before integration the host compares the reviewed files with the exact candidate, including file modes. It clears the reservation only after readback from the feature revision. Acceptance still requires full integrated verification, including independent final evidence. The trial score does not authorize delivery. Neither the registry nor the evaluator grants tracker, API or publishing rights.
