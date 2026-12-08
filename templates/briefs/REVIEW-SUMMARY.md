# Review summary (PR body's last section, and the PR's first comment)

The reviewer writes it; the builder posts it; the coordinator fills `triage` and `ci_run`. The machine block's keys never change, so the coordinator, the board and the auditor can read it.

```
## Review summary

<ticket id>: <one plain line on what changed for the user>

### Round 1 at <sha>
- RED <file>:<line> <claim>. Scenario: <inputs -> wrong outcome>. Fix: <fix>. Fixed at <sha>.
- AMBER <file>:<line> <claim>. Fixed at <sha> | Follow-up <ticket id>.
Round 1, mutants <M>

### Round 2 at <sha>
- All earlier findings rechecked: fixed.
- No red open.
Round 2, mutants <M>

### Follow-ups
- <ticket id>: <one line> | none

<!-- engine-summary
ticket: <id>
head_sha: <sha the reviewer cleared>
rounds: <n>
round_cap: <n>
findings: { red: <n>, amber: <n>, amber_fixed: <n>, amber_followup: <n> }
kinds: [<kind-slug>, ...]
lines_non_test: <n>
shared_contract: <true|false>
high_risk: <false | area>
models: { builder: "<Running on line from the Checklist note>", reviewer: "<what the reviewer runs on>", dispatch_match: <true|false> }
triage: <auto | human: trigger>
ci_run: <link>[, <second run link and why, after a merge-in>]
-->
```
