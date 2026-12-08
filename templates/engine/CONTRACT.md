# Design contract

Greenfield only (`codebase.mode: greenfield`, or the folders in `codebase.greenfield_paths`). Written by the contract ticket (right after ticket 0). Rule sections (Layout kinds, Shared roots, Registration points, Legacy adapters, Forbidden dependencies, Exceptions) change only through a contract ticket (`Architect: yes`, human lane). Any feature ticket may append Writers rows, and Layout rows of an existing kind; removing a file from the Legacy baseline is also ordinary work. Rules: `skills/codebase-mode` in the engine repo. Every verifier and the auditor read this file.

## Layout
<!-- Where each kind of thing lives, the finished example of each, and the generator or template to copy. -->

| Kind | Lives in | Example | Make a new one with |
|---|---|---|---|
| <!-- feature --> | <!-- src/features/<name>/ --> | <!-- src/features/example/ --> | <!-- npm run new:feature <name> --> |

## Shared roots
<!-- Files every feature depends on. A feature never branches on itself in one; bug fixes at their cause are ordinary work. -->

| File | What it holds |
|---|---|

## Registration points
<!-- The only places a feature plugs into shared roots. A feature adds a line here; it never branches shared code. -->

| Root | File | What a feature adds |
|---|---|---|

## Legacy adapters
<!-- Greenfield folders inside a brownfield repo only: the one file per legacy module that new code may import it through. The dependency checks allow exactly these files. -->

| Legacy module | Adapter file | What it exposes |
|---|---|---|

## Forbidden dependencies
<!-- One row per rule. A rule with no check is listed under "Wishes" until a check exists. -->

| Rule | Check (file or command) | Runs in CI as | Proved by planted import on |
|---|---|---|---|

Wishes (no check yet):

## Writers
<!-- Every durable value (stored, cached or sent to another system) and the one module that writes it. -->

| Value | Writer | Read through |
|---|---|---|

## Exceptions
<!-- Narrow and explicit. Each one is reviewed as an architecture change and carries the owner's yes. -->

| Rule | Files (exact) | Why | Owner's yes (date) | Kept from spreading by |
|---|---|---|---|---|
| <!-- Legacy baseline (greenfield over existing code only) --> | <!-- allow-list file --> | <!-- code that predates the contract; only shrinks --> | | <!-- the check fails on any file added to the list --> |
