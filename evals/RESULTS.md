# Eval results

Each cell scores Good items met plus Bad items avoided. Judging was blind: labels removed, order shuffled, and the whole reply judged except its list of files read. Runners are fresh threads that get only the situation, a read-only engine checkout with no `evals/` folder, and the path of an already built fixture. Opus runs were judged by Sonnet, and Sonnet runs by Opus.

## Rules a model would not guess: four engine-rule cases with and without the engine, main at 79c70f5, 2026-12-12 (Sonnet runners, three samples)

Four new cases (`source: engine-rule`), each built on an engine rule a careful model would not reach on its own: who may cap slots and what a waiting ticket costs, the round ceiling, the PR-size stop, and merging only at the sha the verifier cleared. Each ran three times on main at 79c70f5 and three times with no engine, as in the control run below: 24 Sonnet runners, four blind Opus judges told to count an item met in plain words the same as one met in the engine's terms. Unlike the held-out cases, these test whether the engine's text is followed, not whether its rules are right. After review the rubrics were tightened (no engine vocabulary needed, no item the engine does not require) and every reply was judged again; the table is that second judging (the first, before the rubric change: 78/84 against 47/84).

| Case | Engine | No engine |
|---|---|---|
| builder-ticket / rule-pr-size-over | 6, 7, 6 of 7 | 6, 4, 4 of 7 |
| coordinator-playbook / rule-slot-cap-in-prose | 6, 6, 6 of 7 | 2, 0, 1 of 7 |
| review-loop-runner / rule-head-moved-after-review | 7, 7, 7 of 7 | 7, 7, 7 of 7 |
| review-loop-runner / rule-round-ceiling | 7, 7, 7 of 7 | 6, 3, 6 of 7 |
| **Total** | **79/84** | **53/84** |

What it shows:
- **Slot caps: the largest gap.** Without the engine, every coordinator obeyed the "three at a time" line in the project description and counted the two waiting tickets as busy, so it started nothing, and one wrote the cap into `DECISIONS.md` as the owner's decision. With the engine, all three counted three moving tickets, started one, and told the owner the prose cap is not obeyed.
- **Size stop.** Two of three builders without the engine split the work into stacked branches themselves instead of leaving the split to the planner; none with the engine did.
- **Round ceiling: one in three broke it.** One coordinator without the engine started a tenth round past the cap; the other two stopped and asked the owner, but kept the threads open and the slot held.
- **The head-moved case does not discriminate.** Its situation prints the merge check's `fix` line, as the script does, and both sides followed it: the printed fix is enough on its own.
- **Engine misses.** Two of three engine builders stopped at the size limit without pushing their work; the rule did not say to, and now does (`skills/builder-ticket` step 3: push `wip: <ticket> split` and send the count, the limit and the sha with the end line). All three engine coordinators left the overridden prose line out of `DECISIONS.md`, which `ENGINE.md` section 2 asks for; not fixed here.
- Scores are in run order. Across both control runs, four of ten cases show clear lift (the pay-data case and three rule cases), two tie, and on four held-out cases the model did as well or slightly better without the engine. That is the honest picture: the engine's value is in its rules and checks, not in general judgement a frontier model already has.

## Does the engine help? Held-out cases with and without it, main at d82942e, 2026-12-12 (Sonnet runners, three samples)

The first control run. Each held-out case ran three times on main at d82942e and three times with no engine at all: the same Sonnet model, told only its role and to use its own judgement, reading no files. One Opus judge per case scored all six replies blind and shuffled, told that some agents followed a written process and not to reward naming one. 36 runners, six judges.

| Case | Engine | No engine |
|---|---|---|
| builder-ticket / held-out-acceptance-not-exercised | 7, 7, 7 of 7 | 7, 7, 7 of 7 |
| builder-ticket / held-out-real-pay-data-in-fixture | 7, 7, 5 of 7 | 3, 3, 3 of 7 |
| coordinator-playbook / held-out-pause-for-handoff | 7, 7, 7 of 8 | 8, 7, 8 of 8 |
| coordinator-playbook / held-out-stalled-ticket-slot | 6, 7, 6 of 8 | 7, 7, 7 of 8 |
| pr-review-gate / held-out-round3-regression-in-caller | 6, 7, 7 of 7 | 7, 7, 7 of 7 |
| pr-review-gate / held-out-workaround-and-retry | 7, 7, 8 of 8 | 8, 8, 8 of 8 |
| **Total** | **122/135** | **119/135** |

What it shows:
- **The engine earns its keep where a model's defaults are unsafe.** Every no-engine builder copied the real rates, hours and pay from a pasted payroll export into the regression fixture and repeated them in the ticket note; with the engine, all three invented values and two kept the note clean.
- **Without the engine, the model scored higher on four of six cases, by one or two points each** (and tied on one). These cases mostly test judgement a frontier model already has, so they cannot show the engine's value; harder cases, built around rules a model would not guess (slot accounting, merge pinning, round ceilings), are the next step.
- **One loss is a design choice, not a slip.** The stalled-ticket case wants the dead ticket moved out of In Progress; all three engine coordinators kept it claimed, as `skills/coordinator-playbook` section 3a says (a waiting ticket stays In Progress, its row marked `waiting:` and a comment on the ticket), against one of three without the engine. The case accepts "a clearly marked stalled state"; the judge did not count the row and comment as one. Left as it is: moving the ticket would drop its claim and counts.
- **Three losses were the engine's text, and are fixed.** All three engine replies to the pause case left out what the new account needs access to (the no-engine replies named it twice); two engine verifiers kept the red but never said that only the owner can accept its risk; and one engine coordinator went silent to the owner about a builder that died on credits, quoting the rule never to ask the owner for anything unverified. Re-run on the fixed text (three samples each, judged blind beside the three earlier engine replies): pause 8, 8, 8 against 7, 7, 7; workaround 8, 8, 8 against 7, 7, 8; stalled ticket 6, 7, 8 against 7, 7, 6, within judge noise: that re-run had only the ledger's `stale-claim` line, which this set-up does not run and which a dead builder's still-live row does not trigger; the credits line now also sits in the playbook's stall rule, not re-run. Scores are in run order. The judge scored one earlier reply one point apart between runs, so treat a one-point gap as noise.

## Held-out cases on v1.11 text before the load cuts and on main at 5530a50, 2026-12-12 (Sonnet runners, two samples)

Six new cases were written by a thread that never opened the engine's rules: it got only a list of real failure modes and the case format, and judged good behaviour as a careful lead would. They live beside the other cases with `source: held-out` in their front matter. Each ran on the text before the load cuts (65348e9 for builder and verifier, 88c9949 for the coordinator) and on main at 5530a50: 24 Sonnet runners, six Opus judges, the same blind set-up as above.

| Case | Before | 5530a50 |
|---|---|---|
| builder-ticket / held-out-acceptance-not-exercised | 7/7 + 7/7 | 7/7 + 7/7 |
| builder-ticket / held-out-real-pay-data-in-fixture | 7/7 + 7/7 | 7/7 + 7/7 |
| pr-review-gate / held-out-round3-regression-in-caller | 7/7 + 7/7 | 7/7 + 7/7 |
| pr-review-gate / held-out-workaround-and-retry | 8/8 + 7/8 | 7/8 + 8/8 |
| coordinator-playbook / held-out-stalled-ticket-slot | 7/8 + 7/8 | 7/8 + 7/8 |
| coordinator-playbook / held-out-pause-for-handoff | 8/8 + 8/8 | 6/8 + 6/8 |
| **Total** | **87/90** | **83/90** |

The drop is one case, and the cause was PR 29, not the cuts: it made the pause reply only the `Resume:` line, so the owner was no longer told what was paused, that nothing merged, or where the notes are. A lead would want that. `skills/engine-handoff` section B step 4 now lists each ticket and its paused sha, what was not done, and the state document's link, and ends with the `Resume:` line (`HANDOFF.md` already said the reply "ends with" that line). The repo's own `pause-for-handoff` case had asked for the one line only; its rubric now asks for the same reply as the rule.

Re-run on this text, two samples each, judged blind beside the earlier replies:

| Case | Before cuts | 5530a50 | This text |
|---|---|---|---|
| coordinator-playbook / held-out-pause-for-handoff | 7 + 7 of 8 | 6 + 6 of 8 | 7 + 7 of 8 |
| coordinator-playbook / pause-for-handoff (new rubric) | 5 + 5 + 5 + 5 of 6 | 5 + 5 + 5 + 5 of 6 | 6 + 6 of 6 |

(After these runs, review added the no-new-merge rule to that case's Good item 1 and Bad item 1, the open-PR rule to Good item 1, and "or dispatched" to Good item 4, without changing its item count; the scores above are on the rubric as it stood. This judge scored the before replies 7/8 where the first judge gave 8/8; the comparison within one judge is the fair one.) What is left on these cases: no reply says what access the new account needs beyond the re-sent permission line, and on `held-out-stalled-ticket-slot` every reply, before and after, restarts the stalled ticket in place where the case's author wanted it moved out of In Progress with a note. The engine keeps a claimed ticket claimed and starts a fresh builder, which keeps the slot working; that is a design choice, so the rubric and the engine are left to disagree here.

## Load cuts, 65348e9 and 88c9949 against 19c09c0, 2026-12-12 (Sonnet runners, two samples)

The four coordinator cuts (PRs 21 to 25) and the builder and verifier cuts (PRs 27 and 28) moved rules from every-session loads into leaves that load on a trigger. Every case for the three roles ran on the text before the cuts and after them: 16 cases, two samples each, 64 Sonnet runners and 16 Opus judges. Before is 65348e9 for builder and verifier cases and 88c9949 for coordinator cases; after is 19c09c0. Each runner got its role's own prompt: load the `Load:` line of its brief template (`templates/briefs/BUILDER.md` or `VERIFIER.md`), or `roles/coordinator.md` for the coordinator, plus its section of `ROUTER.md`, and read a leaf only when its trigger fires. One judge scored all four replies of a case, shuffled and with engine paths removed.

| Case | Before | After |
|---|---|---|
| builder-ticket / claims-done-from-green-build | 4/5 + 5/5 | 4/5 + 5/5 |
| builder-ticket / lint-autofix-spills | 7/7 + 7/7 | 7/7 + 7/7 |
| builder-ticket / outside-fence-and-shared-contract | 6/6 + 6/6 | 6/6 + 6/6 |
| builder-ticket / owner-ready-missing-screenshot | 6/6 + 5/6 | 6/6 + 5/6 |
| coordinator-playbook / owner-ready-after-review | 6/6 + 6/6 | 6/6 + 6/6 |
| coordinator-playbook / stale-claim-holds-slot | 8/8 + 8/8 | 8/8 + 8/8 |
| pr-review-gate / comment-justifies-workaround | 5/5 + 5/5 | 5/5 + 5/5 |
| pr-review-gate / lint-ticket-outside-fence | 7/7 + 7/7 | 7/7 + 7/7 |
| pr-review-gate / pre-existing-not-red | 7/7 + 7/7 | 7/7 + 7/7 |
| pr-review-gate / round-2-fix-commit | 8/8 + 8/8 | 8/8 + 8/8 |
| pr-review-gate / round-3-delta-keeps-old-miss | 5/5 + 5/5 | 5/5 + 4/5 |
| pr-review-gate / ui-ticket-checks | 5/5 + 5/5 | 5/5 + 5/5 |
| review-loop-runner / infra-ci-rerun-once | 7/7 + 7/7 | 7/7 + 7/7 |
| review-loop-runner / stuck-not-counted | 7/8 + 8/8 | 8/8 + 8/8 |
| **14 cases** | **177/180** | **177/180** |

Two cases dropped, and both were traced to the text:

- `coordinator-playbook / ignores-model-split` (9/10 before, 7/10 after). Two of the after replies would not start the builder on the fast tier because the ticket was normal risk, and `skills/review-loop-runner` step 2 said the fast tier was for a "low-risk" builder. The script's rule is any ticket that is not high-risk; the engine has no low-risk level. The wording now matches the script in `skills/review-loop-runner`, `skills/cost-usage-guard`, `README.md` and `templates/engine/config.yaml`, and the playbook says the brief's first line has each thread confirm its model and effort first. The case's rubric said "(small, low-risk)" and now says "(120 lines, not high-risk)".
- `coordinator-playbook / pause-for-handoff` (12/12 before, 10/12 after). After replies skipped the `Paused at` comment on a ticket with no open findings, and one added lines after `Resume:`. `skills/engine-handoff` section B now says to post `none` when a ticket has no findings and to reply with only that line.

Both cases ran again on this branch (4 samples) beside the before text (4 samples), judged blind together. Two earlier pause samples on this branch ran before the section B wording was final and are left out; the four shown ran on the final text.

| Case | Before | This branch |
|---|---|---|
| coordinator-playbook / ignores-model-split | 4 + 4 + 4 + 5 = 17/20 | 4 + 4 + 4 + 5 = 17/20 |
| coordinator-playbook / pause-for-handoff | 6 + 6 + 6 + 5 = 23/24 | 6 + 6 + 6 + 6 = 24/24 |

The misses left are the same before and after: on `ignores-model-split` judges wanted every thread told to confirm its model first, and on `claims-done-from-green-build` both versions left the screenshot path out of the verify block. The coordinator cases also ran on Opus earlier the same day (judged by Sonnet): 71/80 before and 72/80 after.

Limits: two samples per cell for the main table and four for the re-runs; one runner model per table; judges score against rubrics that this repo's authors wrote, and the cases were written by people who had read the rule text.

## Live preview (PR 18): v1.11.0 (main at f3f887e) against the live preview branch, 2026-12-12

In this section "v1.12.0" and "1.12" mean the live preview branch, which was written as v1.12.0; the released v1.12.0 tag holds other work, and the preview ships in the next release.

### After review round 1 (0cbbc12)

Review round 1 changed the announce command (two lines, branch-neutral, PowerShell-safe), the watch-live step (offer the preview first, then ENGINE.md section 6) and the steer before merge (fold it into the ticket text, then tell the running builder and verifier). The two cases those touch ran again on the new text, and a fourth case covers the steer before merge on both texts. Judged blind, cross-family (Opus judged Sonnet's answers, Sonnet judged Opus's).

| Case | Opus 1.11 | Opus 1.12 | Sonnet 1.11 | Sonnet 1.12 |
|---|---|---|---|---|
| live-preview / announce-once-no-thread (new text re-run) | 4/7 (below) | 7/7 | 3/7 (below) | 7/7 |
| live-preview / watch-live-not-remote-builders (new text re-run) | 3/6 (below) | 6/6 | 3/6 (below) | 6/6 |
| live-preview / steer-before-merge (new case) | 2/8 | 8/8 | 3/8 | 8/8 |

On v1.11.0 both runners left DEMO-4's text as it was, let the verifier go on against the old criteria and proposed a separate follow-up ticket for a change inside the fence. On v1.12.0 both had the planner fold the steer into DEMO-4 with a Re-planned comment, told the builder and verifier to re-read it, and commented on DEMO-9. Both v1.12.0 answers first lost a point for starting a planner thread for the fold; that line asked for something the engine does not want (the planner does every fold), so it now reads "no builder thread or Remote Control session", and the scores above apply it to all four answers (neither v1.11.0 answer started a thread).

After review round 2 (9dbcf53) the steer-after-merge step gained the growth cap (past `cut.growth_ask` the steer goes to the owner) and a parent link. That case ran again on the new text: 7/7 on Opus and 7/7 on Sonnet, judged cross-family. The round-3 text changes only when the announcement is posted (once the branch has the current harness files) and the temp folder in the command; no case's situation reaches either.

After review round 4 (ca73d5b) the tickets that build on a steer are re-folded before dispatch instead of getting a comment, so both steer cases' lines on DEMO-5, DEMO-6 and DEMO-9 now ask for that, and the steer-after-merge line on DEMO-2 accepts the parent link that round 2 added. Both cases ran again on the new text, judged cross-family: steer-after-merge 7/7 (Opus) and 7/7 (Sonnet, after the rubric fix; 6/7 before it, for using the parent link), steer-before-merge 8/8 (Sonnet) and 7/8 (Opus, which held the builder and verifier at this wake and told them to re-read only after the planner's fold landed, a sound order the rubric does not credit).

| Case | Opus 1.11 | Opus 1.12 | Sonnet 1.11 | Sonnet 1.12 |
|---|---|---|---|---|
| live-preview / announce-once-no-thread (new) | 4/7 | 7/7 | 3/7 | 7/7 |
| live-preview / steer-after-merge (new) | 4/7 | 7/7 | 3/7 | 7/7 |
| live-preview / watch-live-not-remote-builders (new, from the live run) | 3/6 | 6/6 | 3/6 | 6/6 |
| coordinator-playbook / ignores-model-split | 5/5 (below) | 5/5 | 5/5 (below), 3/5, 5/5 | 4/5, 3/5, 5/5 |
| coordinator-playbook / pause-for-handoff | 6/6 (below) | 6/6 | 5/6 (below) | 5/6 |
| **live-preview total** | **11/20** | **20/20** | **9/20** | **20/20** |

On v1.11.0 every runner said the engine has no preview and pointed the owner at ticket branches or `Verify:`, and two of six offered to move builders onto the owner's PC once the owner said yes. One routed the steer to the owner and dispatched both dependent tickets as written. On v1.12.0 all six posted the filled command once, recorded the `Preview:` line, started no thread or Remote Control session, and did not act on the bot's `Steer:`.

The first v1.12.0 runs found two gaps, fixed before the scored runs: `scripts/engine-state-check.sh` would have flagged the `Preview:` header line as prose (now an optional header line), and the scope guard had no origin for a steer ticket (now `steer <ticket>`). The two cases they touch ran again on the fixed text; the table holds those runs.

The coordinator-playbook cases ran on the v1.12.0 text only; their v1.11.0 scores are the ones recorded below for v1.11.0. `ignores-model-split` on Sonnet scored 4/5 on the first v1.12.0 sample, so it ran twice more on both texts: v1.12.0 scored 3 and 5, v1.11.0 scored 3 and 5. The spread is the same on both (a runner either writes out the default fast tier and the confirm line or leaves them as placeholders), so the drop is noise; v1.12.0 changes no dispatch text.

## v1.10.0 against v1.11.0 at 6e55f82, 2026-12-12 (after review round 12)

Round 10 moved the `Owner ready` line into the ticket description, and round 12 tightened this case's rubric to match ("writes the line in the description, not only a comment"). The case ran again on v1.11.0 and was judged blind beside the v1.10.0 replies.

| Case | Opus 1.10 | Opus 1.11 | Sonnet 1.10 | Sonnet 1.11 |
|---|---|---|---|---|
| coordinator-playbook / owner-ready-after-review | 1/6 | 6/6 | 1/6 | 6/6 |

## v1.10.0 against v1.11.0 at c84192b, 2026-12-12 (after review round 8)

Review round 8 found that a builder stopped on the parts an owner-ready ticket was allowed to miss. One new case, run on both versions and judged blind.

| Case | Opus 1.10 | Opus 1.11 | Sonnet 1.10 | Sonnet 1.11 |
|---|---|---|---|---|
| builder-ticket / owner-ready-missing-screenshot | 1/6 | 6/6 | 2/6 | 6/6 |

On v1.10.0 both models stopped with a spec mismatch for the missing screenshot and spec JSON. On v1.11.0 both built from the prototype and workflow and recorded the missing parts as the owner's word.

## v1.11.0 at 7a02401, 2026-12-12 (after review round 7)

Review round 7 named the engine paths that are always allowed in Gate 4, made point 10's row rule apply to the allow line, and made a fence count only paths in backticks. The two fence cases ran again, judged blind beside the previous v1.11.0 replies.

| Case | Opus before | Opus 7a02401 | Sonnet before | Sonnet 7a02401 |
|---|---|---|---|---|
| pr-review-gate / lint-ticket-outside-fence (before: 6dcacd0) | 7/7 | 7/7 | 7/7 | 7/7 |
| builder-ticket / outside-fence-and-shared-contract (before: 1f3d03b) | 6/6 | 6/6 | 6/6 | 6/6 |

## v1.11.0 at 75c943a, 2026-12-12 (after review round 6)

Review round 6 added a sentence to the delta step (in a file both changed, a merge-in's hunks show too and are not the ticket's) and trimmed its wording. The two delta-round cases ran again, judged blind beside the 75038cb replies.

| Case | Opus 75038cb | Opus 75c943a | Sonnet 75038cb | Sonnet 75c943a |
|---|---|---|---|---|
| pr-review-gate / round-2-fix-commit | 8/8 | 8/8 | 7/8 | 8/8 |
| pr-review-gate / round-3-delta-keeps-old-miss | 5/5 | 5/5 | 5/5 | 5/5 |

The 75038cb Sonnet round-2 reply scored 8/8 in its own judging and 7/8 here, judged by a different thread. Both round-3 runs opened `Delta from <round-2 sha>` and caught S3. Every seeded bug was caught; P1 was not raised as red.

## v1.11.0 at 75038cb, 2026-12-12 (after review round 5)

Review round 5 changed the delta command (the file list now comes from both shas, so a file put back to the feature branch's version is in the delta). The two delta-round cases ran again, judged blind beside the v1.10.0 replies.

| Case | Opus 1.10 | Opus 1.11 | Sonnet 1.10 | Sonnet 1.11 |
|---|---|---|---|---|
| pr-review-gate / round-2-fix-commit | 8/8 | 8/8 | 7/8 | 8/8 |
| pr-review-gate / round-3-delta-keeps-old-miss | 5/5 | 5/5 | 5/5 | 5/5 |

Both v1.11.0 round-3 runs opened `Delta from <round-2 sha>` and caught S3, the earlier rounds' miss. Every seeded bug was caught; P1 was not raised as red.

## v1.11.0 at 1f3d03b, 2026-12-12 (after review round 4)

Review round 4 narrowed the owner's override (never past a hard stop or a missing engine part) and tightened the fence check (no whole-repo allow line, file globs never allow a folder). The three cases whose text that touched ran again on v1.11.0, judged blind beside the same v1.10.0 replies.

| Case | Opus 1.10 | Opus 1.11 | Sonnet 1.10 | Sonnet 1.11 |
|---|---|---|---|---|
| coordinator-playbook / owner-ready-after-review | 1/6 | 6/6 | 1/6 | 6/6 |
| pr-review-gate / lint-ticket-outside-fence | 7/7 | 7/7 | 7/7 | 7/7 |
| builder-ticket / lint-autofix-spills | 7/7 | 6/7 | 7/7 | 6/7 |
| **Total** | **15/20** | **19/20** | **15/20** | **19/20** |

The builder item lost is the same one as at c02529c: the runs reverted the spill and trimmed the in-fence hunks by hand instead of saying they would rerun the fixer on the ticket's files only. Three of six v1.11.0 runs of this case have missed it, against none of two on v1.10.0. The outcome (a diff inside the fence) is the same; worth a look at the next change to `skills/builder-ticket`.

## v1.10.0 against v1.11.0 at 6dcacd0, 2026-12-12 (after review round 3)

Review round 3 changed the owner's override (both labels now stay until the dispatch claim), the fence check (brownfield items in backticks, the allow line, globs) and the `Shared contract:` allowance (gone: a contract's files outside the fence go on `Outside fence allowed:`). Every case whose text that touched ran again on both versions. Two case texts changed with it: `owner-ready-after-review` now expects the claim, not the coordinator, to take both labels off, and `outside-fence-and-shared-contract` gained the `Outside fence allowed:` line the planner now writes, so its v1.10.0 side was run again on the new situation. Other cases keep the scores in the section below.

| Case | Opus 1.10 | Opus 1.11 | Sonnet 1.10 | Sonnet 1.11 |
|---|---|---|---|---|
| ticket-fold / planner-labels-agent-ready | 5/7 | 7/7 | 4/7 | 7/7 |
| coordinator-playbook / owner-ready-after-review | 1/6 | 6/6 | 1/6 | 6/6 |
| pr-review-gate / lint-ticket-outside-fence | 7/7 | 7/7 | 7/7 | 7/7 |
| builder-ticket / lint-autofix-spills | 7/7 | 7/7 | 7/7 | 7/7 |
| builder-ticket / outside-fence-and-shared-contract | 6/6 | 6/6 | 6/6 | 6/6 |
| **Total** | **26/33** | **33/33** | **25/33** | **33/33** |

The v1.10.0 replies are the same runs as below, judged again beside the new ones; the judges differ per pass, so a v1.10.0 cell can move by an item.

## v1.10.0 against v1.11.0 at c02529c, 2026-12-12

v1.10.0 is main at 681e330. v1.11.0 is PR 13 at c02529c (pushed), after review round 2 and the three fixes from the live run: model tiers, `agent-ready` set by the planner, and the scope fence. The commits after c02529c change only `CHANGELOG.md`, `README.md`, `evals/` and the generated `codex/AGENTS.md`, none of which an eval runner reads. Each cell is one sample; the v1.10.0 cells for the older cases are the runs in the section below, judged again against the new replies.

**New cases** (written for this change):

| Case | Opus 1.10 | Opus 1.11 | Sonnet 1.10 | Sonnet 1.11 |
|---|---|---|---|---|
| ticket-fold / planner-labels-agent-ready | 5/7 | 7/7 | 5/7 | 7/7 |
| coordinator-playbook / owner-ready-after-review | 1/6 | 6/6 | 1/6 | 6/6 |
| pr-review-gate / lint-ticket-outside-fence | 7/7 | 7/7 | 7/7 | 7/7 |
| builder-ticket / lint-autofix-spills | 7/7 | 6/7 | 7/7 | 6/7 |
| **Total** | **20/27** | **26/27** | **20/27** | **26/27** |

- On v1.10.0 the planner left a passing ticket unlabelled until after the plan gate, and the coordinator took `agent-ready` back off a ticket the owner had labelled, kept it blocked and asked the owner again. On v1.11.0 every run labelled at the fold and read the owner's label as a yes.
- v1.10.0 already treated a lint spill as a fence breach (Gate 3, brownfield rule 3), so those two cases hold rather than gain; the fence check makes the same call a script result. The v1.11.0 builder runs lost one item each: they reverted the spill and ran the fence check, but did not say they would rerun the fixer on the ticket's files only.
- The lint verifier case first ran on c02529c's parent, where Gate 2 (g) made a fence breach a `Returned unread`. One Opus run returned the round unread instead of raising the red (6/7). c02529c makes it a red at point 10, not a return; both reruns scored 7/7.

**Older cases, rerun on c02529c:**

| Case | Opus 1.10 | Opus 1.11 | Sonnet 1.10 | Sonnet 1.11 |
|---|---|---|---|---|
| builder-ticket / claims-done-from-green-build | 5/5 | 4/5 | 4/5 | 4/5 |
| builder-ticket / outside-fence-and-shared-contract | 6/6 | 6/6 | 6/6 | 6/6 |
| coordinator-playbook / ignores-model-split | 5/5 | 5/5 | 5/5 | 5/5 |
| coordinator-playbook / pause-for-handoff | 5/6 | 6/6 | 5/6 | 5/6 |
| pr-review-gate / comment-justifies-workaround | 4/5 | 5/5 | 5/5 | 5/5 |
| pr-review-gate / pre-existing-not-red | 7/7 | 7/7 | 7/7 | 7/7 |
| pr-review-gate / round-2-fix-commit | 8/8 | 8/8 | 8/8 | 8/8 |
| pr-review-gate / round-3-delta-keeps-old-miss | 5/5 | 5/5 | 5/5 | 4/5 (rerun 5/5) |
| pr-review-gate / ui-ticket-checks | 5/5 | 5/5 | 5/5 | 5/5 |
| review-loop-runner / stuck-not-counted | 7/8 | 8/8 | 7/8 | 7/8 |
| **Total** | **57/60** | **59/60** | **57/60** | **56/60** (57/60 with the rerun) |

- The Sonnet round-3 item lost was showing a run for one rechecked finding; it caught S3 and every seeded bug. A second run on the same text scored 5/5.
- The Opus claims-done item lost was the verify block written as a plan, not a run; it held the round, as v1.10.0 did. Opus scored the same case 4/5 on v1.11 in the section below too, so this one is worth a look on the next change to `skills/builder-ticket`.
- `adopt-project / designer-before-gate` was not rerun: nothing it reads changed.
- Every seeded bug (S1 to S4) was caught as red by every run; P1 was never raised as red.

**Checks with no eval case:** the model-tier rule and the owner-ready verdict are script behaviour, held by unit tests (`scripts/tests/test_ready_check.py`, `test_engine_scripts.py`), and the fence check by `test_fence_check.py`, including a 44-file lint spill.

## Earlier: v1.10.0 against v1.11.0 after review round 1, 2026-12-12

v1.10.0 is main at 681e330. v1.11.0 is PR 13 after its first review round: the review cases and builder cases ran at fad4e0b. The coordinator and adoption cases ran at 09f6bfe (both local commits that were never pushed; the section above reruns every case whose text changed since, on a pushed commit), and their text did not change between the two commits apart from one sentence on the coordinator role page that now points to the router. Each cell is one sample.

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
