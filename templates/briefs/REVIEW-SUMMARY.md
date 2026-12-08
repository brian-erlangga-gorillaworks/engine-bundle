# Review summary (PR body's last section, and the PR's first comment)

The verifier writes it; the builder posts it; the coordinator fills `triage` and `ci_run`. The machine block's keys never change, so the coordinator, the board and the auditor can read it.

**Re-verify comment.** After any push to an open PR (a merge-in, a CI fix), the verifier drives the new head and the builder posts a new comment: `### Re-verified at <sha>` with one line on what changed and the verify block, and a copy of the machine block with `head_sha`, `verify.verified_at` and `ci_run` updated. The merge check reads the last machine block, and only from the PR body and comments by the PR's author (all engine threads post as one account).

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
head_sha: <sha the verifier cleared>
rounds: <n>
round_cap: <n>
findings: { red: <n>, amber: <n>, amber_fixed: <n>, amber_followup: <n> }
kinds: [<kind-slug>, ...]
lines_non_test: <n>
shared_contract: <true|false>
codebase: { mode: <greenfield | brownfield>, existing_files_touched: <n>, contract_changed: <true|false> }
blast_radius: { consumers: <n>, proven: <n>, tickets: [<ids>] }
verify: { level: <V0-V3>, verified_at: <sha>, evidence: "<link to the verifier's verify comment on the ticket>", properties: <n violations | n/a>, formal: <pass | n/a> }
root_cause: "<the Cause line | n/a>"
high_risk: <false | area>
models: { builder: "<Running on line from the Checklist note>", verifier: "<what the verifier runs on; under a swarm, every verifier's, comma separated>", dispatch_match: <true|false> }
fresh_start: <true|false>
cost: { builder_rounds: <n>, verifier_rounds: <n>, builders: <1 | 2 after a fresh start>, verifiers: <1 | 3>, formal: <true|false> }
trust: <new | proven>
triage: <auto | human: trigger>
ci_run: <link>[, <second run link and why, after a merge-in>]
-->
```
