---
name: "comment-pass"
description: "Before each review round the builder removes comments that only narrate the code and keeps the ones on the keep-list, so the comments that remain are ones a future reader needs."
---

# Comment pass

AI-written code arrives full of comments that repeat the line below them ("increment the counter", "loop over the items"). They cost reading time and go stale. Before every review round (Gate 2) the builder reads every comment the ticket added or changed and deletes each one that is not on the keep-list. Off when `verify.comments: off`.

## Keep-list: a comment stays only if it says one of these
1. **Why, when the code cannot say it:** a business rule, a legal or payroll rule, a choice between two reasonable options and why this one.
2. **A trap:** something that looks wrong but is right, or looks safe but is not ("order matters: tax before deductions").
3. **A link to the outside:** the spec section, the issue in a dependency, the standard being followed.
4. **A contract:** what a public function promises callers, its units, what it does with bad input.
5. **A pending owner decision** that the ticket names, with the ticket id. Never a bare TODO.
6. **Generated or required text:** licence headers, tool directives, doc comments a public API must have.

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

The verifier treats a narrating comment the pass missed as amber, never red.
