---
name: "bug-intake"
description: "Opt-in outer loop: watch where users report bugs (a chat channel, a Linear triage view, a support inbox), post one triage verdict per report, reproduce confirmed bugs twice through the real UI, verify any existing fix, and open only a draft PR with before and after proof for a person to take on. Off by default."
---

# Bug intake (opt-in outer loop)

Bug reports arrive in chat and email, not as tickets. This pack turns them into reproduced, evidenced tickets and, where the fix is small, a draft PR, so a person starts from proof instead of a vague message. It runs around the clock when on, so it costs tokens all the time: off unless `intake.enabled` is true.

## Settings (`.engine/config.yaml`, section `intake`)
`enabled` (false), `sources` (which channel, Linear view or inbox, by connector), `target_branch` (where draft PRs point; never main without the owner naming it), `marker` (default `[engine-triage]`), `max_open_drafts` (3).

## 1. Triage (one verdict per report)
For each new report in a source, once (the marker on the reply means "already triaged"; never triage twice):
- **Verdict**, one of: `bug, will reproduce` / `not a bug: <why, in the reporter's words>` / `duplicate of <ticket>` / `needs info: <the one question>` / `feature request: sent to planning`.
- Reply in the source with the marker, the verdict and the ticket link. Plain words, no internal codes.
- `bug` creates or updates one Linear ticket labelled `bug` with the report summarised. Never copy customer data, names, figures or screenshots of real records; describe them ("an approved timesheet with overtime").

## 2. Reproduce (only `bug` verdicts)
Follow `skills/verify-ticket` steps 2 and 3 on the target branch head, with synthetic data shaped like the report: reproduce twice through the real UI with a read-only cross-check. Attach the verify block to the ticket.
- Cannot reproduce twice: the ticket says so with what was tried, and the source gets one reply asking for the missing detail.
- Reproduces: label `reproduced`.

## 3. Existing fix?
Search open PRs, branches and recent merges for a change touching the cause. If one exists, verify it (baseline twice, patched twice) and comment the result on that PR and the ticket. Never write a competing patch.

## 4. Draft PR (small, reproduced, no existing fix)
Only when the fix is inside one ticket's size and outside `review.high_risk_areas`:
- A builder and a verifier run the normal loop (`skills/review-loop-runner`) against `target_branch`.
- The PR is opened as a **draft**, with before (failing repro) and after (passing drive) evidence. It is never marked ready or merged by the engine; a person takes it from there.
- At most `max_open_drafts` at a time.

High-risk bugs (money, permissions, personal data) stop at a reproduced ticket for the owner.

## Never
Reply to a reporter with anything but the verdict and the link; contact anyone outside the configured sources; merge; use real data to reproduce.
