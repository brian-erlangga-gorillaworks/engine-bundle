---
name: "formal-check"
description: "Opt-in formal checks for V3 tickets: pick the tool from the question being asked (TLA+ by default for orderings and retries, a statechart for UI flows, property tests for data rules), prove the model catches a planted bug, and keep model and code in the same commit."
user-invocable: false
---

> Optional extra in gwstack v2 (`skills/gwstack-extras`). Written for v1: where it names v1 files or roles, read them as that page says.

# Formal check

Tests check the cases someone thought of. A model checker checks every order of steps up to a size you set, including the ones nobody thought of. That is worth the cost only where a wrong order loses money, data or trust: approvals, payroll runs, retries, imports that can run twice, two people editing one record. Those tickets are V3 (`skills/verify-ticket`).

Off unless `verify.formal` is `propose` (default: the planner proposes V3 tickets at the plan gate and the owner approves each) or `required` (every ticket in `review.high_risk_areas` that has state is V3).

## 1. The question picks the tool
Write the question first, in one plain sentence. Then pick:

| The question | Tool | Why |
|---|---|---|
| "Whatever order these steps happen in, and whatever fails or retries, is X always true?" | **TLA+** with the TLC model checker (default) | Built for interleavings, retries, crashes; checks every order up to the bound |
| "Can the user always get out of every screen, and does every action lead where the spec says?" | **Statechart** (the designer draws it at the plan gate; tests are generated from it) | The UI flow is a state machine; dead ends and unreachable states show up on the chart |
| "For any input of this shape, does the rule hold?" (rounding, tax brackets, parsing) | **Property-based tests** (fast-check, FsCheck, Hypothesis) | Random inputs plus shrinking find the smallest failing case |
| "Is this rule proved correct for every input, not only the ones a generator found?" | **A machine-checked proof** (Lean 4 by default), only when `verify.formal_proofs` is `propose` and the owner approved it for this ticket (section 8) | The strongest promise there is, and the most expensive. Property tests answer almost every such question well enough |

## 2. Write the model (formal-verifier role)
- Model only what the question needs: the states, the actions, the invariant. A good first model is one page.
- Every action in the model names the code that does it: `\* code: src/Approvals/ApproveService.cs ApproveAsync`.
- The invariant is the plain sentence, written as a formula, with the sentence above it as a comment.
- Pick small bounds that still allow the bad order (two users, two retries, three records).
- Header comment: the question, the code files modelled, and the sha the model matches.

## 3. Prove the model can fail
Before trusting a pass, break it on purpose. Make a copy with a planted bug that matches a real risk (drop the lock, skip the status check, allow a double retry) and run the checker. It must report the invariant violated with a trace. A model that cannot fail on a planted bug proves nothing. Record both runs.

## 4. Check it
- TLA+: `java -cp tla2tools.jar tlc2.TLC -workers auto -config <Spec>.cfg <Spec>.tla`. The jar comes from the TLA+ project's releases; the ticket pins the version.
- Statechart: the generated path tests run in `ci.commands.e2e`.
- Property tests: in `ci.commands.test`, with a fixed seed recorded in the failure output.

## 5. Keep model and code in step
- The model lives beside the code: `<area>/formal/<Name>.tla` and `.cfg`, or the chart file.
- Any later change to a modelled file changes the model in the **same commit**, or says in the commit why the model is unaffected. The verifier checks this on every ticket that touches a file named in a model header.
- QA reruns every model at each checkpoint.

## 6. Evidence (in the verify block)
```
V3 formal: <question>
Model: <path> at <sha>, bounds <...>
Planted bug: <what> -> violated, trace <n> steps (<path>)
Real model: <states> states, no violation, <time>
```

## 7. Verifier
A broken formal property is red (Gate 3). A V3 ticket with no planted-bug run is red. A modelled file changed without its model or a written reason is red.

## 8. Proofs (opt-in, `verify.formal_proofs`)
Off by default, and only available when `verify.formal` is `propose` or `required`: a proof is a V3 tool, so `verify.formal: off` turns proofs off too, whatever `verify.formal_proofs` says. A proof is worth its cost only for a small, pure rule whose every wrong answer is expensive and whose inputs no generator can cover with confidence: a rounding or allocation rule that must always sum to the total, a parser's core, a permission lattice. Never for code with I/O, time or framework types in it.

- **Who decides.** With `verify.formal_proofs: propose` the planner may mark such a ticket `V3 proposed, tool: proof`, with the theorem as one plain sentence ("the split amounts always add up to the total, for any total and any number of parts"). The owner approves each one at the plan gate. With `verify.formal_proofs: "off"` the planner uses property tests and says in one line what they do not cover.
- **What is proved.** The formal-verifier restates the rule as a function in the proof language and proves the theorem about it. The risk is the gap between that function and the product code, so close it mechanically: the same table of example inputs and outputs runs against both in `ci.commands.test`, and property tests compare the two on generated inputs where the product language can call or mirror it. The header names the product function and the sha it matches.
- **It must be seen to fail** (section 3): state the theorem about a planted wrong variant of the rule (off by one, the remainder dropped) and show the proof does not go through. Record both.
- **Pinned and reproducible.** The toolchain version is pinned in the proof folder (`lean-toolchain`), the check runs from one command recorded in the header, and no proof uses an escape hatch (`sorry`, `axiom`, `admit`): the verifier greps for them and any hit is red.
- **Kept in step** as in section 5, and rerun by QA at each checkpoint. A change to the product rule without the matching proof change is red.
- A cloud environment that cannot install the toolchain: the ticket stops with a `needs owner` line naming what to allow, and falls back to property tests only on the owner's word.
