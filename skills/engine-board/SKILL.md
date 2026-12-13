---
name: "engine-board"
description: "Publish and read the live board for a run: one page that reads the Linear project live and shows percent done, finished and new in 24 hours, checkpoints, milestones, just finished, what is moving and what needs the owner."
---

# Engine board

Linear is the source of truth, so the board reads Linear live and never a copy. Published once per run by the bootstrap thread; it never needs republishing.

## Publish (once)
- Claude: `engine-setup` fills the config block at the top of `board/index.html` (`project`: the Linear project id or slug; `title`; `featureBranch`: the branch URL; `stallMinutes`; `labels`: `needsDev`, `poCritical` and `followUp` from `issues.labels.needs_dev`, `issues.labels.po_critical` and `issues.labels.follow_up`), publishes it as an artifact page, and declares the `mcp` capability for the `Linear` connector with the tools `list_issues` and `list_documents`. The page reads the project each time it opens and every 60 seconds with the viewer's own Linear access.
- Elsewhere (no live page support): the coordinator answers "board" or "status" with the text form below, built the same way.
- The page holds no tokens and asks Linear only for ticket ids, titles, states, labels, milestones and dates, plus the round column of the state document. No ticket bodies or comments.
- `?demo=1` on the page shows it with made-up data.

## What it shows (in this order)
1. Header: percent done (Done over all, cancelled left out), need you, moving, finished in the last 24 hours, new in the last 24 hours.
2. **Need you**: open tickets labelled `needs owner` (a decision or a step only a person can do), `needs-human-review` (a PR in the human lane) or `needs-dev` (a stopped review loop waiting for `Continue`), and any ticket, Done or not, labelled `needs-po-critical` (it holds the feature's merge into main). The last two names come from the config block's `labels`, which setup fills from `issues.labels`.
3. **Moving**: tickets In Progress or In Review, with the round from the state document's `In flight` table, and a flag when a ticket has had no update for `stallMinutes`. A ticket whose `In flight` next step starts `waiting:` shows `Waiting` with what it waits for, and no stall flag (it holds no slot); the header's moving count leaves it out, and the section count adds `· m waiting`. The `Follow-ups: <milestone>` list tickets are left out of every count.
4. **Just finished**: the last 5 Done.
5. **Checkpoints**: tickets labelled `checkpoint` (one per milestone, created by the planner), open, running or closed.
6. **Milestones**: a bar each, done over total.

## Text form
```
<project>: <p>% done, <f> finished and <n> new in 24h
Need you (<k>): <one line each>
Moving (<m>, <w> waiting): <id> <title> - round <r> / <state> | waiting: <for what>
Checkpoints: <milestone> <open|closed, grade> ...
Just finished: <id> <title> (<PR>)
```

## Drift check (coordinator, at each status request and checkpoint)
The page cannot see GitHub. The coordinator checks that every Done ticket has a merged PR into the feature branch and every In Review ticket an open PR; a mismatch goes under Need you in the text form and into the state document.

## Local studio floor

When the owner uses Feature Studio HQ, open the [local studio guide](../../docs/FEATURE-STUDIO.md). The coordinator can mirror observed dispatches, handoffs and ends into the local roster. A missing check-in does not release a slot. The Linear state document remains the dispatch record.
