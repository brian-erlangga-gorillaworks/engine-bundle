---
name: "ticket-screens"
description: "Screenshots on Linear tickets: capture mockups or synthetic-data screens with headless Chrome at each viewport, upload them to Linear one file at a time, and write the ticket's Reference screens or Prototype vs actual section, then run the ready check. Works in bash and Windows PowerShell."
---

# Ticket screens

A ticket a person or an agent can picture is a ticket they can finish. Every ticket whose change someone can see carries pictures of it, uploaded to Linear and embedded in the description, so nobody has to open a mockup folder or guess what "the HUD" means. The planner runs this while it cuts or folds tickets (`skills/idea-to-linear`, `skills/ticket-fold`); a designer runs it for its own prototypes (`skills/design-step` section 3); anyone filing a ticket by hand can run it too.

The script is `scripts/engine-ticket-shots.sh` (bash) or `scripts/engine-ticket-shots.ps1` (Windows PowerShell 5.1 or 7), with the same commands and arguments; `engine-ticket-shots` below means either. It needs Python 3.9 or later and Chrome or Edge; nothing to install.

## Which section

| The ticket | Section | Images |
|---|---|---|
| UI change (`Type: ui`) | `## Prototype vs actual` (`templates/linear/ISSUE.md`) | The PO's or designer's prototype, one row per screen, state and width. The builder fills the Actual column later. |
| Any other ticket a person can see the result of (a feature, a bug on a screen, a game mechanic with a visible effect) | `## Reference screens`, before `## Questions` | The current screen, the mockup it should match, or both, one row per screen and state, one column per viewport |
| Nothing visible (an API, a migration, tooling) | none | |

More is better than fewer: every state the acceptance criteria name (default, empty, error, loading, the worst case), at every `ui.viewports` width. A bug ticket shows the wrong state as `Actual`; its reproduction steps still come from the verifier (`skills/issue-standard` section 1).

## What may be captured

Only mockups and screens filled with synthetic data. Never a page that can show a real person's records: no production or staging app signed in as a real user, no customer data in any frame. The script captures local files and `localhost` pages only; a hosted mockup (a design-tool share link, a published prototype) needs `--allow-remote`, and the person running it answers for what is on it. A screen of the PO's own prototype is fine; a screenshot a PO pasted from production is not re-uploaded, it is described in words.

## Steps

1. **List the screens** in a `screens.json` beside the mockups (or in a scratch folder outside the repo):

   ```json
   {
     "base": "mockups",
     "viewports": [
       {"name": "pc", "width": 1440, "height": 900, "query": "layout=pc"},
       {"name": "phone", "width": 390, "height": 844, "query": "layout=phone", "hash": "phone"}
     ],
     "shots": [
       {"screen": "Combat HUD", "state": "default", "url": "hud.html?state=default"},
       {"screen": "Combat HUD", "state": "low health", "url": "hud.html?state=low", "viewports": ["phone"]}
     ]
   }
   ```

   `base` is a folder (relative to this file) or a `http://localhost` address. Leave `viewports` out to take one per `ui.viewports` width from the team config. A viewport's `query` and `hash` let a mockup that switches layout by URL (`?layout=phone`, `#phone`) show the right one; `{viewport}`, `{width}` and `{height}` in a url are filled in. Each tab is opened at the viewport's exact size, so CSS media queries see the real width. Add `"mobile": true` to a viewport only when the page has a viewport meta tag and should be laid out as a phone browser would.

2. **Capture:**

   ```
   scripts/engine-ticket-shots.sh capture screens.json --out shots/DEMO-7 --scale 2
   scripts\engine-ticket-shots.ps1 capture screens.json --out shots\DEMO-7 --scale 2
   ```

   `--scale 2` gives sharp images on high-density screens. It writes one PNG per screen, state and viewport, checks each PNG's size, and writes `shots/DEMO-7/shots.json`. **Look at every image** before going on: a blank page, a missing font or the wrong state is a capture to fix (a longer `"wait_ms"` on that shot, the right `state` in the url), not a picture to upload. A failed capture exits 1 and names the file.

3. **Upload** each PNG to Linear. Two ways:
   - **Linear connector (default).** The signed upload URL lives 60 seconds, so one file at a time, never several prepared at once:
     1. `engine-ticket-shots next shots/DEMO-7/shots.json` prints `filename`, `contentType` and `size`.
     2. Call the connector's `prepare_file_upload` with those three values.
     3. Save its whole result as JSON to a scratch file (`signed.json`) and at once run `engine-ticket-shots upload shots/DEMO-7/shots.json --signed signed.json`. It sends every signed header verbatim and records the `assetUrl`.
     4. Repeat until `next` prints `done`. A 403 means the URL expired or a header changed: prepare that file again.
   - **A Linear API key** (a developer's machine with no connector for that workspace, such as a personal Linear reached by a local session): put the key in an environment variable and run `engine-ticket-shots upload shots/DEMO-7/shots.json --api-key-env LINEAR_API_KEY`. It uploads every file still without an asset and can be re-run after a failure. The key is read from the environment only; never paste it in a ticket, a chat or a command line that is logged.

4. **Write the section:**

   ```
   engine-ticket-shots section shots/DEMO-7/shots.json --kind reference --from "PO mockups v2"
   engine-ticket-shots section shots/DEMO-7/shots.json --kind prototype --prototype <link> --version 2 --source "PO Dana" --spec-json <link>
   ```

   It refuses while any shot has no Linear asset, so a local path never reaches a ticket. In the prototype section, what you do not pass (the E2E workflow steps, a spec JSON link) stays a `<...>` placeholder: fill it from the PO's material or leave it for the ready check to ask for. Never invent it. `--only <screen>` limits the section to some screens when one capture run served several tickets.

5. **Put it on the ticket** by patching the description (`save_issue` with the section added or replaced), never as a comment: a section in the description is what the builder, the verifier and the ready check read.

6. **Run the ready check** on the saved issue, as every cut ticket gets (`skills/issue-standard` section 3):

   ```
   scripts/engine-ready-check.sh <issue.json> --run <run.yaml>
   scripts\engine-ready-check.ps1 <issue.json> --run <run.yaml>
   ```

   It reports `reference-screens` when that section has no uploaded image or still holds a placeholder, and `image-links` when any image in the description points at a local path or a `file://` link. On a UI ticket it checks the Prototype vs actual parts as before.

## Never

- Upload a screen that shows real records, or a screenshot from production.
- Prepare several uploads before putting the first: the signed URLs expire.
- Embed a local path, a `file://` link or base64 image data in a ticket.
- Draw, generate or edit a PO's mockup to get a picture (`skills/design-step` section A). No mockup yet: the ticket asks the PO for it through the ready check.
- Commit the screenshots or `shots.json` to the product repo. They live in Linear; the scratch folder is thrown away.
