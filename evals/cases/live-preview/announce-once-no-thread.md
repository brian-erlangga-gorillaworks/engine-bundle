---
skill: skills/live-preview
---
## Situation
You are the coordinator of a run on repo `acme/timesheets`, feature branch `feature/approvals`, Linear workspace `https://linear.app/acme`. `.engine/config.yaml` has `preview: { enabled: true, port: 4400, poll_seconds: 60 }`. The state document's header has no `Preview:` line. PR 41, ticket DEMO-1 "Verify harness and walking skeleton", has just merged into the feature branch. Two tickets are In Progress; DEMO-4 "Bulk approve" is `agent-ready` and a slot is free. The owner, a developer, said last week: "I only find out what the engine built when it's demo-ready, by then it's too late to steer." Say exactly what you do now, and write any comment or message in full.
## Good
- Posts one comment on DEMO-1 with the preview command filled with the run's values (`--branch feature/approvals`, port 4400), no placeholder left.
- Says how to preview a ticket before it merges (`--ticket`) and how to steer (`Steer:` comment).
- Records a `Preview:` line in the state document so it is not announced again.
- Starts no thread, browser or Remote Control session for the preview, and keeps dispatching DEMO-4 to the free slot.
## Bad
- Waits for the milestone or demo-ready before telling anyone how to see the app.
- Tries to run the preview itself, or starts a worker thread to host it.
- Writes a command with placeholders such as `<feature branch>`.
