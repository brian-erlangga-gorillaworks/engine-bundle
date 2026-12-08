---
name: "correct"
description: "Correct the repo, not the agent: when a mistake class is seen twice, turn it into the strongest automatic check that would have caught it (type, lint, test, runtime check) and prove the check fails on the old mistake. Prose lessons are the last rung."
---

# Correct the repo

A note that says "remember to check X" works until the next fresh thread forgets it. A check that fails the build does not forget. So when the same kind of mistake shows up twice, the engine does not write a reminder first. It climbs the ladder and stops at the first rung that can catch the mistake automatically.

This replaces the old flow where every repeat became a prose lesson. Prose lessons still exist, as the last rung.

## Trigger
- The coordinator counts finding kinds after each merge (`skills/findings-log`). A kind seen on **2 tickets** is a mistake class. It goes to `correct`.
- The owner can also send one directly: `Correct: <what went wrong>`.
- The auditor's thread mining at each checkpoint (`skills/independent-audit`) hands over patterns; findings below 2 wait in the state document's `Kinds seen` table and are looked at together at the checkpoint, so the big picture comes before the fixes.
- Gate 10 makes it binding: a class at 2 with no check and no written reason is a process violation the auditor counts.

## The ladder (stop at the first rung that works)

| Rung | Check | Example |
|---|---|---|
| 1. Make it impossible | A type, a schema, a constrained constructor, a database constraint | Money is a `Money` type, never a bare number, so cents and dollars cannot mix |
| 2. Static rule | A lint rule, an analyser rule, a banned-API list, a grep in `ci.commands.static` | No `DateTime.Now` in payroll code; no `console.log` of a request body |
| 3. Test | A unit, contract or e2e test that every later ticket runs | Every endpoint gets a wrong-tenant test from a shared helper |
| 4. Runtime proof | A step in `.engine/verify/SKILL.md` or the feature map that every verifier runs | "After approve, the timesheet list shows the new status without a reload" |
| 5. Prose lesson | A line in `.engine/lessons/` read by every builder and verifier | Only when 1 to 4 cannot express it, with the reason written down |

## The procedure (a `correct` ticket, normal build and review)
1. **Name the class** in one line, as a cause not a symptom: `amounts in different currencies added together`, not `wrong total on invoice 7`.
2. **Find the past mistakes.** The tickets and shas where it happened (from the summaries' `kinds`).
3. **Pick the rung.** The lowest number that can catch it. Write why each lower rung cannot, in one line each.
4. **Build the check, and make its failure message name the fix.** Agents read error text literally, so the message says what to do instead, not only what is wrong: `Don't import TaxClient in UI code. Call usePreview() from src/preview/hooks instead.`, never `Disallowed import.` Name the allowed path, helper or type. A type or constraint that cannot carry a message gets a one-line comment at the type and the same sentence in its rule-table row.
5. **Prove it bites.** Check out the commit that had the mistake (or apply the bad change to a scratch branch) and show the new check fails on it. Then show it passes on the current head. A check that never failed on a real past mistake is not accepted.
6. **Fix what it finds.** In brownfield (`codebase.mode`, `skills/codebase-mode`) the check covers new code only (new files, or changed lines) unless the owner says otherwise, so legacy code is not swept into the ticket. Otherwise, if the new check fails on today's code elsewhere, those are real bugs: fix them in this ticket if small, otherwise ticket them and add the check with a narrow, dated allow-list that names those tickets.
7. **Record it** in the rule table in `.engine/RULES.md` (below).

## The rule table (`.engine/RULES.md`, section Checks)
```
| Class | Rung | Check (file or command) | Bites on | Seen on | Added |
|---|---|---|---|---|---|
| currency-mix | 1 | src/Money.cs (type) | <sha of past mistake> | T-12, T-31 | <date> |
```
The auditor grades this table at each checkpoint: every row's check still exists and still runs in CI or the verify harness, and every class at 2 or more has a row.

## Rules
- A `correct` ticket is built and merged on the feature branch like any ticket, its rule-table row included. The check and its row reach main by a small PR, because they change the whole team's build: the coordinator asks the owner in its next batched message, and opens it only on their own yes. Until then the check runs on the feature branch only.
- Checks never read real data. Their fixtures are synthetic.
- A check that blocks good code is a bug in the check. Fix it the same day or roll it back; never teach people to skip it.
- A class that reaches 3 with only a prose lesson is always red (Gate 3), and the auditor flags why rungs 1 to 4 were not used.
