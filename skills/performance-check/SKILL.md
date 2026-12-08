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

## Make it faster: the order to try (cheapest first)
1. **Don't do it.** Is the work needed at all?
2. **Do it once.** Cache or memoize what is computed again with the same inputs.
3. **Do less.** Fewer rows, fields, renders, round trips (paginate, project, batch the N+1).
4. **Do it later.** Defer what the user does not need yet.
5. **Do it when they're not looking.** Background, idle time, precompute.
6. **Do it concurrently.** Parallel where the work is independent.
7. **Do it cheaper.** A better algorithm, index or data structure, last, because it costs the most.

## Find the cause with a trace, not a guess
- **Baseline trace first,** before any change: a CPU profile or trace of the slow task (browser: a DevTools performance trace from a Chrome DevTools Protocol session (`Tracing.start` or the `Profiler` domain). The harness's `trace start/stop` is a Playwright replay trace (screenshots, DOM snapshots, network), useful for seeing what happened but carrying no CPU profile; .NET: `dotnet-trace` or `dotnet-counters`; Node: `--cpu-prof`), plus a heap snapshot when memory is the question.
- **Query, don't eyeball.** Large traces go into a table you can query (export to JSON or CSV and load it into SQLite or DuckDB): top functions by self time, by call count, longest tasks. Paste the query and its top rows as evidence.

## Hill-climb
One change, one measurement, keep or revert. Each step: the change, the number before, the number after (same machine, same data, at least 5 runs, median and spread), kept or reverted. A table of steps goes on the ticket. Never stack untested changes.

## Before you trust a number (principle 21)
Answer all seven, in the report:
1. What is the bottleneck: CPU, memory, I/O, network, a lock, the database? How do you know?
2. Does the measurement include only the work you think (no warm-up, compile, cache-cold first run, logging)?
3. Is the data realistic in size and shape?
4. How much does it vary run to run, and is the change bigger than the variation?
5. Is the environment the same before and after (machine, build flags, background load)?
6. Did correctness hold (same outputs) while speed changed?
7. What limits it now, after the change, and is that limit expected?

## Games and apps
Measure frame time, memory, load time and network or DataStore call rates on the lowest target device (a phone for mobile-first games), plus peak concurrent players or users; replace "query count" with those.

## Rules
- No real customer data in load tests.
- A failed or skipped measurement is "not checked" with the reason, never pass.
