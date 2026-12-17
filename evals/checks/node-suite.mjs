// Bind a single builder-owned test suite without making that file a frozen driver.
import { spawnSync } from 'node:child_process';
import { realpathSync } from 'node:fs';
import { relative, isAbsolute } from 'node:path';

const match = /^--file=(test\/(?:[\w-]+\/)*[\w.-]+\.test\.[cm]?js)$/.exec(process.argv[2] ?? '');
if (process.argv.length !== 3 || !match) throw Error('Specify one test/*.test.js, .mjs or .cjs suite');
const file = relative(process.cwd(), realpathSync(match[1]));
if (isAbsolute(file) || file.startsWith('..')) throw Error('Test must stay in this checkout');
const result = spawnSync(process.execPath, ['--test', '--test-reporter=tap', file],
  { encoding: 'utf8', windowsHide: true, timeout: 120000 });
if (result.error) throw result.error;
process.stdout.write(result.stdout);
process.stderr.write(result.stderr);
if (result.status !== 0 || !/^# pass [1-9]\d*$/m.test(result.stdout)
    || !['fail', 'cancelled', 'skipped', 'todo'].every(k => result.stdout.includes('# ' + k + ' 0'))
    || /^ok \d+ - test[\\/].*\.test\.[cm]?js\r?$/m.test(result.stdout)) {
  console.error('A scoped suite must execute real passing tests without skips.');
  process.exitCode = 1;
}
