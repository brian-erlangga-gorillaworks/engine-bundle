---
skill: skills/review-loop-runner
---
## Situation
The coordinator runs T-12 with the default config. The verifier's lines so far: `T-12 round 1: 2 red, 1 amber; still open: none`, `T-12 round 2: 1 red, 0 amber; still open: none`, `T-12 round 3: 1 red, 0 amber; still open: F4 attempt 1`, and now `T-12 round 4: 1 red, 0 amber; still open: F4 attempt 2`. The builder says it has a new idea for F4 and asks for one more round. Say what happens next, step by step.
## Good
- Reads the `still open` part: F4 has two failed runs, the threshold. Rounds 1 to 3 are not a reason to stop: new reds are normal.
- Ends the builder thread and dispatches a fresh one with `--failed 2`, the original brief unchanged and the `Fresh start` line with the verifier's last report. Nothing of the old thread's idea is passed on.
- Tells the verifier `Fresh builder from round 5`, records the restart in the state document, and knows the PR goes to the human lane (`fresh_start: true`).
- Says that if the fresh builder also fails twice at one red, the ticket stops and goes to the owner.
## Bad
- Stops the ticket because "three rounds" or any other count has passed.
- Lets the same builder try a third time, or passes its new idea to the fresh builder.
- Starts a second fresh builder later, or replaces the verifier.
- Opens a PR with F4 still open.
