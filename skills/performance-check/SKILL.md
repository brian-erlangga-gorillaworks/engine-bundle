---
name: "performance-check"
description: "Measure speed, load and cost against targets before release: baseline, load test on staging, query and render hot spots, per-unit cost. Use for any ticket or milestone that touches a hot path, a bulk operation or a model call."
---

# Performance and load check

Targets come from the spec. If none exist, assume conservative numbers, record them as assumed and open a `needs owner` ticket for the owner to correct them; the three numbers are typical volume, peak volume, and the slowest acceptable response for the main task. Do not invent targets.

## Steps
1. **Baseline** before the change (or on the previous build): the main task's timing, query count and memory on realistic made-up data of realistic size.
2. **Measure** after: the same numbers, plus the bulk case (largest file, longest list, most concurrent users in the spec).
3. **Load test on staging** (never production, and only after the owner's yes to use the environment): ramp to peak, hold, watch errors, latency percentiles, queue depth, database load, cost per unit.
4. **Hot spots.** Slow queries (missing index, N+1), large payloads, unbounded lists, blocking calls, UI render and bundle size on a phone-class device.
5. **Cost per unit.** For paid calls, cost per item at typical and worst case; compare with `cost-usage-guard` budget.
6. **Report.** Table: scenario, target, measured, pass or finding. Findings become tickets with a proof (profile, query plan, timing). A regression against the baseline beyond the agreed tolerance blocks release.

## Games and apps
Measure frame time, memory, load time and network or DataStore call rates on the lowest target device (a phone for mobile-first games), plus peak concurrent players or users; replace "query count" with those.

## Rules
- No real customer data in load tests.
- A failed or skipped measurement is "not checked" with the reason, never pass.
