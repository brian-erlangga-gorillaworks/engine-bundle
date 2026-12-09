# Engine state: <feature-slug>

Linear project document. The coordinator owns it and rewrites the tables in place (no appending). Under 30 lines of tables. No data, secrets or personal details.

**Active coordinator:** <claude | codex | chatgpt>, since <time>
**Run:** <feature branch link> · engine <version> · board <link> · updated <time>
**Phase:** <plan | adopt | design | plan gate | adoption gate | build | checkpoint <milestone> | release>
**Standing yes:** <recorded <date> in DECISIONS.md | not given | needs re-confirm after handoff>

## Workers
Tokens: the count on the thread's end line (`skills/coordinator-playbook` section 7); `unknown` until then, and for good if the thread ends without one. Never an earlier count from a Checklist note or a round line. A row stays when its thread ends. One row per thread or task started, never reused (`skills/coordinator-playbook` section 7).

| Title | Role | Ticket | Platform | Link | State | Tokens |
|---|---|---|---|---|---|---|

## In flight
| Ticket | Builder | Verifier | Branch | Last sha | Round | Open red / amber | Next step, owner |
|---|---|---|---|---|---|---|---|
| <id> | | | | | <n (failed runs: <F-id attempts, ...; stalls n>; fresh start: <no, used at round n>)> | | |

## Dispatch lines
| Ticket | Role | Line | At (UTC, ISO-8601, from `date -u +%FT%TZ` when you dispatch; with no shell, the creation time of the dispatch comment on the Linear ticket; else `unknown`) |
|---|---|---|---|

## Model mismatches
| Ticket | Role | Dispatched | Ran on |
|---|---|---|---|

## Waiting on the owner
Keep answered rows. A row counts toward its ticket's `owner_interventions` only when the ticket waited on it before it was cleared for merge (a decision, a `needs owner`, a ruling); leave the Ticket cell empty for housekeeping yeses, such as deleting arena branches. Rows with an `Answered` value no longer feed the board's need-you list or the batched message.

| Ticket | What | Since | Recommendation | Answered |
|---|---|---|---|---|

## Kinds seen (findings-log)
| Kind | Count | Tickets |
|---|---|---|

## Paused for handoff
<empty unless paused: per ticket, branch, sha, round, open findings verbatim, next step>
