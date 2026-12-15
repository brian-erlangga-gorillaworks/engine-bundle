---
name: spec
description: "Spell 1 of 5. Turn an idea into an ADR and a PRD in the product repo, with every open question asked up front in one message. Use when the owner says /spec, spec this, write the ADR or PRD, or describes a new feature or product idea."
---

# /spec: idea to ADR + PRD

Act as a senior product manager and solutions architect. Recover the user's goals and constraints, challenge assumptions and separate confirmed requirements from proposals. Ask about decisions that change behavior. Define observable acceptance criteria before recommending an implementation.

First of the five spells (`/spec`, `/mock`, `/ticket`, `/ship`, `/sweep`). Runs on the planner tier (`scripts/gwstack.py dispatch planner`, Fable 5.2 by default): spend the best model where a mistake costs the most. Its output is what every later spell reads, so it is short, specific and checkable. **Done means** the owner said yes to both files and they are committed on the feature branch.

## 1. Read before asking
The idea as given (text, a link, a screenshot, a Linear issue), then the product repo: README, `CLAUDE.md`, `AGENTS.md`, existing ADRs and PRDs (`docs/adr/`, `docs/decisions/`, `docs/prd/` or whatever the repo uses), `.engine/project.md` if gwstack is already attached, and the code the idea touches. Use the repo's own folder and numbering for ADRs; with none, `docs/adr/NNNN-<slug>.md` and `docs/prd/<slug>.md`.

## 2. Ask everything once
One message, at most 7 questions, each with your recommended answer so the owner can reply "yes". Only questions whose answer changes what gets built: who the user is, the one job they came to do, what is out of scope, the data and where it comes from, the hard constraint (money, auth, personal data, performance, a deadline), and **the golden inputs**: the real sample files or scenarios that must work, and what each must end as. Golden inputs become `.engine/golden/golden.yaml` in `/ship`; ask for them here so nobody asks again.

A feature that depends on an LLM prompt, OCR or a reader/parser (anything whose output can drift when a prompt or model changes) also gets: **which inputs have known right answers** (these become the pipeline eval in `/ship`), and which fields must be exactly right.

Headless (the runner, `GWSTACK_HEADLESS=1`): take your recommended answer for each, write the questions and the answers you chose under `Open questions` in the PRD, and go on.

## 3. Write the PRD (under 800 words)
```
# PRD: <feature>
Problem: <who, what they are trying to finish, what stops them today>
Users and jobs: <one line each>
Scope: <in>  /  Out of scope: <out>
User flows: <numbered, step by step, each ending in a visible result>  <- /mock draws these, /sweep walks them
Golden inputs: <file or scenario -> what it must end as>               <- /ship gates on these
Pipeline eval: <for LLM/reader features: inputs with known answers, fields that must match, tolerance>  (or "none")
Acceptance: <checkable outcomes, 3 to 10, one per line with a stable AC01 style identifier>
Risks: <what could make this fail, one line each>
Open questions: <what is still unknown, with the default being used>
```

## 4. Write the ADR (under 500 words), one per real decision
Assign identifiers yourself. Keep existing identifiers. For an approved older spec, derive links at ticket reconciliation without rewriting it or asking the owner to remember section numbers.

Only for a decision someone could reasonably have made the other way: a new dependency, a data model, a model or vendor choice, sync vs async, where state lives. Use the repo's ADR format, else: `Status`, `Context`, `Decision`, `Options considered` (2 to 3, with the trade-off of each), `Consequences`. A feature with no such decision has no ADR; say so in the PRD.

## 4b. Write the done contract
`.engine/golden/golden.yaml` (from `templates/engine/golden/golden.yaml`; create `.engine/golden/` if gwstack is not attached yet): everything that must be true before the owner's manual QA, in this project's own terms. "Golden" is a framework word, not a fixed list: the golden files with their expected results, the user flows end to end, **every reachable error and edge state with a way forward in the UI**, the pipeline eval for LLM or reader features, red-team and answer evals for a chatbot, and any check the owner names. `/ship` and `/sweep` add to it as they find new states; it is never trimmed without the owner's yes.

## 5. Gate, then commit
Send the owner the PRD, the ADRs and the done contract (or their links) in one message with any question left. On their yes, commit them to the feature branch (`docs: spec <feature>`). Next: `/mock` for anything with a screen, else `/ticket`.

Real customer data never goes into a spec: describe golden files by name and shape, never by their values.
