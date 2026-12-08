---
name: "arena"
description: "When a design has a real fork, build two or three small competing prototypes in parallel, compare them on the same checks side by side, and graft the best parts into one choice, instead of arguing in the abstract."
---

# Arena

Arguing about two designs costs more than building both small. Use the arena when a fork is real: both options are defensible, the choice is expensive to reverse, and a small prototype can show the difference.

## Run it
1. **The question.** One sentence: what the prototypes must show (for example "which import shape survives a file with 10,000 rows and three bad dates").
2. **The checks.** The same for every entry, decided before any is built: a test, a timing, a screen at 390 px, a code size, whatever answers the question.
3. **Two or three entries,** each a separate thread in its own container, each given the same brief verbatim and nothing about the others. Different models where `models.platforms` allows (`skills/cost-usage-guard`). Each entry is a throwaway branch `arena/<ticket>/<n>`; time-boxed; synthetic data.
4. **Compare** in one table: entry, each check's result, size, what it got right that the others did not.
5. **Graft.** Pick one, and name any part of another worth taking. The judge is a fresh thread that did not build any entry, and when possible on another model family.
6. **Record** the choice and the table on the ticket and in `DECISIONS.md` if it changes the plan. Arena branches never merge. They are not ticket branches, so deleting them needs the owner's yes (`ENGINE.md` section 3): the coordinator lists them in the state document's **Waiting on the owner** table (`templates/briefs/STATE.md`), which feeds the board's "need you" list and the next batched message, as one item, "delete arena branches for <ticket>", after the choice.

## When not to
A fork a test can settle in minutes, a style preference, or anything inside a single function.
