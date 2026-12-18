# Code repair under fixed session budgets

A local benchmark of the actual runner, prompts, check executor, Git commits, budget accounting and receipt gates. Model invocations are scripted. No hosted operations or live mode. Use this only in a dedicated experiment checkout. All examples and labels are synthetic.

## Predeclared decision

Compare the frozen release `4139f20` and the preceding local candidate `bbdee80` with one change. Pass all observed failed golden check IDs from an already scheduled parallel batch to the same repair. Do not schedule extra commands or relax any review. Stop after this change or on missing evidence. The comparison uses the installed offline hill-climb scorer with the same guards and case inventory throughout.

* Five deliverables per family and one required veto. Require an additional correct delivery in five on validation and no per-case regression. Three fresh full workloads per arm with stable outcomes, six workers, identical queue order. No credit for a hold or partial completion.
* Require at least 15% fewer simulated calls and rendered prompt characters per correct delivery in each family against both references, comparing the worst candidate repeat to the best reference repeat. Include repairs, reviews, sweeps, vetoes and incomplete attempts. Total calls may change only within the fixed per-case ceilings. Tokens, tool messages, responses, cache discounts and subscription charges remain unknown.
* Median correct deliveries per offline wall-clock hour must increase against both references. Time from worker-pool creation through teardown including setup, readbacks, failed work and controls, excluding archive and scoring. Report ranges and overlap. The timing is specific to this workload and host. Scripted responses have no generation latency.
* The development family exercises SQLite booking persistence across invocations, overlap boundaries, ownership and replay. Validation uses a CSV payroll export with overnight shifts, breaks and rounding. Independent readback also checks separate employee IDs, quoting, replacement on rerun and cents per row. No tuning on validation traces. The small families share a scenario design and are exploratory.
* In each family run two concurrent failures at a tight four-session cap, three at six and two at five. Include a five-session builder that discovers related failures itself and a five-session serial verification case. The scripted focused builder consumes the actual rendered check list and applies the corresponding code edits. It cannot simulate a model's reasoning, error rate or ability to discover related failures.
* Each four-session negative control substitutes a plausible bad repair that passes all public checks. Independent intermediate review must veto it before sweep and withhold the receipt. Every delivered app must retain the frozen contract and tests and pass the integrated checks, independent readback, intermediate review, sweep, final review and clean receipt on the same revision. Only the documented four-session capacity hold is a scored miss. Any other hold or missing observation invalidates the arm.

## Reproduce offline

Use Python 3.11+ and Git in the isolated checkout. Choose a fresh private output path outside Git. The runner exports the references from local Git. For the candidate it overlays only `scripts/gwstack_proof.py` and `runner/gwstack_runner.py` on the preceding archive. Each arm refuses an existing destination. The manifest pins scripts, case sources, protocol and environment. Keep reports outside the checkout.

```powershell
$lab = "evals/experiments/code-repairs"
$compare = "$HOME/.agents/skills/gwstack-hillclimb/scripts/hillclimb.py"
$env:GIT_ALLOW_PROTOCOL = "file"
$env:PYTHONUTF8 = "1"
python -B -c "import sys;sys.path[:0]=['runner',sys.argv[1]];import apps;[apps.calibrate(f) for f in apps.BUGS]" $lab
python -B "$lab/trial.py" $out original
python -B $compare --baseline "$out/original/trial.json"
python -B "$lab/trial.py" $out prior
python -B $compare --baseline "$out/prior/trial.json"
# Only after both baseline signals permit measurement
python -B "$lab/trial.py" $out one
python -B $compare "$out/prior/trial.json" "$out/one/trial.json"
python -B $compare "$out/original/trial.json" "$out/one/trial.json"
```
