---
name: mock
description: "Spell 2 of 5. Turn the PRD's user flows into full, clickable end-to-end mockups (every screen, every state, every error path), published as an artifact for the owner to approve before anything is built. Use when the owner says /mock, mock it up, mockups, prototype the screens, or after /spec for a feature with UI."
---

# /mock: PRD to mockups you approve

Second spell, on the planner tier (`scripts/gwstack.py dispatch planner`, Fable 5.2 by default). Reads the PRD from `/spec` (or the spec the owner points at). **Done means** the owner approved a version of the mockups and they are committed on the feature branch; `/ship` builds to them and `/sweep` compares against them.

## 1. Before drawing
- The PRD's users, jobs and **User flows**. One mockup set per flow, not per ticket.
- The repo's look: its design system, tokens and existing screens (a brownfield app keeps its style; never restyle existing screens). A new product with no styles: a small, plain palette, stated in the design note for approval.
- Mockups the owner already has (Figma links, screenshots, a prototype in the repo) are the approved version: link them in `.engine/mocks/<flow>/README.md` and do not redraw them.
- The quality floor: `skills/design-step/craft.md` (states, accessibility, worst case).

## 2. Make
Under `.engine/mocks/<flow>/`:
1. **Full end to end, not a few hero screens**: every user flow in the PRD clickable from its first screen to its final result, including every error and edge path the PRD or the done contract names (for the PDF import: each kind of misread, and the screen that lets the user fix it). One self-contained HTML file per screen (inline CSS, no external calls, obviously fake data), plus `index.html`, a flow map that links every screen and state.
2. Every state each screen can be in: `default`, `empty`, `loading`, `error`, `worst` (long names, many rows), plus any the PRD names, each reachable as `screen.html?state=<name>` (and `&lang=<code>` for every language the app ships).
3. Run `node <engine>/templates/engine/verify/ui-check.mjs <file>` on each screen and state at the repo's viewports (else 1440 and 390). No red at hand-back.
4. `README.md`: the flow step by step (it becomes the e2e test), the screens and states, decisions and what was left out, the keyboard path.

Games and non-web products: a storyboard of the core loop and the first 60 seconds instead of HTML.

## 3. Publish as an artifact, then gate
Publish the mockups as one artifact the owner can click through: where the platform has an artifact tool (claude.ai Artifacts), publish `index.html` with the screens as its files, private to the owner, titled `<feature> mockups v<n>`; otherwise give the folder and a local preview link. Then one message: the artifact link, a screenshot per screen (default state, widest and narrowest viewport), at most 3 questions with your recommendation. The owner's corrections are a new version (`v2`, `v3`), never an edit in place after approval. On their yes, commit `.engine/mocks/` (`docs: mockups <feature> v<n>`).

Headless: commit the mockups to the feature branch, put the screenshots and the folder link in the run report, mark them `awaiting approval`, and stop. `/ship` will not build UI from unapproved mockups unless the owner says so.

After approval `/ship` builds to these mockups (`.engine/mocks/<flow>/`, the approved version), and QA and `/sweep` compare the built screens against them.

Next: `/ticket`.
