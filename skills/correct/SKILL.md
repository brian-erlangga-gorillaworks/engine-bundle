---
name: correct
description: "Turn a demonstrated recurring defect into a durable project check. Use during authorized repairs when first-case prevention is enabled, when two distinct tickets share a cause, when a protected case fails again, or when the owner asks to prevent a known mistake."
---

# Prevent repeated mistakes

Act as a developer productivity engineer responsible for preventing recurring defects. Prefer a reusable check close to the cause and prove it rejects the historical failure.

Use the current builder and tests. Keep the independent reviewer separate. No extra planning session, issue or model call is required.

## Record evidence

For an authorized fix, identify the first wrong decision and the stable ticket or case ID. Reuse the same lowercase cause slug across tickets. For example, use `unanswered-review-card` across distinct missing answer paths. Multiple widths, languages, attempts and retests of the same defect count once. Use the original case ID, never a fresh sweep row number. Exclude speculation, private values and infrastructure failures.

- In interactive work run `python -B <engine>/scripts/gwstack_correct.py --repo <checkout> record --kind <cause> --ticket <id>` at the observed head before fixing it. Keep the failing assertion or sanitized reproduction with the test. For a diagnostic-only sweep, report candidates in the local report and leave the correction history unchanged.
- In a full headless ship the runner records structured findings after a failed sweep or independent review. Use `python -B <engine>/scripts/gwstack_correct.py --repo <checkout> status` to read the pending causes and evidence. The history stores IDs and commit hashes only. Do not remove past evidence.
- Fix individual defects with regression tests from the first occurrence. With `regression_policy: first` in `.engine/config.yaml`, a single confirmed finding also needs executable protection. Older configurations with no policy use `repeat`. When a cause is pending, add or extend the shared protection in the same repair. For an explicit prevention request, one proven example suffices.

## Choose the strongest practical check

1. Remove the unsafe path or enforce the boundary in the architecture.
2. Express the constraint in a type or schema.
3. Add a static rule whose error explains the supported alternative.
4. Test the contract, property or journey that failed.
5. Exercise the behavior with a runtime assertion when only the running product can establish it.

Prefer a native project check. Keep it in the normal build or CI when possible. Limit the change to the demonstrated failure class. If no reliable check is feasible, document the gap and leave verification pending. A reminder cannot satisfy the gate.

## Prove the protection

Add two tracked files under `tests/gwstack/<cause>/` using a lowercase slug. Keep the logic in the product's native checks and use a thin Python driver where needed.

- `rule.json` contains the layer, the reason for choosing it, and every covered ticket. For example, `{"layer":"test","reason":"Only the rendered form exposes the missing action.","cases":["DEMO-12","DEMO-39"]}`. Layers are `architecture`, `type`, `lint`, `test` and `runtime`.
- `check.py --broken <id>` exercises the same invariant on a synthetic version of that past defect. Exit 42 only when the intended violation is reproduced. Unknown cases, missing dependencies, skipped tests and setup errors must fail with another nonzero exit. Never return 42 just because the flag is present.
- `check.py --current` runs the protection on the actual current code or app for all covered cases. It must fail if any required case is missing or skipped. Exit zero only on success.

Run both paths before handoff. The full proof gate reruns the controls independently from the product root. Ask the fresh reviewer to inspect the shared assertion, compare the controls to the original failures and check that no protection was weakened. Give the owner the root cause, the new safeguard and the observed result. Preserve existing approval and publication boundaries.
