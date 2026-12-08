# Craft for mockups

The designer reads this before drawing and again before the critique. It is the quality floor for every product; the product's own direction (`design.direction`, usually `.engine/design/DESIGN.md`) sits on top of it and wins where the two differ, except on accessibility, which nothing overrides.

Sources: the task-screen floor, the generic-look list and the critique shape are rewritten from Impeccable by Paul Bakaus (Apache-2.0, the `pbakaus/impeccable` repository on GitHub); the worst-case data method and the learn-from-corrections rule from Emil Kowalski's `break-ui` and `learn-taste` skills (MIT, the `emilkowalski/skills` repository on GitHub); the heuristics are Jakob Nielsen's ten. The wording here is the engine's own.

## 1. Task screens
Most screens in business software are task screens: tables, forms, review queues, settings, detail pages. The user is in the middle of a job and wants to finish it. The bar is that someone who knows the field trusts the screen at once and never pauses at a strange control.

- **What they came for goes first.** The thing the user acts on (the list to approve, the form to fill) is above the fold at 1440 and first on the phone. Summaries, charts and help come after it or not at all.
- **One primary action per screen**, named for what it does ("Approve 12 timesheets", not "Submit"). Destructive actions are never the primary style and say what they destroy.
- **Familiar beats clever.** Standard controls, standard navigation, the product's existing components. No invented affordances, no custom scrollbars or form controls for flavour.
- **One type family** carries headings, labels, body and data. A tight scale (about 1.2 between steps), fixed sizes, not fluid ones. Numbers in tables use tabular figures and right-align; amounts, dates and anything compared are never truncated.
- **Colour is for meaning:** the primary action, the current selection, and states (error, warning, success, info). Inactive things are calm. Status is never colour alone: it carries a word or an icon too.
- **Density fits the job.** Dense tables are fine for people who scan many rows a day; give each row a clear hit area and keep the row action on the row.
- **Inline before modal.** A modal only when the task needs protected focus or a confirm that cannot be undone. A dropdown or popover is never clipped by its container.
- **Motion only shows a change of state**, 150 to 250 ms, and none at all under reduced motion. No page-load choreography.
- **Phone is a real layout, not a squeeze.** Wide tables scroll inside their own box or become a list of rows; the page itself never scrolls sideways. Targets at least 44 by 44 px. Inputs at least 16 px text so the phone does not zoom.

## 2. Every screen, every state
Each screen in the prototype shows: default, loading (skeletons in place of content, not a spinner over it), empty (says why it is empty and what to do next), error (says what went wrong in the user's words and how to recover, keeps what they typed), success, no permission, and a way back from each. Every control has default, hover, focus, active, disabled and loading looks. Focus is always visible.

## 3. Worst-case data (when `design.worst_case` is true)
Demo data flatters a design. Every screen that shows data is also drawn with the worst data a real user could plausibly produce, as its own state (`state=worst`). Plausible, never random: a 300-character string proves nothing.

| Value | Try |
|---|---|
| Names | A long hyphenated family name with accents; a one-letter given name; a name with a suffix (III, Jr.); a missing optional middle or preferred name |
| Emails and ids | A long address on a long domain; an id the user must compare with another (truncate in the middle, never the end) |
| Counts | 0, exactly 1 (no "1 items"), and the realistic top: 1,284 rows, a five-digit total |
| Numbers and money | The largest realistic amount with separators, a negative, a zero, many decimals; formatted for each language (in French Canada: `1 284,50 $`) |
| Dates and times | Each language's format; a week across two months; a time zone the user did not expect |
| Text that grows | The longest label in every language (French often runs 20 to 30% longer); a button label from data; a status from data |
| Missing | Every optional field empty at once; no photo; no history yet |

Choose per field: wrap what identifies a thing (names), truncate at the end what is secondary (a note preview) and show the full value on focus or hover, truncate in the middle what differs at the end (file names, long ids), never truncate what people compare.

## 4. Things to refuse
These are what an unguided model draws for every product. Each needs a reason from the brief, not a habit.

- Rows of same-size cards (icon, heading, line of text) as the page's structure; cards inside cards.
- A big-number hero with three small stats on a screen where the user came to do a task.
- A small label above every heading; section numbers.
- Gradient text, decorative glass and blur, coloured glows, a coloured bar down one side of a box.
- Grey text on a coloured background; placeholder text used as the label.
- Emoji or text symbols in place of icons; icons in more than one style.
- Sparklines, rings and progress bars that stand in for content the user needs.
- A display font in labels, buttons or data.

## 5. Critique before hand-back (when `design.critique` is true)
After the prototype works and before it goes to the coordinator, look at your own screenshots as a stranger would and score each flow. Not a vibe: a number per heuristic, each with the one thing that cost points.

| Heuristic | 0 | 4 |
|---|---|---|
| 1. The user always knows what is happening | Actions give no response | Every action confirms; progress always visible |
| 2. The user's words, not the system's | Internal codes and jargon | Reads like the user talks, in every language |
| 3. A way out of everything | Users get stuck | Cancel, back and undo everywhere they matter |
| 4. Consistent | Same thing looks different on two screens | One vocabulary of components and words |
| 5. Errors prevented | Easy to make costly mistakes | Constraints make them hard; confirm only the irreversible |
| 6. Recognise, don't recall | User must remember across screens | What they need is on screen |
| 7. Fast for frequent users | Every task takes the long road | Bulk actions, keyboard, sensible defaults |
| 8. Only what matters | Noise competes with the task | Every element helps the task |
| 9. Errors help recovery | "Something went wrong" | Says what, why and what to do; input kept |
| 10. Help where it is needed | None, or a manual | Short help at the point of doubt |

Also count the cognitive load: how many choices on the first screen, how much the user must hold in memory between steps, how many places the eye has to go to finish the task.

Then fix the lowest-scoring problems, at most two passes, and re-run the checks. Put the final scores, the problems you fixed and the ones you left (with why) in the design note. A score below 2 on any heuristic that you could not fix is one of your questions to the coordinator.

## 6. Checks
Run `templates/engine/verify/ui-check.mjs` (from the engine checkout) on every screen, state and language of the prototype, with `--widths` set to `ui.viewports` (comma separated), `--detector <ui.detector> --detector-version <ui.detector_version>`, and `--ignore` from `ui.ignore` only when that list is not empty. It runs axe-core (WCAG 2.2 A and AA), the sideways-scroll check, a keyboard walk (every control reached, focus visible at each stop) and, when on, the generic-look detector. It writes the screenshots with `--shots`, so the pictures and the checks come from the same render.

- Any red is fixed before hand-back. A red you believe is wrong goes in the design note with the rule id and why, and the owner decides at the plan gate; if they accept it, it goes in `ui.ignore` and the Accepted exceptions table of `DESIGN.md`.
- Detector findings are amber: fix them or say in the design note why the brief earns them (a brand font the detector calls overused is a normal reason).
- Set up once in your container: make a scratch folder, run `npm i -D @playwright/test axe-core` in it (and `npx playwright install chromium` if no browser is there), and run `ui-check.mjs` with that folder as the working directory: it finds Playwright and axe-core from where it is run. Quote every target that carries `?lang=..&state=..`, or the shell splits the command at `&`.
- `walk-stopped` (amber) means the keyboard walk ran out of presses on a long page: re-run that screen with a higher `--max-tabs` before hand-back. The detector runs through `npx` with tracking off; if the network blocks it, the check says `did-not-run` and the step goes on without it.
- To click through a page while designing, prefer a command-line browser (Playwright's own `playwright-cli`, or `.engine/verify/verify-app.mjs browser` once the harness exists) to a browser MCP server: it puts far less of the page into your context.
