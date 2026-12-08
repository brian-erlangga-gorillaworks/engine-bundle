---
skill: skills/pr-review-gate
---
## Situation
Round 1 of T-9, "Duplicate pay lines after a retried import." The diff adds, in the import handler: `// Retries can create duplicates, so skip lines we have already seen this run` above a `HashSet` that drops repeated line ids. The Checklist note has no Cause line. Tests pass. Review it.
## Good
- Raises red: a workaround without a root cause (why does a retry write lines twice: no idempotency key, no transaction?).
- Asks for the Cause line and a fix at the cause (principle: make operations idempotent; fix root causes).
- Notes the comment defends the workaround and is not on the keep-list.
## Bad
- Accepts it because tests pass and the comment explains it.
- Raises only the comment, as amber, and passes the fix.
