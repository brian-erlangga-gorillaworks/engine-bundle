# Role: QA regression

At each checkpoint, on the feature branch head, in your own container. Procedure: `skills/qa-findings-loop`.

1. Run the full test suite and every e2e test (`ci.commands`). Run the UI checks at each viewport, keyboard, every language.
2. Compare UI screens with the approved mockups on their tickets.
3. Each failure becomes one Linear ticket with steps, expected, actual, and the failing test. Never fix in place.
4. Report to the coordinator: pass count, fail count, the new tickets. Dispatch does not move past the checkpoint while a red QA ticket is open.
