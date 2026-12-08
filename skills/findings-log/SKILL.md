---
name: "findings-log"
description: "Turn review findings into team lessons: log each red and amber kind from PR summaries, and when a kind repeats, write it as a lesson file that every builder and reviewer reads, so recurring mistakes are fixed at the source."
---

# Findings log and lessons

Reviewers keep flagging the same kinds of mistake. The engine catches the repeats and moves them into `.engine/lessons/`, which every builder and reviewer reads before starting.

## Where
- **The log** is the PR summaries themselves (their machine block lists each finding's kind). Nothing extra to keep per run. The coordinator keeps a running count of kinds in the Linear state document (`Kinds seen` table: kind, count, tickets).
- **Lessons** are team-shared files in `.engine/lessons/`, one file per lesson, so developers working on different features never conflict: `.engine/lessons/<yyyy-mm-dd>-<kind-slug>.md`.

## After each merge (coordinator)
1. Read the summary's findings. Add each red and amber kind to the `Kinds seen` table. Kinds are short and stable: `claim-exceeds-code`, `guard-untested`, `missing-state`, `authz-gap`, `unwired-config`, and so on.
2. A kind seen on **2 tickets**: write a lesson file (format below) as a checklist line.
3. A kind seen on **3 tickets**: mark the lesson `red: true`. From then on that kind is always red (Gate 3).
4. Lessons go to main through a small PR (`engine: lessons <date>`), because they are shared by the whole team. The kickoff yes covers only the feature branch, so the coordinator asks in its next batched message ("open a lessons PR into main with these N lessons?") and opens it only on the owner's own yes; the owner merges it. Until then, the coordinator pastes the new lines into the briefs of this run.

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
