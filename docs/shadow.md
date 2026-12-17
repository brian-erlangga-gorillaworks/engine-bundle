# Shadow delivery

Use `$gwstack-chat shadow` to answer “What would ship, what would wait, and why?” It previews delivery to the configured **feature branch**. A hold is a valid result. This action cannot push, create a PR, request a reviewer, merge, move an issue, approve a release or start a model session. Live PR decisions need [the approved CI inventory](delivery.md#evidence-from-product-ci). The legacy standalone merge command refuses writes.

## Running from chat

1. Check the feature checkout and read its `.engine/config.yaml`. Use a matching runner config when available. Do not fetch, switch branches, stash, run tests, edit the product or start another writer.
2. For a linked Linear project, use the connected read tools to get current non-archived issues from that project only. Page to completion. Request only the fields below. Keep the snapshot outside the checkout in a local temporary directory. Skip the snapshot if access, scope or completeness is uncertain. Respect any stricter read-only instructions.
3. Run one of the following commands from the bundle with the actual paths. Omit `--linear` if unavailable. Never invent a QA receipt. If the user requires offline operation, substitute `--snapshot <file>` for `--github` with a previously collected snapshot.

```powershell
python -B runner/gwstack_runner.py shadow --config <config> --github --linear <issues.json>
python -B scripts/gwstack_shadow.py --repo <checkout> --github --linear <issues.json>
```

4. Summarize checkout drift, CI, PR risk and holds, proposed tracker transitions and missing inputs. State which data was unavailable. Never carry out the proposals. Keep usernames, raw titles, code, transcripts and client data out of a shared summary.

## Evidence

- The GitHub CLI reads refs, open PRs targeting the feature, changed paths, reviews and checks using GET. Unavailable, truncated or moving inputs can halt the preview. The collector does not fetch Git objects. A missing published commit locally blocks history comparison.
- A successful headless ship loop saves a compact `qa-delivery.json` beside `ship.json`. The standalone command can read that directory via `--state-dir`. The planner checks ready status, checkout, branch, commit, case count and the current verification fingerprint. A chat-only review without this receipt leaves local delivery pending. The planner never runs the commands in a contract.
- A clean, verified, ahead-only low-risk sprint change can propose a feature push when the published feature has green CI. Other verified changes can propose a draft from a separate topic branch into the feature. Existing PRs take precedence. No action targets the base branch.
- PR review checks both risk and correctness. Strict paths, watched pipeline code without an evaluation, a high-risk label, size and independent review can raise risk. Risky work needs a single named `review.human_reviewer` distinct from the author and organization. Drafts, failed checks and missing proof stay held. A human approval counts only on the current PR commit. Use [verify-pr](delivery.md) to create a receipt tied to the exact PR head and feature base. The live planner reads these receipts from the external state directory. Offline simulations never authorize delivery.
- Tracker proposals cover open PRs and references in the last 100 published commit subjects, including aliases from `.engine/linear-map.md`. A single linked draft can explain a move from Todo to In Progress even if CI failed. A ready PR can move In Progress to In Review. A commit reference alone never closes a ticket. Done also needs a current published receipt, green CI, no open PR and an explicit `accepts_ticket: DEMO-1` on a verified golden case. Only add this field when that case establishes the ticket's approved acceptance criteria. Parked and parent issues are held and terminal states are left alone.

## Snapshot formats

Use UTC timestamps no older than one hour. A tracker snapshot has `project` matching the configured project string exactly, the resolved `projectId`, `captured_at` and an `issues` array. Each issue includes `id` (team identifier such as DEMO-1), `projectId`, `status`, `labels` (names) and `parentId` (identifier or null). No customer material is needed.

The optional GitHub replay file uses the normalized object returned by `github()` in [the planner](../scripts/gwstack_shadow.py). Only offline replay accepts a `simulations` object keyed by PR number. Each test entry contains `approved`, `head`, `branch`, `base_head`, `inputs` (SHA-256), `cases` and `risk`. See [offline tests](../scripts/tests/test_shadow.py). These fixtures are for decision testing only. Exit code 0 means a preview was produced, including holds. Exit code 2 means no reliable preview was available.
