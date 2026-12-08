# Design contract

Greenfield only (`codebase.mode: greenfield`, or the folders in `codebase.greenfield_paths`). Written by ticket 0, changed only by a contract ticket (`Architect: yes`, human lane). Rules: `skills/codebase-mode` in the engine repo. Every verifier and the auditor read this file.

## Layout
<!-- Where each kind of thing lives, the finished example of each, and the generator or template to copy. -->

| Kind | Lives in | Example | Make a new one with |
|---|---|---|---|
| <!-- feature --> | <!-- src/features/<name>/ --> | <!-- src/features/example/ --> | <!-- npm run new:feature <name> --> |

## Registration points
<!-- The only places a feature plugs into shared roots. A feature adds a line here; it never branches shared code. -->

| Root | File | What a feature adds |
|---|---|---|

## Forbidden dependencies
<!-- One row per rule. A rule with no check is listed under "Wishes" until a check exists. -->

| Rule | Check (file or command) | Proved by planted import on |
|---|---|---|

Wishes (no check yet):

## Writers
<!-- Every durable value (stored, cached or sent to another system) and the one module that writes it. -->

| Value | Writer | Read through |
|---|---|---|

## Exceptions
<!-- Narrow and explicit. Each one is reviewed as an architecture change and carries the owner's yes. -->

| Rule | Files (exact) | Why | Owner's yes (date) | Kept from spreading by |
|---|---|---|---|---|
