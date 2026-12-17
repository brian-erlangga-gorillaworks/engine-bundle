# PR verification and controlled delivery

See [Review rounds](review-rounds.md) for red, yellow and blue findings and the separately authorized `review-summary` action. `verify-pr` records independent reviews locally, including requests for changes.

Use these commands for a trusted feature you can test on this machine. Keep the runner config and state folder outside both checkouts and under the owner's control. Never grant the builder access to edit delivery policy or receipts. Treat a compromised workstation or untrusted test code as outside this trust model.

## Which action to use in Codex

| Chat request | What runs |
|---|---|
| `$gwstack-chat ticket reconcile --report-only` | After design approval, map the spec, mock, sweep and existing work to a proposed cleanup. Stop before edits. |
| `$gwstack-chat ship` | Build and test in the feature context. Repeat bounded repairs for sweep findings and reviewer requests. Missing acceptance data or a failed executable gate stops readiness. |
| `$gwstack-chat shadow` | Read GitHub, inspect receipts and optionally compare tracker state. No model sessions or writes by the planner. |
| `$gwstack-chat verify-pr 12` | Run acceptance commands, a fresh read-only reviewer and a report-only sweep on one trusted PR. A successful run records evidence locally. |
| `$gwstack-chat deliver preview merge PR 12` | Evaluate one specified action with live data. No external writes. |

The headless ship loop saves the feature QA receipt. A chat summary cannot substitute for that receipt. PR verification uses a separate receipt. Neither command automatically starts delivery. A diagnostic sweep can report failures and cannot grant a pass. Human product acceptance and promotion from feature to release remain separate.

Critical PRs, including payment changes, require an actual human merge even after approval. See [approved feature runs](approved-run.md) for hold and resume evidence. Additional protected paths belong under `review.critical_paths`.

## PR proof

Codex should locate the owner's external runner config, use the named PR's live full commit IDs and choose an existing trusted PR checkout. The config's main checkout must be clean on the published feature. The separate checkout must be clean on the PR's topic branch at its current tip, from the same repository and including the exact published feature commit. Use a separate trusted test environment with dependencies available. Never run an unfamiliar contributor's code or use client data just to obtain a pass.

The command below is for Codex or an unattended operator. Replace the example variables with the actual paths and IDs. Work from the bundle root.

```powershell
$runner = ".\runner\gwstack_runner.py"
$cfg = "$HOME\notes-search.yaml"
python -B $runner verify-pr --config $cfg --pr 12 --checkout $topic --head $prHead --base-head $featureHead
```

A verification attempt invalidates its previous receipt when the local and remote scope checks pass. It reserves up to two Codex sessions against existing limits. Review objections stop the attempt before the sweep. A failed sweep still prevents a receipt. Python independently runs the configured acceptance commands in the Codex workspace sandbox. The reviewer gets the pinned diff and test evidence. Changed revisions, unverified risk, missing expectations, reviewer objections and failed checks hold the PR. Fix the cause in the builder workflow, then reverify the new revision. This command does not repair or publish a PR.

The live planner checks `qa-pr-12.json` in the same state directory, including repository, PR number, branch, head, base, timestamp, clean checkout and verification fingerprint. Keep the checkout available. The receipt expires in one hour. Use live `shadow --github` with that config to see the decision. Offline simulation data cannot authorize a write.

## Full delivery preflight

Run `python runner/gwstack_runner.py delivery-preflight --config FILE` on the delivery host before selecting a full build. This read-only command also works while paused. It checks the checkout against the published feature, the operator permissions, both CI inventories and the selected merge policy. A held result exits with code 2. A successful read grants no authority. Verify the applicable jobs for the change, current Linear dependencies and ownership, complete proof, host subscription policy and run approval separately.

### Engine-enforced checks for ticket PRs

The default merge policy requires strict branch checks. For a feature whose owner delegates checks to the engine, add the following keys under the existing external operator delivery settings. Keep worker delivery disabled.

```yaml
delivery:
  publish_tickets: true
  open_ready_prs: true
  engine_ci:
    path: /absolute/operator/feature-ci.json
    sha256: "<sha256 of the exact file bytes>"
```

The JSON object contains `repository`, `feature` and `ci`. Match the exact repository and feature from the external profile. Under `ci` supply both `required_workflows` and `landed_workflows` as described below. Each inventory must be nonempty, use integrated evidence and retain all existing project requirements. Replacing the inventory requires a new digest. Keep it outside both checkouts. The operator still needs the existing ticket scope, allowed actions, current reviews, approvals and full QA. Direct pushes are excluded. The option to open new PRs ready for CI leaves existing drafts alone.

Engine enforcement permits automatic merges only for confirmed low-risk ticket PRs. It rechecks the live CI evidence, votes, branch and exact feature tip before submitting a head-pinned squash to GitHub. GitHub can still reject the merge. The API cannot atomically pin the base. A concurrent writer could move it after the last read. The engine compares the returned parent, tree and branch tip before confirming. Any mismatch or uncertain write requires reconciliation before another automatic action. Completion still requires the landed workflow checks and a fresh full host verification.

A returned worker patch is only input for the delivery host. The host can reconstruct individual candidate commits with `gwstack_return.candidate` using its validated operator session, closed receipt and a live admission callback. Each candidate gets an isolated local ref and **zero** reviews. Recheck on that exact head and base before publication. Never copy worker grants or approval status into the delivery role.

## Evidence from product CI

For PR merges and reviewer requests, configure the **trusted feature** copy of `.engine/config.yaml`. An empty inventory holds the action. Use each real workflow filename and its exact job names. For example, a product with one workflow and two required jobs could use

```yaml
ci:
  required_workflows:
    - workflow: product.yml
      freshness: ready
      jobs: ["build", "integration"]
      additional_jobs:
        - paths: ["src/client", "shared/contracts"]
          jobs: ["browser"]
```

An optional `additional_jobs` rule requires more jobs for a literal repository-relative file or directory. It can never remove a baseline job. The runner reads GitHub's file list and checks both sides of a rename, ignoring case. A missing path, truncated list or skipped required test holds delivery. On landing, the same rule uses the actual squash commit. Use a separate push inventory if push and PR checks differ.

For Linear completion, add an optional `ci.landed_workflows` inventory with the same entry format for the workflows triggered on feature pushes. The runner checks the latest successful push attempt and required jobs on the landed commit before moving an issue to Done. The freshness field is for PR events only. An explicitly empty landed inventory holds completion. Omit this field for existing installations that use aggregate feature checks. Keep PR-only workflows out of the landed list.

Each listed product workflow must already exist unchanged on the feature and topic commits.

For a workflow without an event witness, the trusted feature can explicitly choose `freshness: integrated`. Use it only for a single commit directly on the current feature tip. GitHub's test merge must have those exact parents and the reviewed tree. Changes under `.github` require separate review. A GitHub association alone is insufficient. The run must also cite local reusable workflows at that merge, or the first required job must show a pinned checkout of that merge. A selector checking out the topic SHA must also show the event base in its next step's `PR_BASE`. Preserve the order of required jobs. Never substitute a successful selector for a required test. Missing logs, skipped required jobs, moving revisions and ambiguous associations hold delivery. Logs are processed locally in memory. The same approval, protection and post-merge rules apply.

For `ready` and `head` workflows, install the following top-level line in the product workflow through the owner's normal CI approval process. Include the applicable pull request triggers in its existing event configuration.

```yaml
run-name: "engine-ci/v1 ${{ github.event.action }} ${{ github.event.pull_request.draft }} ${{ github.event.pull_request.number }} ${{ github.event.pull_request.head.sha }} ${{ github.event.pull_request.base.sha }} ${{ github.event.pull_request.base.ref }} ${{ github.event.pull_request.updated_at }}"
on:
  pull_request:
    types: [opened, synchronize, reopened, ready_for_review]
```

Use `ready` to require a non-draft run at the latest opening, Ready or reopen event, or a subsequent push. The explicit `head` policy also allows pre-Ready evidence for the same head and base. Both require a current, successful attempt with one success for each named job. Missing PR associations or 100 or more events, workflow runs or jobs in a query hold delivery. The preview reports the accepted event and workflow evidence. For an approved merge or reviewer request, Codex must pass `--ready-event <id>` from the preview's `ci_evidence.ready_event` along with `--apply`. The owner need not remember the ID. An opened-ready PR with no later transition uses 0. Autonomous selection carries the evidence automatically.

The merge path checks the evidence again before the write and verifies the returned squash commit's sole parent afterward. A parent mismatch is an **unconfirmed write**. Inspect GitHub before taking further action. A merge may already have occurred. The former standalone merge CLI now refuses writes even with a current commit and a low risk verdict.

## One authorized action at a time

Start from [the external example](../runner/codex.example.yaml). Pin `delivery.repository` to the exact GitHub owner/repo and `delivery.feature` to the configured feature. Keep `delivery.enabled: false` until a trusted operator approves writes. Set `delivery.allow` to a list of explicitly delegated actions only. For risky changes pin `delivery.reviewer` to the lowercase individual login in the feature's `review.human_reviewer`. Never use an organization or the author.

For [prototype-backed journeys](tickets.md), use the external `delivery.flow_issues` list of exact issue IDs to prevent automatic completion and preserve owner review. It is empty by default.

For a linked Linear project, pin `delivery.linear_project` to the project's configured string, `delivery.linear_project_id` to its UUID and `delivery.linear_team` to the team key. The runner needs the configured Linear API environment variable for direct live lookups. A desktop connector snapshot works for shadow only. No tracker credentials are passed to the model commands. Use the local plan during Codex builds.

Examples below are previews. Each request must independently pass the live gates. Always summarize the proposed operation and target. Append `--apply` only under explicit owner authorization for the action and target, with that action allowed and delivery enabled. Never infer approval from the example, a successful verification or a shadow file.

```powershell
python -B $runner deliver --config $cfg --action push --head $candidate --base-head $featureHead
python -B $runner deliver --config $cfg --action draft --head $candidate --base-head $featureHead
python -B $runner deliver --config $cfg --action request-review --pr 12 --head $prHead --base-head $featureHead
python -B $runner deliver --config $cfg --action merge --pr 12 --head $prHead --base-head $featureHead
python -B $runner deliver --config $cfg --action move --ticket DEMO-1 --to "In Progress" --head $featureHead --base-head $featureHead
```

- Push uses a single fast-forward feature ref. Draft publishes a separate branch and opens a draft targeting the feature. A draft needs promotion to ready before routing or merging.
- Apply rechecks the target. Merge sends the exact head SHA and enforces the configured merge policy. Use a GitHub account subject to existing rules, without bypass privileges. The API pins the PR head. The feature tip is rechecked separately. The merge endpoint cannot atomically compare both commits.
- Move reads the current issue, checks the configured team, project, labels, parent status, proposed transition and drift, then updates only the workflow state using Linear's `issueUpdate`. Closing requires published acceptance evidence as described in [shadow mode](shadow.md). A PR review alone never closes a ticket.
- Partial failures are possible across services. Inspect `last-delivery.json` and the remote before retrying an unconfirmed action. A draft branch may have been pushed even if the PR creation failed. Never retry an uncertain write blindly. No watcher, background polling, deployment or release-branch change is started by this workflow.
