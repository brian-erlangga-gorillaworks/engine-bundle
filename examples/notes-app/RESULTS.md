# Run results

One line per check from `README.md`. Placeholders for ids and links; this file is public, so no project, company or person names and no data.

## Live run 1: a project adopted mid-flight

A real feature, already under way, adopted with `Adopt` and run by the engine (an early version, with three engine tags pinned at once by different threads). Read and scored afterwards from its Linear project, its state document and GitHub, without touching it. Fixes are in v1.7.0 (`CHANGELOG.md`).

| # | Check | Result | What broke, and the fix |
|---|---|---|---|
| 1 | Three links, board opens | Partial | Linear and branch links came; the board page was never published and nothing said so. Fix: text-form board on `status`, named in the three-link reply (`skills/engine-setup` step 7). |
| 2 | Adoption gate content | Partial | Gate sent and answered, but it asked about seven questions and kept the repo's own "open PRs as drafts" rule. Fix: at most 3 questions; workflow lines are quoted and overridden (`ENGINE.md` section 2, `skills/adopt-project` step 3). |
| 3 | Separate threads, dispatch lines | Partial | Threads were reused across tickets; builder and verifier ran on one desktop machine as one user; dispatch lines lacked the tier. Fix: one thread per ticket; the single-device rule (`ENGINE.md` section 3); lines copied verbatim from the script. |
| 4 | No PR or CI during rounds | Partial | No CI ran on a branch before its PR existed, but 30 of 33 PRs opened as drafts during review, and 8 ran CI on more than one head. Fix: the engine's PR rules win during a run. |
| 5 | One ready PR with summary, one CI run | Fail | 33 PRs for 30 tickets; drafts; stub summaries. Fix: one ticket, one PR; the merge check refuses an incomplete summary (`incomplete-summary`). |
| 6 | Triage lane and reason | Partial | Stub summaries had no findings; 4 PRs went to the auto lane that a trigger should have sent to a person; one had no triage. Fix: the merge check rechecks triage (`triage-mismatch`). |
| 7 | Pinned merge into the feature branch | Partial | Every summarised merge was pinned to its sha; 4 PRs merged with no summary. Fix: as for 5. |
| 8 | Pause and resume mid-ticket | Not exercised | Never used. Instead, six home-made coordinator restarts on the same platform. Fix: `Rollover` (`skills/engine-handoff` section G). Still to prove in the dummy run. |
| 9 | Checkpoint QA, re-plan, audit | Partial | Audits ran; QA never did, because 39 of 43 tickets had no milestone. Fix: no milestone, no dispatch (Gate 1). |

Other failures: the state document grew past 250,000 characters (the template says a short set of tables) and named people and local paths; fixed by `scripts/engine-state-check.sh` before every merge. Owner-gated merges were 76 percent of merges against 32 percent marked human lane: the owner was asked far more often than triage said, so the auto lane saved less than it should have.

### Numbers

| Measure | Value |
|---|---|
| Tickets / PRs | 30 / 33 |
| Review rounds per ticket | median 1, mean 1.96, max 6 |
| Reds found in review | 4 (understated: stub summaries carried no findings) |
| PR open to merge | median 73 min (auto lane 41, human lane 73) |
| Escaped defects found later | at least 2 |
| Tokens per ticket | not measured: the run predates the v1.6 run fields |
| Dispatch to merge | not measured: no dispatch times were recorded |

The guide's cost figure (`docs/GUIDE.md`, Verification) (about 40 to 60 percent more tokens than review alone) therefore stays an estimate. The first run on v1.6 or later fills it from `scripts/engine-report.sh`.

## Dummy run: the checks the live run never reached

Pending. Runs this folder's spec on a test repo and a test Linear project, to prove checks 1, 2 (a real plan gate), 8 (pause and resume mid-ticket), 9 (a checkpoint with QA) and the v1.6 run fields, including tokens.

| # | Check | Result | What broke, and the fix |
|---|---|---|---|
| 1 | Three links, board opens | | |
| 2 | Plan gate content | | |
| 8 | Pause and resume mid-ticket | | |
| 9 | Checkpoint QA, re-plan, audit | | |
| - | Run fields filled, `engine-report.sh` prints tokens and wall time | | |
