---
name: "bug-intake"
description: "Opt-in outer loop: watch where users report bugs (a chat channel, a Linear triage view, a support inbox), post one triage verdict per report, reproduce confirmed bugs twice through the real UI, verify any existing fix, and open only a draft PR with before and after proof for a person to take on. Off by default."
---

# Bug intake (opt-in outer loop)

Bug reports arrive in chat and email, not as tickets. This pack turns them into reproduced, evidenced tickets and, where the fix is small, a draft PR, so a person starts from proof instead of a vague message. It runs around the clock when on, so it costs tokens all the time: off unless `intake.enabled` is true.

## Settings (`.engine/config.yaml`, section `intake`)
`enabled` (false), `sources` (which channel, Linear view or inbox, by connector), `target_branch` (where draft PRs point; never main without the owner naming it), `marker` (default `[engine-triage]`), `max_open_drafts` (3).

With `target_branch` empty, intake does triage, reproduction and the existing-fix check only, and the coordinator asks the owner once which branch drafts should point at. No draft PR is opened until it is set.

## Who runs it
- **Turning it on:** the owner sets `intake.enabled` and names `target_branch` in their own words; the coordinator quotes that in `DECISIONS.md`. Intake PRs point outside the run's feature branch, so the kickoff's standing yes does not cover them.
- **When:** each time the coordinator wakes (an owner message, a thread report, or a reminder it set, but not the heartbeat (`flow.heartbeat_minutes`) unless the owner asked for a schedule), never in a polling loop. For steady coverage the owner can ask for a scheduled reminder; "around the clock" means as often as those wakes come.
- **Triage (section 1):** the coordinator. It reads the report, writes the verdict and creates or updates the Linear ticket; it never drives the app or reviews code.
- **Reproduce and verify an existing fix (sections 2 and 3):** a verifier thread dispatched like any other (`scripts/engine-dispatch.sh <ticket> verifier`), in its own container. The coordinator only searches for the existing fix and hands it over.
- **Draft PR (section 4):** the planner folds the ticket; the coordinator dispatches a builder and a verifier as for any ticket.

## 1. Triage (one verdict per report)
For each new report in a source, once (the marker on the reply means "already triaged"; never triage twice):
- **Verdict**, one of: `bug, will reproduce` / `not a bug: <why, in plain words; never quote the report>` / `duplicate of <ticket>` / `needs info: <the one question>` / `feature request: sent to planning`.
- Record the verdict with the marker. In the project's own Linear triage view it is a comment on the issue. In any other source (a chat channel, a support inbox) a reply leaves the project, so it is drafted with the verdict and the ticket link as a Linear comment on the ticket, and held as a short row (`reply <n>`, the comment's link) in the state document's **Waiting on the owner** table (`templates/briefs/STATE.md`), which feeds the board's "need you" list and the next batched message, until the owner says yes to that reply (`ENGINE.md` section 3: per action; config and the kickoff never grant it). The coordinator numbers pending replies in its next batched message so the owner can answer them in one line ("send 1, 3"). Plain words, no internal codes.
- `bug` creates or updates one Linear ticket labelled `bug` with the report summarised. Never copy customer data, names, figures or screenshots of real records; describe them ("an approved timesheet with overtime").

## 2. Reproduce (only `bug` verdicts)
Follow `skills/verify-ticket` steps 2 and 3 on the target branch head, with synthetic data shaped like the report: reproduce twice through the real UI with a read-only cross-check. Attach the verify block to the ticket.
- Cannot reproduce twice: the ticket says so with what was tried, and one reply asking for the missing detail is drafted under the same rule as the verdict.
- Reproduces: label `reproduced`, and fill the ticket's `## Reproduction` section (`templates/linear/ISSUE.md`): steps, expected, actual, `Reproduced: twice at <sha>` with the verify block, the failing test to write, and `Evals:` (the eval case when the bug is in AI output, else `n/a`). The ready check then decides `agent-ready` (`skills/issue-standard` section 3).

## 3. Existing fix?
Search open PRs, branches and recent merges for a change touching the cause. If one exists, the verifier thread verifies it (baseline twice, patched twice) and comment the result on that PR and the ticket. Never write a competing patch.

## 4. Draft PR (small, reproduced, no existing fix)
Only when the fix is inside one ticket's size and outside `review.high_risk_areas`:
- The planner folds the ticket first (`skills/ticket-fold`), and writes the line `Intake: draft PR into <target_branch>` into the ticket's description (the ready check reads it, so the ticket needs no milestone). The planner also writes the Goal, Acceptance criteria and Done check from the reproduction's Expected and Actual, so an intake ticket waits on no PO; a report whose expected behaviour only a PO can settle is `needs info`, not a draft PR. The coordinator's builder and verifier briefs carry the same line.
- A builder and a verifier run the normal loop (`skills/review-loop-runner`) with `target_branch` in place of the feature branch everywhere: the ticket branch is cut from `target_branch`, Gate 2 (a) merges `target_branch` in, and the draft points at it. Nothing from the run's feature branch enters an intake branch.
- The PR is opened as a **draft**, with before (failing repro) and after (passing drive) evidence. This is the one exception to "ready, not draft" in `skills/review-loop-runner` and `skills/builder-ticket`, and it applies only to briefs that carry the `Intake:` line. The engine never marks it ready or merges it; `scripts/engine_merge_check.py` answers `blocked` for any draft. A person takes it from there.
- At most `max_open_drafts` at a time.

High-risk bugs (money, permissions, personal data) stop at a reproduced ticket for the owner.

## Never
Reply to a reporter with anything but the verdict and the link; send a reply outside the project without the owner's yes; contact anyone outside the configured sources; merge; use real data to reproduce.
