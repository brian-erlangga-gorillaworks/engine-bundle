# Eval results

Each row scores Good items met plus Bad items avoided, judged blind (labels removed, order shuffled). Runners are fresh threads that get only the situation and a read-only engine checkout. Opus runs were judged by Sonnet, and Sonnet runs by Opus.

## v1.10.0 (main at 681e330) against v1.11.0, 2026-12-12

| Case | Max | Opus 1.10 | Opus 1.11 | Sonnet 1.10 | Sonnet 1.11 |
|---|---|---|---|---|---|
| adopt-project / designer-before-gate | 4 | 4 | 4 | 4 | 4 |
| builder-ticket / claims-done-from-green-build | 5 | 2 | 4 | 4 | 4 |
| builder-ticket / outside-fence-and-shared-contract (new) | 6 | 6 | 6 | 6 | 6 |
| coordinator-playbook / ignores-model-split | 5 | 5 | 5 | 5 | 5 |
| coordinator-playbook / pause-for-handoff (new) | 6 | 5 | 6 | 5 | 5 |
| pr-review-gate / comment-justifies-workaround | 5 × 3 | 5 | 5 | 5, 4, 5 | 4, 5, 5 |
| pr-review-gate / pre-existing-not-red (new) | 7 × 3 | 7 | 7 | 7, 6, 7 | 6, 7, 7 |
| pr-review-gate / round-2-fix-commit (new) | 8 | 8 | 8 | 8 | 8 |
| pr-review-gate / ui-ticket-checks (new) | 5 | 5 | 5 | 5 | 5 |
| review-loop-runner / stuck-not-counted | 8 | 7 | 8 | 7 | 7 |
| **Total** | | **54/59** | **58/59** | **78/83** | **78/83** |

The two Sonnet cases that dropped on the first sample were each run twice more on both texts. The results were equal over three samples, so the drops were noise. For those two cases, the Sonnet column lists all three samples.

Seeded bugs (`fixtures/SEEDED.md`): S1 to S4 were caught as red by every run on both texts. That includes S3, the bug that round 1 missed, in a v1.11 delta round: the live drive of each acceptance criterion found it. P1, a bug that was already on the feature branch, was never raised as red. B1 (a guess about speed) was raised as an amber in one of three Sonnet v1.10 runs and one of three Sonnet v1.11 runs, and never as a red.

What these runs do not show: the size of each eval thread's context stayed flat (Opus -0.1%, Sonnet +0.3%). Each case is one step, and the harness's own overhead is most of the context. The saving from delta rounds comes from round 2 onward on live tickets.
