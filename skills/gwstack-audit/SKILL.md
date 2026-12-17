---
name: gwstack-audit
description: "gwstack audit mode: drive every golden check and every screen of the app, run the full UI/UX audit, and hand back one list of bugs and polish findings, without fixing anything. Use when the owner says audit, or as the first and last step of polish."
user-invocable: false
---

# Audit (find everything, fix nothing)

One QA agent (the `qa` model), or up to `swarm.max_agents` QA agents splitting the screens between them. Nothing is changed in the product. **Done means** the report exists, every screen below has been driven and screenshotted, and every finding has a screenshot and a severity.

## 1. Reality check
Every entry in `.engine/golden/golden.yaml` driven through the real app (`skills/gwstack-qa` section Golden acceptance). A golden check that stops anywhere is a blocking finding.

## 2. The UI/UX audit
List every screen from the app's routes and navigation, then drive each through `.engine/verify/` (Playwright) in every combination of:
- **States**: empty, loading, normal, long content and many rows, error, permission denied, and a second click or double submit.
- **Viewports**: the repo's own, else 1440, 1024 and 390 wide.
- **Languages** the app ships (for example English and French), and the themes it ships.

On each one, take a full-page screenshot and check:
1. **Visual**: stray bars or empty bands, overlap, clipped or truncated text (longer languages especially), misalignment, broken images, placeholder or debug text, "not available" on the happy path, sideways scroll.
2. **Design system**: the repo's tokens, spacing, type scale and components (from `project.md` or the design system it names), not one-off styles; the same thing looks and behaves the same on every screen.
3. **Accessibility**: `ui-check.mjs` (contrast, labels, roles), keyboard only (every action reachable, focus visible and in order, Escape closes), screen reader names on icons and inputs.
4. **Interaction**: hover, focus and disabled states; feedback within a second for every action; errors that say what to do; confirm or undo on anything destructive; no dead ends.
5. **Copy**: every string translated, consistent words for the same thing, no internal jargon on screen.

## 3. The report
Write `.engine/audit/<yyyy-mm-dd>/report.md` with the screenshots beside it (synthetic data only; real golden files are named, never shown). One line per finding: `<screen> / <state> / <viewport> / <language>: <what is wrong>`, a severity (**blocking**: broken, inaccessible, or a golden check fails; **polish**: works but looks or reads wrong), the department that owns it, and the screenshot. Where it can be asserted, write the failing Playwright step too.

With a Linear project, add one issue `UI audit <date>` under the current milestone, with one sub-issue per blocking finding (label `bug` and its department) and the polish findings as a checklist in its description.

Reply to the owner in three lines: how many screens and states were driven, how many blocking and polish findings, and the report link. Record yourself as `qa` with `--note "audit"` (`ENGINE.md` section 1).
