// Rerunnable proof for the North Star run-page prototype.
//   node flows.test.cjs            (needs `playwright` resolvable; no network, no server)
// Drives every flow through the real controls, asserts the changed state, checks for console errors.
const { chromium } = require('playwright');
const path = require('path');
const assert = require('assert');
const BASE = 'file://' + path.join(__dirname, 'index.html');
const tests = [];
const test = (name, fn) => tests.push([name, fn]);
const txt = (p, s) => p.locator(s).first().innerText();
async function wait(p, s, re, ms = 8000) { await p.waitForFunction(([s, src]) => { const e = document.querySelector(s); return e && new RegExp(src, "s").test(e.innerText) }, [s, re.source], { timeout: ms }) }
const status = (p, id) => p.locator(`[data-check="${id}"]`).getAttribute('data-status');
const step = async (p, n = 1) => { for (let i = 0; i < n; i++) await p.click('#b-simStep') };

test('F1 preflight: checks run, Start disabled until every failure is fixed (GitHub device code incl. expired code)', async p => {
  await p.goto(BASE + '?state=preflight');
  await wait(p, '#preCount', /7 of 9/);
  assert(await p.locator('#b-toConfirm').isDisabled(), 'start disabled with failures');
  assert.equal(await status(p, 'github'), 'fail');
  // device-code flow: cancel keeps it failed
  await p.click('#b-fix-github');
  await wait(p, '#ghCode', /WDJB-MJHT/);
  await p.click('#dlg #b-dlgClose');
  assert.equal(await status(p, 'github'), 'fail');
  // expire, new code, approve
  await p.click('#b-fix-github');
  await p.click('#b-simExpire');
  await wait(p, '#dlg', /expired/);
  await p.click('#b-ghNew');
  await wait(p, '#ghCode', /KQPL-7TRX/);
  await p.click('#b-simApprove');
  await p.click('#b-ghDone');
  assert.equal(await status(p, 'github'), 'pass');
  assert(await p.locator('#b-toConfirm').isDisabled(), 'still disabled at 8 of 9');
  await p.click('#b-fix-feed');
  await wait(p, '#preCount', /9 of 9/);
  assert(await p.locator('#b-toConfirm').isEnabled());
  // recheck keeps the fixes
  await p.click('#b-recheck');
  await wait(p, '#preCount', /9 of 9/);
});

test('F1 preflight: one-click fix fails, recovery by pasting a token (validation keeps input)', async p => {
  await p.goto(BASE + '?state=preflight&scenario=fixfails');
  await wait(p, '#preCount', /8 of 9/);
  await p.click('#b-fix-feed');
  await wait(p, '[data-check="feed"]', /expired on 14 Dec/);
  assert.equal(await status(p, 'feed'), 'fail');
  await p.fill('#tokenIn', 'short-token');
  await p.click('#b-tokenSave');
  await wait(p, '[data-check="feed"]', /too short/);
  assert.equal(await p.inputValue('#tokenIn'), 'short-token');
  await p.fill('#tokenIn', 'synthetic-ado-token-0000000000000000000000000000000000000000');
  await p.click('#b-tokenSave');
  await wait(p, '#preCount', /9 of 9/);
  assert(await p.locator('#b-toConfirm').isEnabled());
});

test('F1 preflight: machine unreachable shows stale data, restart fails once then recovers', async p => {
  await p.goto(BASE + '?state=preflight&scenario=unreachable');
  await wait(p, '#preCount', /3 of 9.*14:02/);
  assert.equal(await status(p, 'machine'), 'fail');
  assert.equal(await status(p, 'github'), 'stale');
  assert(await p.locator('#b-toConfirm').isDisabled());
  await p.click('#b-fix-machine');
  await wait(p, '[data-check="machine"]', /timed out/);
  await p.click('#b-fix-machine'); // now labelled Try again
  await wait(p, '#preCount', /9 of 9/);
  assert.equal(await p.locator('.notice.warn').count(), 0, 'stale notice gone');
});

test('F1 preflight: five failures (paused project, engine, CI) each fixed in one click', async p => {
  await p.goto(BASE + '?state=preflight&scenario=many');
  await wait(p, '#preCount', /4 of 9/);
  for (const id of ['status', 'engine', 'ci', 'feed']) { await p.click('#b-fix-' + id); await p.waitForFunction(id => document.querySelector(`[data-check="${id}"]`).dataset.status === 'pass', id) }
  await p.click('#b-fix-github'); await p.click('#b-simApprove'); await p.click('#b-ghDone');
  await wait(p, '#preCount', /9 of 9/);
});

test('F2 confirm: scope, parked list, limits validation, settings carry into the live run', async p => {
  await p.goto(BASE + '?state=preflight&scenario=allgreen');
  await wait(p, '#preCount', /9 of 9/);
  await p.click('#b-toConfirm');
  await wait(p, '#page', /66 open tickets.*50.*16/s);
  await p.click('#parkedList summary');
  assert.equal(await p.locator('#parkedList li').count(), 19);
  await wait(p, '#capNote', /add up to 11.*10/);
  // invalid spend keeps what was typed
  await p.fill('#spend', 'lots');
  await p.click('#b-approve');
  await wait(p, '#page', /isn’t a whole dollar amount/);
  assert.equal(await p.inputValue('#spend'), 'lots');
  await p.fill('#spend', '20');
  await p.click('#b-approve');
  await wait(p, '#page', /\$50 is the smallest cap/);
  await p.fill('#spend', '500');
  // change limits: max 10 -> 8, QA 2 -> 1; effort Max
  await p.click('#b-max-max-dn'); await p.click('#b-max-max-dn'); await p.click('#b-cap-qa-dn');
  await p.selectOption('#effort', 'Max');
  await wait(p, '#summary', /up to 8 agents.*Max.*\$500/s);
  // back and forth keeps the settings
  await p.click('#b-toPre'); await p.click('#b-toConfirm');
  await wait(p, '#summary', /up to 8 agents/);
  await p.click('#b-approve');
  await wait(p, '#launchPanel', /Starting the run/);
  await wait(p, '#headline', /0 of 66/);
  await wait(p, '#because', /Configured 8/);
  await wait(p, '#usage', /of \$500/);
  await wait(p, '.sec-runbar', /Opus 5\.5 · Max/);
  await wait(p, '#noReviews', /No review has finished/);
});

test('F2 confirm: all departments at zero is refused', async p => {
  await p.goto(BASE + '?state=confirm');
  for (const k of ['reader', 'service', 'web']) for (let i = 0; i < 3; i++) await p.click(`#b-cap-${k}-dn`);
  await p.click('#b-cap-qa-dn'); await p.click('#b-cap-qa-dn');
  await wait(p, '#capNote', /No agent can start/);
  await p.click('#b-approve');
  assert.equal(await p.locator('#launchPanel').count(), 0);
  await p.click('#b-cap-reader-up');
  await wait(p, '#summary', /up to 1 agent /);
});

test('F2 launch fails on a locked worktree, clear the lock and retry reaches live; back to settings also works', async p => {
  await p.goto(BASE + '?state=confirm&scenario=launchfail');
  await p.click('#b-approve');
  await wait(p, '#launchPanel', /Couldn’t start the run.*locked/s);
  await p.click('#b-cancelLaunch');
  await wait(p, '#summary', /Starts up to 10 agents/);
  await p.click('#b-approve');
  await wait(p, '#launchPanel', /locked/);
  await p.click('#b-clearLock');
  await wait(p, '#headline', /0 of 66/);
});

test('F2 attach to an already-running run without relaunching', async p => {
  await p.goto(BASE + '?state=preflight&scenario=running');
  await wait(p, '#page', /A run is already going/);
  assert.equal(await p.locator('#b-toConfirm').count(), 0, 'no Start while a run is live');
  await p.click('#b-attach');
  await wait(p, '#headline', /38 of 66/);
  await wait(p, '#message', /Nothing was restarted/);
});

test('F3 live: the 3-second answer, honest concurrency readout, agents move by themselves', async p => {
  await p.goto(BASE + '?state=live');
  await wait(p, '#headline', /Moving\. 38 of 66 tickets merged/);
  await wait(p, '#subline', /7 agents working.*last merge 6 min ago.*20:40 and 22:30/);
  await wait(p, '#jumpNeeds', /3 decisions need you/);
  await wait(p, '#jumpBlocked', /6 tickets can’t move/);
  await wait(p, '#because', /Configured 10, running 7 because 3 have no ticket ready/);
  assert.equal(await p.locator('.slot').count(), 10);
  assert.equal(await p.locator('[data-flight="MAR-1110"]').getAttribute('data-station'), '2');
  // real clock: QA hands MAR-1110 to merge, then it lands
  await p.waitForFunction(() => document.querySelector('[data-flight="MAR-1110"]')?.dataset.station === '3', null, { timeout: 9000 });
  await wait(p, '#headline', /39 of 66/, 9000);
  await wait(p, '#mergeList', /MAR-1110/);
});

test('F3 live: builder→reviewer→QA handoffs, repair loop, convergence flags, dependency unblocks (stepped)', async p => {
  await p.goto(BASE + '?state=live&freeze=1');
  assert.equal(await p.locator('[data-rev="MAR-1095"]').getAttribute('data-verdict'), 'Not converging');
  assert.equal(await p.locator('[data-rev="MAR-1086"]').getAttribute('data-verdict'), 'Converging');
  assert.equal(await p.locator('[data-held="MAR-1104"]').getAttribute('data-why'), 'overlap');
  assert.equal(await p.locator('[data-held="MAR-1112"]').getAttribute('data-why'), 'dep');
  await step(p, 3); // 1110 merges, 1086 review comes back clean and goes to QA
  assert.equal(await p.locator('[data-rev="MAR-1086"]').getAttribute('data-verdict'), 'Clean');
  assert.equal(await p.locator('[data-flight="MAR-1086"]').getAttribute('data-station'), '2');
  await step(p, 1); // builder hands MAR-1111 to a reviewer
  assert.equal(await p.locator('[data-flight="MAR-1111"]').getAttribute('data-station'), '1');
  await step(p, 1); // review sends MAR-1021 back
  assert.equal(await p.locator('[data-flight="MAR-1021"]').getAttribute('data-station'), '0');
  await wait(p, '[data-flight="MAR-1021"]', /back to the builder/);
  await step(p, 2); // 1086 merges, which frees MAR-1104
  await wait(p, '#headline', /40 of 66/);
  assert.equal(await p.locator('[data-held="MAR-1104"]').count(), 0);
  await wait(p, '[data-flight="MAR-1104"]', /Unblocked/);
  // park the non-converging ticket, undo, park again
  await p.click('#b-parkTicket-MAR-1095');
  assert.equal(await p.locator('[data-flight="MAR-1095"]').count(), 0);
  await p.click('#b-unparkTicket-MAR-1095');
  assert.equal(await p.locator('[data-flight="MAR-1095"]').count(), 1);
});

test('F3 controls: pause after current step, resume, change limits, stop with confirm', async p => {
  await p.goto(BASE + '?state=live&freeze=1');
  await p.click('#b-pause');
  await wait(p, '#runState', /Pausing after current step/);
  await step(p, 1);
  await wait(p, '#runState', /Paused by you/);
  await wait(p, '#headline', /Not moving/);
  await wait(p, '#because', /running 0 because the run is paused/);
  await p.click('#b-resume2');
  await wait(p, '#runState', /Running/);
  await p.click('#b-adjust');
  for (let i = 0; i < 5; i++) await p.click('#b-max-max-dn');
  await wait(p, '#because', /Configured 5, running 5/);
  assert.equal(await p.locator('.slot').count(), 5);
  await wait(p, '#flights', /Over the new limit/);
  await p.click('#b-adjustDone');
  // stop: cancel first, then confirm
  await p.click('#b-stopAsk');
  await wait(p, '#dlg', /Stop all 5 agents now/);
  await p.click('#dlg #b-dlgClose');
  await wait(p, '#runState', /Running/);
  await p.click('#b-stopAsk');
  await p.click('#b-stopNow');
  await wait(p, '#doneTitle', /Run stopped by you/);
  await wait(p, '#brief', /run stopped by owner/);
});

test('F3 rate-limited: explains 10 configured vs 3 running, one-click lower max, cooldown ends', async p => {
  await p.goto(BASE + '?state=live&scenario=ratelimited&freeze=1');
  await wait(p, '#ratelimit', /cooling down until 17:42/);
  await wait(p, '#because', /Configured 10, running 3 because 5 are cooling down for the rate limit, and 2 have no ticket ready/);
  await wait(p, '#headline', /Moving slowly/);
  await p.click('#b-lowerMax');
  await wait(p, '#because', /Configured 6/);
  await p.click('#b-simCool');
  assert.equal(await p.locator('#ratelimit').count(), 0);
  await wait(p, '#headline', /Moving\./);
});

test('F3 CI failing on a PR: re-run fails again, send back to builder clears it', async p => {
  await p.goto(BASE + '?state=live&scenario=cifail&freeze=1');
  assert.equal(await p.locator('[data-held="MAR-1021"]').getAttribute('data-why'), 'ci');
  await p.click('#b-ciRerun');
  await wait(p, '[data-held="MAR-1021"]', /failed again/);
  await p.click('#b-ciBack');
  assert.equal(await p.locator('[data-held="MAR-1021"]').count(), 0);
  assert.equal(await p.locator('[data-flight="MAR-1021"]').getAttribute('data-station'), '0');
});

test('F3 ticket parked after 3 failures: retry needs a note, cancel, leave parked + undo, retry', async p => {
  await p.goto(BASE + '?state=live&scenario=parked&freeze=1');
  await wait(p, '[data-held="MAR-1093"]', /failed 3 times/);
  await p.click('#b-leaveParked');
  await wait(p, '[data-held="MAR-1093"]', /left it parked/);
  await p.click('#b-unpark');
  await p.click('#b-retryOpen');
  await p.click('#b-retrySend');
  await wait(p, '[data-held="MAR-1093"]', /Say what the builder should do differently/);
  await p.click('#b-retryCancel');
  await p.click('#b-retryOpen');
  await p.fill('#retryNote', 'Page 2 has columns swapped on purpose; read the header row first.');
  await p.click('#b-retrySend');
  assert.equal(await p.locator('[data-held="MAR-1093"]').count(), 0);
  await wait(p, '[data-flight="MAR-1093"]', /Retry with your note/);
});

test('F3 auto-paused (no merge in 2 h): says why, resume restarts', async p => {
  await p.goto(BASE + '?state=live&scenario=stalled&freeze=1');
  await wait(p, '#autopause', /no merge for 2 hours/);
  await wait(p, '#runState', /Paused by the run/);
  await p.click('#b-resume2');
  await wait(p, '#runState', /Running/);
  assert.equal(await p.locator('#autopause').count(), 0);
});

test('F3 auto-paused (spend cap): bad amounts refused, raise cap resumes', async p => {
  await p.goto(BASE + '?state=live&scenario=spendcap&freeze=1');
  await wait(p, '#autopause', /\$400 spend cap is reached/);
  assert(await p.locator('#b-resume').isDisabled(), 'plain resume is off at the cap');
  await p.fill('#capIn', '300'); await p.click('#b-raise');
  await wait(p, '#autopause', /already spent \$400/);
  assert.equal(await p.inputValue('#capIn'), '300');
  await p.fill('#capIn', '550'); await p.click('#b-raise');
  await wait(p, '#runState', /Running/);
  await wait(p, '#usage', /\$400 of \$550/);
});

test('F3 machine offline mid-run: stale banner, controls off, reconnect fails once then works', async p => {
  await p.goto(BASE + '?state=live&scenario=offline&freeze=1');
  await wait(p, '#offline', /as it was at 16:27/);
  assert(await p.locator('#b-pause').isDisabled());
  assert(await p.locator('#b-stopAsk').isDisabled());
  await p.click('#b-reconnect');
  await wait(p, '#offline', /Still no answer after 1 try/);
  await p.click('#b-reconnect');
  await p.waitForFunction(() => !document.querySelector('#offline'));
  assert(await p.locator('#b-pause').isEnabled());
});

test('F3 loading and empty states', async p => {
  await p.goto(BASE + '?state=live&scenario=loading');
  await wait(p, '#page', /Loading the run/);
  await wait(p, '#headline', /38 of 66/);
  await p.goto(BASE + '?state=live&scenario=quiet&freeze=1');
  await wait(p, '#needs', /Nothing right now/);
  await p.goto(BASE + '?state=live&scenario=fresh&freeze=1');
  await wait(p, '#merges', /No merges yet/);
});

test('F4 decisions: one click, undo, choose again, the run acts on it and the board changes', async p => {
  await p.goto(BASE + '?state=live&freeze=1');
  await wait(p, '#needCount', /3 open/);
  await p.click('#jumpNeeds');
  await p.click('#b-pick-d728-merge');
  await wait(p, '[data-dec="d728"]', /You chose: Merge on green CI/);
  await wait(p, '#needCount', /2 open/);
  await p.click('#b-undo-d728');
  await wait(p, '#needCount', /3 open/);
  await p.click('#b-pick-d728-wait');
  await p.click('#b-pick-dfiles-run');
  await p.click('#b-pick-dtoken-copy');
  await wait(p, '#page', /Nothing needs you/);
  await step(p, 1); // the run acts: undo goes away, results show
  assert.equal(await p.locator('#b-undo-d728').count(), 0);
  await wait(p, '[data-dec="dfiles"]', /All 14 real files passed.*3 PRs merged/);
  await wait(p, '[data-dec="dtoken"]', /valid until 18 Mar/);
  assert.equal(await p.locator('[data-held="MAR-728"]').getAttribute('data-why'), 'choice');
  assert.equal(await p.locator('[data-held="PRs #3686–#3688"]').count(), 0);
  await wait(p, '#headline', /41 of 66/);
  await wait(p, '#mergeList', /MAR-1071/);
});

test('F5 hand off: brief reflects decisions, copy, back to live keeps state, end run, start next run', async p => {
  await p.goto(BASE + '?state=live&freeze=1');
  await p.click('#b-pick-dfiles-later');
  await step(p, 1);
  await p.click('#b-handoff');
  await wait(p, '#brief', /38 of 66 merged/);
  await wait(p, '#brief', /PRs #3686–#3688: Remind me at hand off/);
  await wait(p, '#brief', /MAR-728: OPEN, needs an answer/);
  await wait(p, '#brief', /MAR-1112: Dependency/);
  await p.click('#b-copyBrief');
  await wait(p, '#b-copyBrief', /Copied/);
  await p.click('#b-backLive');
  await wait(p, '[data-dec="dfiles"]', /Remind me at hand off/);
  await p.click('#b-handoff');
  await p.click('#b-endAsk');
  await p.click('#b-endCancel');
  assert.equal(await p.locator('#doneTitle').count(), 0);
  await p.click('#b-endAsk');
  await p.click('#b-endRun');
  await wait(p, '#doneTitle', /Run handed off/);
  await wait(p, '#brief', /run ended by hand off/);
  await wait(p, '#page', /19 tickets parked before the run/);
  await p.click('#b-newRun');
  await wait(p, '#preCount', /9 of 9/);
});

test('Reset returns to a clean first screen', async p => {
  await p.goto(BASE + '?state=live&scenario=cifail&freeze=1');
  await p.click('#reset');
  await wait(p, '#preCount', /7 of 9/);
});

test('Phone (390 px): no sideways scroll in any state', async (p) => {
  await p.setViewportSize({ width: 390, height: 844 });
  for (const q of ['?state=preflight&freeze=1', '?state=preflight&scenario=unreachable&freeze=1', '?state=confirm', '?state=live&freeze=1', '?state=live&scenario=ratelimited&freeze=1', '?state=live&scenario=spendcap&freeze=1', '?state=handoff', '?state=done']) {
    await p.goto(BASE + q);
    const over = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    assert(over <= 0, `sideways scroll ${over}px at ${q}`);
  }
});

(async () => {
  const browser = await chromium.launch();
  let failed = 0;
  for (const [name, fn] of tests) {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, permissions: ['clipboard-write'] });
    const page = await ctx.newPage();
    const errors = [];
    page.on('console', m => { if (m.type() === 'error') errors.push(m.text()) });
    page.on('pageerror', e => errors.push(String(e)));
    try { await fn(page); assert.deepEqual(errors, [], 'console errors'); console.log('ok   ' + name) }
    catch (e) { failed++; console.log('FAIL ' + name + '\n     ' + String(e.message).split('\n').slice(0, 4).join('\n     ')) }
    await ctx.close();
  }
  await browser.close();
  console.log(`\n${tests.length - failed} of ${tests.length} passed`);
  process.exit(failed ? 1 : 0);
})();
