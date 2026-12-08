---
name: "findings-log"
description: "Count review findings by kind from PR summaries; when a kind repeats, hand it to skills/correct to become an automatic check, and keep prose lessons for what no check can express."
---

# Findings log and lessons

Verifiers keep flagging the same kinds of mistake. The engine catches the repeats and turns each into a check the build runs (`skills/correct`). Only what no check can express becomes a prose lesson in `.engine/lessons/`, which every builder and verifier reads before starting.

## Where
- **The log** is the PR summaries themselves (their machine block lists each finding's kind). Nothing extra to keep per run. The coordinator keeps a running count of kinds in the Linear state document (`Kinds seen` table: kind, count, tickets).
- **Lessons** are team-shared files in `.engine/lessons/`, one file per lesson, so developers working on different features never conflict: `.engine/lessons/<yyyy-mm-dd>-<kind-slug>.md`.

## After each merge (coordinator)
1. Read the summary's findings. Add each red and amber kind to the `Kinds seen` table. Kinds are short and stable: `claim-exceeds-code`, `guard-untested`, `missing-state`, `authz-gap`, `unwired-config`, `god-file`, `check-without-fix`, and so on.
2. A kind seen on **2 tickets** is a mistake class: open a `correct` ticket for it (`skills/correct`, Gate 10) before the next batch is dispatched. The check it adds is a row in `.engine/RULES.md` section Checks. Only when that ticket ends on the prose rung, write a lesson file (format below).
3. A kind seen on **3 tickets**: any lesson for it is marked `red: true`, and that kind is always red (Gate 3). A kind at 3 with only a prose lesson is flagged to the auditor.
4. Checks and lessons go to main through a small PR (`engine: lessons <date>`), because they are shared by the whole team. The kickoff yes covers only the feature branch, so the coordinator asks in its next batched message ("open a PR into main with these N checks and lessons?") and opens it only on the owner's own yes; the owner merges it. Until then, the coordinator pastes the new lines into the briefs of this run.

## Lesson file
```
---
kind: <kind-slug>
red: false
seen: [<ticket ids>]
---
<One rule, in the imperative, a builder can check before review.>
Evidence that meets it: <a test name, a probe and its result, or a screenshot>.
```
No data, names, figures or secrets: causes only.

## Pruning
At a checkpoint the auditor lists lessons not triggered for 20 tickets; the owner keeps or drops them.

## The core checklist (always on, every builder)
1. Never claim more than the code does: commit messages, UI text and the Checklist note match what a probe would show.
2. Treat stored and external data as untrusted: refuse missing members and out-of-contract values.
3. Every guard has a test that fails without it.
4. Every failure path leaves a cause the user and the logs can act on, without personal data in it.
5. Units, currencies and kinds that differ from the main one are never treated as the main one.
6. Test against the real dependency's behaviour, not a lenient stand-in.
7. Every value in a deployment or release instruction is confirmed by its owner.
8. A fix that drops or hides data shows a visible flag that says so.
9. Files that may hold real data (drafts, samples, run output) are gitignored.
10. UI: every state the ticket names exists, keyboard path works, focus is visible, every language is shown.
