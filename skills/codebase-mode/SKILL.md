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
| Day one | Ticket 0 writes `.engine/CONTRACT.md` and its checks | Ticket 0 builds the verify harness only, in new files |
| The verifier adds | Contract breaches are red | An edit to existing code the ticket did not need is red |

## Which mode (engine-setup sets it)
1. A `Mode: greenfield` or `Mode: brownfield` line in the kickoff wins.
2. Otherwise an `Adopt` kickoff is brownfield.
3. Otherwise a repo with no application code yet (only a README, licence, ignore files or a bare framework scaffold) is greenfield; any other repo is brownfield.

A missing key means `brownfield`: a repo set up before this setting existed keeps its code as it is. Setup says which mode it picked, and why, in its hand back, and the plan gate repeats it. Changing to brownfield is allowed at any time. Changing an existing repo to greenfield is an architecture change: the owner's own yes, and a contract ticket (as ticket 0 below) before any feature ticket depends on it.

**Greenfield inside a brownfield repo.** `codebase.greenfield_paths` lists folders (for example `[src/features/]`) where new code follows the greenfield contract. Everything outside them stays brownfield. The contract's dependency checks are scoped to those folders, so they never fail on legacy code.

## Greenfield: the design contract
The idea is from Lauren Tan's talk on designing codebases for agents; the wording is the engine's. Five rules, written into `.engine/CONTRACT.md` (`codebase.contract`, template `templates/engine/CONTRACT.md`) and enforced mechanically where a check can do it.

1. **The conventional path needs fewer decisions than a shortcut.** Ticket 0 leaves one finished example of each kind of thing the product will have (a feature folder, an endpoint, a screen, a test), and a generator or copyable template for each that is quicker to use than writing from scratch. Agents copy the nearest pattern, so the nearest pattern must be the right one.
2. **Forbidden dependencies fail mechanically.** Each layering rule (UI does not reach the database; features do not import each other's internals; domain code does not import frameworks) is an architecture test or a lint dependency rule in `ci.commands.static`, set up in ticket 0. Each rule is proved by a planted import that makes the check fail, then removed. A rule with no check is a wish, and the contract lists it as one.
3. **Every durable value has one obvious writer.** The contract's Writers table names, for each stored or cached value, the one module that writes it. Other code reads it or asks that writer. Easy to find from the value's name.
4. **New product work adds isolated files, not branches in shared roots.** A feature lives in its own folder and is plugged in at a registration point (a route table, a DI module, a menu list). A feature never adds an `if <feature>` to shared code. Shared roots change only through a contract ticket.
5. **Exceptions are narrow, explicit and reviewed as architecture changes.** An exception is a row in the contract's Exceptions table: the rule, the exact files, why, the owner's yes with its date, and the check that keeps it from spreading (an allow-list entry naming those files only). The ticket that adds one is `Architect: yes`, and its PR goes to the human lane.

Who does what:
- **Planner:** ticket 0 (beside the harness, `skills/verify-harness`) writes the contract, the example feature, the generators and the dependency checks. Feature tickets name their feature folder and registration point in the scope fence. A ticket that needs a shared-root change or an exception is its own ticket, `Architect: yes`.
- **Builder:** uses the generator or copies the example; adds no shared-root branch; a new durable value gets a Writers row in the same PR; a needed exception stops the ticket and goes to the coordinator (`Contract exception needed: <rule> / <files> / <why>`).
- **Verifier:** red for a forbidden dependency (also a failing static check), a second writer of a durable value, a feature branch added to a shared root, a contract exception not in the table with the owner's yes, or a new durable value with no Writers row. Amber for a hand-written copy where a generator exists, when the copy drifted from the convention.
- **Auditor:** at each checkpoint, every contract rule still has a running check and every exception still matches its files.

## Brownfield: add, don't edit
The code in the repo already works for its users and is already understood by its reviewers. Every line the engine changes in it is a line a human must re-review and a chance to break something nobody asked about. So the ticket's diff to existing code is as small as the ticket allows.

1. **New logic goes in new files.** A new class, component, service, handler, test file or module, beside the existing ones and in their style, naming and folders. Copy the local pattern, even where the engine's principles would shape it differently.
2. **Touch an existing file only where the ticket needs a hook:** a registration line, a route, a DI line, a call site, a field the ticket adds, a menu entry. Smallest diff that works. Each touched existing file is in the scope fence as `hook: <file>, <what>`.
3. **No refactor.** No rename, move, reformat, reordered members, import clean-up, type tightening, dead-code removal, comment rewrite or "while I am here" fix in existing code, even when it would be better. Formatters and fixers run on new files and changed lines only. Something worth fixing becomes a follow-up ticket listed in the PR, never part of it.
4. **Reuse, don't fork.** Call existing code as it is. Copying or near-copying existing logic into a new file (a second validator, a second mapper, a second pay calculation) is a fork that will drift. If existing code cannot be reused without changing it, the smallest change that makes it reusable is a needed edit: list it.
5. **Bug fixes still fix the cause** (Gate 3, root-cause rule). If the cause is in an existing file, the fix edits that file at the cause. Brownfield forbids changing more than the fix needs, not editing the buggy file. A workaround beside the cause is still red.
6. **Nothing imposed on the repo.** No architecture tests, folder moves, new lint or formatter rules on existing code, renamed projects or changed build files beyond what the ticket needs. A `correct` check (`skills/correct`) is scoped to new code (new files or changed lines) unless the owner says otherwise. Ticket 0 adds the verify harness in `.engine/` and, only if missing, test and e2e setup as new files.

Principles that shape existing code (*subtract before you add*, *minimize reader load*, *redesign from first principles*, *outcome-oriented execution*, *migrate callers, then delete the legacy API*) apply inside new files only. Name this rule when one of them would have changed existing code: "by *add, don't edit*, left the old validator as it is".

Who does what:
- **Planner:** the scope fence lists new files to create and each hook into an existing file. A feature that cannot be added without restructuring existing code is not cut as a refactor ticket: it goes to the owner as a plan-gate question with a recommendation.
- **Designer:** new screens match the existing screens. Existing screens are not restyled.
- **Builder:** the Checklist note's `Existing files touched` table, one row per existing file: file, lines changed, the hook or fix it is, why the ticket needs it. A needed change the fence did not list: stop and ask (as for shared files, Gate 4).
- **Verifier:** for each hunk in an existing file, ask "could the ticket be done without this hunk?" Yes is red: kind `unneeded-existing-edit`, proof is the hunk and the way the ticket works without it. Also red: logic copied from existing code instead of called (`forked-existing-logic`, proof is both excerpts), a fix beside the cause instead of at it, and an architecture rule, folder move or repo-wide formatting the ticket did not need. An `Existing files touched` table that misses a file or understates a change is red (a claim that exceeds the code).
- **PR:** the summary's `Existing files touched` section repeats the table, so the human reviewer starts from the files that need the closest look.
