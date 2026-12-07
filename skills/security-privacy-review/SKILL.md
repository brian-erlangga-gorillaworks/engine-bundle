---
name: "security-privacy-review"
description: "Review a project's security and data privacy before release: authorization, secrets, injection, data exposure, logging, retention, third-party data flow. Use before release readiness, and for any ticket touching auth, permissions, money or personal data."
---

# Security and privacy review

Run by a separate reviewer at high effort. Findings use the engine's scale: red blocks release; amber is fixed or accepted by the owner in their own words; blues are not raised.

## Checks (each one with proof: file and line, probe, or test)
1. **Authorization.** Every route and action checks who is asking and which tenant or account the data belongs to. Try a wrong-tenant and a wrong-role request; both must fail. Server-side, not only in the UI.
2. **Authentication.** Token lifetime, scopes, service-to-service identity, no shared or default credentials.
3. **Secrets.** None in the repo, logs, URLs, test fixtures, CI output or PR text. Each has a named home (a vault entry) and an owner. Rotation noted.
4. **Input to output.** Validation at the edge; no raw input reaches a query, a command, a file path or the DOM. Uploads: type, size, content checks, safe storage names.
5. **Data exposure.** New fields: who can see them at the API level? No private data returned to everyone.
6. **Logging and URLs.** Sensitive values (money, tax, personal details, tokens) never logged and never in a URL or query string. Errors carry cause codes, not data.
7. **Data flow.** (The approval for real data must exist before the first real-data run, not only here; see `eval-regression-runner`.) A map of what data goes to which service (including any model or third party), what is masked, how long it is kept, and who approved it. An approval needs a named person and a date, recorded by the owner. Never invent one.
8. **Dependencies.** Known vulnerabilities, licences, pinned versions.
9. **Test data.** Made-up only; no real records in fixtures, screenshots or run logs.
10. **Abuse and failure.** Rate limits where needed, a safe state when a dependency is down, no silent data loss.

## Extra checks for games and services with young users
11. **Server authority.** Every client-sent event or call is validated on the server: type, range, rate, ownership. Currency, items and progress change only on the server.
12. **Saves.** Saved data is versioned, migrated forward, never overwritten on a failed load, tested against a copy; a rollback exists.
13. **Chat, user content and minors.** Where players are under 13 or teens: what personal data is collected, chat and user-content filtering and reporting, parental consent or platform rules, ads and purchases rules.
14. **Economy abuse.** Duplication, race conditions on purchases, refund and chargeback handling.

## Output
A table: check, result (pass, finding, not checked and why), proof. Findings go to Linear as tickets. Report what you could not check. "Nothing found" is a valid result.

## Owner decisions
Privacy approvals, risk acceptances and any waiver are the owner's. Record them as a dated line in the run's `DECISIONS.md`.
