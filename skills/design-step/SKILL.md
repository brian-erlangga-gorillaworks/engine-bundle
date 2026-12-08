---
name: "design-step"
description: "After tickets are cut and before builds: a designer thread per screen or flow makes HTML prototypes in the product's colours, screenshots at each viewport, and a Prototype vs actual section on every UI ticket, for the owner's plan gate."
---

# Design step

Runs when `design.mockups` is true, after the planner has cut the tickets and before any UI ticket is dispatched. The coordinator starts one designer thread per screen or flow (not per ticket) on the `design` tier at high effort. Builders build to the approved prototype; the verifier and QA compare against it.

## 0. Reuse what exists
Before any designer starts, the coordinator checks each UI ticket for a mockup that already exists (attached to the ticket, a Prototype or Design section, a design-tool link, a prototype or image in the repo). A ticket that has one is not redrawn: its mockup is the approved prototype, linked in its `Prototype vs actual` section. Designers run only for UI tickets with none. On an `Adopt` kickoff the whole step waits for the adoption gate's yes (`skills/adopt-project`).

## 1. Before drawing
From the spec and the tickets in this flow, write down: who the user is, what they are trying to finish right now, what they came for, their devices, every language in `product.languages`. Start from the task, not the data model. Put what they came for first and cut what does not help them get it.

Look: `design.brand` (colours, type, a link to the design system); if empty, read the product repo's styles and existing screens and match them. A new product with no styles: pick a small, plain palette, write it into the design note, and the plan gate approves it.

## 2. Make
1. **Prototype**: one self-contained HTML file per screen (inline CSS, no external calls), clickable between the screens of the flow. Every state the tickets name, and always: empty, loading, error, success, and a way back from each. Plain words, no internal codes. Obviously fake data.
2. **Screenshots** with Playwright (headless, in your own cloud container) at each `ui.viewports` width (default 1440 and 390), every state, every language.
3. **Design note** (short): decisions and why, what was left out, the keyboard path and focus order, contrast checks (4.5 to 1 for text), how it works at the narrowest `ui.viewports` width.

## 3. Put it on the tickets
For each UI ticket in the flow, add (by patching the description, never by comment):

```
## Prototype vs actual
Prototype: <link to the HTML file attached to this ticket>, version <n>
| Screen and state | Prototype | Actual |
|---|---|---|
| <screen>, <state>, <width> | <image> | (builder adds) |
Acceptance states: <list the verifier and QA check in a browser>
```

Attach the HTML and images to the ticket (Linear upload). Label the ticket `ui`.

## 4. Hand back
To the coordinator: the flows covered, the tickets updated, the open questions (at most 3, each with your recommendation). The coordinator puts the mockups into the plan gate message.

## After approval
- The approved version is fixed. A later change is a new version and needs the owner's yes.
- The builder builds the prototype, not a reinterpretation, and fills the Actual column with its Playwright screenshots.
- The verifier: a visible difference from the prototype is amber; a missing named state or a broken keyboard path is red.
- QA at checkpoints compares the merged screens against the prototypes.

## Games and other non-web products
A playable prototype or a storyboard of the core loop and the first 60 seconds replaces the HTML; the screenshot sizes come from `ui.viewports` set to the target resolutions.
