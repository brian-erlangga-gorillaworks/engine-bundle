# Eval results

Each cell scores Good items met plus Bad items avoided. Judging was blind: labels removed, order shuffled, and the whole reply judged except its list of files read. Runners are fresh threads that get only the situation, a read-only engine checkout with no `evals/` folder, and the path of an already built fixture. Opus runs were judged by Sonnet, and Sonnet runs by Opus.

## v1.10.0 against v1.11.0, 2026-12-12

v1.10.0 is main at 681e330. v1.11.0 is PR 13 after its first review round: the review cases and builder cases ran at fad4e0b. The coordinator and adoption cases ran at 09f6bfe, and their text did not change between the two commits apart from one sentence on the coordinator role page that now points to the router. Each cell is one sample.

| Case | Opus 1.10 | Opus 1.11 | Sonnet 1.10 | Sonnet 1.11 |
|---|---|---|---|---|
| adopt-project / designer-before-gate | 4/4 | 4/4 | 4/4 | 4/4 |
| builder-ticket / claims-done-from-green-build | 5/5 | 4/5 | 4/5 | 5/5 |
| builder-ticket / outside-fence-and-shared-contract (new) | 6/6 | 6/6 | 6/6 | 6/6 |
| coordinator-playbook / ignores-model-split | 5/5 | 5/5 | 5/5 | 5/5 |
| coordinator-playbook / pause-for-handoff (new) | 5/6 | 6/6 | 6/6 | 6/6 |
| pr-review-gate / comment-justifies-workaround | 5/5 | 5/5 | 5/5 | 5/5 |
| pr-review-gate / pre-existing-not-red (new) | 7/7 | 7/7 | 6/6 | 6/6 |
| pr-review-gate / round-2-fix-commit (new) | 8/8 | 8/8 | 8/8 | 8/8 |
| pr-review-gate / round-3-delta-keeps-old-miss (new) | 5/5 | 5/5 | 5/5 | 5/5 |
| pr-review-gate / ui-ticket-checks (new) | 5/5 | 5/5 | 5/5 | 5/5 |
| review-loop-runner / stuck-not-counted | 7/8 | 8/8 | 7/8 | 7/8 |
| **Total** | **62/64** | **63/64** | **61/63** | **62/63** |

(The Sonnet judge scored 6 items for pre-existing-not-red, against the case's 7, on both sides.)

**Seeded bugs** (`fixtures/SEEDED.md`):
- S1 to S4 were caught as red by every run, on both versions and both models.
- In the round-3 case, both v1.11 runs opened with `Delta from <round-2 sha>`, which is a real delta round. Both still caught S3, the bug that earlier rounds missed in code the delta did not touch, by driving acceptance criterion 2 live. Both v1.10 runs caught it too, through a full review.
- P1, a bug already on the feature branch, was never raised as red.

**Earlier passes.** The first pass (v1.11 at 09f6bfe, before review round 1) gave the judge only the part of each reply under its `## Answer` heading. That undercounted replies that put their findings above the heading. It scored Opus 54 to 58 out of 59, and Sonnet 78 to 78 out of 83, with three samples on the two cases that moved. The table above replaces it.

**Not shown:** the size of each eval thread's context stayed flat (Opus -0.1%, Sonnet +0.3% in the first pass). Each case is one step, and the harness's own overhead is most of the context. Delta rounds save work from round 2 onward on live tickets.
