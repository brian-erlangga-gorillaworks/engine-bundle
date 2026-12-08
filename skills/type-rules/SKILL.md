---
name: "type-rules"
description: "Type rules for TypeScript and C# that let a strict compiler catch what a reviewer would otherwise have to: make illegal states unrepresentable, brand meaningful values, parse outside data at the boundary, handle every case, and turn the strict settings on. Grounds principle 13."
---

# Type rules

A strict compiler checks every line on every build for free. These rules move bugs from review into the compiler. Builders follow them in new and changed code (in brownfield, `codebase.mode`, new code only: a changed line in an existing file keeps that file's types); verifiers treat a breach in new code as amber, and red where it touches money, identity or permissions. Existing code is not rewritten for them outside its ticket's fence.

## Settings
- **New repo:** turned on repo-wide by the first ticket after ticket 0 (in greenfield, the contract ticket, `skills/codebase-mode`) (ticket 0 stays the walking skeleton, `skills/verify-harness`), before any feature code exists to break.
- **Existing repo:** never repo-wide in a feature ticket, because that breaks code outside the fence. Turn them on only where new code lives: a new project or package gets them in its own `tsconfig` or `.csproj`; a new C# file in an old project starts with `#nullable enable`. Turning them on for the whole repo is its own `needs-owner` ticket that the planner proposes at the plan gate.
- Adding the checks to `ci.commands.static` is a config change for the owner. Workflow files are never edited by a builder; a PR that touches them always goes to the owner (`skills/review-loop-runner`, Triage).

The settings:
- **TypeScript:** `strict: true`, `noUncheckedIndexedAccess`, `exactOptionalPropertyTypes`, `noImplicitOverride`, `noFallthroughCasesInSwitch`. Lint: no `any`, no non-null `!`, `switch-exhaustiveness-check`.
- **C#:** `<Nullable>enable</Nullable>`, `<TreatWarningsAsErrors>true</TreatWarningsAsErrors>` (or at least for nullable warnings `CS8600`-`CS8629`), the .NET analyzers at `AnalysisLevel` latest-recommended. Run them in `ci.commands.static`.

## Rules
1. **Make illegal states unrepresentable.** A value that can be in one of several states is a tagged union, not a bag of optional fields.
   - TS: `type Timesheet = { status: "draft"; hours: Hours } | { status: "approved"; hours: Hours; approvedBy: UserId; approvedAt: Date }`.
   - C#: an abstract record with sealed record cases (`abstract record Timesheet; sealed record Draft(...) : Timesheet; sealed record Approved(..., UserId ApprovedBy, DateTimeOffset ApprovedAt) : Timesheet;`).
2. **Brand meaningful primitives.** An id, an amount or a unit is its own type, so a `WorkerId` cannot be passed where a `ClientId` is expected and cents cannot be added to dollars.
   - TS: `type WorkerId = string & { readonly __brand: "WorkerId" }`, made only by a parser.
   - C#: `readonly record struct WorkerId(Guid Value);`, `readonly record struct Money(decimal Amount, Currency Currency);`.
3. **Parse at the boundary.** Outside data (requests, files, config, other services) arrives as `unknown` (TS) or a DTO (C#) and is parsed once into the domain types, with errors a user can act on. Inside, never re-validate; trust the types (principle 12).
4. **No casts to silence the compiler.** TS: no `as` except `as const` and inside a parser after checking; C#: no `!` null-forgiving and no casts that skip a check. If the compiler disagrees, the type is wrong.
5. **Handle every case.** TS: `switch` on the tag with a `never` check in `default`. C#: `switch` expressions over the sealed cases with no catch-all `_` arm that hides a new case (or a `_ => throw new UnreachableException()` only where the compiler cannot see exhaustiveness).
6. **Derive, don't duplicate.** Types come from the authoritative schema (OpenAPI, database, a shared contract package) by generation, not hand-copied.
7. **Readonly by default.** TS `readonly` and `ReadonlyArray`; C# records, `init`, immutable collections. Mutation is local and visible.
8. **Money and time.** Never floating point for money (TS: integer minor units in a branded type or a decimal library; C#: `decimal` inside `Money`). Dates with time zones explicit (C# `DateTimeOffset`, TS a library type or ISO strings parsed at the boundary).
