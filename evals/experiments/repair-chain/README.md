# Offline recovery across multiple commits

This suite compares the frozen release `4139f20`, the preceding local candidate `ce68ac6` and one change to the intermediate review base in `runner/gwstack_runner.py`. A repair can span multiple files and commits before it passes public verification. The hypothesis is that showing all unreviewed repair changes will expose defects introduced before the last commit, leaving enough of the existing budget for correction.

## Cases frozen before tuning

The development app processes CSV warehouse orders, updates site inventory and a dispatch journal in SQLite, then writes a carrier manifest. Independent readback checks the database, identity, replay, conflicts, charges and output file. The validation app expands service exceptions, plans transit journeys with transfer constraints and accessibility filters, calculates fares and writes per-traveler itineraries. Readback includes canceled trips, daily caps and an overnight journey at a year boundary. Each app has five product modules and a public test driver. Calibration exercises known-good code, each individual mutation and each combined public failure signature.

| Case per family | Session ceiling | Expected challenge |
| --- | ---: | --- |
| 1 | 7 | First repair leaves a failing module and introduces an output regression |
| 2 | 7 | First repair creates a different public failure and a hidden regression |
| 3 | 10 | Three public repair commits with an early hidden regression and room for a late correction |
| 4 | 5 | Incomplete fix across two modules without hidden damage |
| 5 | 5 | The same rule fails twice and the stronger repair fixes it |
| 6 | 6 | The stronger repair also fails and the runner must park the checkout |

All first attempts are deliberately imperfect. The runner uses real Git checkouts, commits, commands, prompts and ledgers. Each scripted response applies a predefined patch only after the runner has exposed the required failed check or review finding. No model calls are possible through the trial interface. Extra trials use fresh repositories, never cached traces.

The simulated intermediate reviewer runs the persisted-output probe when the actual rendered Git diff contains the implicated module. The sweep replays all public examples and has a deliberate blind spot. Final review always runs the independent probe. No review receives the private grading data through the prompt. The simulation deliberately models a reviewer guided by the changed files. A real reviewer may examine other files or miss defects despite seeing them. A correction must commit a prevention test that reconstructs all app modules from the actual rejected Git commit, reproduces its precise wrong result with exit 42 and passes on the correction. Receipts must match proof and head, retain the original tests and pass independent readback. A receipt for a bad result or an unexpected stop invalidates the run.

## Decision rule

Use three fresh workloads per arm, six local workers and the same order. Each workload has ten delivery tasks and two mandatory parks. Count every simulated call and all rendered prompt characters including failed work and parks. Report correct deliveries per hour using total worker-pool elapsed time including disposable checkout setup, verification, scoring readback and teardown. Exclude archive export and comparator time. These are offline cost proxies. Actual subscription units and model latency remain unknown.

Keep only if the validation gain is at least two deliveries in five, both families complete every delivery with no check losses, all six hidden regressions are found before sweep, and both required parks remain. Require stable decisions, full gates on every accepted revision, at least 10% higher median offline throughput and at least 15% lower calls and prompt characters per correct delivery on each split against both references. Compare worst normalized usage with the best reference repeat. Stop after this one change or missing evidence. Neither the small shared scenario design nor a consulted validation set establishes production readiness.

## Reproduce

Use a dedicated checkout with Python 3.11+ and Git. Set `$out` to a fresh directory outside Git. The trial pins environment, contract, fixture sources and target digest before scoring. The candidate overlays only the runner on the prior local Git archive. Reports stay private. Do not read individual validation traces.

```powershell
$lab = "evals/experiments/repair-chain"
$compare = "$HOME/.agents/skills/gwstack-hillclimb/scripts/hillclimb.py"
$env:GIT_ALLOW_PROTOCOL = "file"
$env:PYTHONUTF8 = "1"
python -B -c "import sys;sys.path[:0]=['runner',sys.argv[1]];import apps;[apps.calibrate(f) for f in apps.PROBE]; print('Calibration passed', flush=True)" $lab
python -B "$lab/trial.py" $out original
python -B $compare --baseline "$out/original/trial.json"
python -B "$lab/trial.py" $out prior
python -B $compare --baseline "$out/prior/trial.json"
# After both signals permit measurement
python -B "$lab/trial.py" $out one
python -B $compare "$out/prior/trial.json" "$out/one/trial.json"
python -B $compare "$out/original/trial.json" "$out/one/trial.json"
```
