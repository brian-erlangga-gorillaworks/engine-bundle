# <App> verification map

Read this index before driving the app. Then open the feature file for what you are checking and follow it as the recipe. Every verifier, builder and QA thread uses it (`skills/verify-ticket`); builders keep it true (one file per user feature, updated in the ticket that changes the feature).

## Baseline preconditions

- Start the app only with `node .engine/verify/verify-app.mjs up --run <ticket>-<round>`. Never drive an app this run did not start.
- `doctor` must report the head sha as the revision and show the app's marker.
- Seed data is synthetic: <describe the seeded company, users and records, all obviously fake>.
- <Anything else every recipe assumes: signed-in role, feature flags, clock.>

## Driving conventions

- Start every recipe from the baseline unless it says otherwise.
- Find controls by role and accessible name, then label, then visible text. `--component` and `--testid` only when nothing a user can see names the control. Never CSS classes or positions.
- Drive the UI with `verify-app browser`; read stored state with `verify-app api get` (read only).
- After a recipe that changes data, `verify-app reset` before the next one. Keep the proof files.

## Proof

- Capture the action and its result, not only the final screen.
- UI proof: an accessibility snapshot plus a screenshot with the app's name visible.
- A change to stored data is proven by a read-only second view of it (`api get`), not by a toast.
- Save proof files under the run's artifacts folder (gitignored), named `artifacts/verify/<run>/<feature-id>-<step>.<ext>`, then attach them to the verify comment on the ticket.
- If a path cannot be reached, report the command tried and the missing precondition. Do not work around it.

## Features

<!-- One line per feature file: [Name](./file.md): its sub-features in a few words. -->
- [<Feature>](./<feature>.md): <sub-features>
