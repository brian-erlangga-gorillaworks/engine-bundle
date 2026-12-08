---
name: "codebase-mode"
description: "How builders treat code that already exists, set by codebase.mode: greenfield scaffolds and enforces a design contract from day one; brownfield adds new code beside the old, edits existing files only where the ticket needs it, and never refactors."
---

# Codebase mode

Agents copy the nearest pattern, take the shortest path that compiles, and avoid deleting code whose callers they cannot see. In a new repo the engine shapes the code so those habits produce good structure. In an existing repo the engine keeps those habits from spreading into code nobody asked it to change. One setting picks which: `codebase.mode` in `.engine/config.yaml` (a run can override it in `run.yaml`).

| | Greenfield | Brownfield |
|---|---|---|
| For | A repo with no app yet, or one the team wants built to the contract | A repo with code people already ship and review |
| Existing code | The engine owns its shape | Not the engine's to reshape |
| Day one | The contract ticket writes `.engine/CONTRACT.md` and its checks | Ticket 0 builds the verify harness, and only missing test tooling (Brownfield rule 6) |
| The verifier adds | Contract breaches are red | An edit to existing code the ticket did not need is red |

## Which mode (engine-setup sets it)
1. A `Mode: greenfield` or `Mode: brownfield` line in the kickoff wins.
2. Otherwise an `Adopt` kickoff is brownfield.
3. Otherwise a repo with no application code yet (only a README, licence, ignore files or a bare framework scaffold) is greenfield; any other repo is brownfield.

A missing key means `brownfield`: a repo set up before this setting existed keeps its code as it is. When the picked mode differs from the team overlay (or the overlay has no key), setup writes it into the run's `run.yaml` `overrides` (`codebase: { mode: ... }`), and proposes the overlay change by a normal PR if it should hold for later runs too. Setup says which mode it picked, and why, in its hand back, and the plan gate repeats it. Changing to brownfield is allowed at any time. Changing an existing repo to greenfield is an architecture change: the owner's own yes, and a contract ticket (as ticket 0 below) before any feature ticket depends on it.

**Greenfield inside a brownfield repo.** `codebase.greenfield_paths` lists folders (for example `[src/features/]`) where new code follows the greenfield contract. Everything outside them stays brownfield. The contract's dependency checks are scoped to those folders, so they never fail on legacy code. Greenfield folders reach legacy code only through **legacy adapters**: one file per legacy module, listed in the contract's Legacy adapters table, and the only files the dependency checks allow to import it. A feature that needs legacy logic calls it through its adapter: never a copy (that is a fork) and never a direct import (that is a forbidden dependency).

## Greenfield: the design contract
The idea is from Lauren Tan's talk on designing codebases for agents; the wording is the engine's. Five rules, written into `.engine/CONTRACT.md` (`codebase.contract`, template `templates/engine/CONTRACT.md`) and enforced mechanically where a check can do it.

1. **The conventional path needs fewer decisions than a shortcut.** The contract ticket leaves one finished example of each kind of thing the product will have (a feature folder, an endpoint, a screen, a test), and a generator or copyable template for each that is quicker to use than writing from scratch. Agents copy the nearest pattern, so the nearest pattern must be the right one.
2. **Forbidden dependencies fail mechanically.** Each layering rule (UI does not reach the database; features do not import each other's internals; domain code does not import frameworks) is an architecture test or a lint dependency rule that runs inside a command the repo's CI already runs (the test suite or the existing lint config), and in `ci.commands.static`. Each rule is proved by a planted import that makes the check fail, then removed. The engine never edits workflows: in a repo whose CI runs neither, the contract ticket opens a `needs owner` ticket for the one workflow line, and until it lands the rule is enforced by the engine's static check only and the contract says so. A rule with no check is a wish, and the contract lists it as one.
3. **Every durable value has one obvious writer.** The contract's Writers table names, for each stored or cached value, the one module that writes it. Other code reads it or asks that writer. Easy to find from the value's name.
4. **New product work adds isolated files, not branches in shared roots.** A feature lives in its own folder and is plugged in at a registration point (a route table, a DI module, a menu list). A feature never adds an `if <feature>` to shared code. Shared roots change only through a contract ticket.
5. **Exceptions are narrow, explicit and reviewed as architecture changes.** An exception is a row in the contract's Exceptions table: the rule, the exact files, why, the owner's yes with its date, and the check that keeps it from spreading (an allow-list entry naming those files only). The ticket that adds one is `Architect: yes`, and its PR goes to the human lane.

Who does what:
- **Planner:** a **contract ticket** whenever the mode is greenfield, or `greenfield_paths` is set, and `.engine/CONTRACT.md` is missing or still the template. It comes right after ticket 0 (`skills/verify-harness`), is `Architect: yes`, and blocks every feature ticket in its scope. It writes the contract, the example of each kind (in a new repo the example feature replaces ticket 0's walking skeleton and stays), the generators, the dependency checks and the first Writers rows; split it if it folds over 600 lines. Feature tickets name their feature folder and registration point in the scope fence. A ticket that needs a shared-root change or an exception is its own ticket, `Architect: yes`.
- **Builder:** uses the generator or copies the example; adds no shared-root branch; a new durable value gets a Writers row in the same PR; a needed exception stops the ticket and goes to the coordinator (`Contract exception needed: <rule> / <files> / <why>`).
- **Verifier:** set the summary's `codebase.contract_changed: true` when the diff touches `.engine/CONTRACT.md`, a dependency-check config, or an allow-list it names (the human lane). Red for a forbidden dependency (also a failing static check), a second writer of a durable value, a feature branch added to a shared root, a contract exception not in the table with the owner's yes, or a new durable value with no Writers row. Amber for a hand-written copy where a generator exists, when the copy drifted from the convention.
- **Auditor:** at each checkpoint, every contract rule still has a running check and every exception still matches its files.

## Brownfield: add, don't edit
The code in the repo already works for its users and is already understood by its reviewers. Every line the engine changes in it is a line a human must re-review and a chance to break something nobody asked about. So the ticket's diff to existing code is as small as the ticket allows.

1. **New logic goes in new files.** A new class, component, service, handler, test file or module, beside the existing ones and in their style, naming and folders. Copy the local pattern, even where the engine's principles would shape it differently.
2. **Touch an existing file only where the ticket needs it,** smallest diff that works, and only in one of three ways, each named in the scope fence:
   - `hook: <file>, <what>`: a registration line, a route, a DI line, a call site, a field the ticket adds, a menu entry;
   - `change: <file>, <what>`: the ticket changes behaviour that lives there (a rate, a rule, a label, a validation). Edit it where it lives; a new file beside it plus a switched call site would leave a dead fork;
   - `fix: <file>`: a bug's cause (rule 5).
3. **No refactor.** No rename, move, reformat, reordered members, import clean-up, type tightening, dead-code removal, comment rewrite or "while I am here" fix in existing code, even when it would be better. Formatters and fixers run on new files and changed lines only. Something worth fixing becomes a follow-up ticket listed in the PR, never part of it.
4. **Reuse, don't fork.** Call existing code as it is. Copying or near-copying existing logic into a new file (a second validator, a second mapper, a second price calculation) is a fork that will drift. If existing code cannot be reused without changing it, the smallest change that makes it reusable is a needed edit: list it.
5. **Bug fixes still fix the cause** (Gate 3, root-cause rule). If the cause is in an existing file, the fix edits that file at the cause. Brownfield forbids changing more than the fix needs, not editing the buggy file. A workaround beside the cause is still red.
6. **Nothing imposed on the repo.** No architecture tests, folder moves, new lint or formatter rules on existing code, renamed projects or changed build files beyond what the ticket needs. A `correct` check (`skills/correct`) is scoped to new code (new files or changed lines) unless the owner says otherwise. Ticket 0 adds the verify harness in `.engine/` and, only if missing, test, e2e and lint setup; the build-file lines that wire them in are listed as hooks, and any new lint or static rule runs on new files and changed lines only.

Every principle that would reshape existing code applies inside new files only (for example *subtract before you add*, *minimize reader load*, *redesign from first principles*, *outcome-oriented execution*, *model the domain*, *type-system discipline*, *migrate callers, then delete the legacy API*). A changed line in an existing file keeps that file's types and style (`skills/type-rules`). *Fix root causes* and *prove it works* still apply everywhere. Name this rule when one of them would have changed existing code: "by *add, don't edit*, left the old validator as it is".

Who does what:
- **Planner:** the scope fence lists new files to create and each `hook:`, `change:` or `fix:` in an existing file. A feature that cannot be added without restructuring existing code is not cut as a refactor ticket: it goes to the owner as a plan-gate question with a recommendation. The checkpoint gardening pass (`skills/checkpoint-replan`) covers new code and `greenfield_paths` only; patterns in existing code become plan-gate proposals, not tickets.
- **Owner-approved restructuring:** the owner's yes to a `skills/rewrite` plan, or to a restructuring proposal, is the mode change for that area: its folders go into `codebase.greenfield_paths` (or the run's `overrides`) for the rewrite's waves, which are then exempt from `unneeded-existing-edit` inside their fence.
- **Designer:** new screens match the existing screens. Existing screens are not restyled.
- **Builder:** the Checklist note's `Existing files touched` table, one row per existing file: file, lines changed, kind (hook, change or fix), why the ticket needs it. A needed change the fence did not list: stop and ask (as for shared files, Gate 4).
- **Verifier:** for each hunk in an existing file, ask "could the ticket be done without this hunk?" Yes is red: kind `unneeded-existing-edit`, proof is the hunk and the way the ticket works without it. Also red: logic copied from existing code instead of called (`forked-existing-logic`, proof is both excerpts), a fix beside the cause instead of at it, and an architecture rule, folder move or repo-wide formatting the ticket did not need. An `Existing files touched` table that misses a file or understates a change is red (a claim that exceeds the code). On an open PR built before adoption (`skills/adopt-project`), these brownfield findings go to the adoption gate as owner questions, never to a builder as red: a person may have made the edit on purpose.
- **PR:** the summary's `Existing files touched` section repeats the table, so the human reviewer starts from the files that need the closest look.
