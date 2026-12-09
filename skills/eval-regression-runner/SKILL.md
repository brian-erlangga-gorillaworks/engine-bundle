---
name: "eval-regression-runner"
description: "Set up and run a fixed real-world test set (golden set) so every change to a reader, model or pipeline is scored before and after, with a hard gate against ready-but-wrong results. Use when a ticket touches a model, parser or any AI output."
---

# Eval and regression runner

Defining test: fully correct with no silent errors. A result marked "ready" that is wrong is a failure, worse than a result marked "needs a person".

## The set
- A fixed set of real or realistic inputs, each with a known-correct answer (the key). Name items by code (S01, S02...), never by real name.
- Real inputs that hold customer or personal data never enter a cloud container, a ticket, a log or a chat. They stay where the owner keeps them, and the owner runs an approved script there that emits only codes, counts and booleans (a `needs owner` ticket). Fixtures and shared evidence are synthetic.
- Keep a sealed part of the set that is never used while tuning and is run only at gates, to catch overfitting. Answer keys come from a person, or from a different model and input than the one being tested with a person checking every disagreement and a 10 percent sample; record the source per item.
- Keep a small "never regress" subset of the hardest items.

## Scoring (per item)
- **Fully right:** every figure and field matches the key.
- **Held for a person:** the system stopped and said why. Acceptable, counts against hands-off rate only.
- **Ready but wrong:** failed. This count must be 0 to ship. It outranks any other metric.
- Report: fully right / held / ready-but-wrong, totals, and the item codes that changed since the baseline.

## Before the first real-data run (privacy gate)
No real file goes to a model or outside service until the data-flow note exists and the owner has approved it in their own words, with a named approver and a date, recorded in the run's `DECISIONS.md` (see `security-privacy-review` check 7). Plan this approval as a ticket before the first AI ticket, not at hardening. Until then use synthetic items only.

## Who runs it, and how results come back
- Real items live only where the owner keeps them. No engine thread can read them, by design.
- The project ships a **runner script** (a ticket) that takes a candidate build and the set, and prints only: item code, outcome class (right, held, ready-but-wrong), changed-since-baseline flag, cost, and a run id. No content. The owner runs it and pastes the table back into the `needs owner` ticket.
- The **baseline file** is committed: commit SHA, date, per-item code and outcome class. Each run's result is compared by item code with the committed baseline; a new baseline is committed only after the owner agrees.
- CI runs only the synthetic subset. The real-set gate is a separate checkpoint: a merge that changes the reader, prompt or rules waits for the pasted real-set table (no ready-but-wrong, no right-to-wrong).

## When to run
- Before and after every change to the reader, model prompt, parser or rules. Run free checks first.
- After every merge to the service that wraps it. Same set, same scoring, compare with the pinned baseline.
- A new pin or load requires the eval to pass first (hard gate).

## Procedure
1. Pin the baseline: commit SHA, date, scores per item. Keep it in one file.
2. Run the set on the candidate. Diff against the baseline per item.
3. Any item that went from right to wrong or from held to ready-but-wrong blocks the change.
4. Record the run (commit, counts, changed items, cost) as a comment on the ticket. Put the headline numbers in the state document's `Evals` table, one row per set, in place, not appended.

## Cost
Paid runs follow `cost-usage-guard`. Report cost after each paid run.
