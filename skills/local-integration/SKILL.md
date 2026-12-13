---
name: "local-integration"
description: "Opt an approved run into isolated local ticket review, serialized candidates, served acceptance proof and a single final hosted PR."
---

# Local integration

## Activate

The coordinator records the owner's decision, eligible new tickets, all existing PRs and
their tickets, the approved case revision, the final check inventory and the target
writer policy in `DECISIONS.md`. Post the opt-in and any CI changes through the
repository's existing approval flow before dispatch. See the commented block in
`templates/engine/run/run.yaml`. A brief opts in one new ticket at a time. Tickets
with an existing PR, including intake and adopted PRs, keep their original review and CI.
Finish any remote dependency under its existing workflow before dispatching dependent work.

Confirm that the target accepts a single final PR, can squash merge, and can run every
required job on the combined PR at the selected base. Inventory required repository,
organization and engine rules and the exact check names and app IDs. For the engine
CI template, install the opt-in-aware workflow and pin the supporting engine on the
target. For custom CI, check it applies its normal gates to the combined candidate,
consumes the pinned head/base pair and emits its results as PR-associated GitHub check
runs at the candidate head. Each configured check validates and annotates the current
manifest with `ci --annotate`, or is mapped in `hosted_attestors` to an annotating job
in the same GitHub Actions workflow run. Include that job in `hosted_checks` too.
An independently running workflow needs its own annotation. Each configured workflow
must start a new PR event run when the manifest is edited. If policy requires a PR per ticket, a lower aggregate cap,
or an unsupported check identity, stop before dispatch and record the conflict. Budget
the full batch against the approved aggregate cap. The file-size gate applies to the
combined diff as well as the ticket diffs.

Use `exclusive-writer` and record the actual authority that keeps the target fixed
from final CI through squash. Include automation, humans, syncs and old PRs, then obtain
the exclusive window before final CI. Respect every existing repository protection.
Strict up-to-date checks also allow a target that advances to a candidate ancestor.
The checker can read the target SHA and the approval record. The coordinator must
verify the exclusive window can be enforced. Pause publication if it cannot.

The acceptance case set is a local or approved versioned JSON file. Record the SHA-256
of its exact bytes in the opt-in. Use stable case IDs and explicit required cells.
For example, use `{"version":"demo-v1","cases":{"upload":["en-wide","fr-narrow","reject-invalid"]},"excluded":["legacy-import"]}`.
Only agreed cases are scored. An agreed blocked, failed, unrun or partially exercised
case stays in the denominator. Each case passes once, when every required cell passes.
The owner approves any change in scope or required cells as a new revision. Keep
separately measured read accuracy and ticket status in their usual reports.

Run the CLI in the product checkout with Python 3.10+, Git 2.38+ and authenticated
`gh`. All local commands receive `--run`, `--config`, `--plan` and `--cases`.
Pass `--adapter` except for `verify-squash`. Before dispatch, run `preflight` at the
clean target using a plan with `base` equal to the full target SHA and `tickets: []`.
Pass the proposed batch's `--estimated-lines` against the approved cap.
Repeat preflight on the proposed candidate to check the actual size and ancestry.

## Build and review

- **Builder.** Use your own worktree or clone and isolated app data. Branch from the
  coordinator's pinned local SHA. For builder steps 0 and 3, use that exact starting
  SHA in place of the remote feature ref for the fence, size, and code review range.
  Apply the scope, tests, file size, feature map and live proof as usual. A dependency
  counts as locally available only if the coordinator names its promoted integration SHA.
  A remote dependency must have merged. If the starting SHA changes, obtain fresh review.
- **Handoff.** Keep ticket work local. Send the full SHA, reviewed base, Checklist and
  review link through the authorized project handoff. For a separate clone, share a
  local read-only Git source or a Git bundle (export the ticket ref with
  `git bundle create <local-file> <ticket-branch>`). Transfer no local data or secrets.
  Skip the remote push, draft, ready and PR steps of the builder procedure. Post the
  acceptance proof on the ticket and send the clean summary to the coordinator.
- **Verifier.** Use a separate machine or the isolation in Engine §3. On one device,
  use a separate OS user, VM or container with its own clone, no ticket write/push
  access, and its own harness session, data and ports. Fetch the handed-off ref locally,
  detach at the exact SHA and verify it. Re-run the checks and live acceptance yourself.
  Send the clean summary and proof links to the coordinator. Report findings through
  the usual loop. Scope, high-risk review, swarm, mutations and triage still apply
  when the run calls for them. Tickets stay In Review until the final merge.

## Integrate and prove

Only the coordinator writes the candidate checkout and proof refs. Work from a clean
disposable checkout of the pinned base. Add one independently cleared ticket at a time
via `git merge --no-ff <reviewed-sha>`. Abort conflicts and return for review against
the new starting SHA. The CLI recomputes each merge and compares changed lines,
surrounding context, modes and binary diffs with the reviewed patch. Disjoint
text edits can shift line offsets or file hashes without changing the reviewed
hunks. A hand-edited merge goes back for review.

The plan is coordinator-owned JSON. It holds the complete ordered chain from the
pinned target. Copy review data from trusted verifier handoffs and owner links.
For each ticket use this shape, with full 40-character commits.

```json
{
  "base": "<target sha>",
  "tickets": [{
    "id": "DEMO-1", "base": "<reviewed starting sha>", "head": "<reviewed ticket sha>",
    "integrated": "<two-parent integration commit sha>",
    "builder": "builder-id", "builder_login": "builder-login", "verifier": "reviewer-id",
    "review": "https://example.com/review",
    "summary": {
      "rounds": 1, "findings": {"red": 0, "amber": 0, "red_open": 0, "amber_open": 0},
      "fresh_start": false, "high_risk": false, "shared_contract": false,
      "codebase": {"contract_changed": false}, "verified_at": "<reviewed ticket sha>"
    },
    "owner_yes": null
  }]
}
```

Record the normal human-lane authorization on each affected ticket in `owner_yes`.
The coordinator checks the authorship of approval and review links, the builder's
GitHub account mapping, the fence,
test/eval and verify blocks, findings and trust decisions. The CLI validates commit
relationships and the recorded verdict. A link or claimed identity is not authentication.

From the checkout at the combined head, build and serve that clean candidate. Use the
project's independently reviewed adapter. It is a Python file pinned by the exact
SHA-256 of its bytes. The CLI calls it with `identity` or `verify` as argv[1] and
passes a JSON request on stdin. Return one JSON object on stdout and exit zero.

- `identity` queries the running app or runtime for the full source commit, fingerprint
  of its actual loaded artifact (or a manifest spanning all served components),
  runtime-input fingerprint and unique launch/build session. Return `head`, `artifact`,
  `runtime`, `session`. The digests cover the loaded artifact bytes, harness,
  dependencies, config, input/fixture revision and backing-store identity. Include a
  session ID that changes when the app is restarted or rebuilt. Reading Git HEAD,
  the requested revision or an unused artifact from disk is insufficient.
- `verify` runs the combined ticket checks and integration invariants and drives the
  approved cells against that same session, including any required live saved-state
  cross-check. Return `{"integration":"pass"|"fail","cases":{caseId:{cellId:"pass"|"fail"|"blocked"}}}`.
  A missing cell is unrun. A final failure supersedes a prior pass. Emit opaque
  IDs, results and digests. Keep raw inputs, screenshots and private data out of output.

Run `prove --previous <last-promoted-full-sha>` (40 zeros only on first use).
The CLI takes a repository-local proof lock, claims an attempt and verifies clean source and served identity before and after
the drive. Passing combined checks, no failed acceptance cells and no regression of
previously passed cells allow a provisional promotion for dependent tickets. Blocked
and unrun cases stay in the denominator. Only full proof advances the publication-ready
`tested` ref. Git's compare-and-swap protects both stages. Failure or interruption
keeps the previously promoted and tested commits and blocks publication of the current
attempt. Retry from the actual prior promoted SHA. Keep proof runs in the coordinator's checkout and reserve the running
app and database for that proof while it runs.
Use `report` with the same inputs to read current acceptance and ticket counts.
Missing, superseded or stale proof is unscored. Keep the tested refs and attempt refs
local, including when pushing the final publication branch. A new target, candidate,
case set, runtime or artifact requires current proof.

## Publish, review and close

After a `passed` result, the coordinator pushes only the tested commit to one publication
branch and opens one final PR. Copy the CLI's `manifest` object as one JSON line inside a
fenced `engine-local-integration` block in the body. Link each ticket and its proof,
plus the scope and risk decisions. The hosted template validates the target's opt-in,
manifest and commit chain. It checks per-ticket and aggregate size and keeps the
combined file-size check. The coordinator's CLI checks the local proof independently.

The final verifier independently reviews the whole diff and the combined acceptance
evidence at the candidate SHA and pinned base. Use an approved GitHub reviewer
independent of the PR opener, integrator and constituent builders. The CLI excludes
the opener and the recorded builder accounts. Record an approval at that SHA with a line
`engine-local-proof: <manifest.proof>` in the GitHub review body. Posting a normal
comment does not count. Run `check-pr --pr <number>` while the tested session is
available. A complete named set of exact-head, exact-base hosted checks must succeed
and attest the current manifest's proof digest. For a carried check, GitHub's Actions
jobs API must place that exact check and its attesting check in the same workflow run.
If an identity or the target changes, rebuild and re-prove, update the manifest,
request new review and rerun final CI.

Only the coordinator merges under the owner's authorization, including any additional
human-lane approval. Check state size and privacy as usual. Keep the target guard
in force through the normal head-pinned squash into the named target. Run
`verify-squash --pr <number>` before marking tickets Done. It verifies the squash
parent equals the pinned base and the result tree equals the tested candidate.
Record the same merged SHA and CI link on each ticket's own Gate 5 proof, with that
ticket's eval result where applicable. A mismatch blocks closure and goes to the owner.
