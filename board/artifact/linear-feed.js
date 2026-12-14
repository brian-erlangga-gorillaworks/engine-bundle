// Feature Studio HQ, fed live from one Linear project through the viewer's own Linear connector.
// Linear has no agent identity on these tickets, so a desk is a ticket being worked:
// In Progress = builder at work, In Review = verifier at work, finished in 24h = done,
// open and labelled needs owner / agent-blocked = blocked on the owner.
(() => {
  const PROJECT = ''; // the Linear project slug, filled when published
  const TITLE = 'Feature Studio HQ';
  const REPO = 'Linear';
  // Departments: first matching label wins, top to bottom. Same shape as .engine/departments.yaml.
  const DEPARTMENTS = [
    { name: 'Coordination', room: 'ops', color: '#e0bd7a', labels: ['checkpoint', 'needs owner', 'needs-human-review'] },
    { name: 'Frontend', room: 'design', color: '#8dccfc', labels: ['ui'] },
    { name: 'QA', room: 'qa', color: '#98d6b8', labels: ['tests', 'eval', 'proof-owed'] },
    { name: 'Backend', room: 'code', color: '#83d7c5', labels: ['fbo', 'devops', 'security', 'bug'] },
  ];
  const FIELDS = ['id', 'title', 'status', 'statusType', 'labels', 'assignee', 'updatedAt', 'startedAt', 'completedAt', 'url'];
  const REFRESH = 60000;
  let mcpPromise, cache, cachedAt = 0;

  window.studioFeedInterval = REFRESH;
  window.studioFeedLabel = 'Live · Linear';

  function labelsOf(issue) {
    return (issue.labels || []).map(l => String(typeof l === 'string' ? l : l?.name || '').toLowerCase());
  }
  function departmentOf(issue) {
    const labels = labelsOf(issue);
    return DEPARTMENTS.find(d => d.labels.some(l => labels.includes(l)))?.name || 'Unassigned';
  }
  function payloadOf(result) {
    let p = result?.payload ?? result;
    if (p && Array.isArray(p.content)) {
      const text = p.content.find(c => c.type === 'text')?.text;
      if (text) p = JSON.parse(text);
    }
    if (p && p.structuredContent) p = p.structuredContent;
    return p;
  }
  async function linear() {
    if (!mcpPromise) mcpPromise = window.claude?.use ? window.claude.use('mcp') : Promise.resolve(null);
    const mcp = await mcpPromise;
    if (!mcp) throw new Error('Connect Linear to see the live floor (this page reads the project with your Linear connector).');
    return mcp;
  }
  async function issues() {
    const mcp = await linear();
    const all = [];
    let cursor;
    for (let page = 0; page < 4; page++) {
      const input = { project: PROJECT, limit: 250, fields: FIELDS };
      if (cursor) input.cursor = cursor;
      const p = payloadOf(await mcp.callTool('Linear', 'list_issues', input));
      all.push(...(p?.issues || []));
      if (!p?.hasNextPage || !p.cursor) break;
      cursor = p.cursor;
    }
    return all;
  }
  function snapshot(list) {
    const now = Date.now();
    const day = 24 * 3600 * 1000;
    const workers = [], items = [], events = [];
    const live = list.filter(i => !['Canceled', 'Duplicate'].includes(i.status));
    for (const i of live) {
      const department = departmentOf(i);
      const labels = labelsOf(i);
      const open = !['completed', 'canceled'].includes(i.statusType);
      let role = '', status = '';
      if (i.status === 'In Progress') { role = 'Builder'; status = 'working'; }
      else if (i.status === 'In Review') { role = 'Verifier'; status = 'review'; }
      else if (i.completedAt && now - Date.parse(i.completedAt) < day) { role = 'Builder'; status = 'done'; }
      else if (open && (labels.includes('needs owner') || labels.includes('agent-blocked'))) { role = 'Owner'; status = 'blocked'; }
      if (role) workers.push({ id: 'linear:' + i.id, name: role + ' · ' + i.id, role, department, status,
        issue: i.id, updatedAt: i.updatedAt || '', task: i.title || '', source: 'Linear ticket state' });
      items.push({ id: i.id, title: i.title || i.id, department, status: i.status || 'Unknown',
        owner: typeof i.assignee === 'string' ? i.assignee : i.assignee?.name || 'Unassigned',
        url: /^https:\/\/linear\.app\//.test(i.url || '') ? i.url : '' });
      for (const [key, title] of [['completedAt', 'Completed'], ['startedAt', 'Started']]) {
        if (i[key]) events.push({ at: i[key], title: title + ' · ' + (i.title || i.id), issue: i.id, department });
      }
    }
    const rank = { 'In Progress': 0, 'In Review': 1, Todo: 2, Backlog: 3, Done: 4 };
    items.sort((a, b) => (rank[a.status] ?? 5) - (rank[b.status] ?? 5));
    events.sort((a, b) => b.at.localeCompare(a.at));
    const done = live.filter(i => i.statusType === 'completed').length;
    return {
      repo: REPO, feature: PROJECT, displayName: TITLE, asOf: new Date().toISOString(),
      departments: DEPARTMENTS.map(({ name, room, color }) => ({ name, room, color })),
      workers, items, events: events.slice(0, 60),
      evidence: [
        { label: 'Source', value: 'Linear project, read live with your own Linear connector every minute.' },
        { label: 'Progress', value: `${done} of ${live.length} tickets done (${Math.round(100 * done / Math.max(live.length, 1))}%), cancelled and duplicates left out.` },
        { label: 'Desks', value: 'A desk is a ticket being worked: In Progress builder, In Review verifier, done in the last 24 hours, or open and waiting on the owner.' },
      ],
    };
  }
  window.studioFeed = async () => {
    if (cache && Date.now() - cachedAt < REFRESH - 1000) return cache;
    try {
      cache = snapshot(await issues());
      cachedAt = Date.now();
      return cache;
    } catch (error) {
      const notice = document.getElementById('notice');
      if (notice) {
        notice.textContent = error?.message?.startsWith('Connect Linear') ? error.message
          : 'Could not read the Linear project just now. It will retry in a minute.';
        notice.dataset.source = 'feed';
        notice.hidden = false;
      }
      throw error;
    }
  };
})();
