# A shared starting point after /ticket

One developer drives the interview and reviews the mock with the team. Save the approved decisions and acceptance criteria in the PRD, link the agreed version of the interactive mock, and record ticket IDs, scope and blockers in the plan. When a decision changes, update those files before asking for publication. Chat history is unnecessary.

## What the developer sees

Show the owner a reviewable diff against the base, each proposed file, project, target repository and new branch. Include the engine version and tell them which services will change. Offer to keep the work private or approve the plan and first push together. Never infer permission from a label or a prior approval of the design. Check the files for private content before proposing them. If the owner asks for a draft PR, use the resulting branch as its head. A PR gives the team an optional review page. The worker uses the exact commit.

## What the coordinator does

1. Run `python scripts/gwstack_publish.py preview` with `--repo <product-root> --remote <github-url> --project <project-id> --branch codex/<slug> --base-branch main` and repeated `--file <relative-path>` arguments. Read from the trusted registry for the chosen project. Use an existing remote base that is available locally. The preview contacts the remote for its refs. Use a temporary local bare remote for offline rehearsals.
2. Include the PRD, .engine/plan.md, .engine/golden/golden.yaml, approved mock entry point and its local dependencies. Include relevant decisions, test drivers and context map where present. Only selected text files are supported. Exclude credentials, runtime state, the generated queue, private inputs, chat logs and unrelated changes. If the base lacks required starter code or a required file cannot be included, stop and resolve that gap before publication.
3. After explicit approval of this destination and content, repeat the same arguments with `publish` and `--approved <preview-digest>`. The digest checks for drift. Keep a separate trusted record of the human approval. Publication builds one commit from the base, selected files and .engine/handoff.json. It leaves the developer's index and branch alone. It creates a fresh branch only. Never overwrite an existing branch or retry uncertain pushes blindly.
4. Store the returned JSON receipt outside the repository with the operator's approval and pinned engine revision. A trusted dispatcher can provide it to `python scripts/gwstack_publish.py receive --receipt <receipt.json> --folder <new-path>` on a machine with read access. This verifies the branch, commit, parent, manifest and file contents. Discard a failed checkout. Only a verified result can enter the separate approved-run gate.
5. For revisions after team review, reconcile the affected tickets, reapprove the changed context and use a new named snapshot. Never quietly follow the latest branch tip. This helper handles initial publication and receipt verification only. There is no built-in PR creation, cloud dispatch, provider sign-in or automatic merge.

With several developers, keep implementation branches or worktrees separate. Serialize integration. Follow [approved-run.md](approved-run.md) for claims, human holds and permission to run.
