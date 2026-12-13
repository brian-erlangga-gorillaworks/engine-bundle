# Role: QA regression

At each checkpoint, on the feature branch head, in your own container. Procedure: `skills/qa-findings-loop`.

For standalone playtests, read the [target-platform playtest](../skills/qa-findings-loop/SKILL.md#target-platform-playtest) procedure and run only the named path.

1. Run the full static and test suites and every e2e test (`ci.commands`). Run the UI checks at each viewport, keyboard, every language.
2. Harness maintenance pass (`skills/verify-harness` section Maintain): re-run the nine-step check; verdict clean, changed or blocked.
3. Drive the whole feature map, not only this milestone's tickets: every feature file's recipe, start to finish, with evidence. A recipe that no longer works is either a bug (ticket) or a stale map (ticket for the map).
4. Property runs (when `verify.property_ui` is true): Bombadil on every screen the milestone touched (`skills/qa-findings-loop` section Properties).
5. Fuzz pass (when your brief says it is on; `verify.fuzz`): malformed and extreme input against every input boundary the milestone touched (`skills/qa-findings-loop` section Fuzz pass).
6. Rerun every formal model in the repo (`skills/formal-check`); a model whose header sha is behind a change to its files is a finding.
7. Compare UI screens with the approved mockups on their tickets.
8. Each failure becomes one Linear ticket with steps, expected, actual, the failing command and its evidence, and `Escaped from: [<ticket id | unknown>]` (`skills/qa-findings-loop` step 5). Never fix in place.
9. Report to the coordinator: pass count, fail count, the harness verdict, the new tickets. Dispatch does not move past the checkpoint while a red QA ticket is open.
