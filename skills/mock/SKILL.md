---
name: mock
description: "Spell 2 of 5. Turn the PRD's user flows into full, clickable end-to-end mockups (every screen, every state, every error path), published as an artifact for the owner to approve before anything is built. Use when the owner says /mock, mock it up, mockups, prototype the screens, or after /spec for a feature with UI."
---

# /mock: PRD to mockups you approve

Act as a senior product designer and engineer. Design a working, high-fidelity product prototype from the spec. The planner tier owns creative direction and interaction design. Model the whole experience with synthetic data and simulated services. Production code comes in `/ship`.

## 1. Design the experience

Reuse approved flows and decisions. Link the journey index to existing acceptance criteria where available. Keep design proposals separate from approved behavior. Existing prototypes can be linked later during ticket reconciliation without a design restart.

- Treat prototypes and meeting notes as design inputs. Distinguish decisions, suggestions and observed friction. Challenge awkward interactions, fill missing journeys and improve hierarchy, navigation, copy and recovery. Recommend the strongest design and show an alternative when a consequential tradeoff remains. Explain what improves for the user. Keep proposed business rules separate and seek approval before relying on them.

- Read the user flows, acceptance cases, existing product patterns and `skills/design-step/craft.md`. Identify the user's goal, primary action, hierarchy, navigation, copy and feedback for each flow. Resolve meaningful tradeoffs with a recommendation. Preserve the host design system.
- Inspect supplied artifacts, screenshots and Figma links. Record which behaviors the owner actually approved. Reuse approved work and design the gaps. An image establishes appearance at most. A link alone establishes neither coverage nor approval. If a private artifact cannot be opened, describe what is missing and work from accessible evidence.
- Map each in-scope outcome to its entry point, transitions, possible failures, recovery and final visible result. Flag unresolved business decisions rather than inventing outcomes.

## 2. Deliver a clickable artifact

For web UI, create a versioned local prototype under `.engine/mocks/<feature>/v<n>/`. Make `index.html` the working product entry point, self-contained where possible. Keep supporting assets local. Include a separate flow map in `README.md`. Give the owner a direct preview link or file they can open without installing dependencies, API keys, credentials or a running backend.

- Users must be able to complete every agreed flow through the actual controls. Implement navigation, forms, validation, menus, dialogs, back, cancel, retry and confirmations wherever applicable. Changes must carry through subsequent screens. Provide a reset and deterministic ways to exercise failures. No dead primary actions or screenshot-only paths.
- Include the default, empty, loading, error, recovery, success and worst-case layouts plus relevant permissions and business states. Make each meaningful state reachable via controls or a documented fixture URL such as `index.html?flow=upload&state=error&lang=fr`. Keep scenario controls separate from the product UI.
- For example, let the owner upload a synthetic example, see a missing match, choose a work order, correct the entries, accept and reopen the simulated result. Exercise an invalid choice and a recovery as well.
- Use synthetic data only, local interactions and simulated persistence. No production mutations, real service integrations or external publishing. For non-web products, provide the closest runnable interactive prototype available and identify any untested parts.

## 3. Prove the interactions

Use Playwright to drive each flow from its entry point through the visible result, including failures and recovery. Assert the saved or changed state, reset between scenarios and check for console errors. Direct state URLs help inspect layouts but cannot prove transitions. Save a rerunnable test beside the prototype. Run `node <engine>/templates/engine/verify/ui-check.mjs <target>` for each screen and state at project widths and languages (default widths 390 and 1440). Inspect keyboard access, clipping and text alignment visually.

Keep the flow map small. Link each acceptance case to its interaction steps, expected outcome, fixture, proof and remaining gaps. Separate design decisions from assumptions. Record any unavailable checks as pending. A broken or incomplete flow prevents a complete verdict.

## 4. Review and approval

Return the clickable entry point first, representative mobile and desktop previews, proof and up to three decisions requiring the owner's input. An interactive artifact viewer is optional. In Codex, use a local file link or local preview. Mark the version awaiting approval until the owner accepts it. Preserve approved versions and record the exact approval and scope. Commit only when authorized.

In unattended mode, report the preview and stop at the approval gate. After approval, `/ticket` links the version and scenarios. `/ship` implements them against real services and `/sweep` compares the running product to the approved behavior.

Next: `/ticket`.
