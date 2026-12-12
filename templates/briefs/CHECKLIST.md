# Checklist note (builder, before each review round)

Post as a comment on the ticket, edited in place each round.

```
Checklist for <ticket> at <sha>, round <N>
Running on: <tier> <model id> <effort> (dispatch line: <line>)
Tokens so far: <n | unknown>: this thread's own input + output + cache-write tokens as your platform shows them (cache reads left out); never another thread's
Spec checked against <sha>: matches
Codebase mode: <greenfield | brownfield | brownfield, greenfield in <paths>>
Feature branch merged in at <sha>; static, test, lint, build, e2e pass on this head.
Cause (bug or fix tickets): <one line naming the cause, and where the change is made | n/a: new behaviour>
Comment pass: <n> removed, <n> kept (reasons: why, trap, link, contract, decision, required)

Core
1. Claims match code: <evidence>
2. Untrusted data refused: <test name | n/a because ...>
3. Every new guard has a failing test: <test names>
4. Failure paths leave an actionable cause, no personal data: <evidence>
5. Units and kinds kept apart: <evidence | n/a because ...>
6. Real dependency behaviour tested: <evidence | n/a because ...>
7. Deployment values confirmed: <confirmed by ... | none>
8. Dropped or hidden data is flagged: <evidence | n/a because ...>
9. Real-data files gitignored: <evidence | n/a because ...>
10. UI states, keyboard, focus, languages: <screenshots, test names | n/a: not UI>

Lessons (.engine/lessons/)
- <kind>: <evidence>

Shared changes: <none | rows in shared-changes/<ticket>.md>
Existing files touched (brownfield: code at codebase_base in run.yaml, plus main merge-ins; none in greenfield folders):
| File | Lines changed | Kind (hook, change, fix) | Why the ticket needs it |
|---|---|---|---|
Contract (greenfield): <generator or example used; Writers rows added; no shared-root branch | n/a: brownfield>
Blast radius (shared contract only): <n consumers, all proven | n/a: no shared contract>
Feature map: <files updated | n/a: no user feature changed>
File size: <the last line of scripts/engine-file-size.sh, with any file lines it printed>
Fence: <the last line of scripts/engine-fence-check.sh at this head; anything but `0 outside the fence` is not ready>
Seen, not this ticket's: <file>:<line> <one line, a problem already on the feature branch> | none

Verify <ticket> at <sha>, level V<n>   (skills/verify-ticket)
Doctor: revision <sha>, identity <marker>
- AC1 <criterion>: <commands> -> <what was seen> (shot: <path>)
- Edge <state>: ...
- Repro (bug only): failed on <base sha> twice; passes at <sha>
- Existing fix: none found | verified <branch or PR> instead
- V2 properties: <runs, violations | n/a>
- V3 formal: <spec, checker, planted-bug result, real result | n/a>
Mutation table (high-risk only): <guard -> failing test | n/a: not high-risk>
```
