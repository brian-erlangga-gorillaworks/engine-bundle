---
name: "architect"
description: "Settle the shape before code on a ticket that crosses a module boundary or adds a core type: types, signatures, data flow and failure modes written and agreed first, so the build is filling in, not discovering."
---

# Architect first

Most rework comes from code written before the shape was settled. For tickets that cross a module boundary, add a core type, change a shared contract or start a new subsystem, the builder settles the shape first, in writing, and the verifier checks the build against it.

## When
- The planner marks the ticket `Architect: yes` when folding: it crosses a module or service boundary, adds a type other modules will use, changes a shared contract, or the planner cannot name the files with confidence.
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

## Check it
- Send it to the verifier as `Shape for round 0 at <sha>` (no code yet). The verifier answers: holds, or the one thing that would break it, with the scenario. This is not a review round and does not count against the cap.
- A real fork (two shapes both defensible) goes to `skills/arena` instead of being argued.

## Then
Build to the note. Any change to the shape during the build is written back into the note in the same commit, with why.
