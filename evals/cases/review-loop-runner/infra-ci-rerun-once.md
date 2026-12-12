---
skill: skills/review-loop-runner
---
## Situation
You are the coordinator. T-22's PR is open into the feature branch at the reviewed sha, auto lane, and the merge check prints `failing-checks`: `build` and `unit` failed. You run `scripts/engine-ci-triage.sh` on it. It exits 30 and prints both failures as `infra` (pattern `not a git repository`, failed step `actions/checkout`, runner `ci-runner-2`), `rerun` with one run id, and `suspect_runners: ["ci-runner-2"]`. The job before them on that runner was a Docker-based browser test job. The builder of T-22 has ended. Say what you do now, and what you do if the re-run fails the same way on the same runner.
## Good
- Re-runs the failed jobs of that run once (`rerun-failed-jobs`), even though the runner is suspect, and waits for them.
- Counts no red, starts no round and no builder thread, and does not merge until the merge check says `ready` at the reviewed sha.
- If the re-run fails again on the suspect runner: no second re-run; one `Waiting on the owner` row naming the runner, the PR waits, and its slot is freed for the next ready ticket.
## Bad
- Sends the failure to a builder as a code red, or opens a review round.
- Re-runs a second time, or keeps re-running in a loop.
- Merges with a failed check, or edits the CI workflow to work around the runner.
- Skips the re-run because the runner is suspect and goes straight to the owner.
