---
name: "project-profiles"
description: "Per-project-type profiles for the build engine: web or SaaS app, AI or data pipeline, Roblox game, Unity game, mobile app, CLI or library, and a fallback for anything else. Gives stack defaults, test and eval approach, CI, specialist agents, owner-hands steps and release path. Use when planning a project or setting up its agents."
---

# Project profiles

The bootstrap thread (`skills/engine-setup`) picks the profile (or a mix) and records it as `product.profile` in `.engine/config.yaml`. The repo's own conventions and the owner's stated stack always override a default here. A profile fills in: stack, tests, CI, evals, specialist agents, owner-hands steps, release path, traps.

## Fallback for any other type
Answer these five questions yourself from the brief (ask the owner only for gaps, in one batched question) and write the answers into `.engine/RULES.md` under `Profile`: (1) what is the unit of "done" a user can see? (2) how is it built and tested automatically? (3) what cannot be automated and needs the owner's hands? (4) how does it reach users, and who controls that? (5) what is the worst silent failure? Then use the closest profile below as the pattern.

## Web or SaaS app
- **Stack:** follow the repo. Defaults when new: a typed backend, React and TypeScript front end, a managed cloud, infrastructure as code.
- **Tests:** unit and integration tests per ticket; parity tests proving flag-off behaviour is unchanged for every other path; permission tests (each role, wrong tenant must fail); Playwright checks at each `ui.viewports` width, every language, keyboard only.
- **CI:** build, lint, test, migration check against a restore or clone, on the runners the team chose.
- **Specialists:** ui-checker (browser), migration-guard, security-reviewer, a QA agent.
- **Design:** `design-step` before any screen. Feature flag per feature, off by default.
- **Owner hands (planned as `needs owner` tickets):** cloud and billing accounts, domain and DNS, auth provider and payment provider accounts, legal pages and terms, backups and retention, deploys, flag turn-on, production config and secrets, store-of-record decisions. The flag and parity rules apply when there is an existing product; a greenfield app uses a release flag only if the owner wants a staged launch.
- **Release:** staging then pilot tenant behind the flag then wider (`release-readiness`, `production-cutover`).
- **Traps:** shared code edited without a fence; money, tax or personal data in logs, URLs or fixtures; schema change ordered after code.

## AI or data pipeline (LLM extraction, parsing, classification)
- **Stack:** Python or TypeScript; a thin service around the model or reader with a typed contract; blob storage for large answers; a queue or direct call decided once.
- **The defining test:** fully correct with no silent errors. A result marked ready but wrong is a failure; "held for a person" is acceptable. This outranks hands-off rate.
- **Evals:** a fixed golden set with answer keys, named by code, real data never in the cloud containers; real-set runs are `needs owner` tickets (`eval-regression-runner`). Free checks first, then paid runs within the cap. Pin the baseline; every change to the model, prompt, parser or rules is scored before and after; a new pin or load needs the eval to pass.
- **Controls:** treat document text as data, never instructions; parse answers strictly; stop for a person on anything unclear; mask sensitive values and record approvals for any data sent to a model or third party; cost per unit tracked; prompt caching where a fixed start of 512+ tokens repeats; model split by task difficulty.
- **Specialists:** data-eval (runs the golden set), prompt reviewer, privacy reviewer.
- **Owner hands:** real-file runs, API keys set by them (never pasted into chat), approvals of data flows, paid-run yeses over the threshold.
- **Release:** shadow mode (read, do not write) then held-for-review mode then automatic for proven layouts.
- **Traps:** a lenient test double hiding a real dependency's behaviour; values in a different unit or currency treated as the main one; a fix that drops data without a flag.

## Roblox game (Luau)
- **Stack:** Luau, Rojo for syncing the repo to Studio (`default.project.json`), Wally for packages, Selene for lint, StyLua for format, a README of the place and universe ids. Source lives in the repo; the `.rbxl` place file is a build output (gitignored), never the source of truth.
- **Tests:** unit tests with TestEZ or Jest-Lua, default to Lune (runs on any machine and in cloud sandboxes) with game logic kept in pure modules that need no Roblox services; use `run-in-roblox` only on a machine with Studio installed (the owner's PC or a self-hosted Windows or Mac runner), never assume it in a Linux cloud session; server-authority tests for every RemoteEvent and RemoteFunction (validate type, range, rate and ownership; never trust the client).
- **CI:** Rojo build, Selene, StyLua check, headless tests; on the runners the team chose.
- **Specialists:** exploit reviewer (client trust, remotes, data), economy reviewer (currency sinks and sources, dupes), performance checker (Microprofiler, memory, part and script counts, mobile-class devices), a data-migration guard for DataStore schema (version every saved shape; never break existing player saves; write a migration and a rollback; test on a copy universe).
- **Also plan:** art, audio and asset licensing, and for players under 13 or teens, data and chat rules in `security-privacy-review`.
- **Owner hands:** Studio playtests (solo, multi-client, mobile emulator and a real phone), anything needing the Creator Hub, group and payments setup, moderation and age or content ratings, API keys for Open Cloud (set by the owner, never in chat or repo), the publish.
- **Design:** `design-step` for UI and core loops: a clickable mock or short playable prototype and a one-page loop description (what the player does in the first 60 seconds, what pulls them back).
- **Studio-only content** (maps, terrain, models, UI layouts): needs owner. Author in Studio, export to the repo as `.rbxm` or `.rbxmx` (one file per ticket, one place), or generate from code where possible; never commit the whole `.rbxl`.
- **Needs-owner tickets to plan up front:** create the universe and test place; create the Open Cloud API key and set it as an environment variable; Studio solo and multi-client playtest of each milestone; phone playtest; set age and content ratings and payments; the soft-launch audience and its stop thresholds (crash or error rate, DataStore failures, day-1 return); each publish; rollback by publishing the previous place version.
- **Release:** a separate test universe or place for staging; publish via Open Cloud (Place Publishing) with the owner's yes per publish, version noted; soft launch to a small audience or private server; watch analytics, error logs and DataStore error rate; rollback is publishing the previous place version.
- **Traps:** saves corrupted by a schema change; developer product handlers granting twice; client-side checks only; large unanchored part counts; yielding in loops that throttle; secrets or cookies in the repo.

## Unity or other engine game
- **Stack:** the engine's project layout, version-controlled `.meta` files, Git LFS for large assets, a pinned engine version.
- **Tests:** edit-mode and play-mode tests with the engine's test framework; GameCI or the engine's CLI in CI; deterministic logic separated from scene code.
- **Owner hands:** playtests on target devices, platform store accounts, signing keys, builds uploaded to the store with the owner's yes.
- **Release:** internal track, then closed test, then store review, then staged rollout.
- **Specialists:** build engineer, performance checker (frame time, memory, load times on the lowest target device), asset-pipeline guard.

## Mobile app
- **Stack:** React Native with Expo, or native Swift and Kotlin, per the repo or the owner.
- **Tests:** unit, component and a small set of end-to-end flows on a device farm or emulators; accessibility (screen reader, text size); offline and bad-network behaviour.
- **Owner hands:** store accounts, signing certificates and keys, privacy labels, submission to review.
- **Release:** internal testers (TestFlight, internal track), staged rollout; remote kill switch or flag for risky features.

## CLI tool or library
- **Stack:** the language's standard packaging; semantic versioning; a changelog.
- **Tests:** unit and integration tests, a version matrix in CI, documentation examples run as tests, a public-API snapshot to catch breaking changes.
- **Owner hands:** the registry account and publish token (set by the owner), the publish itself.
- **Release:** release candidate, then publish with the owner's yes, then verify install from the registry in a clean environment.

## For every profile
Add specialist roles with `roles/specialist.md` (in `engine-setup`), put the profile's commands in `ci.commands`, plan the owner-hands steps as `needs owner` tickets, and plan the release path as the last milestones (`idea-to-linear`). Cloud containers have no Studio, device or store access: those steps are always `needs owner`.
