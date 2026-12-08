---
name: "architect"
description: "Settle the shape before code on a ticket that crosses a module boundary or adds a core type: types, signatures, data flow and failure modes written and agreed first, so the build is filling in, not discovering."
---

# Architect first

Most rework comes from code written before the shape was settled. For tickets that cross a module boundary, add a core type, change a shared contract or start a new subsystem, the builder settles the shape first, in writing, and the verifier checks the build against it.

## When
- The planner marks the ticket `Architect: yes` when folding, which goes with every `Design:` level but `none` (`skills/idea-to-linear` section 2b): it crosses a module or service boundary, adds a type other modules will use, changes a shared contract, or the planner cannot name the files with confidence.
- A builder who finds mid-ticket that the shape is unclear stops and does this step before more code.

## The design note (on the ticket, before code)
```
## Shape
Goal: <one sentence, the user outcome>
Types: <new or changed types, with fields and what each field means; illegal states ruled out how>
Signatures: <public functions or endpoints, inputs, outputs, errors>
Data flow: <where data enters, is checked, is changed, is stored, is shown>
Failure modes: <each one, and what the user sees>
Concurrency: <who else touches the same data, and how they are kept apart>
Not doing: <what this deliberately leaves out>
Principles used: <names from PRINCIPLES.md and the decision each changed>
```
Write it as code where possible: a types file or interface with no bodies, committed first on the ticket branch.

## Shared code: the usage doc comes first
When the ticket adds code other tickets or teams will call (a shared package, a plug-in point, a generator, a public endpoint), write the page a caller would read before any body exists: what it is for, the smallest working example, what it returns and how it fails, what it deliberately does not do. Commit it beside the types file as `USAGE.md` in the package's folder (or as the doc comment on the public entry point, when the language's tooling publishes those) and send both in round 0. It is not a folder note: the 12-line limit in `skills/codebase-mode` does not apply to it. A doc that is awkward to write means the shape is wrong: change the shape, not the doc.

The verifier's round 0 answer covers the doc as well, and at every later round checks the build against it: an example in the doc that does not run as written is red (a claim the code does not back). The planner marks these tickets `Architect: yes` with `Doc first: yes`.

## Check it
- Send it to the verifier as `Shape for round 0 at <sha>` (no code yet). The verifier answers: holds, or the one thing that would break it, with the scenario. This is not a review round and does not count against the ceiling.
- A real fork (two shapes both defensible) goes to `skills/arena` instead of being argued.

## Then
Build to the note. Any change to the shape during the build is written back into the note in the same commit, with why.
