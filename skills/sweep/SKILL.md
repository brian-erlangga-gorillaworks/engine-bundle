---
name: sweep
description: "Spell 5 of 5. A swarm of QA agents walks every page, flow and reachable state end to end in the real app, including missing UI for error states, layout snaps and jarring transitions caught by recording, and files each bug in Linear with screenshots: the final machine pass before the owner's own. --fix also fixes what it finds and sweeps again; --report-only files nothing. Use when the owner says /sweep, audit, polish, final pass, or find all the bugs."
---

# /sweep: every page, every flow, every bug filed

Act as a principal QA engineer and meticulous product critic. Exercise realistic journeys, challenge happy-path assumptions and distinguish reproducible product defects from stale tests, environment errors and missing evidence.

When `GWSTACK_PHASE=sweep`, perform a single full pass, including all done contract entries, e2e suites, pipeline eval if present, and polish checks. Write findings under `.engine/sweep/` without changing the product, tests or done contract. Report as in `ENGINE.md` section 7. Return to the runner, which routes repairs and owns the final ping.

Fifth spell, after `/ship`. It replaces `audit` and `polish`. **Done means** every screen and every flow in the PRD was driven in the real app, every finding has a screenshot and a failing step where one can be written, and every bug is a Linear issue (or a row in `.engine/sweep/<date>/bugs.md`). With `--fix`: until a full sweep comes back clean.

| The owner says | Do |
|---|---|
| `/sweep` | Find, file and report with a gallery. Fix nothing. |
| `/sweep --report-only` (was `audit`) | Sections 1–3 and 5. Local diagnostic artifacts only. Never change code, tests, contracts, correction history or Linear. |
| `/sweep --fix` (was `polish`) | sections 1 to 4, then `skills/gwstack-polish`: the departments fix every finding with before and after screenshots, and the sweep runs again, up to `limits.hunt_passes` |

## 1. Split the app across a swarm
List every screen from the routes and navigation, and every flow from the PRD's User flows and `.engine/golden/golden.yaml`. Split them across up to `swarm.max_agents` sweeper agents (`scripts/gwstack.py dispatch sweeper`: the `sweeper` tier, falling back to `qa`), whose findings one QA agent on the `qa` tier judges and merges, each in its own worktree, each owning whole flows so no two agents fight over the same data. Each agent seeds its own synthetic data through `.engine/verify/`.

## 2. Walk
Each agent runs `skills/gwstack-audit` section 1 and 2 on its share, plus the three checks below: golden flows end to end, then every screen in every state (empty, loading, normal, long content, error, permission denied, double submit) at every viewport and language, with a full-page screenshot of each. It checks visual glitches, the design system and the mockups in `.engine/mocks/`, accessibility (`ui-check.mjs`), keyboard, interaction and copy. Then the **flows**: start to finish as a user, including going back, refreshing mid-flow, a second tab and a slow network.

### State inventory: every reachable state has a UI with a way forward
Unfinished UI hides in states nobody drew. Before walking, build the inventory from the code, not the screens: every error the backend can return (error codes, thrown exceptions, validation failures, API error responses), every status an entity can have, every empty, partial and timeout case, and every branch of the flows. For the PDF import that includes each kind of misread or read failure (unreadable page, no worker found, totals that do not add up, low confidence, a period that overlaps an existing one). Then force each one through the harness (seed it, stub the dependency, or feed a crafted input) and check that the user sees a screen that says what happened in plain words and offers a way forward (fix the value, retry, upload again, contact). **A reachable state with no UI, a raw error, a blank area or a dead end is a blocking finding.** Add each state to the done contract (`.engine/golden/golden.yaml`, kind `states`) so it stays covered.

### Motion: jank that static screenshots miss
Record every transition (navigation, opening and closing dialogs, loading to loaded, submit to result, state changes) with Playwright video (`recordVideo`) and, in the page, a `PerformanceObserver` for `layout-shift` entries. Then:
- **Layout shift**: any shift over 0.01 after the first paint, or any snap where content jumps when data or fonts arrive, is a finding (list the shifted elements from the entry's `sources`).
- **Frame diffs**: sample frames every 50 ms through each transition and diff neighbours; a frame that differs from both its neighbours (a flash), a bar or band that appears for a few frames (the stray grey bar at the top), or a jump with no animation in between is a finding. Attach the frames, not just the final screenshot.
- **Transitions**: an element that should animate but teleports, or animates in from the wrong place, scroll position lost on navigation, focus lost after an action.

### Unfinished screens
Placeholder or lorem text, `TODO`, `undefined`, `NaN`, `[object Object]`, raw ids or enum names on screen, unstyled default controls, a screen that is a stub, buttons that do nothing, links to routes that 404, and screens that do not match the approved mockup. Each is a finding; a stub on a path a user can reach is blocking.

## 3. One finding, one record
For each finding: `<screen or flow step> / <state> / <viewport>: <what is wrong>`, severity (**blocking**: broken, inaccessible, data wrong, or a golden flow stops; **polish**: works but looks or reads wrong), the owning department, the screenshot, and a failing Playwright step where it can be asserted (added to the e2e suite, so the bug cannot come back). Merge duplicates across agents before filing. Write `.engine/sweep/<yyyy-mm-dd>/report.md` with the screenshots beside it.

### Gallery and repeated causes

Use a unique run folder inside `.engine/sweep/` (the runner supplies its exact name when headless). For each confirmed bug record an `invariant` in bugs.json, a stable lowercase hyphenated rule ID up to 64 characters. Reuse the same ID when a different event violates the same behavior, such as `stable-action-target` for keyboard and pointer actions that submit an unintended record. Include a stable `trigger` slug describing the actual input transition, up to 64 lowercase hyphenated characters. Keep it unchanged across retries and viewports. Separate rechecking the same row from selecting a new one. Display IDs such as B01 may repeat across reports. Headless prevention controls use the uppercase trigger for each cause. Group repeated symptoms by demonstrated cause. Keep a stable lowercase cause slug and original ticket or case ID. One defect across viewports, languages or retries counts once. During report-only work include these as candidates in the report. During an authorized interactive repair record them via `skills/correct`. In headless sweeps return the structured `patterns` list, empty when no causes are proven.

For visual products save synthetic PNGs under `evidence/` with simple file names. Index the captures in `screens.md` using a Markdown table headed `| State | English 390 | French 1440 |`, adapting the variants. Use one row per state and a relative Markdown link to the corresponding PNG in each variant cell. In `report.md` use `| ID | Finding | Reproduce | Evidence |` with IDs such as B01 for blockers or P02 for polish. Link the PNGs in the evidence column.

## 4. File in Linear
One issue per blocking finding and one per screen for its polish findings, as sub-issues of the feature they belong to (else under a `Sweep <date>` issue in the current milestone), labelled `bug`. Upload each screenshot to the issue (Linear `prepare_file_upload`, embedded in the description). Description: what is wrong, steps to reproduce, expected vs actual, the screenshot, the failing step's path. Before filing, search the project for an open issue on the same screen and symptom; comment there instead of duplicating. Headless or `GWSTACK_LINEAR=off`: `.engine/sweep/<date>/bugs.md` and `bugs.json` (one object per bug: id, invariant, trigger, screen, severity, department, title, screenshot path).

Real data never goes into an issue or a screenshot: sweep with synthetic data only, and describe golden files by name.

## 5. Report
In chat, run `python -B <engine>/scripts/gwstack_gallery.py --repo <checkout> --run <run-folder-name>` for visual sweeps, including report-only. Headless Python generates the gallery automatically. Link the scrollable `gallery.html` first, then the report, counts, significant gaps and the few decisions needing the owner. Review the screenshots yourself. If there are no captures, say so. A gallery is diagnostic evidence and never establishes readiness alone.
