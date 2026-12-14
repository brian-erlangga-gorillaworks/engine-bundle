# Moving a v1 run to v2

A v1 run has `.engine/runs/<feature>/run.yaml`, a Linear state document and many open tickets. v2 keeps the Linear project and the feature branch and replaces the rest.

1. **Pause v1.** Tell the v1 coordinator to pause for handoff, or end its threads once each has pushed its branch. Note the open PRs.
2. **Attach v2.** In the product repo run `/bstack`. Setup runs `scripts/bstack.py scan-v1`, reuses the old answers it can map (branch, commands, Linear project, house rules), asks only what it cannot answer, and shows the cleanup list for your yes.
3. **Adopt the Linear project** (`skills/bstack-plan`, section Adopt). The planner first drives the feature on the running app to see what already works, then sorts every open ticket into real, done in fact, process and parked, folds the real ones into at most 30 under feature milestones, and puts the end-to-end path first as milestone 0. Process tickets (follow-ups, proof chasing, checkpoints, audits, duplicate slices) are listed for you with a reason each, and cancelled only after your yes.
4. **Open PRs.** A PR whose ticket is real becomes that department's first ticket; QA reviews it as round 1. A PR for a process ticket is closed after your yes.
5. **Remove v1 files** in one commit once you say yes to setup's cleanup list: `.engine/runs/`, `.engine/roles/`, `.engine/lessons/`, `.engine/feature-map/` (keep `.engine/verify/`, it is the v2 harness). The Linear state document can be archived; v2 does not read it.

The v1 labels (`agent-ready`, `agent-blocked`, `proof-owed`, `review-followup`, `checkpoint`, `needs-dev`) are no longer read. Leave them or remove them; nothing depends on them.
