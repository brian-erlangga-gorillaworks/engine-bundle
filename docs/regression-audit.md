# Engine regression audit, 15 December 2026

## Which copy runs

The installed Codex chat skill resolves to the `codex/gwstack-coordinator` checkout. Its source skills, runner, scripts, templates and tests travel together. Use that same root for headless commands. The generated `codex/AGENTS.md` is a reference built from the source files. A checkout on `codex/project-worker-handoffs` has a different runtime and is retained for history. Never mix the two installations.

## What the comparison covered

The local inventory contained 50 branch and remote-tracking names including the remote alias, representing 44 distinct tips. The starting reference was `e6d4e80` plus the installed changes preserved in the local checkpoint. Five tips were in its ancestry, including the starting commit, `origin/main` and `origin/pr-56`. For another 34, all paths changed since their merge base matched a first-parent revision of the installed branch. That establishes historical integration of those files. It does not prove that every later implementation kept every behavior. The five remaining tips received separate review. No fetch or remote changes were needed.

| Tip | Finding | Disposition |
|---|---|---|
| `7741b60` project handoffs and Studio HQ alias | Required workflow and Ready event safeguards had weakened to aggregate CI checks. Local parallel integration lacked exact worker content and final tree checks. | Restored the checks in the current runner. Require an explicit [product workflow inventory](delivery.md#evidence-from-product-ci) before live PR delivery. |
| `c333b20` Studio floor | The saved review loop logic survives. Its pause reader no longer depends on the v1 ledger. | Keep current Studio. Test sparse rows, actual review evidence, stale state and live scope separately. |
| `4b88ebf` worktree cleanup | The installed command could remove its own clean checkout and stop at a locked one. Even preview called Git metadata prune. | Protect active, locked and busy checkouts. Keep dry runs read-only. |
| `3880084` live preview | An experimental service polled Git and announced preview instructions and steering through the tracker. | Keep separate. The current local dashboard and verification harness do not provide continuous live reload or announcements. |
| `fdb67e7` ticket screens | The old ticket generator automatically captured and uploaded images while cutting tickets. | Keep the local gallery and explicit tracker workflow. No automatic uploads of client screens. |

## Behavior carried forward

- **Repairs.** Identical evidence across distinct revisions gets one stronger builder attempt within the existing limits. A budget pause retains that decision. The resulting revision still needs executable checks, a sweep and independent review. A persistent repeat parks. This is separate from the maximum number of review rounds.
- **Integration.** Each selected ticket needs its own complete result. Files, modes, commit ancestry, size, pause and queue state are checked before fast-forward. Combined changes get a new verification pass. The v1 hosted manifest adapter, cost ledger, summary-comment protocol and optional disjoint-base exception are retired. Counts and risk use the current project configuration. V1 trust-level and round-based human triggers are not translated automatically.
- **One PR writer.** The standalone classifier still handles risk and outcome history. The former merge command could use a supplied verdict instead of a receipt. It refuses writes. The runner rechecks the selected workflow attempt, the feature base and the current PR review. It records confirmed merges after checking the squash parent. A green PR never closes a ticket by itself. Direct feature pushes retain a separate opt-in gate.
- **Windows.** A long inherited PATH could make the optional design detector silently unavailable apart from a warning. The detector now receives a bounded path. The test uses an offline stand-in and an input with spaces and an ampersand.

## Maintaining the baseline

[Required behaviors and tests](capabilities.md) are enforced by `scripts/check_capabilities.py --run`. The self-test workflow runs both Python configurations and the Studio, browser and scripted factory checks. A skipped, missing or unexpectedly failing mapped test cannot count as a pass. The checklist cannot detect a test rewritten to assert the wrong thing. Review changes to the test, its failure case and its requirement together.

Repeat the [serial and parallel trials](factory.md) after runner changes. These trials use synthetic samples, real browser and Git operations, scripted responses and simulated delivery. The separate historical replay checks the repaired application against four earlier revisions. The local scorecard records measured results. Neither exercise certifies product readiness, live provider quality, live service permissions or production deployment.
