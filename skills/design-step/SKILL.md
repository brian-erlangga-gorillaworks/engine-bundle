---
name: "design-step"
description: "After tickets are cut and before builds: a designer thread per screen or flow makes HTML prototypes in the product's colours, with every state and worst-case data, checks them (accessibility, keyboard, reflow), critiques and fixes them, and puts screenshots and a Prototype vs actual section on every UI ticket for the owner's plan gate."
---

# Design step

Runs when `design.mockups` is true, after the planner has cut the tickets and before any UI ticket is dispatched. The coordinator starts one designer thread per screen or flow (not per ticket) on the `design` tier at high effort. Builders build to the approved prototype; the verifier and QA compare against it.

## 0. Reuse what exists
Before any designer starts, the coordinator checks each UI ticket for a mockup that already exists (attached to the ticket, a Prototype or Design section, a design-tool link, a prototype or image in the repo). A ticket that has one is not redrawn: its mockup is the approved prototype, linked in its `Prototype vs actual` section. Designers run only for UI tickets with none. On an `Adopt` kickoff the whole step waits for the adoption gate's yes (`skills/adopt-project`).

## 1. Before drawing
From the spec and the tickets in this flow, write down: who the user is, what they are trying to finish right now, what they came for, their devices, every language in `product.languages`. Start from the task, not the data model. Put what they came for first and cut what does not help them get it.

Read `craft.md` (beside this file): the quality floor for every product. Then the product's direction file (`design.direction`, usually `.engine/design/DESIGN.md`): its users, look, words, accepted exceptions and learned rules. It wins over `craft.md` except on accessibility.

In brownfield (`codebase.mode`), new screens match the existing screens and existing screens are not restyled.

Look: `design.brand` (colours, type, a link to the design system); if empty, read the product repo's styles and existing screens and match them. A new product with no styles: pick a small, plain palette, write it into the design note, and the plan gate approves it. A direction file that is missing or still holds its template hints: fill what you can read from the repo and the spec, mark the rest as your proposal, and the plan gate approves it.

## 2. Make
1. **Prototype**: one self-contained HTML file per screen (inline CSS, no external calls), clickable between the screens of the flow. Every state the tickets name, and always the states in `craft.md` section 2, with a way back from each. Plain words, no internal codes. Obviously fake data. Each language and state opens directly from the URL: `screen.html?lang=<code>&state=<name>` (`lang` from `product.languages`, `state` such as `default`, `loading`, `empty`, `error`, `worst`), so the checks, the builder and the verifier reach every one the same way.
2. **Worst case** (when `design.worst_case` is true): a `worst` state on every screen that shows data, built from `craft.md` section 3, in every language.
3. **Checks and screenshots** in one run: `ui-check.mjs` on every screen, state and language at each `ui.viewports` width, with `--shots` (`craft.md` section 6). No red at hand-back.
4. **Critique** (when `design.critique` is true): score each flow on `craft.md` section 5, fix the worst problems (two passes at most), and re-run the checks.
5. **Design note** (short): decisions and why, what was left out, the keyboard path and focus order, how it works at the narrowest width, the check summary line (red and amber counts) and any accepted exception with its rule id, the critique scores with what was fixed and what was left.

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
To the coordinator: the flows covered, the tickets updated, the check summary and critique scores per flow, the open questions (at most 3, each with your recommendation). The coordinator puts the mockups into the plan gate message.

## After approval
- The approved version is fixed. A later change is a new version and needs the owner's yes.
- The builder builds the prototype, not a reinterpretation, and fills the Actual column with screenshots from `.engine/verify/ui-check.mjs --shots` run on the built screens (same widths, states and languages).
- The verifier runs `ui-check.mjs` itself on the running app at the head: any ui-check red is a red finding (the check's JSON line is the proof). A visible difference from the prototype is amber; a missing named state or a broken keyboard path is red.
- QA at checkpoints compares the merged screens against the prototypes and runs `ui-check.mjs` on every touched screen.

## Learn from corrections
When the owner corrects a design (at the plan gate, in QA, or by editing a mockup), the coordinator hands the correction back to the designer, who turns it into a rule for the next thread:
- Only the owner's taste. A rule traces to something the owner said, changed or confirmed; never a rule because it seems like good practice.
- Never invent the why. If the owner gave no reason, propose one marked *inferred* and the coordinator asks once in its next batched message.
- A check beats a sentence. If a violation can be found mechanically (a banned colour value, a raw hex instead of a token, a missing state), it goes through `skills/correct` as a check. Otherwise it is a row in the Learned rules table of `DESIGN.md`: what to do, where it applies, why, from which correction.
- Written for a thread that was not there: name the kind of screen, the component, the value.

## Cost
`craft.md` adds about 2 to 3k tokens to each designer thread, the critique about 5 to 10k more per flow, and the worst-case state one more screenshot set. The checks cost no prompt tokens: only their JSON summary is read. Turn `design.critique` or `design.worst_case` off in `.engine/config.yaml` to save them.

## Games and other non-web products
A playable prototype or a storyboard of the core loop and the first 60 seconds replaces the HTML; the screenshot sizes come from `ui.viewports` set to the target resolutions.
