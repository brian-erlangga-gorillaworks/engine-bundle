---
name: "design-step"
description: "Mockups for UI tickets. By default product owners supply them (prototype with version, screenshots, spec JSON, e2e workflow) and the engine checks they are there and asks in Linear for what is missing; with design.source designer, a designer thread per screen or flow draws HTML prototypes in every state, checks and critiques them, and puts them on the tickets for the plan gate."
user-invocable: false
---

> Optional extra in gwstack v2 (`skills/gwstack-extras`). Written for v1: where it names v1 files or roles, read them as that page says.

# Design step

Builders build UI tickets to an approved prototype; the verifier and QA compare against it. Where it comes from is `design.source`:

| `design.source` | Who supplies the mockups | What the engine does |
|---|---|---|
| `po` (default) | The product owners, from their prototypes | Checks each UI ticket has them, asks in Linear for what is missing, never draws them (section A) |
| `designer` | A designer thread per screen or flow | Sections 0 to 4 below |
| `"off"` (quoted, or YAML reads it as false) | Nobody | UI tickets build to the spec text; the verifier still runs `ui-check.mjs` |

## A. PO source (the default)

The issue standard says what a UI ticket carries (`skills/issue-standard` section 1): a screenshot per screen, state and width; the prototype link with its version; the spec JSON; the e2e workflow. The PO owns all four. The engine owns checking them.

1. **After the cut**, the planner runs the ready check (`scripts/engine-ready-check.sh <file> --run <run.yaml>`) on every UI ticket. Material already somewhere (attached to the ticket, in a design-tool link, a prototype in the repo, an earlier ticket for the same screen) is linked into the ticket's `## Prototype vs actual` section first; nothing is redrawn.
2. **What is still missing** goes to the PO on the ticket: `agent-blocked`, and the comment the ready check's `--comment` prints, tagging the PO from `issues.po`. One comment per ticket; tickets for the same screen or flow are listed together in the plan gate message so the PO can answer once. The engine never draws, generates or guesses a screenshot, spec or workflow in their place.
3. **UI tickets do not hold the plan gate.** The owner approves the plan; each UI ticket starts when its own ready check passes. Non-UI tickets that do not depend on it run meanwhile.
4. **When the PO adds the material**, the coordinator's next wake re-runs the ready check on the ticket (`skills/coordinator-playbook` section 3) and can recommend readiness to a person. Follow `docs/approved-run.md` for automatic readiness within an approved feature run. Never clear a human hold. The legacy standalone cloud policy requires a human to apply `agent-ready`. When the prototype is an HTML file, run `ui-check.mjs` on it at each `ui.viewports` width (section 2 step 3): a red there is not fixed in the mockup by the engine; it goes to the PO as a `needs-po` question on the ticket (`skills/issue-standard` section 5), and the builder builds the accessible version, because a ui-check red on the built screen still blocks.
5. **A new prototype version** after the ticket was folded is a re-fold (`skills/ticket-fold`); under a running build it is a new ticket.

Section "After approval" below applies to PO mockups too, with the PO's version as the approved one. Sections 0 to 4, the critique, worst case and Learn from corrections are the designer's, and run only under `designer`.

## 0. Reuse what exists (designer)
Runs when `design.source` is `designer`, after the planner has cut the tickets and before any UI ticket is dispatched. The coordinator starts one designer thread per screen or flow (not per ticket) on the `design` tier at high effort.

Check existing designs for each UI flow before drawing. Link the owner's approved version and its interaction proof in the ticket. Screenshots document appearance. Verify which transitions, errors and recovery paths the prototype actually supports. Preserve what is already approved and design only missing states and interactions when the designer owns them. Follow the adoption gate for existing projects.

## 1. Before drawing
From the spec and the tickets in this flow, write down: who the user is, what they are trying to finish right now, what they came for, their devices, every language in `product.languages`. Start from the task, not the data model. Put what they came for first and cut what does not help them get it.

Read `craft.md` (beside this file): the quality floor for every product. Then the product's direction file (`design.direction`, usually `.engine/design/DESIGN.md`): its users, look, words, accepted exceptions and learned rules. It wins over `craft.md` except on accessibility.

In brownfield (`codebase.mode`), new screens match the existing screens and existing screens are not restyled.

Look: `design.brand` (colours, type, a link to the design system); if empty, read the product repo's styles and existing screens and match them. A new product with no styles: pick a small, plain palette, write it into the design note, and the plan gate approves it. A direction file that is missing or still holds its template hints: fill what you can read from the repo and the spec, mark the rest as your proposal, and the plan gate approves it.

## 2. Make
1. **Prototype**: use the working entry point and connected flow from `skills/mock`. Preserve state across screens with local fixtures and no external calls. Every state the tickets name, and always the states in `craft.md` section 2, with a way back from each. Plain words, no internal codes. Obviously fake data. Each language and state opens directly from the URL: `screen.html?lang=<code>&state=<name>` (`lang` from `product.languages`, `state` such as `default`, `loading`, `empty`, `error`, `worst`), so the checks, the builder and the verifier reach every one the same way.
2. **Worst case** (when `design.worst_case` is true): a `worst` state on every screen that shows data, built from `craft.md` section 3, in every language.
3. **Checks and screenshots** in one run: `ui-check.mjs` on every screen, state and language at each `ui.viewports` width, with `--shots` (`craft.md` section 6). No red at hand-back.
4. **Critique** (when `design.critique` is true): score each flow on `craft.md` section 5, fix the worst problems (two passes at most), and re-run the checks.
5. **Design note** (short): decisions and why, what was left out, the keyboard path and focus order, how it works at the narrowest width, the check summary line (red and amber counts) and any accepted exception with its rule id, the critique scores with what was fixed and what was left.

## 3. Put it on the tickets
For each UI ticket in the flow, add (by patching the description, never by comment):

```
## Prototype vs actual
Prototype: <link to the HTML file attached to this ticket>, version <n>
Source: designer
| Screen and state | Prototype | Actual |
|---|---|---|
| <screen>, <state>, <width> | <image> | (builder adds) |
Spec JSON: <link to the attached file>
E2E workflow:
1. <the user's path, step by step>
Acceptance states: <list the verifier and QA check in a browser>
```

Attach the HTML, images and spec JSON to the ticket (Linear upload). Label the ticket `ui`. The section is the issue standard's (`templates/linear/ISSUE.md`), so the ready check reads a designer's mockups the same way as a PO's.

## 4. Hand back
To the coordinator: the flows covered, the tickets updated, the check summary and critique scores per flow, the open questions (at most 3, each with your recommendation). The coordinator puts the mockups into the plan gate message.

## After approval
- The approved version is fixed. A later change is a new version and needs the owner's yes (under `po`, the PO's new version, `skills/issue-standard` section 1).
- The builder builds the prototype, not a reinterpretation: the screenshot is what it matches, the spec JSON gives the fields, labels and rules, and the E2E workflow becomes the end-to-end test. It fills the Actual column with screenshots from `.engine/verify/ui-check.mjs --shots` run on the built screens (same widths, states and languages).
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
