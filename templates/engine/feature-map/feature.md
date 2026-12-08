# <Feature name>

<Two sentences: who uses it, what they get done, what changes once they do.>

## Sub-features

- `<id>` <one behaviour a user can see, in a short sentence>.
- `<id>` <...>.

## How to get to it (user POV)

- <The menu path, as a user reads it.>
- <Other entry points: a dashboard card, a link in an email, a keyboard shortcut.>

## Driving it with verify-app

Preconditions:

- <State the seed must hold: who is signed in, which records exist.>

- **<Step name>.** <What the user does, in words.>
  Run `verify-app browser <action> --role <role> --name "<name>"`.
  <What the user should see, exactly.>
- **Cross-check.** Run `verify-app api get <path> <key>=<value>`.
  <What the stored state must be.>
- **Proof.** Run `verify-app browser snapshot --path <file>` and `verify-app browser screenshot --path <file>`.

Stable handles: <roles and names, labels, data-component values this feature relies on>.
States to check: <loading, empty, error, permission denied, each language, each viewport, any feature-specific state>.

## Gotchas

- <A trap that wasted a run before, and how to avoid it.>
