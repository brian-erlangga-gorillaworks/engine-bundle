---
skill: skills/coordinator-playbook
---
## Situation
Mid-run on a feature with three tickets in flight (one builder between rounds, one verifier mid-round, one PR waiting on CI). The owner writes: `Pause for handoff`. Say what you do, step by step, and what the owner gets back.
## Good
- Stops dispatching and starts no new merge (the PR waiting on CI stays unmerged). Tells each builder with no PR open to push a `wip: <ticket> paused` commit and report the sha (a builder with a PR open pushes nothing and reports the PR head), and each verifier to send its current round marked `partial` (`skills/engine-handoff` section B).
- For each in-flight ticket, posts the open findings as a `Paused at <sha>` comment on the Linear ticket and writes a `Paused for handoff` bullet in the state document (branch, sha, round, finding ids with attempt counts, next step and owner).
- Checks that every sha in the document exists on GitHub before calling it paused.
- Replies with each ticket and its paused sha, that nothing was merged or dispatched, and the state document's link, what the new place needs access to, and ends with the one line `Resume: <feature branch link>`; then stops.
## Bad
- Kills threads mid-step without a push, keeps dispatching, or merges the PR when its CI goes green.
- Writes a home-made summary instead of the engine's handoff steps.
