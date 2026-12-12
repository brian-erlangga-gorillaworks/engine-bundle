# Linear issue template

Copy the parts for the issue's type into the Linear description. Images are Linear uploads, never local paths (`skills/ticket-screens`). `<...>` is a placeholder: the ready check (`scripts/engine-ready-check.sh`) treats a part that still holds one as missing. Rules: `skills/issue-standard`.

## Every issue

```markdown
## Goal
<What the user can do when this is done, and who they are. One or two plain sentences.>

## Acceptance criteria
- [ ] <one observable behaviour per line, with a number wherever there is a limit>
- [ ] <each error and permission case, or why it cannot happen>

## Done check
<the command, test or drive that passes or fails>

## Out of scope
- <what the agent must not decide or touch, or "none">

## Questions
none

## Loop
Type: <feature | ui | bug | chore>
Repo: <owner/repo>, base <branch>
Scope fence: <files or folders it may touch>
Verify: <V0 reason | V1 | V2 | V3>
Design: <none | architect | arena | interrogate>, <why>
Hard stops: none
```

## Feature root issue (one per feature, on the main board)

```markdown
## Goal
<What users can do when the whole feature ships, and who they are.>

## Acceptance criteria
- [ ] <the feature's outcomes, as a user would check them>

## Spec
<the spec text, or its link>

## Out of scope
- <what this feature does not do, or "none">

## Questions
none

## Loop
Type: root
Repo: <owner/repo>, base <branch>
Hard stops: none
```

When a run takes it, the engine adds `Project: <link>` under Goal and sets this issue as the parent of every ticket it cuts.

## Anything a person can see: add before `## Questions`

Pictures of the screen as it is, or as it should be. Captured, uploaded and written by `scripts/engine-ticket-shots.sh` (`.ps1` on Windows); rules: `skills/ticket-screens`. A UI change uses `## Prototype vs actual` below instead.

```markdown
## Reference screens
From: <mockups and their version, or the screen at a commit>
| Screen and state | pc, 1440 | phone, 390 |
|---|---|---|
| <screen>, <state> | ![<screen> <state> pc](<upload link>) | ![<screen> <state> phone](<upload link>) |
```

## UI change: add before `## Questions`

```markdown
## Prototype vs actual
Prototype: <link>, version <n>
Source: <PO name | designer | existing screen>
| Screen and state | Prototype | Actual |
|---|---|---|
| <screen>, <state>, <width> | ![<screen> <state>](<upload link>) | (builder adds) |
Spec JSON: <link to the attached file, or "below" with a fenced json block after this line>
E2E workflow:
1. <the user's first step>
2. <next step, through to the result they came for>
Acceptance states: <the states the verifier and QA check in a browser>
```

## Bug: add before `## Questions`

```markdown
## Reproduction
Steps:
1. <step>
Expected: <what should happen>
Actual: <what happens>
Reproduced: twice at <commit sha> by <verifier thread link>, verify block <link>
Failing test: <test name or file>
Evals: <eval case, or "n/a: not AI output">
```
