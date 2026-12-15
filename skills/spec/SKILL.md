---
name: spec
description: "Spell 1 of 5. Turn an idea into an ADR and a PRD in the product repo, through an adaptive product interview and explicit approval. Use when the owner says /spec, spec this, write the ADR or PRD, or describes a new feature or product idea."
---

# /spec: idea to ADR + PRD

Act as a senior product manager and solutions architect. Recover the user's goals and constraints, challenge assumptions and separate confirmed requirements from proposals. Ask about decisions that change behavior. Define observable acceptance criteria before recommending an implementation.

First of the five spells (`/spec`, `/mock`, `/ticket`, `/ship`, `/sweep`). Runs on the planner tier (`scripts/gwstack.py dispatch planner`, Fable 5.2 by default): spend the best model where a mistake costs the most. Its output is what every later spell reads, so it is short, specific and checkable. **Done means** the owner explicitly approved the PRD, applicable ADRs and done contract and authorized files are committed on the feature branch.

## 1. Read before asking
The idea as given (text, a link, a screenshot, a Linear issue), then the product repo: README, `CLAUDE.md`, `AGENTS.md`, existing ADRs and PRDs (`docs/adr/`, `docs/decisions/`, `docs/prd/` or whatever the repo uses), `.engine/project.md` if gwstack is already attached, and the code the idea touches. Use the repo's own folder and numbering for ADRs; with none, `docs/adr/NNNN-<slug>.md` and `docs/prd/<slug>.md`.

## 2. Interview the owner

Start with a short account of what the evidence establishes and the most important unknown. Ask one concrete product question and wait for the answer. A tightly related pair is fine. Keep each decision separately answerable. Use the answer to choose the next question. Do not send a survey or ask for a blanket yes to a set of recommendations.

**Scale the interview to the uncertainty.** For a clear, small change, confirm the observable result and any material exception, then go straight to the draft if the evidence already answers both. For a new or ambiguous workflow, work through the following topics over as many short turns as needed. Skip settled topics. Stop when the remaining choices are reversible implementation details.

- **Goal.** Who is doing the work, what triggers it, how do they do it today, and what would count as success? Ask for the last real example when the goal sounds abstract.
- **Workflow.** Walk one example from the starting state through the person's actions to what they see and what gets saved. Ask what happens next, including handoffs, permissions and what another person should see where relevant.
- **Examples.** Obtain a specific input and its expected result. Contrast it with a similar case that should produce a different result. Ask for a representative failure or exception, the recovery action, and what must remain unchanged. Select cases by impact and likelihood. Do not enumerate every possible error.
- **Boundaries.** Confirm material scope exclusions and constraints such as privacy, data sources, performance, compatibility or deadlines. Identify costly mistakes and the evidence needed to accept the feature. For readers or probabilistic output, establish which examples have verified answers, which fields require exact matches, tolerances and what to do with uncertainty. Keep private examples local and use anonymized references.

**Follow up on ambiguity.** Reflect back the last answer in the owner's terms. Test it with a concrete counterexample. For “search everything,” first ask what the person was trying to find. If the answer is “an old meeting,” ask whether a note with the phrase only in its body should match. If access is unclear, ask separately whether a shared result should disappear after access changes. Explain a trade-off and recommend a choice when useful. Record a partial answer only for the part it settles. If sources disagree, present the conflict and ask which behavior is intended.

**Keep product discovery separate.** Resolve runner setup, agent models, branches, budgets and test tooling outside the interview. A product constraint such as acceptable response time can matter. Ask about the user-facing limit and defer implementation choices to the ADR.

Maintain a short decision record in the draft. Separate **Confirmed** (cite the owner answer or approved source), **Proposed defaults** (label the recommendation and consequence), and **Open decisions** (question, why it matters and affected workflow). Existing implementation, prototypes, suggested defaults and silence are evidence only. Explicitly delegated choices stay labeled as delegated. Reuse approved decisions. Reopen only affected questions when new evidence conflicts.

**Headless discovery.** With `GWSTACK_HEADLESS=1`, produce a draft only. Return `outcome: needs_owner` with the highest-impact unanswered question in `needs_owner`, or request approval of the draft if all decisions are settled. Include `confirmed`, `defaults`, `examples` and `open_decisions` as arrays of concise strings in the report. Include the consequence and proposed option with each open decision. Leave unknown expected results pending. Do not commit, publish, mark a draft approved, change an approved contract, or start downstream work. Follow the runner's output format.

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
Confirmed: <product decisions and sources>
Proposed defaults: <recommendation and consequence>
Open decisions: <unanswered question, impact, affected flow>
```

## 4. Write the ADR (under 500 words), one per real decision
Assign identifiers yourself. Keep existing identifiers. For an approved older spec, derive links at ticket reconciliation without rewriting it or asking the owner to remember section numbers.

Only for a decision someone could reasonably have made the other way: a new dependency, a data model, a model or vendor choice, sync vs async, where state lives. Use the repo's ADR format, else: `Status`, `Context`, `Decision`, `Options considered` (2 to 3, with the trade-off of each), `Consequences`. A feature with no such decision has no ADR; say so in the PRD.

## 4b. Write the done contract
`.engine/golden/golden.yaml` (from `templates/engine/golden/golden.yaml`; create `.engine/golden/` if gwstack is not attached yet): everything that must be true before the owner's manual QA, in this project's own terms. "Golden" is a framework word, not a fixed list: the golden files with their expected results, the user flows end to end, **every reachable error and edge state with a way forward in the UI**, the pipeline eval for LLM or reader features, red-team and answer evals for a chatbot, and any check the owner names. `/ship` and `/sweep` add to it as they find new states; it is never trimmed without the owner's yes.

## 5. Gate, then commit
Keep the proposed changes in a draft until approval. Never replace an approved baseline during discovery. Summarize the workflow, examples, material trade-offs and exclusions in plain language. Resolve outstanding product decisions or obtain an explicit deferral with its scope excluded. Ask for approval of the current PRD, applicable ADRs and done contract together. An answer to one interview question approves only that answer. If the scope changes, update the draft and seek approval of the revision. Only after explicit approval and within the owner's authorization, commit on the feature branch (`docs: spec <feature>`). Respect draft-only requests. Then recommend `/mock` for a UI or `/ticket` otherwise.

Real customer data never goes into a spec: describe golden files by name and shape, never by their values.
