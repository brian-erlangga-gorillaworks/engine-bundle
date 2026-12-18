# North Star · Build & tests run page · mock v1

Status: **awaiting approval** (nothing here is approved yet). Synthetic data only; no network, no backend.

- Open: `index.html` (double-click; self-contained, no install).
- Proof: `node flows.test.cjs` (Playwright; 22 scenarios, real controls, console errors fail a test).
- Previews: `preview-1440.png`, `preview-390.png` (Live state).
- Prototype controls sit in a dashed box at the bottom of the page, apart from the product UI. `Reset prototype` returns to a clean first screen.
- Fixture URLs: `?state=<preflight|confirm|launching|live|handoff|done>&scenario=<name>`; add `&freeze=1` to stop the clock (steps then only move with "Next run step").

## Flow map

| # | Acceptance (Brian's words, condensed) | Steps through real controls | Fixture | Proof (test name starts with) | Gaps |
|---|---|---|---|---|---|
| 1 | Verify 9 checks before a run; pass / fail / checking; one-click fix; recheck; Start disabled until green | Checks run on load → fix each failed row → `Review scope & start` unlocks at 9 of 9 → `Re-run all checks` | `?state=preflight`, `&scenario=allgreen`, `checking`, `many` | F1 preflight: checks run…; F1 …five failures | — |
| 1a | GitHub device-code sign-in | `Sign in to GitHub` → code shown → cancel / code expires → `Get a new code` → approve → Done | `?state=preflight` | F1 preflight: checks run… | GitHub is stood in for by two buttons inside a dashed "Prototype only" box in the dialog |
| 1b | A fix fails | `Copy token from this PC` fails (source token expired) → paste a token → too-short refused, input kept → valid saves | `?state=preflight&scenario=fixfails` | F1 …fix fails | — |
| 1c | Machine unreachable (Arc stalled), stale data shown | Machine row fails, 5 machine-side rows show "Can't verify · last known 14:02", banner with data age → `Restart Arc agent` times out → `Try again` → all rechecked | `?state=preflight&scenario=unreachable` | F1 …machine unreachable | Picking a different machine is not designed (see decisions) |
| 2 | Confirm scope 66 (50 + 16), 19 parked listed with reasons, per-department limits + max 10, model/effort, spend/session, branch rules; approve → launching → live | Open parked list → steppers → effort → spend (bad values refused, typed text kept) → Back to checks and return (settings kept) → `Approve & start` → launch steps → live; settings show in live | `?state=confirm`, `?state=launching` | F2 confirm: scope…; F2 …zero is refused | — |
| 2a | Launch fails | Sync step fails on a locked working copy → `Back to settings` or `Clear the lock and try again` → live | `?state=confirm&scenario=launchfail` | F2 launch fails… | — |
| 2b | Attach to an already-running run, no relaunch | Ready check shows "A run is already going" with no Start → `Attach to this run` → live at 38 of 66 | `?state=preflight&scenario=running` | F2 attach… | — |
| 3 | In 3 seconds: moving? how far? what's blocked? needs me? | One sentence ("Moving. 38 of 66 tickets merged."), agents / last merge / finish range under it, two jump buttons (decisions, can't move), one scope bar | `?state=live` | F3 live: the 3-second answer… | — |
| 3a | Agents moving, builder → reviewer → QA handoffs | Tokens slide between Build / Review / QA / Merge by themselves; a token moving left = review sent it back | `?state=live` (clock on) and `&freeze=1` + Next run step | F3 live: the 3-second answer…; F3 live: builder→reviewer→QA… | Scripted 7-step sequence, then the simulation rests |
| 3b | Review convergence per ticket, flag non-converging; trust ladder | Findings per round as bars with numbers; verdict word (Clean / Converging / Not converging); 4 proofs per ticket; `Park it and tell me why` + Undo | `?state=live` | F3 live: builder→reviewer→QA… | Findings are counts only; no drill-down into the findings themselves |
| 3c | Merges timeline, ETA range, usage / rate-limit meter | Merges per half hour + latest merges; "20:40 to 22:30, most likely 21:20"; rate limit with the 85% mark, spend, session | `?state=live` | F3 live: the 3-second answer… (merge list), F3 auto-paused (spend…) | Meters are static between scenarios |
| 3d | Honest concurrency: "configured 10, running 3 because…" | "Agents allowed and running": one sentence plus one row per allowed agent with its job or its reason for idling; `Change limits` applies at next step | `?state=live`, `&scenario=ratelimited` | F3 rate-limited…; F3 controls… | — |
| 3e | Blocked with why (dependency / file overlap / waiting on human / CI failing) | "Can't move, and why" list with a labelled reason and what clears it; dependency clears by itself when the other ticket merges | `?state=live`, `&scenario=cifail` | F3 live: builder→reviewer→QA…; F3 CI failing… | — |
| 3f | Pause after current step, Stop (confirm), Hand off, adjust concurrency | Pause → "Pausing" → "Paused by you" → Resume; Stop → dialog → cancel / confirm; limits steppers | `?state=live`, `&scenario=paused` | F3 controls… | — |
| 3g | Rate-limited cooldown | Banner: who cools down, until when, nothing to do; optional `Lower max agents to 6`; cooldown ends (prototype control) | `?state=live&scenario=ratelimited` | F3 rate-limited… | — |
| 3h | CI failing on a PR | `Run CI again` fails again with reason → `Send back to the builder` | `?state=live&scenario=cifail` | F3 CI failing… | — |
| 3i | Ticket parked after 3 failures | `Leave it parked` + Undo, or `Retry with a note` (empty note refused) | `?state=live&scenario=parked` | F3 ticket parked… | — |
| 3j | Auto-paused: no merge in 2 h / spend cap; resume | Banner says why and what is safe → `Resume run`; spend cap: new cap (must exceed spend) → `Raise cap and resume` | `&scenario=stalled`, `&scenario=spendcap` | F3 auto-paused (no merge…); F3 auto-paused (spend cap…) | Session-limit pause not drawn (same pattern as spend cap) |
| 3k | Stale / offline / loading / empty | Offline banner with data time, Pause and Stop off, reconnect fails once then works; skeleton; "just started" and "nothing needs you" | `&scenario=offline`, `loading`, `fresh`, `quiet` | F3 machine offline…; F3 loading and empty… | — |
| 4 | Decision cards: options + recommendation, one click, undo | Pick → "You chose…" + Undo → undo → pick again → at the run's next step it is acted on, Undo goes, board and counts change | `?state=live` | F4 decisions… | Real-file checks are shown as an outcome, not a progress view on the PC |
| 5 | Hand off and done: copyable brief, shipped, parked and why | `Hand off` → brief built from the live state → `Copy brief` → `Back to the live run` (state kept) or `End run and hand off` (confirm) → final page → `Start the next run` | `?state=handoff`, `?state=done`, `?state=done&scenario=stopped` | F5 hand off…; F3 controls… (stopped) | — |
| — | Phone layout | Single column, no sideways scroll, 44 px targets | any at 390 px | Phone (390 px)… | — |

## Checks run

- `flows.test.cjs`: 22 of 22 pass, no console errors.
- `templates/engine/verify/ui-check.mjs` on 21 state URLs × 1440 and 390: **0 red** (axe WCAG 2.2 A/AA, sideways scroll, keyboard walk).
  Amber: `focus-unstable` on some long Live pages, a different control each run even with the clock frozen and animations off. Checked by hand: one global rule gives every control a 2 px white focus outline. Treated as a checker artefact, not fixed.
- Pending: the generic-look detector (`--detector`) was not run; no `ui.*` / `design.*` config exists in this repo. No second language was checked (none configured). Light mode not drawn: the page is dark-only by the brief ("deep navy").
- Chart colours: teal / lavender / amber are the owner's palette. The skill's palette validator passes them for colour-blind separation and contrast on the navy surface but flags their lightness band; every coloured mark also carries a word or number, so nothing is colour-only.

## Design decisions (proposed, not approved)

1. **One page, four stages** (Ready check → Scope & start → Live run → Hand off) with a small stepper, instead of the Notes-style long page.
2. **Live opens with a sentence, not tiles.** "Moving. 38 of 66 tickets merged." answers the first two questions; two buttons beside it answer the other two and jump there.
3. **"Needs you" lives inside the live page** (first thing after the answer on a phone, top of the right column on desktop), not on a separate tab as in the first-pass mock, so a decision never hides behind navigation.
4. **Agents as tickets on a four-station track.** Role is the token's colour and word; a move left is a repair. Replaces the first-pass "dot on a line".
5. **Concurrency is one sentence plus one row per allowed agent**, each idle one giving its reason. This is the direct answer to "settings said 9 builders, 3 ran".
6. **Convergence is numbers on bars plus a verdict word**, and a non-converging ticket offers one action (park it).
7. **Undo on a decision lasts until the run's next step**, then the card says what the run did.
8. **Stop is the only modal confirm** (and the GitHub code dialog). Everything else is inline.
9. Reused from the first-pass mock: palette, Mars header, wording of the allowance and branch rules, the trust-ladder order, the brief idea. Dropped: web fonts (host uses Inter / system), glow effects, the mock-state tabs inside the product header.

## Assumptions (need Brian's confirmation before `/ticket` relies on them)

- Reviewers are drawn from any idle agent, not counted against a department's limit separately.
- Department limits add up to 11 while max is 10; the max wins. Limits range 0–4 per department, 1–12 in total.
- Spend cap range $50–$2,000; session choices 2 / 4 / 8 / 12 h.
- Rate-limit slowdown starts at 85% of the 5-hour window.
- "Stop" halts agents immediately and never merges half-done work; "Pause" always finishes the current step.
- Auto-pause on no merge for 2 hours resumes with one click and no forced change.
- Ticket titles, PR numbers other than #3686–#3688, MAR-1093/1095/1115/1116 and the 19 parked tickets are invented sample data.
- The host sidebar is left out; the page is drawn as the content area under the Mars header.

## Self-critique (0–4 per heuristic)

| Heuristic | Score | What cost points |
|---|---|---|
| 1 Knows what is happening | 4 | — |
| 2 User's words | 3 | "Sweep clean", "runner checks" are engine terms kept from the brief |
| 3 A way out | 3 | A decision can't be reversed once the run has acted on it (by design; stated on the card) |
| 4 Consistent | 3 | Two "resume" buttons when paused (header and banner) |
| 5 Errors prevented | 3 | "Merge without the real-file checks" is one click, guarded only by Undo |
| 6 Recognise, don't recall | 4 | — |
| 7 Fast for frequent users | 3 | No keyboard shortcuts; no "answer all with recommended" |
| 8 Only what matters | 3 | Live page is long on desktop (about 4 screens); three open decision cards are tall |
| 9 Errors help recovery | 4 | — |
| 10 Help where needed | 3 | Trust-ladder terms have no inline explanation |

Fixed after looking at the screenshots: the desktop Live columns left a large gap under Agents (now two independent columns); steppers stretched full width; the Start summary ignored a newly typed spend cap.
