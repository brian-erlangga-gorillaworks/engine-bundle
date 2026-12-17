// Adapted from Brian Erlangga’s Studio HQ. See studio.html for MIT license.
"use strict";
const get = id => document.getElementById(id);
function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function address(value) {
  if (typeof value !== "string" || !value.trim()) return "";
  try {
    const url = new URL(value);
    return !url.username && !url.password && ["http:", "https:"].includes(url.protocol) ? url.href : "";
  } catch {
    return "";
  }
}

function link(label, url, className) {
  const href = address(url);
  if (!href) return el("span", label, className);
  const a = el("a", label, className);
  a.href = href;
  a.rel = "noopener noreferrer";
  a.target = "_blank";
  return a;
}

function sprite(prop) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 256 133");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("preserveAspectRatio", "none");
  function layer(id, x = 0, y = 0) {
    const node = document.createElementNS(ns, "use");
    node.setAttribute("href", "#" + id);
    node.setAttribute("x", x);
    node.setAttribute("y", y);
    svg.append(node);
    return node;
  }
  layer("base");
  layer(prop);
  const desks = [128, 67, 189];
  const monitors = [];
  const staff = [];
  for (const x of desks) {
    layer("workstation", x);
    monitors.push(layer("screen-" + prop, x));
    layer("chair", x);
    const person = layer("worker", x);
    person.style.setProperty("--hair", ["#75475a", "#b7753c", "#38354d"][staff.length]);
    staff.push(person);
  }
  layer("plant", 8, 91);
  layer("plant", 221, 91);
  return { svg, monitors, staff };
}

const rooms = [
  ['Frontend','design','#8dccfc'], ['Backend','code','#83d7c5'], ['Design','art','#c8abfa'],
  ['QA','qa','#98d6b8'], ['Coordination','ops','#e0bd7a'], ['Unassigned','data','#e8ac8a']
];
const roomArt = ['design','code','art','qa','ops','data'];
const sample = [
  ['Mira','Builder','Frontend','Working','Weekly hours overview'],
  ['Kai','Builder','Backend','Working','Save a draft'],
  ['Aria','Designer','Design','In review','Daily entry layout'],
  ['Lin','Verifier','QA','Blocked','Phone keyboard test'],
  ['Eli','Coordinator','Coordination','Working','Release checklist'],
  ['Bea','Reviewer','Frontend','Done','Calendar navigation'],
  ['Sam','Builder','Backend','Working','Validate daily hours'],
  ['Jules','Tester','QA','Done','Desktop smoke test']
];
const demo = {
  repo:'Sample workspace', feature:'Timesheet editor', asOf:'Illustration only',
  workers:sample.map(([name,role,department,status],i)=>({name,role,department,status,issue:'DEMO-'+(101+i)})),
  items:sample.map(([owner,,department,status,title],i)=>({owner,department,status,title,id:'DEMO-'+(101+i)})),
  events:['Weekly overview ready for a first look','Draft storage checks started','Daily layout sent for review','Waiting for a test device','Release checklist updated','Calendar review complete']
    .map((title,i)=>({title,issue:'DEMO-'+(101+i),at:'14:'+ (52-6*i)})),
  evidence:[{label:'Desktop smoke test',value:'8 passed'},{label:'Phone keyboard',value:'Waiting for device'},
    {label:'Layout review',value:'In review'},{label:'Unit tests',value:'142 passed'}]
};
const served = ['http:','https:'].includes(location.protocol);
const statusGroups = new Map([
  ['working',/^(working|in progress|running|active|building)$/],['review',/^(review|in review|reviewing)$/],
  ['done',/^(done|ended|complete|completed|merged|closed)$/],['blocked',/^(blocked|hold|on hold)$/],
  ['failed',/^failed$/],['interrupted',/^interrupted$/],['stale',/^stale$/],
  ['waiting',/^waiting$/],['unknown',/^unknown$/],['ready',/^ready$/],['offline',/^offline$/]
]);
function group(status) {
  const key = status.toLowerCase().replace(/[-_]/g,' ');
  return [...statusGroups].find(([,pattern])=>pattern.test(key))?.[0] || 'other';
}
function normalize(raw) {
  const result = {};
  const fields = {
    proofs:'title kind issue revision status url',
    workers:'id name role department status issue updatedAt model recordedStatus source task origin',
    items:'id title department status owner url',
    events:'id at title issue workerId department role status source', evidence:'label value'
  };
  result.pc = !!(raw?.pc && typeof raw.pc==='object' && !Array.isArray(raw.pc));
  result.scope = result.pc && typeof raw.pc.scope==='string' ? raw.pc.scope : '';
  if (raw?.pc?.rootThreadId || result.scope==='root and descendants') result.scope='This chat and its child agents';
  if (!raw || !Object.keys(fields).some(key=>Array.isArray(raw[key]))) throw Error();
  function read(obj,key) {
    if (obj[key] == null) return '';
    if (!['string','number','boolean'].includes(typeof obj[key])) throw Error();
    return String(obj[key]).trim();
  }
  for(const key of ['repo','feature','asOf','displayName']) result[key] = read(raw,key);
  for(const [key,names] of Object.entries(fields)) {
    const list = raw[key] ?? [];
    if (!Array.isArray(list)) throw Error();
    result[key] = list.map(row=>{
      if (!row || typeof row!=='object' || Array.isArray(row)) throw Error();
      const obj = Object.fromEntries(names.split(' ').map(name=>[name,read(row,name)]));
      if (key==='workers'||key==='items') {
        obj.department ||= 'Unassigned';
        obj.status ||= 'Unknown';
      }
      return obj;
    });
  }
  result.rooms=[];
  if (Array.isArray(raw.departments)) {
    const seen=new Set();
    for (const row of raw.departments) {
      const name=typeof row?.name==='string'?row.name.trim():'';
      if (!/^[A-Za-z][A-Za-z0-9 &+\/-]{0,31}$/.test(name) || seen.has(name)) continue;
      seen.add(name);
      result.rooms.push([name, roomArt.includes(row.room)?row.room:'ops',
        /^#[0-9a-fA-F]{6}$/.test(row.color)?row.color:'#ffb18c']);
    }
    if (result.rooms.length && !seen.has('Unassigned')) result.rooms.push(rooms[rooms.length-1]);
  }
  result.paused=raw.runState==='paused';
  if (result.paused) {result.workers=[]; result.pc=false;}
  return result;
}
let data, mode, department='', filter='', selected='', visible=[], generation=0, timer, agents=false;
let manual=false;
const active=w=>w.status.toLowerCase()==='active';
const metrics = document.querySelector('.metrics');
const deskPages = new Map();
const dialog = document.querySelector('dialog');
const press = (node,pressed)=>node.setAttribute('aria-pressed',String(pressed));
const state = status=>el('span',status,'state '+group(status));
const keyFor = item=>item.id || item.name || item.title;
function usefulIssue(item) {
  return item.title && item.title.toLowerCase()!==item.id.toLowerCase();
}
function initialIssue(items) {
  const open=i=>group(i.status)!=='done' && !/^(cancelled|canceled|duplicate|archived|resolved|wontfix)$/i.test(i.status);
  return items.find(i=>usefulIssue(i) && open(i)) || items.find(usefulIssue) || items.find(open) || items[0];
}
function inspect(entry,isAgent) {
  manual=true;
  agents=isAgent;
  selected=keyFor(entry);
  if (department && entry.department!==department) department=entry.department;
  if (isAgent && filter!==group(entry.status)) filter='';
  render();
  get('expand').focus();
}
get('switch').onclick=()=>{agents=!agents; selected=''; manual=false; render();};
function choose(team,kind) {
  manual=false;
  department=team;
  if (kind!==filter) deskPages.clear();
  filter=kind;
  render();
}
function render() {
  const focused = document.activeElement;
  const parent = focused.closest('#floor,.metrics,#strip,#timeline,#stage,#expanded,#roster,#proofs');
  const focusKey = focused.dataset.key;
  const teams = new Map((data.rooms?.length?data.rooms:rooms).map(([name,icon,color])=>[name,{icon,color,staff:[]}]));
  for(const row of [...data.workers,...data.items]) {
    if (!teams.has(row.department)) teams.set(row.department,{icon:'ops',color:'#ffb18c',staff:[]});
  }
  for(const worker of data.workers) teams.get(worker.department).staff.push(worker);
  if (!teams.has(department)) department='';
  const staff = department ? teams.get(department).staff : data.workers;
  const list = staff.filter(w=>!filter || group(w.status)===filter);
  const buttons = {working:data.pc?'Active':'Working', review:'In review', done:data.pc?'Completed':'Done',
    blocked:'Blocked', interrupted:'Interrupted', failed:'Failed', stale:'Stale', waiting:'Waiting',
    ready:'Ready', offline:'Offline', unknown:'Unknown', other:'Other'};
  metrics.replaceChildren();
  for(const [key,label] of Object.entries(buttons)) {
    if (data.paused) break;
    const count = staff.filter(w=>group(w.status)===key).length;
    if (!count && filter!==key && !(data.pc?['working','done']:['working','review','done','blocked']).includes(key)) continue;
    const b = el('button');
    b.append(el('b',count),label);
    b.dataset.filter=b.dataset.key=key;
    b.setAttribute('aria-controls','roster');
    press(b,filter===key);
    b.onclick=()=>choose(department,filter===key?'':key);
    metrics.append(b);
  }
  get('floor').replaceChildren();
  const ordered=[...teams];
  if (data.pc) ordered.sort((a,b)=>b[1].staff.filter(active).length-a[1].staff.filter(active).length || b[1].staff.length-a[1].staff.length);
  for(const [name,team] of ordered) {
    const b = el('button',null,'room');
    b.dataset.key=name;
    b.style.setProperty('--team',team.color);
    const members = data.pc ? team.staff.filter(active) : team.staff.filter(w=>!filter || group(w.status)===filter);
    const pageCount = Math.ceil(members.length/3);
    const page = (deskPages.get(name) || 0) % (pageCount || 1);
    const shown = members.slice(page*3,page*3+3);
    const art = sprite(team.icon);
    art.staff.forEach((person,i)=>person.setAttribute('visibility',i<shown.length?'visible':'hidden'));
    art.monitors.forEach((monitor,i)=>monitor.setAttribute('class',i<shown.length?'screens':'vacant'));
    const head = el('span',null,'room-head');
    const tone = ['failed','blocked','working','review','interrupted','done'].find(s=>members.some(w=>group(w.status)===s));
    const issueCount=data.paused && data.items.filter(i=>i.department===name).length;
    const count=data.paused ? issueCount+(issueCount===1?' issue':' issues')
      : data.pc?members.length+' active / '+team.staff.length+' assigned':members.length;
    head.append(el('span',name),el('span',count,'room-count '+(tone||'')));
    b.append(head,art.svg);
    b.title=name+' · '+(data.pc || data.paused?count:count+' workers'+(filter?' · '+buttons[filter]:''));
    b.setAttribute('aria-label',b.title);
    b.setAttribute('aria-controls','roster stage');
    press(b,department===name);
    b.onclick=()=>choose(name===department?'':name,filter);
    const office=el('div',null,'office');
    office.append(b);
    if (pageCount>1) {
      office.classList.add('paged');
      const next=el('button',(page+1)+'/'+pageCount+' ›','page-desks');
      next.dataset.key='page-'+name;
      next.title='Next desks in '+name+' · Showing '+(page*3+1)+'–'+(page*3+shown.length)+' of '+members.length;
      next.setAttribute('aria-label',next.title);
      next.onclick=()=>{deskPages.set(name,(page+1)%pageCount); render();};
      office.append(next);
    }
    shown.forEach((w,i)=>{
      const desk=el('button',null,'station '+group(w.status));
      desk.dataset.key='station-'+keyFor(w);
      desk.style.left=[50,26,74][i]+'%';
      desk.title=[w.name,w.origin,w.role,w.model,w.status].filter(Boolean).join(' · ');
      desk.setAttribute('aria-label','Inspect '+desk.title);
      desk.onclick=()=>inspect(w,true);
      if (group(w.status)==='working' && (mode==='demo' || mode==='live' && data.pc)) {
        art.monitors[i].classList.add('lit');
        art.staff[i].classList.add('typing');
      }
      office.append(desk);
    });
    get('floor').append(office);
  }
  press(get('all'),!department && !filter);
  get('focus').textContent=data.pc?(department || 'All teams')+' roster':department || 'Worker check-ins';
  get('detail').textContent=list.length+' of '+staff.length+(filter?' · '+buttons[filter]:'');
  get('roster').replaceChildren();
  for(const w of list) {
    const row = el('li',null,'worker');
    row.style.setProperty('--team',teams.get(w.department).color);
    const name = w.name || w.id || 'Unknown';
    const who = el('div'), status = el('div',null,'status'), task = el('div',null,'task');
    const desk=el('button',name,'desk');
    desk.title='Inspect '+name;
    desk.dataset.key=keyFor(w);
    desk.onclick=()=>inspect(w,true);
    who.append(desk,el('small',w.department));
    status.append(state(w.status),el('small',w.updatedAt));
    task.append([w.origin,w.role || w.model,w.issue].filter(Boolean).join(' · '),el('small',w.id,'ticket'));
    row.append(el('span',name.slice(0,2).toUpperCase(),'avatar'),who,task,status);
    get('roster').append(row);
  }
  if (!list.length) get('roster').append(el('li','No matching worker check-ins.','empty'));
  const items = data.items.filter(i=>!department || i.department===department);
  visible = agents ? list : items;
  const ids = new Set([...items.map(i=>i.id),...staff.map(w=>w.issue)].filter(Boolean));
  if (!visible.some(i=>keyFor(i)===selected)) {manual=false; selected=visible.length?keyFor(visible[0]):'';}
  if (!agents && !manual && visible.length && mode!=='demo') selected=keyFor(initialIssue(visible));
  if (data.pc && agents && !filter && !manual) {
    const first=visible.find(active);
    selected=first?keyFor(first):'';
  }
  review();
  const teamIds = new Set(staff.map(w=>w.id).filter(Boolean));
  const events = data.events.filter(e=>!department || (e.department?e.department===department:
    e.workerId?teamIds.has(e.workerId):ids.has(e.issue)));
  get('eventCount').textContent=events.length+(events.length===1?' event':' events');
  get('timeline').replaceChildren();
  for(const event of events) {
    const li = el('li');
    const worker = event.workerId && data.workers.find(w=>w.id===event.workerId);
    const issue = event.issue && data.items.find(i=>i.id===event.issue);
    const tag = el(worker || issue?'button':'span',worker?.name || event.issue || '—','ticket');
    if (worker || issue) {
      tag.dataset.key=event.id || event.issue+event.at;
      tag.onclick=()=>inspect(worker || issue,!!worker);
    }
    const stamp=el('time',event.at.replace(/^(\d{4}-\d\d-\d\d)T(\d\d:\d\d:\d\d)(?:\.\d+)?Z$/,'$1 $2Z'));
    stamp.title=event.at;
    li.append(tag,el('span',event.title),stamp);
    get('timeline').append(li);
  }
  if (!events.length) get('timeline').append(el('p','No activity recorded.'));
  get('totals').replaceChildren();
  const totals = data.proofs.length || data.pc
    ? ['proven','pending','failed'].map(s=>[s,data.proofs.filter(p=>p.status===s).length])
    : [['Items',data.items.length],['In review',data.items.filter(i=>group(i.status)==='review').length],['Blocked',data.items.filter(i=>group(i.status)==='blocked').length]];
  for(const [title,n] of totals) {
    const box = el('div',n);
    box.append(el('small',title));
    get('totals').append(box);
  }
  get('proofs').replaceChildren();
  for(const status of ['failed','pending','proven']) {
    const proofs=data.proofs.filter(p=>p.status===status);
    if(!proofs.length) continue;
    get('proofs').append(el('li',status.toUpperCase()+' · '+proofs.length,'ticket'));
    for(const p of proofs) {
      const li=el('li');
      li.append(proofRow(p));
      get('proofs').append(li);
    }
  }
  for(const proof of data.evidence) {
    const li=el('li');
    li.append(el('strong',proof.label),el('span',proof.value));
    get('proofs').append(li);
  }
  if (!data.evidence.length && !data.proofs.length) get('proofs').append(el('p','No evidence recorded.'));
  if (parent) {
    const match=[...parent.querySelectorAll('a,button')].find(node=>node.dataset.key===focusKey);
    (match || (dialog.open?get('close'):get('all'))).focus({preventScroll:true});
  }
}
function renderPickup(queue) {
  const panel=get('pickup'), rows=get('queueRows');
  panel.hidden=!queue;
  rows.replaceChildren();
  if (!queue) return;
  const text=value=>typeof value==='string'?value.trim():'';
  const ids=value=>Array.isArray(value)?value.map(text).filter(Boolean):[];
  const slots=Number.isSafeInteger(queue.freeSlots) && queue.freeSlots>=0 ? queue.freeSlots : 'unknown';
  const estimate=queue.status==='pull-requests-unavailable' && slots!=='unknown';
  get('capacity').textContent=(estimate?'Estimated free slots':'Free slots')+' · '+slots;
  const captured=text(queue.capturedAt);
  get('ledgerState').textContent=['Saved ledger',text(queue.run),captured || 'Capture time unknown',
    text(queue.phase),text(queue.status).replaceAll('-',' '),text(queue.runHold)].filter(Boolean).join(' · ');
  const departments=new Map(data.items.map(i=>[i.id,i.department]));
  function add(entry,waiting) {
    const id=text(entry?.id);
    if (!id) return;
    const li=el('li');
    const rank=Number.isSafeInteger(entry.rank)?'#'+entry.rank:'Rank unknown';
    const label=el('span',(waiting?'Waiting':rank)+' · '+id,'ticket');
    const team=departments.get(id);
    if (team && team!=='Unassigned') label.append(el('small',team));
    const held=waiting || entry.status==='recorded-hold';
    const notes=[text(entry.recordedReason) || (held?'Hold reason unavailable':'Needs preflight')];
    if (entry.basis==='claimed') notes.unshift('Claimed');
    const open=ids(entry.openBlockers), unknown=ids(entry.unverifiedBlockers);
    if (open.length) notes.push('Open blockers · '+open.join(', '));
    if (unknown.length) notes.push('Unverified blockers · '+unknown.join(', '));
    li.append(label,el('span',notes.join(' / '),held?'hold':''));
    rows.append(li);
  }
  for (const entry of Array.isArray(queue.ranked)?queue.ranked:[]) add(entry,false);
  for (const entry of Array.isArray(queue.waiting)?queue.waiting:[]) add(entry,true);
  const candidates=ids(queue.foldCandidates);
  if (candidates.length) {
    const fold=el('li');
    fold.append(el('span','Planner review','ticket'),el('span',candidates.join(', ')));
    rows.append(fold);
  }
  if (!rows.childElementCount) rows.append(el('li','No recorded queue entries.','empty'));
}
function illustration(index) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('viewBox','0 0 480 254');
  svg.setAttribute('class','mock');
  svg.setAttribute('aria-label','Illustrative timesheet interface');
  svg.setAttribute('role','img');
  function draw(tag,attrs,text) {
    const node=document.createElementNS(svg.namespaceURI,tag);
    for(const [key,value] of Object.entries(attrs)) node.setAttribute(key,value);
    if (text) node.textContent=text;
    svg.append(node);
  }
  const box=(x,y,width,height,fill,rx=4)=>draw('rect',{x,y,width,height,fill,rx});
  const label=(x,y,text,size=11,fill='#344460',weight=550)=>draw('text',{x,y,fill,'font-size':size,'font-weight':weight},text);
  const accent=['#326cdd','#26766a','#7446b4'][index%3];
  box(0,0,480,254,'#f5f7fc',7);
  box(0,0,480,35,'#223052',6);
  label(16,22,'◈   HOURS',13,'#ffffff',750);
  label(104,22,'Timesheets       Reports       Team',10,'#c8d2e5');
  label(371,22,'DESIGN SAMPLE',10,'#afd8ff');
  label(19,65,'My timesheet',18,'#17274a',700);
  label(316,64,'‹     07 – 13 Dec 2026     ›',12);
  box(17,82,446,120,'#ffffff');
  label(30,104,'Project');
  label(30,136,'Design');
  label(30,169,'Development');
  for(let i=0;i<5;i++) {
    const x=143+i*53;
    label(x,104,['Mon','Tue','Wed','Thu','Fri'][i]);
    box(x-5,117,40,26,'#eaf0fa');box(x-5,150,40,26,'#eaf0fa');
    label(x+10,135,'2');label(x+10,168,'6');
  }
  label(412,104,'Total');label(415,135,'10h');label(415,168,'30h');
  label(19,232,'40 hours   ·   Draft',12,accent);
  box(350,213,112,29,accent);label(376,232,'Save draft',12,'white');
  return svg;
}
function displayTime(value) {
  const date = new Date(value);
  if (!value || Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, {month:'short', day:'numeric', hour:'numeric', minute:'2-digit', second:'2-digit'});
}
function workerDetail(w) {
  const card=el('article',null,'profile');
  const line=el('div',null,'caption');
  line.append(el('span',[w.origin,w.department].filter(Boolean).join(' · '),'ticket'),state(w.status));
  card.append(line,el('h3',w.name || w.id),el('p','Role · '+(w.role || 'Unassigned')+(w.model?'  /  '+w.model:'')));
  if (w.task) card.append(el('strong',w.task));
  if (w.recordedStatus && w.recordedStatus!==w.status) card.append(el('p','Last recorded state · '+w.recordedStatus));
  if (w.updatedAt) {
    const seen = el('time', 'Last change · '+displayTime(w.updatedAt));
    seen.title=w.updatedAt;
    card.append(seen);
  }
  if (w.source) card.append(el('small',w.source));
  const assignment=w.issue && data.items.find(i=>i.id===w.issue);
  if (assignment) {
    const jump=el('button',w.issue+' · '+assignment.title+' ↗','ticket');
    jump.dataset.key=w.issue;
    jump.onclick=()=>{if(dialog.open) dialog.close();inspect(assignment,false);};
    card.append(jump);
  } else if(w.issue) card.append(el('span',w.issue,'ticket'));
  const recent=data.events.filter(e=>w.id && e.workerId===w.id);
  for(const e of recent.slice(0,3)) card.append(el('p',[displayTime(e.at),e.title].filter(Boolean).join(' · '),'turn'));
  return card;
}
function detail(item) {
  const article=el('article');
  if (!item && agents && data.pc && (!filter || filter==='working')) {
    article.append(el('h3','No active turns'+(department?' in '+department:'')),el('p','Choose a worker from the roster to see their last recorded turn.'));
    return article;
  }
  if (!item) return el('p',agents?'No matching worker check-ins.':'No items in this department.','empty');
  if (agents) return workerDetail(item);
  article.append(el('span',[item.id,item.department].filter(Boolean).join('  /  '),'ticket'),el('h3',item.title),state(item.status));
  article.append(el('p','Owner · '+(item.owner || 'Unassigned')));
  for(const w of data.workers.filter(w=>w.issue && w.issue===item.id)) article.append(el('p',[w.name,w.role,w.status,w.updatedAt].filter(Boolean).join(' · ')));
  for(const proof of data.proofs.filter(p=>p.issue && p.issue===item.id)) article.append(proofRow(proof));
  if (address(item.url)) article.append(link('Open issue ↗',item.url));
  return article;
}
function proofRow(p) {
  const row=el('div');
  row.append(link(p.title || p.issue,p.url,'ticket'),el('p',[p.issue,p.kind,p.status,p.revision].filter(Boolean).join(' · ')));
  return row;
}
function review() {
  const index=visible.findIndex(i=>keyFor(i)===selected), item=visible[index];
  get('pane').textContent=get('dialogTitle').textContent=agents?'Agent activity':'Feature review';
  get('switch').hidden=!data.workers.length || !data.items.length;
  get('switch').textContent=agents?'Items':'Agents';
  get('strip').setAttribute('aria-label',agents?'Workers':'Work items');
  get('counter').textContent=item?(index+1)+' / '+visible.length:'';
  get('next').hidden=get('prev').hidden=!item || visible.length<2;
  get('expand').hidden=!item;
  get('stage').replaceChildren(item && mode==='demo' && !agents?illustration(data.items.indexOf(item)):detail(item));
  get('caption').replaceChildren();
  if(item && !agents) get('caption').append(el('h3',item.title),state(item.status));
  get('caption').hidden=agents || mode!=='demo';
  if(dialog.open) get('expanded').replaceChildren(detail(item));
  const strip=get('strip');
  const focus=strip.contains(document.activeElement);
  strip.replaceChildren();
  visible.forEach((entry,i)=>{
    const b=el('button',agents?entry.name || entry.id:entry.id || entry.title,group(entry.status));
    b.append(el('small',agents?entry.status:data.paused && usefulIssue(entry)?entry.title:entry.department));
    b.title=agents?[entry.name,entry.model,entry.status].filter(Boolean).join(' · '):entry.title;
    b.dataset.key=keyFor(entry);
    press(b,i===index);
    b.onclick=()=>{manual=true;selected=keyFor(entry);review();};
    strip.append(b);
  });
  const chosen=strip.children[index];
  if(chosen) {
    strip.scrollLeft=chosen.offsetLeft-strip.firstElementChild.offsetLeft;
    if(focus) chosen.focus({preventScroll:true});
  }
}
for(const [id,step] of [['prev',-1],['next',1]]) get(id).onclick=()=>{
  manual=true;
  const index=visible.findIndex(i=>keyFor(i)===selected);
  selected=keyFor(visible[(index+step+visible.length)%visible.length]);
  review();
};
get('expand').onclick=()=>{manual=true;dialog.showModal();review();};
get('close').onclick=()=>dialog.close();
get('all').onclick=()=>choose('','');
get('people').onclick=()=>{
  const open=document.querySelector('.teams').classList.toggle('large');
  get('people').setAttribute('aria-expanded',open);
  get('people').textContent=open?'Collapse ↙':'Roster ↗';
};
function signal(text,tone) {
  if (get('connection').textContent!==text) get('connection').textContent=text;
  get('connection').className=tone;
}
function show(raw,source) {
  const next=normalize(raw);
  next.loops=Array.isArray(raw.loops)?raw.loops:null;
  next.source=raw.source && typeof raw.source==='object'?raw.source:null;
  next.qa=raw.qa && typeof raw.qa==='object'?raw.qa:null;
  if (source==='live' && raw.pickup?.source==='saved-engine-ledger') next.pickup=raw.pickup;
  const reset=mode!==source || source!=='live' || data.pc!==next.pc || data.feature!==next.feature || data.paused!==next.paused;
  if(next.pc) next.workers.sort((a,b)=>Number(active(b))-Number(active(a)));
  if(reset) {
    manual=false; agents=next.pc;
    deskPages.clear();
    department=filter=selected='';
  }
  if(!next.items.length || !next.workers.length) agents=next.pc || next.workers.length>0;
  const changed=reset || document.body.classList.contains('disconnected') || JSON.stringify({...data,asOf:''})!==JSON.stringify({...next,asOf:''});
  data=next;
  mode=source;
  document.body.classList.toggle('pc',data.pc);
  document.body.classList.toggle('paused',data.paused);
  if (data.paused) {
    document.querySelector('.teams').classList.remove('large');
    get('people').setAttribute('aria-expanded','false');
    get('people').textContent='Roster ↗';
  }
  get('pauseInfo').hidden=!data.paused;
  const feature=data.displayName || (!data.pc && data.feature) || 'Feature Studio HQ';
  get('brandName').hidden=feature.toLowerCase()==='feature studio hq';
  document.querySelector('h1').textContent=feature;
  document.title=get('brandName').hidden?feature:feature+' · Feature Studio HQ';
  get('project').textContent=[data.repo,data.pc?data.scope:''].filter(Boolean).join(' · ');
  get('project').title=get('project').textContent;
  const now=new Date().toLocaleTimeString();
  get('updated').textContent=source==='live'?'Checked '+now:data.asOf || 'Snapshot time unavailable';
  get('source').textContent=(data.repo || 'Studio HQ')+' · Read only';
  get('checked').textContent=mode==='live'?'Snapshot '+data.asOf+' · 2s refresh':'Local only';
  get('reset').hidden=mode==='live' || (!served && mode==='demo');
  get('reset').textContent=served?'Go live':'Demo';
  document.body.classList.remove('disconnected');
  if (data.paused) signal('Paused','review');
  else if (mode==='live') signal(window.studioFeedLabel || (data.pc?'Local Codex':'Live local feed'),'pass');
  else signal(mode==='demo'?'Illustrative snapshot':'Imported snapshot','review');
  if(typeof renderOverview==='function') renderOverview(raw);
  if (changed) {
    if(typeof renderLoops==='function') renderLoops();
    if(typeof renderDesk==='function') renderDesk();
    renderPickup(data.pickup);
    render();
  }
}
async function poll() {
  const token=++generation;
  clearTimeout(timer);
  try {
    if (typeof window.studioFeed==='function') {
      // A host page (e.g. a published artifact) supplies the snapshot instead of the loopback server.
      const raw=await window.studioFeed();
      if (token===generation) {
        show(raw,'live');
        if(get('notice').dataset.source==='feed') get('notice').hidden=true;
      }
      return;
    }
    const response=await fetch('/api/snapshot',{cache:'no-store',redirect:'error',signal:AbortSignal.timeout(8000)});
    if (!response.ok) {
      if (response.status===503 && response.headers.get('Content-Type')?.includes('application/json')) {
        const body=await response.json();
        if(token===generation && typeof body.error==='string') {
          get('notice').textContent=body.error;
          get('notice').hidden=false;
          get('notice').dataset.source='feed';
        }
      }
      throw Error();
    }
    const raw=await response.json();
    if (token===generation) {
      show(raw,'live');
      if(get('notice').dataset.source==='feed') get('notice').hidden=true;
    }
  } catch {
    if(token!==generation) return;
    document.body.classList.add('disconnected');
    if(data && typeof renderLoops==='function') renderLoops();
    signal(mode==='live'?'Refresh failed · last snapshot':mode==='file'?'Offline · imported snapshot':mode==='demo'?'Offline · illustrative snapshot':'Live feed unavailable','fail');
  } finally {
    if (token===generation) timer=setTimeout(poll,window.studioFeedInterval || 2000);
  }
}
get('load').onclick=()=>get('file').click();
get('file').onchange=async e=>{
  const file=e.target.files[0];
  if(!file) return;
  e.target.value='';
  try {
    const raw=JSON.parse(await file.text());
    show(raw,'file');
    ++generation;
    clearTimeout(timer);
    get('notice').hidden=true;
  } catch {
    get('notice').textContent='Could not load this file. Choose a Feature Studio JSON snapshot.';
    get('notice').dataset.source='file';
    get('notice').hidden=false;
  }
};
get('reset').onclick=()=>{get('notice').hidden=true; if(served) poll(); else show(demo,'demo');};
if(served && new URLSearchParams(location.search).get('demo')!=='1') {
  signal('Connecting','review');
  poll();
} else show(demo,'demo');
