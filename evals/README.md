# Evals for the engine's own text

Cases that test whether the engine's skills make agents behave as intended (`skills/skill-evals`). Each case comes from a real failure, rewritten with invented data. Run them on every PR that changes a skill that has cases, or a role page, gate or brief such a skill reads; keep the change only if no score drops. The cases seeded in v1.2.0 shipped without a run; the first PR that changes one of those skills runs them on both texts and records that as the baseline.

```
evals/cases/<skill>/<case>.md
```

## Coverage
Skills with cases: `adopt-project` (1), `builder-ticket` (6), `coordinator-playbook` (6), `pr-review-gate` (8), `live-preview` (4), `review-loop-runner` (2) and `ticket-fold` (1). Two each in `builder-ticket`, `coordinator-playbook` and `pr-review-gate` are held-out (`source: held-out`): written by a thread that had not read the engine's rules. Every other skill has none yet. It gains its first case from its first observed failure.

## Fixtures
Cases that need code to review name a fixture in their front matter. The operator builds it (`fixtures/build-payroll.sh <dir>`: a small synthetic repo with tagged rounds and seeded bugs), puts its path in place of `<fixture>` in the Situation, and keeps the whole `evals/` folder out of the runner's reach. `fixtures/SEEDED.md` lists the bugs, for judges only.

## Results
`RESULTS.md`: scores per case, per model and per version, newest first.
