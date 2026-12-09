# Engine state: <feature-slug>

Linear project document. The coordinator owns it and rewrites the tables in place (no appending). Under 30 lines of tables. No data, secrets or personal details.

**Active coordinator:** <claude | codex | chatgpt>, since <time>
**Run:** <feature branch link> · engine <version> · board <link> · updated <time>
**Phase:** <plan | adopt | design | plan gate | adoption gate | build | checkpoint <milestone> | release>
**Standing yes:** <recorded <date> in DECISIONS.md | not given | needs re-confirm after handoff>

## Workers
| Title | Role | Ticket | Platform | Link | State |
|---|---|---|---|---|---|

## In flight
| Ticket | Builder | Verifier | Branch | Last sha | Round | Open red / amber | Next step, owner |
|---|---|---|---|---|---|---|---|
| <id> | | | | | <n (failed runs: <F-id attempts, ...; stalls n>; fresh start: <no, used at round n>)> | | |

## Dispatch lines
| Ticket | Role | Line | At (UTC, ISO-8601) |
|---|---|---|---|

## Model mismatches
| Ticket | Role | Dispatched | Ran on |
|---|---|---|---|

## Waiting on the owner
Keep answered rows: each one counts toward its ticket's `owner_interventions`. Rows with an `Answered` value no longer feed the board's need-you list or the batched message.

| Ticket | What | Since | Recommendation | Answered |
|---|---|---|---|---|

## Kinds seen (findings-log)
| Kind | Count | Tickets |
|---|---|---|

## Paused for handoff
<empty unless paused: per ticket, branch, sha, round, open findings verbatim, next step>
