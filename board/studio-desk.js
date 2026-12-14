// Source desk and Build & QA cards for Feature Studio HQ. Reads data.source and data.qa from the
// snapshot; fetches one file's diff (/api/diff) and the newest QA screenshot (/api/shot) from the
// loopback server only. Loaded before studio.js, which calls renderDesk() after each change.
"use strict";
let deskTab = '', deskFile = '', diffToken = 0;
function deskAgo(at) {
  const t = Date.parse(at);
  if (!at || Number.isNaN(t)) return '';
  const m = Math.max(0, Math.round((Date.now() - t) / 60000));
  return m < 60 ? m + 'm' : m < 2880 ? Math.round(m / 60) + 'h' : Math.round(m / 1440) + 'd';
}
function deskLive() { return typeof mode !== 'undefined' && mode === 'live' && typeof window.studioFeed !== 'function'; }
function renderDesk() {
  const source = data?.source && Array.isArray(data.source.files) ? data.source : null;
  get('sourceDesk').hidden = !source;
  if (source) renderSource(source);
  renderQa(data?.qa && typeof data.qa === 'object' ? data.qa : null);
}
function renderSource(source) {
  get('watched').textContent = (Number(source.watched) || 0) + ' files watched';
  const names = ['', ...new Set(source.files.map(f => String(f.department || 'Unassigned')))];
  if (!names.includes(deskTab)) deskTab = '';
  get('sourceTabs').replaceChildren(...names.map(name => {
    const b = el('button', name || 'All');
    b.setAttribute('role', 'tab');
    b.setAttribute('aria-selected', String(name === deskTab));
    b.onclick = () => { deskTab = name; deskFile = ''; renderDesk(); };
    return b;
  }));
  const files = source.files.filter(f => !deskTab || f.department === deskTab);
  if (!files.some(f => f.id === deskFile)) deskFile = files[0]?.id || '';
  get('sourceFiles').replaceChildren(...files.map(f => {
    const b = el('button', null, 'file' + (f.state === 'uncommitted' ? ' dirty' : ''));
    b.setAttribute('aria-pressed', String(f.id === deskFile));
    b.title = f.path + (f.state === 'uncommitted' ? ' · uncommitted' : '') + (f.branch ? ' · ' + f.branch : '');
    const top = el('span', null, 'file-top');
    top.append(el('b', f.name || f.path), el('time', deskAgo(f.at)));
    const sub = el('span', null, 'file-sub');
    sub.append(el('small', f.department || 'Unassigned'), el('span', '+' + (f.added | 0), 'plus'), el('span', '−' + (f.removed | 0), 'minus'));
    b.append(top, sub);
    b.onclick = () => { deskFile = f.id; renderDesk(); };
    return b;
  }));
  if (!files.length) get('sourceFiles').append(el('p', 'No changes in the last 48 hours.', 'empty'));
  const chosen = files.find(f => f.id === deskFile);
  get('codeName').textContent = chosen ? chosen.path : '';
  get('codeMeta').textContent = chosen ? (chosen.state === 'uncommitted' ? 'Uncommitted' : 'Diff') + ' · ' + deskAgo(chosen.at) : '';
  showDiff(chosen);
}
async function showDiff(file) {
  const code = get('code');
  if (!file) { code.replaceChildren(); code.dataset.id = ''; return; }
  if (code.dataset.id === file.id + file.at) return;
  code.dataset.id = file.id + file.at;
  if (!deskLive() || !/^[0-9a-f]{16}$/.test(file.id)) { code.replaceChildren(el('span', 'The diff opens when the dashboard runs live on this computer.', 'ctx')); return; }
  const token = ++diffToken;
  try {
    const r = await fetch('/api/diff?id=' + file.id, { cache: 'no-store', signal: AbortSignal.timeout(8000) });
    const body = r.ok ? await r.text() : 'Diff unavailable.';
    if (token !== diffToken) return;
    const lines = body.split('\n').slice(0, 1500).map(line => {
      const kind = line.startsWith('+++') || line.startsWith('---') || line.startsWith('diff ') || line.startsWith('index ') ? 'meta'
        : line.startsWith('@@') ? 'hunk' : line.startsWith('+') ? 'add' : line.startsWith('-') ? 'del' : 'ctx';
      return el('span', line + '\n', kind);
    });
    code.replaceChildren(...lines);
  } catch { if (token === diffToken) code.replaceChildren(el('span', 'Diff unavailable.', 'ctx')); }
}
function renderQa(qa) {
  const cards = get('cards');
  cards.replaceChildren();
  get('qaExtra').hidden = !qa;
  if (!qa) return;
  for (const c of Array.isArray(qa.cards) ? qa.cards : []) {
    const box = el('div', null, 'card ' + (['pass', 'review', 'fail'].includes(c.tone) ? c.tone : ''));
    const top = el('span', null, 'card-top');
    top.append(el('b', String(c.title || '')), el('time', deskAgo(c.at)));
    box.append(top, el('strong', String(c.value || ''), 'state'), el('small', String(c.detail || '')));
    cards.append(box);
  }
  if (qa.shot && /^[0-9a-f]{16}$/.test(qa.shot.id) && deskLive()) {
    const fig = el('figure', null, 'shot');
    const img = el('img');
    img.alt = 'Latest QA screenshot: ' + String(qa.shot.name || '');
    img.loading = 'lazy';
    img.src = '/api/shot?id=' + qa.shot.id;
    const a = el('a');
    a.href = img.src; a.target = '_blank'; a.rel = 'noopener';
    a.append(img);
    fig.append(a, el('figcaption', 'Latest QA screenshot · ' + deskAgo(qa.shot.at)));
    cards.append(fig);
  }
  const reports = Array.isArray(qa.reports) ? qa.reports : [];
  get('reportCount').textContent = reports.filter(r => r.badge === 'Passed').length + ' passed · ' + reports.length + ' total';
  get('reports').replaceChildren(...reports.map(r => {
    const li = el('li', null, ['pass', 'fail', 'notes'].includes(r.tone) ? r.tone : '');
    const main = el('div');
    main.append(el('b', String(r.title || '')), el('small', String(r.detail || '')));
    li.append(main, el('span', String(r.badge || ''), 'badge'), el('time', deskAgo(r.at)));
    return li;
  }));
  if (!reports.length) get('reports').append(el('li', 'No finished agents or follow-ups yet.', 'empty'));
}
