# Principles

Twenty-four short rules every thread works by. They are shared words: when one changes a decision, name it in the Checklist note, the finding or the commit message ("by *subtract before you add*, removed the old validator instead of adding a second one"). A named rule is checkable; "best practice" is not.

The set and the names come from Lauren Tan's pstack (MIT licence). The wording and the engine examples are the engine's own. Gates win over these where they differ; a team adds its own in `.engine/RULES.md`.

## Core: how to approach the work
1. **Laziness protocol.** The smallest change that solves the problem. Deleting beats adding; adding one line beats adding a module.
2. **Foundational thinking.** Before logic, choose the types and data structures, decide what is scaffold and what is feature, and ask what concurrent actors share. Get the data right and the code becomes obvious.
3. **Redesign from first principles.** When a new requirement arrives, design as if it had been there from day one instead of bolting it on.
4. **Attack the premise.** When two fixes that share one assumption have failed the same check, write the assumption down and test it before writing a third.
5. **Subtract before you add.** Remove dead code, duplicate validators and stub references first, then build on the simpler base.
6. **Minimize reader load.** Count the layers between a question and its answer. Collapse one-caller wrappers, shrink mutable scope, keep state out of the reader's head.
7. **Outcome-oriented execution.** In a planned migration, converge on the target design. Do not keep smooth in-between states alive with throwaway compatibility code.
8. **Experience first.** Choose the user's experience over the implementation's convenience. Fewer polished features beat more rough ones.
9. **Exhaust the design space.** For a real fork in the design, build two or three small competing prototypes and compare them side by side before committing (`skills/arena`).
10. **Build the lever.** For any non-trivial edit, migration, analysis or check, build the tool that does or proves it (a script, a codemod, a generator, a skill) instead of working by hand. The tool is what a verifier can rerun.

## Architecture: where things go
11. **Model the domain.** Put the domain in a structure (a type, a table of rules, a state machine), not in conditionals scattered across files.
12. **Boundary discipline.** Validate at the edges (API input, files, config, external services). Inside, trust the types and keep business rules in pure functions.
13. **Type-system discipline.** Make illegal states unrepresentable, brand meaningful primitives, parse outside data at the boundary, handle every variant, derive types from the authoritative schema (`skills/type-rules`).
14. **Make operations idempotent.** Running it again after a partial run ends in the same state. Imports, payroll runs and migrations above all.
15. **Migrate callers, then delete the legacy API.** In the same wave. No compatibility layer that outlives the migration.
16. **Separate before serializing shared state.** Remove the sharing first. Add locks or a single writer only when one writer is a real rule of the domain.

## Verification: how to know it works
17. **Prove it works.** Check the real thing: run the feature, read the stored value, look at the diff. "It compiles" and "tests pass" are not proof of behaviour (Gate 9).
18. **Fix root causes.** Follow the symptom back to the first place things went wrong and fix it there. A guard is a fix only when the state it handles is legitimate (Gate 3, root-cause rule).
19. **Sequence verifiable units.** Break multi-step work into small units that each end in a state you can check; check each before the next; order commits and PRs so the sequence proves itself.
20. **Test behaviour, not implementation.** Assert what users of the code can observe, so the test fails when behaviour breaks and keeps passing when only internals change.
21. **Explain the number.** Before trusting or reporting a measurement (a speed-up, a latency, an eval score), find what limits it and rule out that it measured something else (`skills/performance-check`, section Before you trust a number).

## Delegation: how threads work together
22. **Guard the context window.** Send bulk reading to a helper and keep summaries, not raw dumps, in the thread that decides.
23. **Never block on the human.** Do reversible work and show the result; ask only before a step that cannot be undone, and before every step `ENGINE.md` section 3 names, reversible or not (a merge into main, a deploy, spend, anything sent outside the project).

## Meta: how the engine improves
24. **Encode lessons in structure.** Turn a rule into a type, a lint, a test or a runtime check instead of more text (`skills/correct`, Gate 10).
