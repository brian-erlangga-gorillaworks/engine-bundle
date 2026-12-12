# Engine state: <feature-slug>

Linear project document. The coordinator owns it and rewrites the tables in place (no appending). Tables only: no prose, no extra sections; rulings go to `DECISIONS.md`, history to Linear comments. Under `flow.state_max_chars` (12000). When a ticket merges, move any rows it still has in `Workers` and `Dispatch lines` (threads started after triage) into its `Engine threads` comment, then delete all its rows here: its numbers are in the PR summary. No data, secrets or personal details: no names of people, machine paths or figures. `scripts/engine-state-check.sh` checks all of this before every merge.

**Active coordinator:** <claude | codex | chatgpt>, session started <time>
**Run:** <feature branch link> · engine <version> · board <link> · updated <time>
**Phase:** <plan | adopt | design | plan gate | adoption gate | build | checkpoint <milestone> | release>
**Standing yes:** <recorded <date> in DECISIONS.md | not given | needs re-confirm after handoff>
**Ledger:** <last line of scripts/engine-ledger.sh>, <time>
**Preview:** announced <date> on <harness ticket> (only once it is announced, `skills/live-preview`)

## Workers
At triage, fill the run fields first, then move the ticket's rows here and in `Dispatch lines` into one Linear comment on the ticket (`Engine threads`: title, link, tokens, dispatch line, its `At` time); the auditor reads thread links there. A later thread for the ticket (a re-verify, a merge-in) gets a new row, and the ticket's sum counts the comment's rows too.
State: `running, last report <UTC time>` (update the time at each report it sends) or `ended` (its end line came, or it was ended or died); `scripts/engine-ledger.sh` reads both for stale claims.
Tokens: that thread's own count, never another's, from its end line only: a builder's `PR <link>` report (a short merge-in or CI-fix thread: its last report); a verifier's `summary handed over` line (a swarm seat or per-round task that writes no summary: its last round line); a formal verifier's `formal:` line; a re-verify's count line; at a pause, the `partial` or wip report. Ask a thread you end for its end line first. `unknown` until then, and for good if it ends without one (a stall, usage running out, no answer), and so is the ticket's sum. Never an earlier count from a Checklist note or a round line. A row stays when its thread ends, until triage moves it. One row per thread or task started, whatever its role or reason (a stall replacement, a fresh start, a merge-in, CI-fix or re-verify thread, a per-round task on another platform), never reused.

| Title | Role | Ticket | Platform | Link | State | Tokens |
|---|---|---|---|---|---|---|

## In flight
| Ticket | Builder | Verifier | Branch | Last sha | Round | Open red / amber | Next step, owner |
|---|---|---|---|---|---|---|---|
| <id> | | | | | <n (failed runs: <F-id attempts, ...; stalls n>; fresh start: <no, used at round n>)> | | <next step and its owner, or `waiting: <for whom or what>, since <time>, <Waiting at comment link>`> |

Free slots: <n, every ready ticket shares files with <ticket ids> | n, nothing dispatchable: <each ready ticket and why> | n, draining for <ticket>, which changes a contract | n, <ticket> changes a contract and runs alone | none (every slot full)>

## Dispatch lines
A ticket's rows in `Workers` and here stay in the order their threads started, one line per thread, a Continue builder included.
| Ticket | Role | Line | At (UTC, ISO-8601, from `date -u +%FT%TZ` when you dispatch; with no shell, the creation time of the dispatch comment on the Linear ticket; else `unknown`) |
|---|---|---|---|

## Model mismatches
| Ticket | Role | Dispatched | Ran on |
|---|---|---|---|

## Waiting on the owner
Keep answered rows until the ticket merges. The `Answered` cell holds the date and where the ruling is recorded (`DECISIONS.md`, Rulings, <date>), never the ruling itself. A row counts toward its ticket's `owner_interventions` only when the ticket waited on it before it was cleared for merge (a decision, a `needs owner`, a ruling); leave the Ticket cell empty for housekeeping yeses, such as deleting arena branches. Rows with an `Answered` value no longer feed the board's need-you list or the batched message.

| Ticket | What | Since | Recommendation | Answered |
|---|---|---|---|---|

## Skipped steps
A step this platform cannot do (`ENGINE.md` section 6).

| Step | Platform | Why | Covered by |
|---|---|---|---|

## Evals
The latest eval run per set, in place (`skills/eval-regression-runner`); the full record is a comment on its ticket.

| Set | Candidate | Right / held / wrong | Changed items | Ticket |
|---|---|---|---|---|

## Kinds seen (findings-log)
| Kind | Count | Tickets |
|---|---|---|

## Paused for handoff
Empty unless paused or rolling over. Then one bullet per in-flight ticket: `- <ticket>: branch, sha, round, open finding ids and attempts, link to the ticket's Paused comment, next step`. The findings' text stays in that comment. Cleared once the run resumes.
