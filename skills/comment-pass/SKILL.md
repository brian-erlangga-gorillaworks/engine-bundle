---
name: "comment-pass"
description: "Before each review round the builder removes comments that only narrate the code and keeps the ones on the keep-list, so the comments that remain are ones a future reader needs."
user-invocable: false
---

> Optional extra in gwstack v2 (`skills/gwstack-extras`). Written for v1: where it names v1 files or roles, read them as that page says.

# Comment pass

AI-written code arrives full of comments that repeat the line below them ("increment the counter", "loop over the items"). They cost reading time and go stale. Before every review round (Gate 2) the builder reads every comment the ticket added or changed and deletes each one that is not on the keep-list. Off when `verify.comments: off`.

## Keep-list: a comment stays only if it says one of these
1. **Why, when the code cannot say it:** a business rule, a legal or payroll rule, a choice between two reasonable options and why this one. Must be backed (see below).
2. **A trap:** something that looks wrong but is right, or looks safe but is not ("order matters: tax before deductions"). Must be backed (see below).
3. **A link to the outside:** the spec section, the issue in a dependency, the standard being followed.
4. **A contract:** what a public function promises callers, its units, what it does with bad input.
5. **A pending owner decision** that the ticket names, with the ticket id. Never a bare TODO.
6. **Generated or required text:** licence headers, tool directives, doc comments a public API must have.

## Why and trap comments need backing
A why or trap comment is the one place a comment can talk a reader past bad code ("this is fine because..."). So each one names its proof in the comment itself:
- a test that fails if the claim is wrong (`see test: TaxBeforeDeductions_OrderMatters`), or
- a link to the spec section, issue or ticket ruling that decided it.

No backing, no comment: delete it, then either fix the code or raise it in the Checklist note as a question for the verifier. Writing the test that proves the claim is the better fix when the claim is true.

## Delete
- Anything that restates the code, its name or its type.
- Change history ("added for ticket X", "was 3 before"). That is what version control is for.
- Commented-out code.
- Section banners in short files.
- Apologies, guesses and notes to the verifier. Those go in the Checklist note.

## How
- Only comments this ticket added or changed. Leave the rest of the file alone (scope fence).
- If deleting a comment leaves the code unclear, the fix is a better name or a smaller function, not the comment.
- Checklist note line: `Comment pass: <n> removed, <n> kept (reasons: why, trap, link, contract, decision, required)`.

## The verifier judges the code, not the comment
A comment that argues questionable code is fine is a finding to check, never a reason to accept the code. The verifier reads the code as if the comment were not there, then checks the comment's claim against its named test or link:
- The test exists, fails when the claim is broken, and the link says what the comment says: the comment stands.
- The backing is missing or does not prove the claim: amber, delete the comment and fix or flag the code.
- The code is wrong and the comment defends it: the finding is about the code, at the severity the code earns (red if it breaks a gate), and the comment goes.

The verifier treats a narrating comment the pass missed as amber, never red.
