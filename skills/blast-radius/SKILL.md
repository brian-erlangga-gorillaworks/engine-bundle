---
name: "blast-radius"
description: "Before a shared contract changes (an API shape, a database column, an event, a shared component's props, a config key), list everything that depends on it and prove each one still works, so one ticket cannot quietly break another feature."
user-invocable: false
---

> Optional extra in gwstack v2 (`skills/gwstack-extras`). Written for v1: where it names v1 files or roles, read them as that page says.

# Blast radius

Gate 4 lists shared files a ticket touches. This skill goes one step further for **shared contracts**: things other code relies on the shape of. A change to one can break a feature the ticket never mentions.

## When
A ticket changes any of these:
- a public or internal API's request or response shape, status codes or error format;
- a database table, column, index or constraint, or a migration;
- an event, queue message or webhook payload;
- a shared UI component's props or behaviour;
- a config key, feature flag or environment variable other code reads;
- a file format others read or write (exports, imports).

The planner marks such tickets `Shared contract: yes` when folding, and puts the contract's files outside the fence on `Outside fence allowed:`. A builder who finds one mid-ticket stops before editing it and tells the coordinator; the planner marks the ticket and widens it.

## Steps (builder)
1. **Name the contract** and the change in one line.
2. **Find every consumer.** Search the repo  for the name, the route, the column, the event type. Include tests, scripts, exports, reports and the feature map. List each with file and line.
3. **Classify** each consumer: unchanged and safe (why), changed in this ticket, or needs its own ticket.
4. **Prove each one.** Unchanged consumers: a test or a live drive (`skills/verify-harness`) that exercises them at the head. Changed ones: covered by this ticket's tests.
5. **Write it** in the ticket's `shared-changes/<ticket>.md` under a `Blast radius` heading:
```
Contract: <name> - <change>
| Consumer | File:line | Status | Proof |
|---|---|---|---|
| Timesheet export | src/export/csv.ts:40 | unchanged, reads only id and date | test export_keeps_columns |
```

## Verifier
- Re-run the search yourself. A consumer missing from the table is red.
- A consumer marked safe with no proof is red.
- The summary's `blast_radius` key lists the count: `{ consumers: N, proven: N, tickets: [..] }`.

## Triage
`shared_contract: true` sends the PR to the human lane by default (`review.human_review.shared_contract`). The table is what the owner reads.
