# Kickoff

The one message that starts a run. Send it as your first message in a Claude project that has this engine repo and your product repo attached, and the Linear and GitHub connectors on.

## The message

```
Run engine-bundle (<engine repo URL>) at <tag>.
Spec: <link to the spec, or paste it below this block>
Linear: <Linear project link, or the feature's root issue>
GitHub: <feature branch link>
Agents may commit engine run files to this feature branch, push ticket branches and open PRs, and the coordinator may merge PRs that pass triage into this feature branch.
```

- **Spec**: a doc link, a Linear document, a file in the repo, or plain text pasted under the block. One line is enough to start ("a note-taking app"); the planner asks up to three questions in the plan gate and plans on its own recommendations meanwhile.
- **Linear**: an existing project, empty or not; or the feature's root issue (`skills/issue-standard` section 7), whose `## Spec` is then the spec. From a root issue the engine creates one project for the feature, named after it, in the root's team, and links the two. It never creates any other project, and never a second one for the same root (a root that already links a project uses that one).
- **GitHub**: a link to the feature branch (`https://github.com/<org>/<repo>/tree/<branch>`). Create the branch first, from main. More than one repo: one `GitHub:` line each.
- **The version**: a release tag that passes the check at the top of [QUICKSTART.md](QUICKSTART.md). None yet? Ask the engine's owner; name the branch instead (`at main`) only if they say so.
- **Mode** (optional): add `Mode: greenfield` or `Mode: brownfield` on its own line. Without it the engine picks: greenfield for a repo with no app code yet, brownfield for one with code (and for `Adopt`). Greenfield sets up and enforces a design contract from day one; brownfield adds new code beside the old and never refactors what the ticket does not need (`skills/codebase-mode`).
- **The last line** is your standing yes. It covers exactly what it says, and only this feature branch. Leave it out and every push and merge waits for you. Change the words to give less (for example drop the merge part: you then merge each PR yourself).

## A project already under way (adopt)

For a project that already has a Linear plan, merged work and open PRs. Nothing is re-planned and nothing finished or running is touched. Start the message with `Adopt` instead of `Run`:

```
Adopt this project into engine-bundle (<engine repo URL>) at <tag>.
Spec: <link to the spec, or "the Linear project description">
Linear: <Linear project link>
GitHub: <feature branch link>
Agents may commit engine run files to this feature branch, push ticket branches and open PRs, and the coordinator may merge PRs that pass triage into this feature branch.
```

You get the same three links, then one **adoption gate** message: tickets sorted into done, open PR, started, ready and waiting; any drift; every place your project's rules differ from the engine's and what it will do; the first tickets and PRs it will pick up. Nothing builds until you say yes. Procedure: `skills/adopt-project`.

## In an existing Claude project

Nothing to change. The engine never touches the project's instructions: it saves a one-page note named `Engine` to project memory, and your instructions keep applying. Attach this engine repo next to your product repo, check the Linear and GitHub connectors, cut the feature branch, and send the message above. Your repo's own `CLAUDE.md` or `AGENTS.md` keeps governing how code is written (`ENGINE.md` section 2).

## In Codex

1. In the Codex cloud environment for your product repo, add this line to the setup script, so every task has the engine at the same version:
   ```
   git clone --depth 1 --branch <tag> <engine repo URL> "$HOME/engine-bundle"
   ```
   (No tag passes the quick start's check yet? Ask the engine's owner; use `--branch main` only if they say so.)
2. Give Codex access to Linear (its Linear integration or the Linear MCP server). Linear is required here too.
3. Start a task on the product repo with:
   ```
   Run engine-bundle from ~/engine-bundle. Read ~/engine-bundle/codex/AGENTS.md first and follow it.
   Spec: <link or text>
   Linear: <Linear project link>
   GitHub: <feature branch link>
   Agents may commit engine run files to this feature branch, push ticket branches and open PRs, and the coordinator may merge PRs that pass triage into this feature branch.
   ```
Codex places cloud tasks outside any Codex desktop project and does not let you move them in. The coordinator titles every worker `[<run tag>] <Role> <ticket>` and lists it with a link in the state document's Workers table (after triage, in the ticket's `Engine threads` comment), so search for the tag or open the table to find them.

For a project already under way, start the task with `Adopt this project into engine-bundle from ~/engine-bundle.` instead of the first line. Nothing is copied into your repo's own `AGENTS.md`; it keeps applying to how code is written, while its workflow lines (PR timing, CI) give way to the engine's for the run (`ENGINE.md` section 2); a line that opens PRs as drafts is kept, and each draft goes ready when its review is clean. `codex/AGENTS.md` ships in this repo and is regenerated on every tag.

## What you get back

One reply with three links: the Linear project, the live board (or a note that the board comes as text on `status`, where the platform cannot publish a page), the feature branch. Plus one line each for anything you must do first (a connector, a repo to attach, a token for a private package feed). Then the planner starts. The next message you get is the plan gate.

## Other commands

| Say | What happens |
|---|---|
| `status` or `board` | The board link, or the board as text where there is no live page. |
| `Pause for handoff` | Everything is pushed and written to Linear; you get a short summary ending in one line to paste elsewhere. |
| `Resume: <feature branch link>` | Picks the run up in this project, account or platform. |
| `Rollover` | Swaps a long, slow coordinator chat for a fresh one on the same platform; threads keep running. |
| `Correct: <what went wrong>` | Turns a mistake you spotted into an automatic check, proved on the mistake itself (`skills/correct`). |
| `Interrogate: <PR or ticket>` | Reviewers on different models try to break it; only proven findings come back, as tickets (`skills/interrogate`). |
| `Teach: <concept>` | A plain explanation with an example from your own domain (`skills/explain`). |
| `Verify: <feature or ticket>` | A fresh verifier drives that feature on the feature branch head and reports with evidence. Changes nothing. |
| `Continue: <ticket> [<n> rounds]` | A ticket stopped at the round ceiling with reds still closing goes on for n more rounds (default 4). Stuck on one red instead: add one line of direction (`Continue: <ticket>, <direction>`) and a fresh builder starts with it, beside a new verifier that carries the open findings on (`skills/review-loop-runner` step 5). |
| `Stop` | No new dispatches; running threads finish their current step and push. `Go` starts again. |
