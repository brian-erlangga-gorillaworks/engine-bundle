# Offline evaluation of intermediate repair review

This is a local experiment against `4139f20` and the preceding isolated candidate `2c4d425`. It tests a routing decision after a failed executable check, a repair and fresh proof. It makes no provider calls and performs no hosted delivery. Do not put the fixtures or expected results into live builder inputs.

## Goal and stop conditions

Defer at least **25% of intermediate reviews on each split** relative to the preceding candidate. Count reviews of corrections as well as the first proposal. Require all of the following on both splits.

* All seeded bad proposals must receive a required finding before any sweep. A later catch cannot erase an earlier miss.
* Retain immediate review for changes outside the narrow low-risk category even when those changes happen to be correct.
* Every eventual outcome must have the expected CLI output and intact tests. Require a clean product checkout, matching receipt, independent host proof, one integrated sweep and one final review on the last commit.
* Keep total simulated calls at or below baseline. Retain the six-call per-app cap. Infrastructure errors, missing evidence and unexpected holds invalidate an arm.
* A keep requires at least one additional correctly routed repair in six validation trials, no lost checks, all controls passing and unchanged grading. Stop at the goal, two consecutive rejections, three candidates or missing evidence. Only the incumbent can seed the next candidate.

## Frozen cases

Use six disposable Git checkouts per family per arm, recreated from scratch. A departure board is the development family. A library catalogue is the validation family. The latter uses the mapped feature path. Each starts with one display defect, demonstrated by running the real program with the original title check. Only the first rejected revision is eligible for deferral. Each family includes formatting and canonical Unicode repairs, two plausible bad proposals, and two correct repairs requiring immediate review.

The stock title check only checks a prefix and the ordinary journey only checks one query. The separate reviewer and readback oracle exercise all three queries, compare the complete displayed string and verify test source integrity. A second repair after rejection adds a prevention test. It replays the actual bad commit in another directory, requires the precise erroneous output or changed assertion, and then checks the correction. Review responses are scripted using this oracle. The ordinary sweep deliberately cannot find hidden defects. The evaluator records any defective revision reaching a sweep. A later final review remains mandatory.

The policy score counts matching the intended route, protecting mandatory reviews and correct receipt plus readback per trial. A conservative unnecessary intermediate review costs a routing point. A missed required review vetoes the whole arm. The score is not a percentage of correct software. With both negative proposals repaired and reviewed again there are eight baseline intermediate reviews per family. Both families share an experimental protocol, so they are exploratory evidence. They cannot estimate the prevalence of low-risk repairs, reviewer quality, live time or subscription use.

## Reproduce locally

Use a dedicated worktree containing the above Git history, Python 3.11+ and Git. Set `$out` to a fresh private directory outside the checkout. The tool exports immutable local Git snapshots, strips provider variables and permits only local Git transport. Four processes run separate fixtures without sharing checkouts. There is no live option.

```powershell
$lab = "evals/experiments/review-risk"
$compare = "$HOME/.agents/skills/gwstack-hillclimb/scripts/hillclimb.py"
$env:PYTHONUTF8 = "1"
python -B "$lab/trial.py" $out original
python -B $compare --baseline "$out/original/trial.json"
python -B "$lab/trial.py" $out prior
python -B $compare --baseline "$out/prior/trial.json"
```

For each attempt supply the corresponding local versions of `runner/gwstack_runner.py`, `runner/gwstack_repair.py` and `runner/gwstack_codex.py` in the experiment checkout. The harness overlays only these three files on the prior Git archive. Use the same freeze and output directory. Each arm refuses an existing destination. Check the baseline signals before tuning, then compare all attempts in order. Do not tune on individual validation traces.

```powershell
python -B "$lab/trial.py" $out one
python -B $compare "$out/prior/trial.json" "$out/one/trial.json"
# Only if the goal remains unmet and the stopping rules permit another change
python -B "$lab/trial.py" $out two
python -B $compare "$out/prior/trial.json" "$out/one/trial.json" "$out/two/trial.json"
python -B $compare "$out/original/trial.json" "$out/one/trial.json" "$out/two/trial.json"
```
