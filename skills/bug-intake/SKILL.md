---
name: "bug-intake"
description: "Opt-in outer loop: watch where users report bugs (a chat channel, a Linear triage view, a support inbox), post one triage verdict per report, reproduce confirmed bugs twice through the real UI, verify any existing fix, and open only a draft PR with before and after proof for a person to take on. Off by default."
---

# Bug intake (opt-in outer loop)

Bug reports arrive in chat and email, not as tickets. This pack turns them into reproduced, evidenced tickets and, where the fix is small, a draft PR, so a person starts from proof instead of a vague message. It runs around the clock when on, so it costs tokens all the time: off unless `intake.enabled` is true.

## Settings (`.engine/config.yaml`, section `intake`)
`enabled` (false), `sources` (which channel, Linear view or inbox, by connector), `target_branch` (where draft PRs point; never main without the owner naming it), `marker` (default `[engine-triage]`), `max_open_drafts` (3).

With `target_branch` empty, intake does triage, reproduction and the existing-fix check only, and the coordinator asks the owner once which branch drafts should point at. No draft PR is opened until it is set.

## 1. Triage (one verdict per report)
For each new report in a source, once (the marker on the reply means "already triaged"; never triage twice):
- **Verdict**, one of: `bug, will reproduce` / `not a bug: <why, in the reporter's words>` / `duplicate of <ticket>` / `needs info: <the one question>` / `feature request: sent to planning`.
- Record the verdict with the marker. In the project's own Linear triage view it is a comment on the issue. In any other source (a chat channel, a support inbox) a reply leaves the project, so it is drafted with the verdict and the ticket link and held in `HELD.md` for the owner's yes, per reply or as a standing yes the owner gives in their own words for that source (`ENGINE.md` section 3; config alone never grants it). Plain words, no internal codes.
- `bug` creates or updates one Linear ticket labelled `bug` with the report summarised. Never copy customer data, names, figures or screenshots of real records; describe them ("an approved timesheet with overtime").

## 2. Reproduce (only `bug` verdicts)
Follow `skills/verify-ticket` steps 2 and 3 on the target branch head, with synthetic data shaped like the report: reproduce twice through the real UI with a read-only cross-check. Attach the verify block to the ticket.
- Cannot reproduce twice: the ticket says so with what was tried, and one reply asking for the missing detail is drafted under the same rule as the verdict.
- Reproduces: label `reproduced`.

## 3. Existing fix?
Search open PRs, branches and recent merges for a change touching the cause. If one exists, verify it (baseline twice, patched twice) and comment the result on that PR and the ticket. Never write a competing patch.

## 4. Draft PR (small, reproduced, no existing fix)
Only when the fix is inside one ticket's size and outside `review.high_risk_areas`:
- The planner folds the ticket first (`skills/ticket-fold`), and its brief carries `Intake: draft PR into <target_branch>`.
- A builder and a verifier run the normal loop (`skills/review-loop-runner`) against `target_branch`.
- The PR is opened as a **draft**, with before (failing repro) and after (passing drive) evidence. This is the one exception to "ready, not draft" in `skills/review-loop-runner` and `skills/builder-ticket`, and it applies only to briefs that carry the `Intake:` line. The engine never marks it ready or merges it; `scripts/engine_merge_check.py` answers `blocked` for any draft. A person takes it from there.
- At most `max_open_drafts` at a time.

High-risk bugs (money, permissions, personal data) stop at a reproduced ticket for the owner.

## Never
Reply to a reporter with anything but the verdict and the link; send a reply outside the project without the owner's yes; contact anyone outside the configured sources; merge; use real data to reproduce.
