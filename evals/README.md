# Evals for the engine's own text

Cases that test whether the engine's skills make agents behave as intended (`skills/skill-evals`). Each case comes from a real failure, rewritten with invented data. Run them on every PR that changes a skill that has cases, or a role page, gate or brief such a skill reads; keep the change only if no score drops. The cases seeded in v1.2.0 shipped without a run; the first PR that changes one of those skills runs them on both texts and records that as the baseline.

```
evals/cases/<skill>/<case>.md
```

## Coverage
Skills with cases: `adopt-project`, `builder-ticket`, `coordinator-playbook`, `pr-review-gate` (one each, seeded in v1.2.0 from failures seen in real runs). Every other skill has none yet and gains its first from its first observed failure.
