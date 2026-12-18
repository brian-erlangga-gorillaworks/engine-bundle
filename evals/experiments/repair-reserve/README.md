# Adaptive repair budgets in disposable apps

This offline experiment checks whether independently verified progress can unlock enough of an existing reserve to finish a repair. It compares the original engine, the prompt-only incumbent and one scheduling change. There is no live mode. Git archives and app checkouts are temporary. Use Python 3.11+ and Git from the isolated engine checkout.

## Frozen protocol

* Original is `4139f20`. The prior local candidate is `ac74094`. The trial exports each from local Git. The candidate overlays only `runner/gwstack_repair.py` and `runner/gwstack_runner.py` on the prior archive. A fresh directory outside the repository holds the manifest, revision digests, aggregate summaries and portable reports. Retain the pre-run metadata for incomplete attempts.
* Development uses a stock reservation CLI with overdraw and replay defects. Validation uses a text search CLI with Unicode and blank input defects. Each family remains in one split. These small synthetic cases share control flow. They are suitable for a deterministic routing test, not a generalization claim.
* Start with an already built feature and a passing ordinary contract. Introduce one challenge per broad pass. For each repair, replay the real broken revision, require exactly the earlier wrong output for exit 42, then require the corrected output on the new commit. The final gate checks both controls, both fixes, ordinary and end-to-end jobs, a separate CLI readback, a clean product checkout and a matching approved local receipt. The two ignored paths contain only runtime reports and sweep evidence.
* The worker edits and review decisions are scripted. The engine runs its actual budget, prompt, sweep routing, Git commit, proof and receipt paths. No model, external tracker, provider credentials, runner grant or hosted delivery is involved. A scripted verdict is not an independent human or model review.
* The main pair starts at seven sessions with an eight-session ceiling. One explicitly enables repair review. The other exercises the effective feature policy with the legacy option set false. The expected path is sweep, repair, review, sweep, repair, review, sweep and final review. A correct candidate unlocks exactly one extra slot within the configured cap.
* A seven-session ceiling must hold without a false receipt or new allowance. A separate unreviewed intermediate path must still finish in six simulated sessions with its original three-session repair cycle and final independent review stage. Missing checks, wrong outputs, unexpected holds and cap violations invalidate the trial.
* Predeclare one deterministic repeat, a minimum gain of 0.5 in validation, no lost checks and all budget controls passing. Stop after this one change. Elapsed time is descriptive only. Count all simulated calls, including incomplete attempts. This benchmark cannot measure live speed, subscription spend or production delivery.

## Reproduce

Set `$out` to a fresh private directory outside Git. Use the same checkout, environment and evaluator for every arm. No dependency installation is required.

```powershell
$lab = "evals/experiments/repair-reserve"
$compare = "$HOME/.agents/skills/gwstack-hillclimb/scripts/hillclimb.py"
$env:PYTHONUTF8 = "1"
python -B "$lab/trial.py" $out original
python -B $compare --baseline "$out/original/trial.json"
python -B "$lab/trial.py" $out prior
python -B $compare --baseline "$out/prior/trial.json"
```

Stop on any incomplete trial or inconclusive baseline. Use the proposed two-file scheduling patch for the last arm. Compare against both references. The prior arm is the starting point for the single-variable change. The original comparison includes the earlier prompt edits too.

```powershell
python -B "$lab/trial.py" $out candidate
python -B $compare "$out/prior/trial.json" "$out/candidate/trial.json"
python -B $compare "$out/original/trial.json" "$out/candidate/trial.json"
```
