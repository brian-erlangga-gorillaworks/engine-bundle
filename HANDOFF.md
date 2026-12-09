# Handoff: carry on somewhere else

Out of usage, switching accounts, or moving to ChatGPT or Codex: the run moves with you because its state is in Linear and GitHub, never only in a chat. Procedure for the agent: `skills/engine-handoff`.

## Planned (you see it coming)

1. In the current coordinator chat: `Pause for handoff`.
2. Wait for the reply. It ends with one line: `Resume: <feature branch link>`. Everything in flight is pushed and written into the Linear state document.
3. Go to the new place (below) and send that line.

## Same platform, fresh coordinator

A coordinator chat that has run for a long time gets slow and starts to forget. Send `Rollover` (or the coordinator does it itself): it brings the Linear state document up to date and either starts a fresh coordinator or gives you one line, `Rollover: <feature branch link>`, to send in a new chat in the same project. Threads keep running; your standing yes still stands.

## Unplanned (usage ran out mid-step)

Nothing to do in the old place. In the new place send `Resume: <feature branch link>`. Work since each thread's last push is redone from the last round boundary; the coordinator tells you which tickets that hit.

## Another Claude account

1. Create a Claude project. Attach the engine repo and your product repo. Connect Linear and GitHub.
2. Send `Resume: <feature branch link>`.
3. The coordinator quotes your original kickoff permission and asks you to send it again (a yes from another account never carries over). Send it. Until you do, builders keep working, but nothing is pushed, opened or merged, so review rounds wait.

## Codex

1. Open your product repo in Codex with cloud tasks on, and Linear connected.
2. Copy `codex/AGENTS.md` from the engine at the run's version into the session, or point Codex at it.
3. Send `Resume: <feature branch link>` and re-send the permission line when asked.
4. Each role runs as its own cloud task. Builder and verifier tasks are always separate.
5. Cloud tasks do not appear in a Codex desktop project and cannot be moved into one. Each is titled `[<run tag>] <Role> <ticket>` and listed in the state document's Workers table (after triage, in the ticket's `Engine threads` comment). On Resume the coordinator starts new tasks for in-flight tickets (`skills/engine-handoff` section D step 5) and never gives a task a second ticket.

## ChatGPT

1. Make a ChatGPT project with `codex/AGENTS.md` as its instructions, and the Linear and GitHub connectors on. Give the GitHub connector this engine repo as well as your product repo, so the chat can read `skills/` and `templates/` at the run's version.
2. Send `Resume: <feature branch link>` and re-send the permission line when asked.
3. A chat has no shell: dispatch lines, builds, reviews, the fold check and the pinned merge all run as Codex cloud tasks (the clerical ones on the small tier), which have the engine checked out. The chat decides; each task reports back a sha or a line.

## Back again

Same steps the other way. A run can go Claude, Codex, Claude. The round count never resets on a move.

## What does not move

- Chat history and memory: not needed, by design.
- Your standing yes: re-send it once in the new place.
- Secrets: set them again as environment secrets in the new place's cloud environment. Never paste them in chat.
- Approval for real data to go to a model: a new vendor needs a new approval.
