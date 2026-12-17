---
name: mock
description: "Design or redesign a high-fidelity, clickable product prototype from an idea, spec, existing app or screenshot. Use for /mock, interface redesigns and interactive mockups before implementation."
---

# /mock — design and verify a clickable experience

Act as a senior product designer and engineer. Own the creative direction on the planner tier. A short request is enough. Infer the brief from the current feature, take initiative on layout and interaction design, and ask only about decisions that change the outcome. Keep production work in `/ship`.

## 1. Understand the work

- Find the relevant approved PRD, ADR, journeys, latest approved prototype and product design direction. Read `skills/design-step/craft.md`. Inspect the running UI when available, related product screens, screenshots, feedback and pertinent sweep findings. Use the host's visual language. Keep the review scoped to the requested experience.
- Identify the main task, information needed at the moment of action, common repeat task and costliest mistake. Walk the affected journey from entry through correction, recovery and confirmation. Look for missing states and interactions. Separate observed friction, approved behavior, assumptions and proposed changes.
- Compare the approved design with what shipped. If the design already solves the problem, show the implementation gap and recommend a focused fix. Respect an explicit redesign request. A screenshot establishes appearance only. Describe inaccessible evidence and continue with what is available.
- Preserve business rules, acceptance criteria, permissions and side effects. Challenge the arrangement of the work, including navigation and interaction patterns. Flag proposed behavior changes for explicit approval. Keep them out of the baseline.

## 2. Choose a direction at the right scale

With just `/mock` and a screenshot or broad critique, rethink the pictured task. For a new experience or feature-wide redesign, start with the highest-friction screen. When the owner has not chosen a direction, **show two genuinely different rendered directions side by side** before expanding across the feature. Change how the task is organized, what stays visible and how users move through it. A palette swap fails this test.

- Use one comparison page with the same realistic synthetic data, task and viewport in both options. Include the existing view when safe and useful. Show the important interaction or transition. Open the comparison, test the controls and inspect each direction at actual size. Compare legibility, steps, scrolling, recovery and tradeoffs. Recommend one and give the owner a single preview and one decision. In interactive mode wait for their choice before building out every screen. A direction choice only selects the approach.
- If the owner delegates the choice, pick the stronger direction and continue. In unattended mode, use the recommendation provisionally and stop before approval. If business decisions are unresolved, mark the affected paths pending.
- For a focused edit, approved direction, continuation or explicit request for one design, go directly to the requested work. Preserve unaffected flows. Never repeat the direction round merely because the chat changed.

## 3. Build the experience

Create the next unused version under `.engine/mocks/<feature>/v<n>/`. Preserve approved versions and other in-progress work. For web UI, provide a self-contained `index.html`, local assets and a short `README.md` flow map. Keep comparison and scenario controls outside the product UI. Use synthetic data, local interactions and simulated persistence. No backend, credentials, production edits, tracker writes or external publication. For non-web products deliver the closest runnable interactive prototype and identify untested parts.

- Make the next decision and primary action obvious. Establish a consistent type scale, spacing, alignment and control sizing. Remove redundant navigation, metadata, borders and competing actions. Give the working content room. Test whether a single item needs a permanent sidebar and whether users can compare related information without losing their place. Keep destructive actions distinct.
- Carry the selected direction across every agreed screen, state and transition in scope. Use real controls for navigation, input, validation, confirmation, back, cancel and retry. Preserve selections and drafts through recovery. Verify the simulated result after reopening. Provide reset and deterministic failures. No dead primary actions or screenshot-only paths.
- Cover default, empty, loading, error, recovery, success, worst-case data and relevant permissions. Exercise one item, a crowded realistic workload, ambiguous values and the longest supported language where relevant. Design narrow layouts deliberately. Make states reachable through controls or documented fixture URLs.

## 4. Verify and critique before handoff

Drive every in-scope flow with Playwright through visible controls, including failures and recovery. Assert the saved or changed state, reset between scenarios and check console errors. Direct state URLs cannot prove transitions. Save a rerunnable test beside the prototype. Run `node <engine>/templates/engine/verify/ui-check.mjs <target>` per screen and state at project widths and languages (default widths 390 and 1440).

Inspect the rendered screenshots yourself, including mid-task and error states. Check the first viewport, text and button alignment, clipping, keyboard focus, sticky elements, nested scrolling and layout shifts. Try completing the task without being told which control to use. Compare with the baseline at matching sizes. Fix problems and rerun affected checks before presenting. Record any remaining tradeoffs. Automated passes alone cannot establish usability. Mark unavailable proof pending and incomplete flows incomplete.

## 5. Approval and reconciliation

Return the clickable entry point first, a single scrollable comparison with representative mobile and desktop views, the recommendation, evidence and at most three unresolved decisions. Keep private source material out of previews. Link each journey in the flow map to its existing acceptance IDs, expected outcome, interaction steps, fixture, proof and gaps. Summarize what changed, what stayed the same and which proposed changes would affect the spec or tickets. Find the references for the owner.

Keep the version awaiting approval until the owner accepts that exact scope. Record direction, version and approval separately. Commit only when authorized. After final approval, run the read-only `skills/reconcile/SKILL.md` comparison automatically in this chat with the exact selected version, even if the map still names the previous one. Skip it for drafts and direction choices. Propose only necessary amendments. Reuse covered tickets. For a new project proceed to `/ticket` when requested. `/ship` implements the approved frontend and backend. `/sweep` verifies the running product independently.
