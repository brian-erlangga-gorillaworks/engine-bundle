# Kickoff

The one message that starts a run. Send it as your first message in a Claude project that has this engine repo and your product repo attached, and the Linear and GitHub connectors on.

## The message

```
Run engine-bundle (<engine repo URL>) at v1.0.0.
Spec: <link to the spec, or paste it below this block>
Linear: <Linear project link>
GitHub: <feature branch link>
Agents may commit engine run files to this feature branch, push ticket branches and open PRs, and the coordinator may merge PRs that pass triage into this feature branch.
```

- **Spec**: a doc link, a Linear document, a file in the repo, or plain text pasted under the block. One line is enough to start ("a note-taking app"); the planner asks up to three questions in the plan gate and plans on its own recommendations meanwhile.
- **Linear**: an existing project, empty or not. The engine never creates another.
- **GitHub**: a link to the feature branch (`https://github.com/<org>/<repo>/tree/<branch>`). Create the branch first, from main. More than one repo: one `GitHub:` line each.
- **The version**: a release tag such as `v1.0.0`. Before the first tag exists, name the branch instead (`at main`).
- **The last line** is your standing yes. It covers exactly what it says, and only this feature branch. Leave it out and every push and merge waits for you. Change the words to give less (for example drop the merge part: you then merge each PR yourself).

## What you get back

One reply with three links: the Linear project, the live board, the feature branch. Plus one line each for anything you must do first (a connector, a repo to attach, a token for a private package feed). Then the planner starts. The next message you get is the plan gate.

## Other commands

| Say | What happens |
|---|---|
| `status` or `board` | The board link, or the board as text where there is no live page. |
| `Pause for handoff` | Everything is pushed and written to Linear; you get one line to paste elsewhere. |
| `Resume: <feature branch link>` | Picks the run up in this project, account or platform. |
| `Stop` | No new dispatches; running threads finish their current step and push. `Go` starts again. |
