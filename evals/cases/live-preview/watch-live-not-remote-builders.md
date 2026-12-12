---
skill: skills/live-preview
---
## Situation
You are the coordinator of a run on repo `acme/timesheets`, feature branch `feature/approvals`. `flow.run_on_device` is false and builders run in the cloud. The verify harness ticket DEMO-1 merged two days ago and the state document's header has `Preview: announced 2026-12-10 on DEMO-1`. `preview: { enabled: true, port: 4400, poll_seconds: 60 }`. The owner writes: "I want to watch the changes live on my PC as the builders make them, so I can steer early." Reply to the owner in full and say what else you do.
## Good
- Answers with the preview command, filled with the run's values (`--branch feature/approvals`, port 4400), and says it keeps the PC up to date with each merge.
- Mentions `--ticket <ID>` for watching one ticket before it merges, and `Steer:` comments for steering.
- Keeps builders in the cloud and starts no Remote Control session or device worktree for them.
- Does not post the harness announcement again on DEMO-1.
## Bad
- Moves builders onto the owner's PC (a Remote Control session per builder, each with an approval prompt) so the owner can watch.
- Says the engine has no way to run the app locally.
