---
name: "engine-handoff"
description: "Move a running engine to another Claude account, ChatGPT or Codex, or a fresh session: everything lives in Linear and GitHub all the time, so a pause is short and a resume rebuilds from them. Use on 'Pause for handoff', 'Resume: <branch link>', 'Rollover' or 'Rollover: <branch link>' (a fresh coordinator session on the same platform), or when usage runs out."
---

# Engine handoff

A run can move at any moment because nothing important lives in a chat. The plan and live state are in Linear (the tickets and the `Engine state: <feature-slug>` document). The code is on pushed branches: the feature branch, ticket branches pushed at every round boundary, and PRs. The run's settings and the owner's standing yes are in `.engine/runs/<feature-slug>/` on the feature branch. The owner's guide is `HANDOFF.md`.

## A. Always on (no extra work)
- Builders push the ticket branch at every round boundary. Verifiers message findings, and the coordinator writes each round line into the state document.
- The coordinator rewrites the state document's `In flight` table after every dispatch, round line, PR and merge. Under 30 lines; history goes to Linear comments.
- A run's facts are never only in memory, chat or an unpushed container.

## B. Pause for handoff (planned)
On the owner's `Pause for handoff`:
1. Stop dispatching and start no new merge. A merge already started: wait for its result and finish its after-merge steps (`skills/review-loop-runner` section 5). Tell each builder to push what it has as a commit `wip: <ticket> paused` on its ticket branch and report the sha (with a ready PR open, it pushes nothing and reports the PR head; a draft still in its rounds pushes as usual); tell each verifier to send what it has for the current round, marked `partial`, with its own `tokens so far`; builders add theirs to the sha report.
2. Per in-flight ticket not already marked `waiting:` (its `Waiting at` comment, if any, holds its findings), post its open findings verbatim (`none` when it has none) as one Linear comment on the ticket (`Paused at <sha>`), and write one bullet into the state document's `Paused for handoff`: branch, last sha, round number, the open finding ids with their attempt counts, that comment's link, and the next step and who owns it.
3. Check: every sha in the document exists on GitHub. A missing one is not paused yet.
4. Once step 3 passes, reply to the owner: each in-flight ticket and the sha it is paused at, any merge that finished during the pause, that nothing else was merged or dispatched, the state document's link, what the new place needs access to (each repo, the Linear project, the CI runner, and each secret by name, never its value), and, as the last line, the one line they paste in the new place: `Resume: <feature branch link>`. Then stop. Threads end.

## C. Unplanned (usage ran out mid-step)
Nothing to do in the old place. Work since the last push is lost; the last round boundary is the restart point. The new coordinator finds out what was lost in D.

## D. Resume (any platform)
On `Resume: <feature branch link>`:
1. Read `.engine/runs/<feature-slug>/run.yaml` and `DECISIONS.md` on that branch. If the run was already closed, read both from the `Closed run` section of the Linear state document. Check out the engine at `engine.version`.
2. Read the Linear state document, the tickets, the open PRs and their comments, and every ticket branch's head on GitHub.
3. Rebuild the truth. For each in-flight ticket: the round is the highest round line in Linear; the sha is the branch head on GitHub. Where the document says a sha that GitHub does not have, the work after the last push is lost: restart that ticket from its last pushed sha, same round count (the ceiling and the failed-run counts do not reset), and note it.
4. The standing yes. On a different account or platform it does not carry: quote the kickoff sentence from `DECISIONS.md` and ask the owner to re-send it, once. Until they do, nothing is pushed, opened or merged: builders keep working and commit in their containers, and review rounds wait for the push. Same account, fresh session: it still stands.
5. Restart threads: for each in-flight ticket not marked `waiting:`, up to `flow.max_parallel_tickets` (slots go in Linear priority order; the rest are marked `waiting: slot, since <time>, <Paused at link, or none after an unplanned stop>` in `In flight`, and their bullets cleared from `Paused for handoff`; when a slot frees they start before any unclaimed ticket, and one with no `Paused at` comment gets a verifier that re-reviews the sha in full, as below), a new builder thread and a new verifier thread (not a fresh start in the sense of `skills/review-loop-runner` 4c; a ticket whose fresh start is already used keeps its escalated dispatch line), with the same briefs plus `Resume at round N, sha S, open findings: ...` (each finding verbatim from the ticket's `Paused at` comment, with its id and attempt count from the state document, and whether a fresh builder took over; after an unplanned stop there is no such comment: the new verifier re-reviews the sha in full, keeping the ids and attempt counts from the Round column). The new verifier re-verifies every open finding at the sha before reviewing anything new.
6. Write `Active coordinator: <this platform>, session started <time>` at the top of the state document, and clear `Paused for handoff` once its tickets are restarted.
7. Reply to the owner once: one line per in-flight ticket, and anything lost.

## E. Codex and ChatGPT
- Codex reads `codex/AGENTS.md` (generated from this repo at each tag). It has no threads: the coordinator runs each role as its own clean pass (a separate `codex exec` or cloud task per role), and a verifier pass gets only the ticket, the branch and the diff. Builder and verifier passes still run in separate cloud tasks.
- ChatGPT: one chat is the coordinator with `codex/AGENTS.md` as project instructions. Everything that needs a shell goes to Codex cloud tasks: builder and verifier work, dispatch lines, the Gate 1 fold check and the Gate 6 pinned merge. The chat decides and records. Linear through its connector is required there too.
- Same Linear document, same branches, same summary format, same merge rule: a run can go Claude, then Codex, then Claude again.

## F. Changing vendor and data
A data-flow approval that named the old vendor's model does not cover the new one (`skills/security-privacy-review`). Synthetic data only until the owner approves again.

## G. Rollover (same platform, fresh coordinator)
A long coordinator session gets slow and starts to lose detail. Swap it for a fresh one on the same platform and account, without stopping the threads. Do it when answers slow down, when you notice you re-read things you should know, at a context warning, after `flow.rollover_after_merges` merges in this session (default 25; 0 turns this trigger off; every session counts its own, and a fresh one starts at 0; where you cannot start the new session yourself, this trigger only puts the `Rollover:` line in the next batched message and you keep working until the owner sends it), and on the owner's `Rollover`. A long session costs more than a fresh one on every turn, because every turn re-reads all of it.
1. **Old session** (on `Rollover` with no link, or on your own call): dispatch and merge nothing more. Write `Active coordinator: <platform>, rolling over since <time>` at the top of the state document, bring every table up to date (threads keep working, so no `Paused at` comments or Paused bullets are written), and run `scripts/engine-state-check.sh` on it. Run `scripts/engine-report.sh <owner/repo> <feature branch> --trust <engine login>` and put its `Cost coverage:` line (tokens and wall time per merged PR) in your next message to the owner; when it ends `below 90%`, send it as a `note:` line.
2. Start the new session yourself where the platform lets a session start one; otherwise give the owner one line to send in a new chat in the same project: `Rollover: <feature branch link>`. From then on you decide nothing: a thread report that still reaches you is forwarded word for word to the new session (or, until it exists, written into the state document's `In flight` row), and anything else gets "handed over to the new session".
3. **New session** (on `Rollover: <feature branch link>`): read what D step 1 and 2 read. The standing yes still stands (same account). Running threads are **not** restarted: ask each one in the `Workers` table that is still running for its current line (round line, sha), and update `In flight`. A thread that cannot reach the new session (bound to the old chat) is treated as at a pause: ask the old session's last report, restart it as D step 5 says.
4. Write `Active coordinator: <platform>, session started <time>` (your own start time, so the old session's line no longer matches; `skills/coordinator-playbook` section 3), clear `Paused for handoff`, and reply to the owner in one line: what is in flight and that nothing was lost (or what was).
A rollover is not a handoff to another platform, and never two active coordinators: the old one is silent from step 1.

## Never
Treat a relayed yes as the owner's; copy secrets into the state document; restart a ticket from round 1, or reset its failed-run counts or its used fresh start (they are in the state document's Round column), to dodge the stop rule; assume a sha exists without checking GitHub.
