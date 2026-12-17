# Kickoff

## Start from an idea

Attach Engine Bundle and your product folder to a Codex or Claude project. Send one line.

```text
Build with the engine: a notes app that saves edits after reload. Follow KICKOFF.md in the attached Engine Bundle and work in the attached product folder.
```

The short prompt starts intake. Use the full kickoff below when you want to give standing permission for a named feature branch.

### Intake for the coordinator

1. **Identify the product.** Locate the attached Engine Bundle by `ENGINE.md`, `KICKOFF.md`, and `templates/engine/`. Work in the attached product folder. Read its applicable instructions, Git root, remote, current branch, tracked source, and existing `.engine/runs/` from the relevant refs. An empty folder is greenfield. A repo with app code is brownfield unless the owner says otherwise. If two product folders are plausible, keep discovery read-only and ask which one.
2. **Write the first brief.** Save a small Markdown brief in private scratch outside the tracked checkout. Record the intended user, the outcome they should be able to reach, the smallest executable proof at the product's normal entry point, and any assumptions or exclusions. Use existing product conventions where they fit. For a new service, CLI, library, game, or UI, choose one end-to-end example that fits that surface. For the notes app, the first proof is to type a synthetic note, reload, and confirm the exact text is still visible. Make reversible decisions provisionally and use synthetic input. Keep raw private material out of shared project records. Use the shareable brief text as the kickoff spec after the destination is confirmed.
3. **Choose the existing workflow.** Match the goal, repo, feature branch, and Linear project or root issue before creating anything. If the same Engine run already exists, use its pin, board, and current coordinator. A paused run stays paused until the owner asks it to resume. For a matching feature already under way without an Engine run, use [Adopt](#a-project-already-under-way-adopt). For genuinely new work, propose the feature slug, branch based on the product's default branch, and an existing Linear project or one root issue in the appropriate team. Use the standard setup once for confirmed inputs. An existing product repo alone is no reason to adopt an unrelated project.
4. **Advance to the next gate.** Use the standard [setup](skills/engine-setup/SKILL.md) and [adoption](skills/adopt-project/SKILL.md) skills after their prerequisites are met. Group unresolved connector access, destination choices, and standing permission into one message with a recommendation. The short prompt covers intake and the private brief. Obtain the owner's words before remote creation or publication that the run's existing authorization does not cover. Adopted and new runs keep their normal dispatch and approval rules.
5. **Open the product dashboard.** Reuse the matching run's existing board. On Desktop, start [Studio](docs/FEATURE-STUDIO.md#use-the-engine-from-a-product-repo) from Engine Bundle with `python scripts/engine_studio_live.py serve --repo "<product folder>" --run <feature-slug> --port 0`. Open the printed loopback address. Add `--paused` for a paused run, or `--codex-root <coordinator UUID>` for native activity scoped to the confirmed coordinator of an active run. Before a run exists, use the private brief and a text status, or a labelled local Codex activity view if supported. Offer the normal text board when a live page is unavailable.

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
- **GitHub**: a link to the feature branch (`https://github.com/<org>/<repo>/tree/<branch>`). Create a new feature branch from the product's default branch, or use the existing branch for adoption. More than one repo: one `GitHub:` line each.
- **The version**: an approved release tag that passes the [Quick start check](QUICKSTART.md#start-a-full-run). Use an untagged engine branch only with the owner's approval.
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
    Use the approved release tag for this run. Ask the owner before using an untagged engine branch.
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
