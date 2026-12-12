# Review summary (PR body's last section, and the PR's first comment)

The verifier writes it; the builder posts it; the coordinator fills `triage`, `ci_run` and the run fields below. The machine block's keys never change, so the coordinator, the board, the auditor and `scripts/engine-report.sh` can read it.

**Run fields** (the coordinator fills them when it writes `triage`; they are the run's numbers, so a value nobody measured is `unknown`, never a guess; for `cost.tokens` write `"unknown: <reason>"`, below):
- `engine_version`: `engine.version` from `run.yaml`, so numbers from different engine versions are never mixed up.
- `milestone`: the ticket's Linear milestone name. For a QA fix, the milestone where QA raised it, even if the re-plan moved the ticket.
- `dispatched_at`: when the ticket's first builder was dispatched, ISO-8601 in UTC (`2026-03-02T10:00:00Z`): copy the `At` cell of its first builder dispatch line in the state document, which was taken from the clock at dispatch. Never the time you are filling this in. The report measures wall time from it (or from the PR's opening on GitHub, when it is missing or later) to the merge, split into before the PR, draft, closed and ready to merge, for every merged PR, with or without a summary.
- `trust`: `trust.level` from the config at triage (`new` or `proven`), so a trust change is never read as a trend.
- `escaped_from`: always a list. On a fix for a defect that got past an earlier merged ticket (a QA ticket's `Escaped from:` line, `skills/qa-findings-loop`), that ticket's id, `[DEMO-2]`; `[unknown]` when QA could not trace it (it still counts as an escape); `[]` on every other PR. A fix PR is one QA ticket and counts as one escaped defect, however many tickets it names: a defect that slipped past two tickets names both, `[DEMO-2, DEMO-3]`, and each of them is marked as having let it through.
- `owner_interventions`: how many times the ticket waited on the owner before it was cleared for merge: a decision card answered, a `needs owner` unblocked, a ruling asked for. The human-lane review is not counted here; the report counts it from `triage`. Recheck it just before the merge and edit the last machine block on the PR (a re-verify copy, where there is one) if the ticket waited again after triage.
- `cost.tokens`: the sum of the `Tokens` cells of every row this ticket has in the state document's Workers table and in its `Engine threads` comment (rows move there after triage), ended threads included (builders replaced by a fresh start, a stall or a hand-off, every verifier, formal verifiers). Tokens are counted as input + output + cache writes, cache reads left out, as they dwarf the rest and cost little. Any cell `unknown` makes the sum unknown, and so does a platform that shows a thread no count of its own (the run's cost then comes from the owner's usage export). The coordinator writes an unknown sum with its reason, quoted: `tokens: "unknown: builder 2 ended with no count"`. The verifier leaves the template's `<n filled by the coordinator>`. The merge check stops a PR with anything else here, a bare `unknown` included (`incomplete-summary`, whose reason says what to write), and the report counts each `unknown`.

Write each value plainly, with no `#` comment after it and no thousands separators (`tokens: 1234567`).

**Re-verify comment.** After any push to an open PR (a merge-in, a CI fix), the verifier drives the new head and the builder posts a new comment: `### Re-verified at <sha>` with one line on what changed and the verify block, and a copy of the latest machine block, `triage` and the run fields included, with only `head_sha`, `verify.verified_at` and `ci_run` updated and `cost.tokens` set back to `<n filled by the coordinator>`; the verifier sends the coordinator a fresh count line with its `tokens so far`, and the coordinator then replaces it with the ticket's new sum over the Workers table and its `Engine threads` comment before the merge (the merge check stops a copy with that text, a bare `unknown` or no `tokens`; a sum that is truly unknown is written `"unknown: <reason>"`, as above). After a review round on an open PR (`skills/review-loop-runner` section 3b) the comment follows `No red open` and also carries the new `### Round N` sections, and its block also updates `rounds`, `findings`, `kinds`, `cost.builder_rounds`, `cost.verifier_rounds` and `cost.builders`, every count carried on from the last block; the coordinator then triages again. The report also keeps any value a later block leaves as a `<placeholder>`, but copy them anyway. The merge check reads the last machine block, and only from the PR body and comments by the PR's author (all engine threads post as one account).

```
## Review summary

<ticket id>: <one plain line on what changed for the user>

### Verification
Level V<n>. Verifier drove it at <sha>: <AC count> criteria, <edge count> edges, evidence: <link to the verify comment on the ticket>.
<V2: property runs and result. V3: model, planted bug caught, real run clean.>
Blast radius: <n consumers, all proven | n/a>

### Existing files touched
<brownfield: the Checklist note's table, checked by the verifier hunk by hunk | none | n/a: greenfield>

### Round 1 at <sha>
- RED <file>:<line> <claim>. Scenario: <inputs -> wrong outcome>. Fix: <fix>. Fixed at <sha>.
- AMBER <file>:<line> <claim>. Fixed at <sha> | Follow-up list <milestone>.
Round 1, mutants <M>

### Round 2 at <sha> (delta from <sha> | full review)
- All earlier findings rechecked: fixed.
- No red open.
Round 2, mutants <M>

### Follow-ups
- Follow-up list <milestone>: <finding id>, <one line> | none
- Seen, not this ticket's: <file>:<line> <one line, already on the feature branch> | none

<!-- engine-summary
ticket: <id>
engine_version: <run.yaml engine.version>
milestone: <Linear milestone name>
dispatched_at: <ISO-8601 UTC | unknown>
escaped_from: [<merged ticket id, or unknown; empty when none>]
owner_interventions: <n>
head_sha: <sha the verifier cleared>
rounds: <n>
round_cap: <n>
findings: { red: <n>, amber: <n>, amber_fixed: <n>, amber_followup: <n> }
kinds: [<kind-slug>, ...]
lines_non_test: <n: the counted lines scripts/engine-pr-size.sh prints for the PR>
shared_contract: <true|false>
codebase: { mode: <greenfield | brownfield>, existing_files_touched: <n>, contract_changed: <true|false> }
blast_radius: { consumers: <n>, proven: <n>, tickets: [<ids>] }
verify: { level: <V0-V3>, verified_at: <sha>, evidence: "<link to the verifier's verify comment on the ticket>", properties: <n violations | n/a>, formal: <pass | n/a> }
root_cause: "<the Cause line | n/a>"
high_risk: <false | area>
models: { builder: "<Running on line from the Checklist note>", verifier: "<what the verifier runs on; under a swarm, every verifier's, comma separated>", dispatch_match: <true|false> }
fresh_start: <true|false>
cost: { builder_rounds: <n>, verifier_rounds: <n>, builders: <1 | 2 after a fresh start | 3+ after a directed Continue; a review round's builder counts one more; restarts after a wait or a handoff do not count>, verifiers: <1 | 3>, formal: <true|false>, tokens: <n filled by the coordinator> }
trust: <new | proven, from trust.level at triage>
triage: <auto | human: trigger>
ci_run: <link>[, <second run link and why, after a merge-in>]
-->
```
