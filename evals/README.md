# Evals for the engine's own text

Cases that test whether the engine's skills make agents behave as intended (`skills/skill-evals`). Each case comes from a real failure, rewritten with invented data. Run them on every PR that changes a skill that has cases, or a role page, gate or brief such a skill reads; keep the change only if no score drops. The cases seeded in v1.2.0 shipped without a run; the first PR that changes one of those skills runs them on both texts and records that as the baseline.

```
evals/cases/<skill>/<case>.md
```

## Coverage
Skills with cases: `adopt-project` (1), `builder-ticket` (2), `coordinator-playbook` (2), `pr-review-gate` (4) and `review-loop-runner` (1). Every other skill has none yet. It gains its first case from its first observed failure.

## Fixtures
Cases that need code to review name a fixture in their front matter. `fixtures/build-payroll.sh <dir>` builds a small synthetic repo with tagged rounds and seeded bugs. `fixtures/SEEDED.md` lists the bugs for judges, so never show it to a runner. Copy the case's Situation into the runner's prompt with the fixture path, and keep the `evals/` folder out of the runner's checkout.

## Results
`RESULTS.md`: scores per case, per model and per version, newest first.
