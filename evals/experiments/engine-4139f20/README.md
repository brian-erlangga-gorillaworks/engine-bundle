# Offline headless prompt experiment at 4139f20

This suite measures contradictions in locally rendered builder and sweep prompts. It does not score model behavior or estimate subscription charges. It needs a disposable linked engine checkout, the existing private Notes Phase 1 snapshot, Git, Python 3.10+, Node 22, Playwright 1.57 and its Chromium. Keep all output and the Notes export outside version control. The build and reviewer responses are scripted. There is no live option.

## Reproduction

In a clean disposable checkout at `4139f20b0bb97dd870a5fff55722573e8df23df1`, copy only this experiment directory from the evaluated branch. Use one fresh output directory across the three arms. Set NODE_PATH to the local directory containing Playwright. Set `$snapshot` to the directory with the unchanged Notes export from ef99be50 and `$out` to a new private directory outside the repository. Keep the same checkout path and environment. Use the local GWStack comparator.

```powershell
$lab = "evals/experiments/engine-4139f20"
$compare = "$HOME/.agents/skills/gwstack-hillclimb/scripts/hillclimb.py"
$env:PYTHONUTF8 = "1"
python -B "$lab/offline.py" $snapshot $out base
python -B $compare --baseline "$out/base/trial.json"
```

Check the signal before proceeding. In this disposable checkout only, apply just the builder change to `runner/gwstack_codex.py` from the first candidate commit. Leave the checkout at the baseline commit with this one file changed.

```powershell
python -B "$lab/offline.py" $snapshot $out builder
python -B $compare "$out/base/trial.json" "$out/builder/trial.json"
```

Only after a keep decision, add the second candidate's sweep change to that same file.

```powershell
python -B "$lab/offline.py" $snapshot $out sweep
python -B $compare "$out/base/trial.json" "$out/builder/trial.json" "$out/sweep/trial.json"
```

## Decision rule

Each family has one build, one verified sweep and one unverified sweep. Notes and the CSV demo are development families. The CLI and documentation UI are synthetic validation scenarios. All use the same renderer and hand-authored fixture format. The latter two test structural transfer only. No final holdout has been consumed or certified. Do not inspect per-case validation data to tune the prompts.

The narrow oracle searches for specific incompatible instructions at the frozen revision and checks selected obligations. It tests omission and contradictory-instruction controls. It cannot detect every paraphrase or prove that an agent will do less work. A passing arm needs an absolute validation gain of at least 25 percentage points, zero per-check losses, no aggregate character growth in any prompt category versus the original, and all external gates. One repeat suffices for this deterministic outcome. Stop at two planned edits or on missing evidence. Never count a failed run as a pass.

* Keep the private Notes export separate. The existing probe checks nine scenarios at two widths, each clean and mutated. Treat all 36 observations as developmental controls, regardless of the legacy split labels.
* Run the synthetic CSV factory with one and two builders. Require all three historical failure signals, the repaired HTTP, layout and persisted-row journey, unchanged checks, complete phases and matching local simulated delivery. These configurations change verification scheduling too. Their times do not isolate builder width.
* Run the enumerated engine checks with no skips, including queue and context integrity, failed proof, independent review, escalation and recovery. Missing or failing controls stop the arm. A start file without a completed trial is incomplete.
* The freeze records file digests, environment, grader, policy and private input hashes. The target file is hashed per arm. Run in a dedicated checkout without unrelated files. Compare only within a freeze. Path lengths and checkout conversions affect character and byte counts. Review the patch separately for scope and retained obligations.

For live decisions require new, externally graded outcomes under an approved session budget. Keep final integrated verification, sweep, independent review, human holds and all existing publication requirements.
