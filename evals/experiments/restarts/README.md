# Restarting interrupted local repairs

The deterministic goal is to deliver correct software after the runner process disappears. Compare the frozen release `4139f20` and prior candidate `e322a08` with one change to persist the unreviewed repair range. Overlay only the runner and its repair journal. Stop after this candidate or on missing evidence. The [earlier warehouse fixture](../repair-chain/README.md) is development only. The validation family parses sensor data with offset-aware timestamps, unit conversion, duplicate suppression, threshold alerts and a case-sensitive CSV export.

## Procedure

Each fresh Git checkout has its own external state directory and local session limits. The harness starts a separate Python interpreter and forces it to exit with code 76 using `os._exit`. A supervisor verifies the exit and launches a new process against the same checkout and ledger. Only the scripted fixture and grader use the outside trace. The engine receives no restart hint from the harness. No live providers or hosted systems are involved.

| Stage | Ceiling across processes | Required outcome |
| --- | ---: | --- |
| Charged builder before edits | 5 | Charge the lost call, then repair once |
| Second failed check after a partial commit | 7 | Retain the first repair's changes in review |
| Committed repair after journal update, before proof | 6 | Verify and review the committed fix without rebuilding it |
| During paid intermediate review | 7 | Charge the interrupted attempt and obtain a new verdict |
| During standalone sweep after clean intermediate review | 5 | Reverify and repeat the interrupted sweep without repeating completed review |
| Second failed check, then during intermediate review | 8 | Survive two exits without losing the original review base |
| Dirty, uncommitted edit | 5 | Preserve the edit and stop without a new call |
| Paid escalation before edits | 6 | Remain parked with no duplicate stronger attempt |
| During a mapped campaign sweep | 5 | Preserve pending evidence and stop for reconciliation |

The last three rows are mandatory controls outside the score. The six positive cases include four regressions that pass the public checks after the initial fixes. Intermediate review exercises the independent readback when the affected module appears in the rendered diff. Final review always runs it. A confirmed correction must reconstruct the rejected commit and reproduce the wrong stored output with exit 42, then pass on the new revision. Every delivery needs fresh proof after restart, unchanged public tests, matching receipt, a clean checkout and correct stored results. Unexpected outcomes invalidate the trial. The expected baseline miss is a late finding with too few sessions to correct it.

One deterministic observation per case. No speed claim. Keep only if all positive cases recover, all controls pass and validation improves by at least 3/6 without any lost checks. Include interrupted calls and holds in usage. Require at least 20% fewer simulated calls and rendered prompt characters per correct delivery in each family against both references. The daily and run caps are equal in each fresh fixture and all exits stay within one UTC day. Offline scripted costs cannot establish live subscription savings.

## Reproduce

Use the isolated checkout with Python 3.11+ and Git. Set `$out` to an unused private directory outside Git. The driver pins both experiment directories and the engine source digest for each arm. Calibration checks clean and corrupted examples before scoring. Inspect only aggregate validation results.

```powershell
$lab = "evals/experiments/restarts"
$compare = "$HOME/.agents/skills/gwstack-hillclimb/scripts/hillclimb.py"
$env:GIT_ALLOW_PROTOCOL = "file"
$env:PYTHONUTF8 = "1"
python -B -I "$lab/child.py" "$PWD" calibrate
python -B "$lab/trial.py" $out original
python -B $compare --baseline "$out/original/trial.json"
python -B "$lab/trial.py" $out prior
python -B $compare --baseline "$out/prior/trial.json"
# After checking both baseline signals
python -B "$lab/trial.py" $out one
python -B $compare "$out/prior/trial.json" "$out/one/trial.json"
python -B $compare "$out/original/trial.json" "$out/one/trial.json"
```
