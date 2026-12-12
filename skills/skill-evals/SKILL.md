---
name: "skill-evals"
description: "Test a change to the engine's own skills, roles, gates or briefs before it ships: run fixed scenarios with the old and new text on more than one model, have a judge from another model family grade them blind, and keep the change only if it scores better or equal and fixes what it set out to."
---

# Evals for the engine's own text

The engine is mostly instructions to agents. A wording change can make agents better or quietly worse, and reading the diff cannot tell which. This skill tests it. It runs in the engine repo for changes to the engine, not in product runs (product AI output uses `skills/eval-regression-runner`).

## The cases (`evals/cases/<skill>/<case>.md`)
Each case is one situation an agent meets, with what good behaviour looks like:
```
---
skill: <skill or role page under test>
source: held-out   # optional: the case was written by someone who had not read the engine's rules
---
## Situation
<the brief, the files or ticket text the agent sees; synthetic, never real data>
## Good
- <an observable behaviour a judge can check, one per line>
## Bad
- <a known failure, for example: claims done from a green build without driving the app>
```
Every case comes from a real failure (a finding kind, an auditor note, a correction the owner made), written with invented data. Aim for 3 to 10 per skill, grown from real failures: add one whenever a change is made to fix a failure. A skill with no cases yet is listed as such in `evals/README.md`; it gains its first case from its first failure, never from an invented one.

## Run it (on every PR that changes a skill that has cases)
1. For each affected skill, run every case twice: with the text on main and with the PR's text. Run on at least two models from `models.tiers` (for example the coding tiers of both platforms).
2. Each run is a fresh thread given only the situation and the skill text. Save the transcript.
3. **Blind judge:** a fresh thread on a different model family from the runs gets the case's Good and Bad lists and the transcripts with labels removed and order shuffled. It scores each Good met and each Bad avoided, with the quote that shows it.
4. Report per skill: old score, new score, per model, and the cases that changed.

## Keep or revert
Keep the change when the new score is at least the old on every model and the case it was written for now passes. A drop on any case is a finding for the PR, fixed or explained. Write the table into the PR body under Verification.

## Never
Real customer data in a case; the same model as judge and runner; judging with labels visible.
