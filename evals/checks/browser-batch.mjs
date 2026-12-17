// Use one already-launched Playwright browser. Only isolated scenarios may
// overlap. Each run callback owns its backend fixture and must clean it up.
export async function browserBatch(browser, cases, {workers = 1} = {}) {
  if (!Number.isInteger(workers) || workers < 1 || workers > 3 ||
      !Array.isArray(cases) || !cases.length) throw new Error('Invalid browser batch')
  const ids = new Set()
  for (const item of cases) {
    if (typeof item?.id !== 'string' || !item.id.trim() || ids.has(item.id) ||
        typeof item.run !== 'function' || (workers > 1 && item.isolated !== true))
      throw new Error('Require unique case IDs, run functions and explicit isolation for parallel probes')
    ids.add(item.id)
  }
  const pending = cases.entries()
  const rows = new Array(cases.length)
  async function consume() {
    for (const [index, item] of pending) {
      try {
        const context = await browser.newContext(item.options)
        try {
          // Reject skipped or forgotten assertions. The caller supplies the oracle.
          if (await item.run(context) !== true) throw new Error('Missing affirmative result')
        } finally {
          await context.close()
        }
        rows[index] = {id: item.id, passed: true}
      } catch (cause) {
        rows[index] = {id: item.id, passed: false, cause}
      }
    }
  }
  await Promise.all(Array.from({length: Math.min(workers, cases.length)}, consume))
  const failures = rows.filter(row => !row.passed)
  if (failures.length) {
    const error = new AggregateError(failures.map(row => row.cause),
      'Browser checks failed: ' + failures.map(row => row.id).join(', '))
    error.results = rows
    throw error
  }
  return rows
}
