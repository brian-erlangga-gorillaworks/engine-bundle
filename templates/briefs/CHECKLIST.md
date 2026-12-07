# Checklist note (builder, before each review round)

Post as a comment on the ticket, edited in place each round.

```
Checklist for <ticket> at <sha>, round <N>
Running on: <tier> <model id> <effort> (dispatch line: <line>)
Spec checked against <sha>: matches
Feature branch merged in at <sha>; test, lint, build, e2e pass on this head.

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
Mutation table (high-risk only): <guard -> failing test | n/a: not high-risk>
```
