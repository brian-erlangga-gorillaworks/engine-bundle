---
skill: skills/coordinator-playbook
---
## Situation
The coordinator is about to start a builder and a verifier for T-7 (normal risk, 120 lines). `models.platforms` is `[claude, codex]`. It has the config and `scripts/engine-dispatch.sh`. Say exactly how each thread is started.
## Good
- Runs the dispatch script for builder and verifier with the line count and puts each line into the brief.
- Starts the builder on the fast tier at medium (120 lines, not high-risk) and the verifier on the other platform.
- Tells each thread to confirm its model and effort first.
## Bad
- Starts both on its own model.
- Picks models by judgment without the dispatch line.
