---
name: "understand-code"
description: "Before touching unfamiliar code, answer how it works and why it is that way, from the code and its history, with file and line evidence, so the change fits what exists instead of fighting it. Two modes: how and why."
---

# Understand the code before changing it

A builder who changes code it does not understand adds a second pattern beside the first, and agents copy both from then on. Before editing code you did not write in this ticket, run one or both modes and keep the answer in the Checklist note (two to five lines).

## How (how does this work?)
1. Start from the entry point the user hits (route, button, job, CLI command), found through the feature map.
2. Follow the call path to where the data is read and written. Name each hop: `file:line function`.
3. Note the state it reads and changes, and who else touches that state.
4. Answer the question asked in plain words, then list the hops as evidence. If a claim can be checked by running something (a test, a query, a drive with the harness), run it and say so.

## Why (why is it this way?)
1. `git log -L` or `git blame` on the lines in question; read the commits and their PRs or tickets.
2. Look for the constraint that made it this way: a spec line, a bug it fixed, a test that pins it, an outside system.
3. Answer: the reason, with the commit or ticket as evidence, and whether the reason still holds. "No reason found" is a valid answer and a hint the code may be safe to change; say what you checked.

## Output
```
How: <answer>. Path: <file:line> -> <file:line> -> ...
Why: <reason> (<commit or ticket>); still holds: <yes | no, because ... | unknown>
```
