(()=>{
'use strict';
const $=id=>document.getElementById(id);
const mars='87abf248-a69a-4a73-9e89-212f26f3b3f8',pdf='61338758-fba1-4b8b-a7a1-ccdb324de6a1',notes='f60c1b16-de3c-4360-8667-037b25b3a3a9';
const planTitle=document.querySelector('.proposalTitle[data-project]');
const planProject=planTitle?.dataset.project;
// A direct link to the static review must work offline without starting the live controllers.
if(location.hash==='#ticket-plan'){
 document.title='Ticket proposal · North Star';
 if(planProject===notes)$('proposalBack').href='/#notes-build';
 window.addEventListener('hashchange',()=>location.reload(),{once:true});
 return;
}
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
const teamName=t=>t.key==='USS'?'USS Enterprise':t.name.charAt(0).toUpperCase()+t.name.slice(1);
const projectName=p=>p.id===notes?'Notes search':p.name;
const icons={
 work:'M3 13l3-9h12l3 9v7H3z M3 13h5l2 3h4l2-3h5',
 loops:'M4 11a8 8 0 0114-5l2 2 M20 3v5h-5 M20 13a8 8 0 01-14 5l-2-2 M4 21v-5h5 M9 12l2 2 4-4',
 stats:'M4 20V9m5 11V4m6 16v-7m5 7V7',
 fleet:'M3 3h18v7H3z M3 14h18v7H3z M6 6.5h2 M6 17.5h2',
 down:'M6 9l6 6 6-6',right:'M9 6l6 6-6 6',plus:'M12 5v14M5 12h14',out:'M6 18L18 6M7 6h11v11',
 check:'M4 12l5 5L20 6',hold:'M12 3L2 20h20z M12 9v4m0 3v.1',
 preview:'M3 5h18v14H3z M3 16l6-6 4 4 3-3 5 5M16 8h.1',
 doc:'M5 3h9l5 5v13H5z M14 3v6h5M9 13h6M9 17h5',
 project:'M12 3L2 8l10 5 10-5z M2 12l10 5 10-5M2 16l10 5 10-5',
 bug:'M6 9h12v6a6 6 0 01-12 0z M9 9V7a3 3 0 016 0v2 M6 11L3 8m15 3 3-3M6 14H2m16 0h4M6 17l-3 3m15-3 3 3M12 15v6',
 refresh:'M20 10a8 8 0 10-1 7M20 4v6h-6',clock:'M12 3a9 9 0 100 18 9 9 0 100-18M12 7v5l3 2',
 play:'M6 4l14 8-14 8z',review:'M2 12Q12 -2 22 12Q12 26 2 12z M12 9a3 3 0 100 6 3 3 0 100-6',
 search:'M10 3a7 7 0 100 14 7 7 0 100-14 M15 15l6 6',pause:'M8 5v14 M16 5v14',
 user:'M12 3a4 4 0 100 8 4 4 0 100-8 M4 21v-2a8 6 0 0116 0v2',dot:'M12 4a8 8 0 100 16 8 8 0 100-16'
};
const ic=k=>'<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+icons[k]+'"/></svg>';
const opt=(id,text,sel)=>'<option value="'+esc(id)+'" '+(String(id)===String(sel)?'selected':'')+'>'+esc(text)+'</option>';
function link(url,title,cls='link'){
 try{const u=new URL(url);if(u.protocol!=='https:'||u.username||u.password)return '';
 return '<a href="'+esc(u.href)+'" class="'+cls+'" target="_blank" rel="noopener noreferrer">'+esc(title)+ic('out')+'</a>'}catch{return ''}
}
const when=t=>new Date(t).toLocaleString(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});
function elapsed(s){return s==null?'—':s<1?'<1s':s<60?Math.round(s)+'s':s<3600?Math.round(s/60)+'m':s<86400?Math.floor(s/3600)+'h '+Math.floor(s/60%60)+'m':Math.floor(s/86400)+'d '+Math.floor(s/3600%24)+'h'}
const a={area:'work',teams:[],projects:[],pins:[],scope:'team',team:null,user:{},data:null,filter:null,more:false,mine:false,selected:null,fleet:null,runs:null,arc:null};
let seq=0,modalSeq=0,toastTimer,loopTimer,activeRun,demotimer,sim=null,posting=false;
const scopeNames=new Map([['project/'+notes,'Notes search'],['project/'+pdf,'PDF Timesheet Import']]);
function pref(id){return 'desk.v2.'+a.user.id+'.'+id}
function get(k,d){try{return JSON.parse(localStorage.getItem(pref(k)))??d}catch{return d}}
function save(k,v){try{localStorage.setItem(pref(k),JSON.stringify(v))}catch{}}
function remember(){save('team',a.team.id);save(a.team.id,{pins:a.pins,mode:a.scope,mine:a.mine})}
const project=()=>a.projects.find(p=>p.id===a.scope);
const scopeName=()=>a.scope==='team'?'All team issues':a.scope==='bugs'?'Bugs':projectName(project()||{name:'Project'});
const statusTags=new WeakMap(),pendingReads=new Map(),recentViews=new Map();
let readEpoch=0;
function invalidateViews(){
 readEpoch++;
 recentViews.clear();
 pendingReads.clear();
}
async function requestData(path,body,prior){
 const headers={'X-Desk':body?'draft':'read'};
 if(!body&&path==='runs')headers['X-North-Star-Captures']='digest';
 if(body)headers['Content-Type']='application/json';
 if(prior&&statusTags.has(prior))headers['If-None-Match']=statusTags.get(prior);
 const options={headers,method:body?'POST':'GET'};
 if(body)options.body=JSON.stringify(body);
 else if(typeof AbortSignal!=='undefined'&&AbortSignal.timeout)
  options.signal=AbortSignal.timeout(['runs','fleet'].includes(path)?8000:path==='arc'?110000:45000);
 const r=await fetch('/api/'+path,options);
 if(r.status===304&&prior)return prior;
 if(!r.ok)throw Error(String(r.status));
 const data=await r.json();
 const tag=path==='runs'&&r.headers?.get('ETag');
 if(tag)statusTags.set(data,tag);
 return data;
}
function api(path,body){
 // Never coalesce mutations or a fresh status check after a mutation.
 if(body||path==='runs'||path==='fleet')return requestData(path,body);
 if(pendingReads.has(path))return pendingReads.get(path);
 const key=pref(path),cached=recentViews.get(key);
 if(cached&&cached.until>Date.now())return Promise.resolve(cached.data);
 const epoch=readEpoch;
 const promise=requestData(path).then(data=>{
  if(epoch===readEpoch&&!data.error&&/^(team|projects|project|issue|resources)\//.test(path)){
   if(recentViews.size>=16)recentViews.delete(recentViews.keys().next().value);
   recentViews.set(key,{data,until:Date.now()+15000});
  }
  return data;
 }).finally(()=>{if(pendingReads.get(path)===promise)pendingReads.delete(path)});
 pendingReads.set(path,promise);
 return promise;
}
function toast(text){$('message').hidden=false;$('message').textContent=text;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('message').hidden=true,3800)}
function modal(title,html,kind=''){
 ++modalSeq;$('dialog').className=kind;$('modal-title').textContent=title;$('modal').innerHTML=html;
 if(!$('dialog').open)$('dialog').showModal();$('dialog').scrollTop=0;return modalSeq;
}
function close(){modalSeq++;$('dialog').close()}
function badge(item){
 if(!item)return ic('project');
 const emoji={':ringed_planet:':'🪐',':bird:':'🐦',':rocket:':'🚀',':bug:':'🐛',':sparkles:':'✨'};
 const glyph=emoji[item.icon]||(/^\p{Extended_Pictographic}/u.test(item.icon||'')?item.icon:null);
 if(glyph)return '<i class="emoji" aria-hidden="true">'+esc(glyph)+'</i>';
 const paths={
 Europe:'M12 2a10 10 0 100 20 10 10 0 100-20M3 9l5-1 3-5m-6 9 4 2 3 6 3-6-2-3-4-1m11-4-5 1 2 3 4 1',
 Megaphone:'M3 9h4l13-6v17L7 15H3zM7 9v6l2 6H6l-2-6',
 Brain:'M12 6a4 4 0 00-8 1 5 5 0 000 9 4 4 0 008 1V6a4 4 0 018 1 5 5 0 010 9 4 4 0 01-8 1M4 7l3 2M4 16l3-2M20 7l-3 2M20 16l-3-2',
 Union:'M2 4h12v6h8v11H9v-6H2z',Image:icons.preview,
 Calculator:'M5 3h14v18H5zM8 7h8M9 12h.1M15 12h.1M9 16h.1M15 16h.1',
 Connected:'M4 5h6v6H4zM14 14h6v6h-6zM10 8h7v6',Notified:'M5 17h14l-1-7a6 6 0 00-12 0zM10 20h4'
 };
 const c=/^#[\da-f]{6}$/i.test(item.color)?item.color:'#899bbd';
 return '<svg class="glyph" width="19" height="19" viewBox="0 0 24 24" aria-hidden="true"><path fill="'+c+'" fill-opacity=".35" stroke="'+c+'" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="'+(Object.hasOwn(paths,item.icon)?paths[item.icon]:'M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5m-9 5v10')+'"/></svg>';
}
function skyline(){
 const planet=a.team.id===mars;
 const colors=planet?['#fff2ac','#ff945c','#ed5236','#a02e41','#311c40']:['#b8fff3','#52d0dc','#407ae2','#424290','#171833'];
 return '<svg class="sky" viewBox="0 0 540 94" preserveAspectRatio="xMaxYMid slice" aria-hidden="true">'+
 '<defs><radialGradient id="planet" cx=".35" cy=".1" r=".82">'+colors.map((c,i)=>'<stop offset="'+[0,.21,.5,.69,.96][i]+'" stop-color="'+c+'"/>').join('')+'</radialGradient><clipPath id="orb"><circle cx="358" cy="142" r="132"/></clipPath><radialGradient id="glow"><stop stop-color="'+colors[2]+'" stop-opacity=".7"/><stop offset="1" stop-color="'+colors[2]+'" stop-opacity="0"/></radialGradient></defs>'+
 '<ellipse cx="355" cy="96" rx="214" ry="135" fill="url(#glow)"/>'+
 Array.from({length:62},(_,i)=>'<circle fill="white" fill-opacity="'+(.24+i%5/8)+'" cx="'+((i*113)%537)+'" cy="'+(i*i*31%89)+'" r="'+(i%7===0?1:.55)+'"/>').join('')+
 '<circle cx="358" cy="142" r="132" fill="url(#planet)" stroke="'+colors[1]+'" stroke-width="1.2"/>'+
 '<g clip-path="url(#orb)" fill="'+colors[4]+'" opacity=".22" transform="rotate(-13 358 75)"><path d="M239 46l50-12 32 11 23-2 29 9-13 7-48-5-28 4-42 16zM220 87l68-16 31 1 38-8 46 18-48-5-33 17-51-4-31 8zM405 24l-27 15 24 16 20 38 47-14-26-42z"/><ellipse cx="349" cy="35" rx="13" ry="4"/><ellipse cx="389" cy="76" rx="10" ry="5"/></g>'+
 '<path d="M138 104Q305 75 494 0" stroke="#fffcde" stroke-opacity=".64" fill="none"/><circle cx="449" cy="17" r="3.3" fill="#fff9dd"/>'+
 '<path fill="#172344" opacity=".64" d="M0 90l108-8 74 3 30-10 35 8 15-5 48 12 85-12 31-12 54 8 60-24v44H0z"/><path fill="#111933" d="M0 94l200-5 40-4 73 9 105-12 53-18 20 4 49-9v35z"/></svg>';
}
function pickRow(action,id,label,icon,selected=false,sub=''){
 return '<button class="pick" data-'+action+'="'+esc(id)+'" aria-pressed="'+selected+'">'+(icon==='project'?badge(action==='team'?a.teams.find(t=>t.id===id):a.projects.find(p=>p.id===id)):ic(icon))+'<span>'+esc(label)+(sub?'<small>'+esc(sub)+'</small>':'')+'</span>'+(selected?ic('check'):'')+'</button>';
}
function teamPicker(){modal('Switch Linear team',a.teams.map(t=>pickRow('team',t.id,teamName(t),'project',a.team?.id===t.id,t.key)).join(''))}
function projects(){
 const rows=pickRow('scope','team','All team issues','work',a.scope==='team')+pickRow('scope','bugs','Bugs','bug',a.scope==='bugs');
 return rows+'<div class="eyebrow railcap">Projects</div>'+a.pins.map(k=>a.projects.find(p=>p.id===k)).filter(Boolean).map(p=>pickRow('scope',p.id,projectName(p),'project',a.scope===p.id)).join('')+
 '<button class="pick add" data-add="1">'+ic('plus')+'Add project</button>';
}
function pinPicker(){
 modal('Add a Linear project','<input id="search" type="search" placeholder="Search '+esc(teamName(a.team))+' projects" aria-label="Search projects"><div id="choices"></div>');
 const list=()=>{$('choices').innerHTML=a.projects.filter(p=>p.name.toLowerCase().includes($('search').value.toLowerCase())).map(p=>pickRow('pin',p.id,p.name,'project',a.pins.includes(p.id),p.status?.name)).join('')||'No matching projects'};
 $('search').oninput=list;list();$('search').focus();
}
// Keep the project proposal available independently of tracker and worker status.
let openingBuild=location.hash==='#notes-build';
function showPlanLink(){
 const scope=openingBuild&&a.scope==='team'&&(!a.team||a.team.id===mars)?notes:a.scope;
 const visible=planProject===scope&&['work','loops'].includes(a.area);
 $('proposalNotice').hidden=!visible;
 if(visible)$('proposalName').textContent=planTitle.textContent+' · Proposed work plan';
}
function shell(){
 showPlanLink();
 $('areas').innerHTML=[['work','Tickets'],['loops','Build & tests'],['stats','Progress'],['fleet','Machines']].map(([id,t])=>'<button data-area="'+id+'" aria-pressed="'+(a.area===id)+'">'+ic(id)+'<span>'+t+'</span>'+(id==='fleet'&&a.runs?.busy?'<i></i>':'')+'</button>').join('');
 if(!a.team)return;
 $('shell').classList.toggle('mars',a.team.id===mars);
 if($('sky').dataset.team!==a.team.id){$('sky').innerHTML=skyline();$('sky').dataset.team=a.team.id}
 $('team').innerHTML=(a.team.id===mars?'<i class="marsLogo"></i>':badge(a.team))+'<span>'+esc(teamName(a.team))+'</span>'+ic('down');
 $('projects').innerHTML=projects();
 $('context').innerHTML=a.area==='fleet'?'All machines':badge(project()||a.team)+'<span>'+esc(scopeName())+'</span>'+ic('down');
 $('context').disabled=a.area==='fleet';
 $('sync').textContent=a.area==='fleet'?'Azure Arc':a.data?.at?(a.data.error?'Cached · ':'Linear · ')+new Date(a.data.at).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'}):'';
}
function retry(){
 if(a.area==='fleet')return fleet();
 if(a.area==='loops'&&(a.scope===notes&&a.runs||a.scope!==notes&&project())){
  $('sync').textContent='Linear unavailable';
  return loops();
 }
 $('page').innerHTML='<div class="empty">Can’t load this view. Use Refresh to retry.</div>'}
function projectLink(){
 if(location.hash==='#pdf-build')return {team:mars,id:pdf};
 const hit=/^#project-build\/([a-f0-9-]{36})\/([a-f0-9-]{36})$/.exec(location.hash);
 return hit&&hit[2]!==notes?{team:hit[1],id:hit[2]}:null;
}
async function openVerification(route){
 const t=a.teams.find(team=>team.id===route.team);
 if(!t){$('page').textContent='This project’s team is unavailable.';return}
 if($('dialog').open)close();
 stopSimulation();openingBuild=false;activeRun=null;a.area='loops';window.scrollTo(0,0);
 if(a.team?.id!==t.id||!a.projects.some(p=>p.id===route.id))return team(t,route.id);
 if(!a.pins.includes(route.id))a.pins.push(route.id);
 return scope(route.id);
}
async function init(){
 try{
 const w=await api('workspace');if(!w.teams?.length)throw Error();
 a.teams=w.teams;a.user=w.viewer;
 $('initials').textContent=w.viewer.name.split(' ').map(x=>x[0]).slice(0,2).join('');
 $('name').textContent=w.viewer.name;
 w.teams.forEach(t=>scopeNames.set('team/'+t.id,teamName(t)+' · Team'));
 const route=projectLink();
 if(route)return openVerification(route);
 const buildLink=openingBuild&&location.hash==='#notes-build';
 await team(w.teams.find(t=>t.id===(buildLink?mars:get('team',mars)))||w.teams[0],buildLink?notes:null);
 }catch{retry()}
}
async function team(t,target=null){
 const n=++seq;a.team=t;a.data=null;a.projects=[];a.pins=[];a.scope=target||'team';shell();
 if(!keepVerifiedResult())paint();
 try{
 const p=await api('projects/'+t.id);if(seq!==n)return;if(!p.projects)throw Error();
 a.projects=p.projects;const prev=get(t.id,{});
 a.pins=(Array.isArray(prev.pins)?prev.pins:(t.id===mars?[pdf,notes]:[])).filter(id=>a.projects.some(p=>p.id===id));
 a.projects.forEach(p=>scopeNames.set('project/'+p.id,projectName(p)));
 a.mine=prev.mine===true;
 if(target&&target!==notes&&!a.projects.some(p=>p.id===target)){
  $('page').textContent='This project is unavailable. Check team access or choose another project.';return;
 }
 if(target&&a.projects.some(p=>p.id===target)){
  if(!a.pins.includes(target))a.pins.push(target);
  return await scope(target);
 }
 await scope([...a.pins,'team','bugs'].includes(prev.mode)?prev.mode:a.pins[0]||'team');
 }catch{if(n===seq)retry()}
}
function keepVerifiedResult(){
 return !setupNotes()&&a.area==='loops'&&a.scope===notes&&a.runs?.build?.info?.verified&&
  document.querySelector('.proofDone')&&!sim;
}
async function scope(id){
 mountedProject=null;openingBuild=false;
 const n=++seq;a.scope=id;a.data=null;a.filter=null;a.selected=null;a.more=false;remember();shell();if(!keepVerifiedResult())paint();
 try{
 const d=await api(project()?'project/'+id:'team/'+a.team.id);
 if(n!==seq)return;if(!d.issues)throw Error();a.data=d;shell();if(!keepVerifiedResult())paint();
 }catch{if(n===seq&&a.area!=='fleet')retry()}
}
function paint(){
 if(a.area==='fleet')return fleet();
 if(a.area==='loops'&&(a.scope===notes&&a.runs||a.scope!==notes&&project()))return loops();
 if(!a.data){$('page').innerHTML='<div class="empty">Loading Linear…</div>';return}
 if(a.area==='stats')return stats();
 if(a.area==='loops')return loops();
 work();
}
function mode(id){
 if(id==='loops'&&a.area==='fleet'&&openingBuild&&a.fleet?.machines.some(m=>m.scope==='project/'+notes))return gotoNotes();
 if(id!=='loops')mountedProject=null;
 if(id==='fleet')loadArc();
 clearTimeout(demotimer);sim=null;a.area=id;activeRun=null;shell();paint();window.scrollTo(0,0);
}
function top(title,tools=''){document.title=title+' · North Star';return '<div class="between viewtitle"><h1>'+esc(title)+'</h1>'+tools+'</div>'}
function mockButton(){
 const p=a.data?.previews?.[0];
 return p?'<button class="mock" data-mock="0"><img src="'+p.path+'" alt=""><span>'+(p.version?'Prototype '+esc(p.version):'Prototype')+'</span>'+ic('right')+'</button>':'';
}
function mock(idx){
 const p=a.data.previews[idx];
 modal(projectName(project())+' · '+(p.version?'Approved prototype '+p.version:'Prototype'),'<div class="between"><div class="flex version">'+a.data.previews.map((x,n)=>'<button data-mock="'+n+'" aria-pressed="'+(n===idx)+'">'+esc(x.title)+'</button>').join('')+'</div><button id="feedback">Give feedback</button></div><div id="note"></div><img class="proof" alt="Prototype '+esc(p.title)+'" src="'+p.path+'"><div class="between sub"><small>'+(p.url?'Shared on Linear':'On this computer')+' · '+esc(p.title)+'</small>'+link(p.url||project().url,p.url?'Open mock document':'Open project')+'</div>','wide');
 $('feedback').onclick=()=>{
  $('note').innerHTML='<label>What should change?<textarea id="comment" rows="3" placeholder="Describe the change to the mock or specification."></textarea></label><div class="flex"><button class="primary" id="copy">Copy for Claude or Codex</button><small id="copyState">Paste into your development chat to review. Nothing is sent automatically.</small></div>';
  $('comment').focus();
  $('copy').onclick=async()=>{
   const text=$('comment').value.trim();
   if(!text){$('comment').focus();return}
   const prompt=['Project '+projectName(project())+' · '+project().url,'Prototype · '+(p.version?p.version+' · ':'')+p.title,text,'Compare this feedback with the approved mock and spec. Show the proposed changes, impacted tickets and acceptance checks for review before starting any build.'].join('\n\n');
   try{await navigator.clipboard.writeText(prompt);$('copyState').textContent='Copied. Paste into your project chat.'}
   catch{$('comment').value=prompt;$('comment').select();$('copyState').textContent='Copy the selected text and paste it into your project chat.'}
  };
 };
}
function projectActions(){
 if(!project())return '';
 const info=a.data?.catalog||{},sample=info.defaults?.find(d=>d.prototype);
 return '<div class="projectActions">'+(a.scope===notes&&a.area==='work'?'<button class="primary" id="gotoNotes">'+ic('play')+'Open build</button>':'')+(a.scope===notes?'<button class="outline" id="handoff">'+ic('fleet')+'Rehearse handoff</button>':'')+
 (a.scope!==notes&&project()&&a.area==='work'?'<button class="primary" id="verifyProject">View build and tests</button>':'')+
 (a.scope===pdf?'<button class="outline" id="local">Check local services</button>':'')+
 (a.scope===pdf&&a.runs?.pdfRun?.state==='running'?'':'<button class="outline" id="'+(a.scope===notes?'local':'runRepo')+'">'+ic('play')+'Run locally</button>')+
 (a.scope===notes?'<button class="link" id="runRepo">Run from GitHub</button>':'')+
 (sample?'<button class="outline" id="teamDemo">'+ic('preview')+'Team prototype</button>':'')+
 '</div>'+designLinks(info,a.scope===pdf);
}
function designLinks(info,history){
 const links=(info.designs||[]).map((u,i)=>link(u,info.designLabels?.[u]||'Design '+(i+1))).filter(Boolean);
 if(!links.length)return '';
 return history?'<details class="designHistory"><summary>Earlier designs on Linear</summary>'+links.join('')+'</details>':'<div class="projectActions">'+links.join('')+'</div>';
}
function teamDemo(){
 const d=a.data.catalog.defaults.find(x=>x.prototype),p=d.prototype;
 modal(teamName(a.team)+' · Team prototype','<p class="sub">Shared team demo · '+esc(p.version)+' · '+link('https://github.com/'+p.repo+'/tree/'+p.version,'View source')+'</p><iframe class="teamDemo" sandbox="allow-scripts" title="Team prototype" src="/prototype/'+a.scope+'/'+d.team+'"></iframe>','wide');
}
async function runRepo(){
 const target=a.scope,info=a.data.catalog||{},fallback=info.defaults?.[0],url=project().url;
 const saved=get('repo/'+target,''),choices=[...new Set([...(info.repos||[]),saved,target===pdf?'Gorilla-Works/FBO':'',fallback?.repo].filter(Boolean))];
 const n=modal('Run locally · '+scopeName(),'<p>Checking this computer…</p>');
 const current=()=>n===modalSeq&&$('dialog').open;
 async function act(op,repo='',sha=''){
  if(!current())return;
  const el=$('modal');
  if(op!=='status')el.innerHTML='<p role="status">'+(op==='check'?'Reading package.json from GitHub…':op==='stop'?'Stopping preview…':'Preparing Docker…')+'</p>';
  try{
   const r=await api('launch',{project:target,op,repo,sha});
   if(!current())return;
   if(r.state==='starting'){
    el.innerHTML='<h3>Starting '+esc(r.repo)+'</h3><p role="status">Downloading the source and preparing Node in Docker. You can close this and return later.</p>';
    setTimeout(()=>act('status'),1500);return;
   }
   if(r.state==='ready'){
    el.innerHTML='<h3>Running on this computer</h3><p>'+esc(r.repo)+' · '+esc(r.sha.slice(0,8))+'</p><div class="cta"><a class="primary" target="_blank" rel="noopener noreferrer" href="http://127.0.0.1:'+Number(r.port)+'/">Open app '+ic('out')+'</a><button id="stopApp">Stop app</button></div><small>Stopping discards changes inside the container.</small>';
    $('stopApp').onclick=()=>act('stop');return;
   }
   if(r.state==='checked'){
    el.innerHTML='<h3>'+esc(r.repo)+'</h3>'+link('https://github.com/'+r.repo+'/blob/'+r.sha+'/package.json','Review package.json · '+r.sha.slice(0,8))+
     '<p class="recipe">'+(r.install?'npm '+r.install+' --ignore-scripts<br>':'')+esc(r.run)+'</p><p>Only start code you trust. It runs with network access in Docker on this computer, using Node 22 and port 3000 inside the container.</p><div class="cta"><button id="startApp" class="primary">Start app</button><button id="editRepo">Change repository</button></div>';
    $('startApp').onclick=()=>{save('repo/'+target,r.repo);act('start',r.repo,r.sha)};
    $('editRepo').onclick=()=>form(r.repo);return;
   }
   if(op==='status'&&r.state==='idle'&&choices.length===1&&(!fallback||saved||info.repos?.length))return act('check',choices[0]);
   form(r.repo||saved||choices[0]||'',r.message);
  }catch{if(current())el.textContent='Could not complete this step. Check the GitHub repository name, Docker and your connection, then reopen Run locally.'}
 }
 function form(value,message){
  const reason=info.repos?.length?'From Linear project resources':fallback?'Team suggestion · confirm the repository for this project':'Paste the GitHub URL or owner/repository.';
  $('modal').innerHTML=(message?'<h3>Set up this app on your PC</h3><p>'+esc(message)+'</p>'+link('https://github.com/'+value,'Open repository'):'')+
  '<form id="repoForm"><label for="repoName">GitHub repository</label><input required id="repoName" list="repoChoices" autocomplete="off" placeholder="owner/repository" value="'+esc(value)+'"><datalist id="repoChoices">'+choices.map(c=>opt(c,c,'')).join('')+'</datalist>'+
  '<small>'+esc(reason)+'</small><div class="cta"><button class="primary" type="submit">Check repository</button>'+(fallback?.guide?link(fallback.guide,'Team setup guide'):'')+'</div></form>'+
  '<p class="sub">Requires GitHub CLI access and Docker Desktop. To make this discoverable to teammates, add the repository URL to '+link(url,'Linear project resources')+'.</p>';
  $('repoForm').onsubmit=e=>{e.preventDefault();act('check',$('repoName').value.trim())};
 }
 await act('status');
}
async function localApp(){
 const target=a.scope;
 const n=modal(target===notes?'Notes search':scopeName(),'<p>Checking local services…</p>');
 if(target===notes)return launchNotes(n);
 try{
 const result=await api('local',{project:target});
 if(n!==modalSeq)return;
 $('modal').innerHTML='<h3>Services running on this PC</h3>'+result.services.map(x=>'<div class="run"><span>'+esc(x.name)+' · '+x.port+'</span><b class="'+(x.ok?'passed':'gold')+'">'+(x.ok?'Responding':'Check setup')+'</b></div>').join('')+'<p class="sub">Checks five services and two PDF routes. Use the project preflight to verify storage, flags and browser dependencies. No timesheets were changed.</p>'+
 (result.services[0].ok?'<div class="cta"><a class="primary" href="http://localhost:4200/" target="_blank" rel="noopener noreferrer">Open web app</a></div>':'');
 }catch{if(n===modalSeq)$('modal').textContent='Could not check the local app.'}
}
async function launchNotes(n){
 const b=a.runs?.build;
 if(setupNotes()||!b?.info?.head||notesRoute()?.targets?.length!==1||b.host!==notesRoute()?.targets[0]?.host){
  $('modal').textContent='Set up the assigned Notes machine in Build & tests, then check its revision.';
  return;
 }
 const draft=!completedBuild(b)||!b.previewAvailable;
 const head=b.info.head,run=b.info.history?.[0]?.run,short=head.slice(0,8);
 $('modal').innerHTML='<p role="status">Opening '+(draft?'an unverified preview from '+esc(b.host):'the verified app')+' · '+esc(short)+'…</p>'+
  (draft?'<p>Loading the committed files in local Docker. Work in progress stays on the worker. A new revision replaces the previous draft and its temporary notes.</p>':'');
 const current=()=>n===modalSeq&&$('dialog').open;
 let tab=null;
 try{
  tab=window.open('about:blank','_blank');
  if(tab){tab.opener=null;tab.document.title='Opening Notes';tab.document.body.textContent='Opening '+(draft?'unverified preview ':'verified revision ')+short+'…'}
 }catch{tab?.close();tab=null}
 try{
  const result=await api('local',draft?{project:notes,host:b.host,mode:'draft',head}:{project:notes,head,run});
  if(!current()){tab?.close();return}
  if(draft&&result.state==='draft'&&result.head===head&&result.host===b.host&&Number.isInteger(result.port)&&result.port>0&&result.port<65536){
   const url='http://127.0.0.1:'+result.port+'/';
   $('modal').innerHTML='<h3>Unverified preview · '+esc(short)+'</h3><p>'+(result.hasPage?'The committed Notes screen is running with this revision’s API.':'This revision still has the original screen. The search UI will appear once its changes land.')+'</p>'+
    '<p>Temporary data only. This preview cannot approve QA. Reopen Run locally after the next revision.</p><a class="primary" href="'+url+'" target="_blank" rel="noopener noreferrer">Open preview '+ic('out')+'</a>';
   if(tab&&!tab.closed)tab.location.replace(url);
   return;
  }
  if(draft){
   tab?.close();
   $('modal').textContent=result.state==='changed'?'The revision changed. Refresh Build & tests and reopen Run locally.':result.state==='occupied'?'A preview is opening. Try again in a moment.':result.state==='container'?'Could not start this revision. Check that Docker Desktop is running with the local Node 22 image.':'Could not load the committed files. Check the worker connection in Build & tests.';
   return;
  }
  if(result.state==='ready'&&result.head===head&&result.run===run&&Number.isInteger(result.port)&&result.port>0&&result.port<65536){
   const url='http://127.0.0.1:'+result.port+'/';
   $('modal').innerHTML='<p class="qaRevision">'+ic('check')+' Verified revision '+esc(short)+'</p>'+
    '<p>Test search, adding notes and deleting filtered results. Test data stays in memory and resets after one hour of inactivity.</p>'+
    '<div class="cta"><a class="primary" href="'+url+'" target="_blank" rel="noopener noreferrer">Open Notes '+ic('out')+'</a>'+
    (!approvedQA(b)?'<button id="reviewLocal" class="outline">Approve QA…</button>':'')+'</div>';
   if($('reviewLocal'))$('reviewLocal').onclick=()=>reviewQA(b);
   if(tab&&!tab.closed)tab.location.replace(url);
   return;
  }
  $('modal').textContent=result.state==='changed'?'This build changed. Refresh before testing.':result.state==='occupied'?'Another preview is running.':'The verified files are missing or changed. No other version was opened.';
 }catch{if(current())$('modal').textContent=draft?'Unable to load the preview. Recheck the connection and Docker Desktop.':'Could not open the verified preview. Check North Star and Node.js.'}
 tab?.close();
}
function reviewQA(b){
 if(!completedBuild(b)||approvedQA(b))return;
 const {head,run,proof}=b.info.history[0];
 const n=modal('Approve human QA?', '<p class="qaRevision">'+ic('check')+' Notes search · '+esc(head.slice(0,8))+'</p>'+
  '<p>Confirm you tested this revision and accept it. North Star records your Windows account locally. You’ll merge the feature branch manually. This approval leaves Linear and deployments unchanged.</p>'+
  '<label for="qaPhrase">Type <strong>I approve</strong> to confirm</label>'+
  '<input id="qaPhrase" autocomplete="off" spellcheck="false" aria-describedby="qaMessage">'+
  '<p id="qaMessage" role="status"></p><div class="qaButtons"><button id="qaCancel">Cancel</button><button id="qaSubmit" disabled class="primary">Approve QA</button></div>','qaDialog');
 const field=$('qaPhrase'),submit=$('qaSubmit'),message=$('qaMessage');
 let saving=false;
 const valid=()=>/^i approve$/i.test(field.value.trim());
 field.oninput=()=>{submit.disabled=saving||!valid()};
 $('qaCancel').onclick=close;
 submit.onclick=async()=>{
  if(saving||!valid())return;
  saving=true;submit.disabled=field.disabled=true;submit.textContent='Verifying reviewer…';
  try{
   const qa=await api('build',{project:notes,op:'approve-qa',run,head,proof,confirmation:field.value});
   if(!qa.approved||qa.head!==head||qa.run!==run||qa.proof!==proof){
    message.textContent=qa.error==='reviewer'?'Could not verify the local Windows owner. Use the dashboard owner’s Windows session.':qa.error==='busy'?'The worker is busy. Wait for it to finish.':'The build changed or is no longer eligible. Refresh and review the latest result.';
    if(qa.error==='reviewer'){saving=false;submit.disabled=field.disabled=false;submit.textContent='Approve QA'}
    poll();return;
   }
   if(n===modalSeq)close();
   if(a.runs?.build?.info?.history?.[0]?.run===run){
    a.runs={...a.runs,build:{...a.runs.build,qa}};
    if(a.scope===notes&&a.area==='loops'&&!sim)loops();
   }
   toast('QA approved for '+head.slice(0,8));poll();
  }catch{
   message.textContent='Approval status unknown. Refresh to check the saved result.';
   poll();
  }
 };
 field.focus();
}
function recent(host){return a.runs?.deliveries?.find(d=>!host||d.host===host)}
function receipt(row){
 if(!row)return '';
 const title=esc(row.host)+' · '+esc(when(row.start*1000));
 if(row.status==='running')return '<p class="sub">'+title+' · Sending Notes…</p>';
 if(row.status==='failed')return '<p class="gold">'+title+' · '+(row.stage==='files'?'Approved files changed or unavailable. Review them before sending.':'Delivery incomplete. Check VPN, Arc and Node on this machine.')+'</p>';
 const status={plan:'Plan sign-in detected','signed-out':'Sign in required',unavailable:'CLI unavailable',unverified:'Billing unverified'};
 return '<section class="receipt"><div class="between"><b class="passed">Handoff verified · '+row.seconds.toFixed(1)+'s</b><small>'+title+'</small></div>'+
 '<p class="sub">Six tickets received. First up is '+esc(row.first)+'. Two search checks failed in the starter and passed in the prepared build.</p>'+
 '<details><summary>Transfer time and sign-in status</summary><p>Pack · '+esc(elapsed(row.pack))+'<br>Arc and transfer · '+(row.seconds-row.total-row.pack).toFixed(2)+'s<br>Remote checks · '+row.total+'s<br>Bundle · '+esc(row.digest)+'</p><p class="sub">Codex · '+esc(status[row.accounts.codex])+'<br>Claude · '+esc(status[row.accounts.claude])+'</p></details></section>';
}
function handoff(host){
 const targets=(a.fleet?.machines||[]).filter(m=>m.scope==='project/'+notes);
 const selected=targets.find(m=>m.host===host)||targets[0];
 const h=selected?.host;
 const ready=h&&a.runs?.enabled&&!busy(h)&&!a.runs.reserved[h]&&!a.runs.busy;
 modal('Practice a Notes handoff','<p class="eyebrow">Direct transfer · No GitHub push</p><h3>Approved Notes search · v1</h3>'+
 '<p class="sub">From C:/Projects/notes-search-pilot on this computer</p><ul class="manifest"><li>Spec and six acceptance criteria</li><li>Interactive mock and design decisions</li><li>Six tickets, dependencies and tests</li><li>Starter code and a separate prepared solution</li></ul>'+
 (h?'<label>Assigned machine<select id="targetRunner">'+targets.map(m=>opt(m.host,m.host,h)).join('')+'</select></label>':'<button data-machines="1" class="outline">Assign Notes in Machines</button>')+
 '<p class="sub">North Star checks the files and compares both versions in temporary folders. No model runs, ticket changes or merges.</p>'+
 (h?'<div class="cta"><button class="primary" data-deliver="'+h+'" '+(ready?'':'disabled')+'>'+(ready?'Run rehearsal':'Check availability in Machines')+'</button></div>':'')+
 '<div id="deliveryResult" role="status">'+receipt(recent(h))+'</div>','delivery');
 if(h)$('targetRunner').onchange=()=>handoff($('targetRunner').value);
}
async function deliver(host){
 if(posting)return;
 posting=true;
 const n=modalSeq;
 $('targetRunner').disabled=true;
 document.querySelector('[data-deliver]').disabled=true;
 const start=performance.now();
 const tick=()=>{if(n===modalSeq)$('deliveryResult').textContent='Sending to '+host+' · '+((performance.now()-start)/1000).toFixed(1)+'s'};
 tick();const timer=setInterval(tick,200);
 try{
 const row=await api('deliver',{host,rev:a.fleet.rev,run:crypto.randomUUID()});
 if(n===modalSeq){$('deliveryResult').innerHTML=receipt(row);$('deliveryResult').scrollIntoView({block:'nearest'})}
 else toast(host+(row.status==='passed'?' · Notes handoff verified':' · Handoff stopped'));
 }catch{if(n===modalSeq)$('deliveryResult').textContent='Handoff blocked. Refresh machine assignments and check availability.'}
 finally{clearInterval(timer);posting=false;if(n===modalSeq){$('targetRunner').disabled=false;document.querySelector('[data-deliver]').disabled=false}poll()}
}
function work(){
 const rows=a.data.issues.filter(i=>(a.scope!=='bugs'||i.bug)&&(!a.mine||i.assignee?.id===a.user.id));
 const sets={human:rows.filter(i=>i.action),review:rows.filter(i=>i.review),progress:rows.filter(i=>i.kind==='started'&&!i.review),all:rows,
  ...(project()?{bugs:rows.filter(i=>i.bug)}:{none:rows.filter(i=>!i.project)})};
 const titles={all:'Open issues',human:'Needs your input',review:'In review',progress:'In progress',bugs:'Bugs',none:'No project assigned'};
 if(!sets[a.filter])a.filter=sets.human.length?'human':'all';
 const list=sets[a.filter],selected=list.find(i=>i.uuid===a.selected)||list[0];a.selected=selected?.uuid;
 const count=a.more?list.length:5;
 const buttons='<div class="flex">'+mockButton()+(project()?'<button class="icon" id="resources" aria-label="Project resources">'+ic('doc')+'</button>':'')+'</div>';
 $('page').innerHTML=top(a.scope==='bugs'?'Bug reports':'Linear tickets',buttons)+projectActions()+
 '<div class="between toolbar"><button id="statusPick">'+esc(titles[a.filter])+' <b>'+list.length+'</b>'+ic('down')+'</button><button id="mine" aria-pressed="'+a.mine+'">'+ic('user')+(a.mine?'Mine':'Everyone')+'</button></div>'+
 '<div class="split"><div class="inbox">'+(list.slice(0,count).map(i=>{
 const label=i.action||i.status,color=i.action?'gold':i.review?'purple':i.kind==='started'?'blue':'';
 return '<button class="issue" data-issue="'+i.uuid+'" aria-pressed="'+(a.selected===i.uuid)+'"><span class="signal '+color+'">'+ic(i.action?'hold':i.review?'review':'dot')+'</span><span class="subject"><small>'+esc(i.id)+' <span>·</span> '+esc(label)+(i.high?' · High risk':'')+'</small><strong>'+esc(i.title)+'</strong></span>'+ic('right')+'</button>';
 }).join('')||'<p class="empty">Nothing here. Try a different status or owner.</p>')+
 (list.length>5?'<button id="more" aria-expanded="'+a.more+'">'+(a.more?'Show less':'Show '+(list.length-5)+' more')+ic('down')+'</button>':'')+'</div><section id="reader"></section></div>';
 $('statusPick').onclick=()=>modal('Filter tickets',Object.keys(sets).map(k=>pickRow('filter',k,titles[k]+' · '+sets[k].length,k==='human'?'hold':'work',a.filter===k)).join(''));
 if(selected&&window.matchMedia('(min-width:1120px)').matches)detail(selected,false);
}
async function detail(i,pop){
 const token=pop?modal(i.id,'<section id="sheet"></section>','sheet'):null;
 const panel=$(pop?'sheet':'reader');if(!panel)return;
 const head='<div class="eyebrow">'+esc((pop?'':i.id+' · ')+(i.action||i.status))+'</div>';
 panel.innerHTML=head+'<h2>'+esc(i.title)+'</h2><p class="sub">Checking the ticket…</p>';
 const data=await api('issue/'+i.uuid).catch(()=>({error:true}));
 if(!panel.isConnected||(pop&&token!==modalSeq)||(!pop&&a.selected!==i.uuid))return;
 const links=data.links||[],pr=links.find(x=>x.pr),critical=i.action==='Human merge',needs=!!i.action;
 const brief=i.action==='Decision'?data.brief:null;
 const title=brief?.title||i.title;
 const instruction=critical?'Review the protected change. A person must merge the PR, even if every check passes.':
  brief?.action||(needs&&data.prompt?.text)||({'Human review':'Review the change and record your decision on the ticket.','Blocked':'Read the blocker in Linear and reply with what changed.','Decision':'Check the owner request in Linear and leave your decision in a comment.'}[i.action])||'';
 const target=pr&&(critical||i.review||i.action==='Human review')?pr.url:i.url;
 const more=links.filter(x=>x.url!==target);
 panel.innerHTML=head+'<h2>'+esc(title)+'</h2>'+
 (instruction?'<p class="ask">'+esc(instruction)+'</p>':'')+
 (data.error?'<p class="sub">Ticket details unavailable. Check Linear for the latest request.</p>':'')+
 '<div class="cta">'+link(target,target===i.url?(needs?'Reply in Linear':'Open ticket'):'Review '+pr.title,'primary')+(target!==i.url?link(i.url,'Linear ticket'):'')+'</div>'+
 (needs?'<details class="resume"><summary>How to unblock this ticket</summary><p>After resolving the request, remove the hold and add <b>agent-ready</b> in Linear. The pilot only reads status.</p></details>':'')+
 (more.length?'<div class="related"><div class="eyebrow">On this ticket</div>'+more.slice(0,3).map(x=>link(x.url,x.title)).join('')+(more.length>3?'<details><summary>More ticket links</summary>'+more.slice(3).map(x=>link(x.url,x.title)).join('')+'</details>':'')+'</div>':'');
}
async function resources(){
 const p=project(),n=modal('Project links and documents','Loading…');
 const r=await api('resources/'+p.id).catch(()=>({}));if(n!==modalSeq)return;
 $('modal').innerHTML='<div class="related">'+link(p.url,'Open project in Linear')+(r.links||[]).map(l=>link(l.url,l.title)).join('')+'</div><button id="unpin">Unpin project</button>';
}
function metrics(items){return '<div class="numbers">'+items.map(([label,value])=>'<div><small>'+esc(label)+'</small><strong>'+esc(value)+'</strong></div>').join('')+'</div>'}
function outcomeStats(){
 if(setupNotes()||a.scope!==notes||!a.runs?.build?.outcomes)return '';
 const counts=a.runs.build.outcomes;
 const total=Object.values(counts).reduce((n,v)=>n+v,0);
 const groups=[['environment','Environment'],['implementation','Implementation'],['other','Other holds'],['qa-ready','QA receipts']];
 return '<section class="block buildOutcomes"><div class="between"><h2>Notes build results</h2><button class="link" id="gotoNotes">Open build '+ic('right')+'</button></div><div class="outcomes">'+groups.map(([key,label])=>'<div class="'+key+'"><b>'+Number(counts[key]||0)+'</b><small>'+label+'</small></div>').join('')+'</div><p class="sub">'+(total===1?'1 completed attempt':total+' completed attempts')+' recorded by North Star. Missing tools count as environment failures. Failed checks and review findings count as implementation failures. Tool retries and rehearsals are excluded.</p></section>';
}
let usageTimer;
function usagePanel(){
 const local=a.scope===pdf;
 if(!local&&(setupNotes()||a.scope!==notes||a.runs?.build?.detached))return '';
 const open=a.area==='stats'||$('roleUsage')?.open;
 requestAnimationFrame(()=>{
  const root=$('roleUsage'),box=$('usageRows');
  if(!root||!box||root.dataset.scope!==a.scope)return;
  clearTimeout(usageTimer);
  let next=0,last,packet;
  const build=a.runs?.build;
  const identity=local?'pdf':'notes';
  async function tick(){
   if(!root.isConnected)return;
   if(!document.hidden){
    if(Date.now()>=next){
     if(local)packet=await api('pdf-usage').catch(()=>null);
     else if(build?.info){
      const snapshot=agentSnapshot(build);
      const account=slot=>slot?profileLabel(a.fleet,build.host,slot):'Unattributed';
      packet={byProfile:true,ledger:(build.info.ledger||[]).map(row=>({...row,account:account(row.slot)})),
       currentProfile:account(build.info.slot),agents:snapshot.agents,run:build.job?.run,escalated:snapshot.act.escalated};
     }
     if(!root.isConnected)return;
     next=Date.now()+(local?8000:3000);
     if(!packet||packet.error||!Array.isArray(packet.ledger)){
      box.textContent='Usage unavailable. Waiting for a runner update.';last=null;
     }else{
      const age=Date.now()/1000-packet.stamp;
      const stale=local&&!(age>=0&&age<75)&&packet.agents?.length;
      const active=stale?[]:packet.agents||[];
      const agents=observeAgents(identity,active,packet.ledger,Date.now(),packet.run);
      const html=(stale?'<p class="sub">Last worker update '+esc(when(packet.stamp*1000))+'. Current activity is unconfirmed.</p>':'')+usageMarkup({...packet,agents},esc);
      if(html!==last){
       const expanded=box.querySelector('.usageWhy')?.open;
       box.innerHTML=html;last=html;
       if(expanded&&box.querySelector('.usageWhy'))box.querySelector('.usageWhy').open=true;
      }
      $('usageCount').textContent=agents.length?agents.length+' active':stale?'Waiting for update':packet.ledger.filter(s=>s.launched).length+' recorded';
      if(agents.length&&!root.dataset.wasLive)root.open=true;
      root.dataset.wasLive=agents.length?'yes':'';
     }
    }
    box.querySelectorAll('[data-observed]').forEach(el=>{
     const n=Math.max(0,Math.floor((Date.now()-Number(el.dataset.observed))/1000));
     el.textContent=(n>=60?Math.floor(n/60)+'m ':'')+n%60+'s';
    });
   }
   usageTimer=setTimeout(tick,document.hidden?6000:1000);
  }
  tick();
 });
 return '<details id="roleUsage" data-scope="'+esc(a.scope)+'" class="shipFold" '+(open?'open':'')+'><summary>Time and tokens by role'+(local?' · This PC':'')+' <small id="usageCount"></small></summary><div id="usageRows">Reading sessions…</div></details>';
}
function stats(){
 if(!project()){$('page').innerHTML=top('Project progress')+'<div class="empty">Choose a project to see its ticket history and verification results.<br><button data-pick="1">Choose project</button></div>';return}
 const s=a.data.stats,days=s.days,done=a.data.counts.Done||0,open=a.data.issues.length;
 const first=days.find(x=>x.added),later=a.data.total-(first?.added||0);
 const samples=s.cycles;
 const drawChart=()=>{
 if(!days.length)return '';
 const step=Math.max(1,Math.ceil(days.length/24)),bins=[];
 for(let n=0;n<days.length;n+=step){
 const rows=days.slice(n,n+step);
 bins.push({period:rows[0].date+(rows.length>1?' – '+rows.at(-1).date:''),added:rows.reduce((s,d)=>s+d.added,0),finished:rows.reduce((s,d)=>s+d.finished,0)});
 }
 const peak=Math.max(1,...bins.flatMap(d=>[d.added,d.finished]));
 return '<div class="between legend"><span>▰ Added</span><span>▰ Done</span><small>Peak '+peak+'</small></div><div class="chart">'+bins.map((d,i)=>{
 const label=d.period+' · '+d.added+' added, '+d.finished+' done';
 const bar=(v,c,x)=>'<rect rx="1.5" x="'+x+'" y="'+(100-98*v/peak)+'" width="11" height="'+(98*v/peak)+'" class="'+c+'"/>';
 return '<button class="bin" data-day="'+esc(label)+'" aria-label="'+esc(label)+'" title="'+esc(label)+'"><svg aria-hidden="true" preserveAspectRatio="none" viewBox="0 0 28 100">'+bar(d.added,'added',1)+bar(d.finished,'finished',15)+'</svg></button>';
 }).join('')+'</div><div class="between sub"><small>'+days[0].date+'</small><small>'+days.at(-1).date+'</small></div><p id="day" class="sub">Select a bar for counts. Dates in UTC.</p>';
 };
 $('page').innerHTML=top('Project progress',mockButton())+usagePanel()+outcomeStats()+'<h2>Ticket completion</h2>'+
 metrics([['Completed',done+' / '+(done+open)],['Open',open],['Added after day one','+'+later]])+
 '<progress aria-label="Completed issues" value="'+done+'" max="'+Math.max(1,done+open)+'"></progress>'+
 '<p class="sub">Includes parent issues and subtasks. Progress excludes canceled and duplicate issues.</p>'+
 '<section class="block"><h2>Tickets added and completed</h2><p class="sub">'+(first?first.added+' issues created on the first day. Later additions include fixes and subtasks.':'No issues recorded.')+'</p>'+drawChart()+'</section>'+
 '<section class="block"><h2>Time from start to completion</h2>'+metrics([['Median',elapsed(s.median)],['90th percentile',elapsed(s.p90)],['Timed issues',samples.length+' / '+done]])+
 '<p class="sub">Linear start to completion, including review and waiting. Only issues with both timestamps count.</p>'+
 (samples.length?'<details class="breakdown"><summary>Time by ticket</summary>'+samples.map(c=>'<div class="timeRow">'+link(c.url,c.id+' · '+c.title)+'<b>'+esc(elapsed(c.seconds))+'</b></div>').join('')+'</details>':'')+'</section>'+
 '<section class="block"><h2>App test results</h2>'+runStats()+trust()+'</section>';
}
function runStats(){
 const ended=(a.scope===notes?a.runs?.records||[]:[]).filter(r=>r.app&&r.end);
 if(!ended.length)return '<p class="sub">No completed worker runs for this project yet.</p>';
 const times=ended.map(r=>r.end-r.start).sort((x,y)=>x-y),n=times.length;
 return metrics([['Passed',ended.filter(r=>r.status==='passed').length+' / '+n],['Median run',elapsed((times[(n-1)>>1]+times[n>>1])/2)],['Latest run',elapsed(ended[0].end-ended[0].start)]])+
 '<p class="sub">Last '+n+' app runs including Arc connection time. Independent reviewer outcomes are tracked separately.</p>';
}
function latest(){return a.runs?.records?.[0]}
function running(){return latest()?.status==='running'&&a.runs.busy}
let pollSeq=0;
async function poll(){
 const request=++pollSeq;
 clearTimeout(loopTimer);
 try{
 const previous=a.runs,current=await requestData('runs',null,previous);
 if(request!==pollSeq||previous!==a.runs)return;
 a.runs=current;
 syncLaunch(current.build);
 for(const host of previous?.occupied||[]){
 if(busy(host)||!signingIn(host,previous))continue;
 const row=pendingLogins.get(host)||a.fleet?.machines.find(m=>m.host===host);
 if(host==='minisforum4'&&row&&a.fleet?.models[row.profile])refreshLogin({host,profile:row.profile,slot:row.slot||'primary'}).catch(()=>{});
 }
 if((previous?.build?.job&&!current.build?.job)||current.notesRoute?.rev>a.fleet?.rev){
  const nextFleet=await api('fleet');
  if(request!==pollSeq||current!==a.runs)return;
  if(!a.fleet||nextFleet.rev>=a.fleet.rev)a.fleet=nextFleet;
 }
 if(request!==pollSeq||current!==a.runs)return;
 // Build the picker only after the pause releases the claim and bumps the fleet revision.
 syncPauseDialog(current.build);
 syncHandoffPicker(current.build);
 if(previous?.build?.host!==current.build?.host)pilotReport=null;
 const changed=previous!==current;
 if(changed){if(!previous||previous.busy!==current.busy)shell();if(a.area==='loops'&&!sim&&(a.data||a.scope===notes))loops();if(a.area==='stats'&&a.data)stats();if(a.area==='fleet'){
 fleet();
 if($('dialog').open&&$('dialog').classList.contains('editor')&&!posting){
 const host=$('modal-title').textContent;
 if(editorBase?.host===host&&editorBase.row!==machineRow(host)){manage(host,'This machine changed. Showing its current settings.');return}
 const finished=signingIn(host,previous)&&!signingIn(host);
 if(finished||recoveryFor(host,previous)?.op!==recoveryFor(host)?.op||previous?.occupied?.includes(host)!==a.runs.occupied?.includes(host)||previous?.reserved?.[host]!==a.runs.reserved[host]||previous?.signingIn?.includes(host)!==signingIn(host)){
 const draft=prefs();
 manage(host,'',draft);
 if(finished&&host==='minisforum4'&&draft.profile&&!busy(host)&&a.fleet.models[draft.profile])$('checkLogin').click();
 }
 }
 }} 
 for(const host of pendingLogins.keys())if(!busy(host))pendingLogins.delete(host);
 }catch{if(a.area==='loops')toast('Worker status unavailable.')}
 finally{
  if(request===pollSeq){
   const b=a.runs?.build,starting=b?.job&&launchProgress(b,b.job.run);
   loopTimer=setTimeout(poll,document.hidden?30000:running()||starting||b&&a.runs?.notesRoute?.setup?.busy?1000:a.runs?.occupied?.length||b?.job?2500:15000);
  }
 }
}
const stepText={linear:'Check the original Linear project, ticket state and connection.',register:'Check Arc access and the installed worker version.',handoff:'Compare the project revision and the six-ticket plan.',unit:'Inspect the Notes API baseline test.',mock:'Inspect the two browser checks on the approved mock.',final:'Check the Git revision and working tree.'};
function timeline(r){
 return '<ol class="timeline">'+(r.app?a.runs.appSteps:a.runs.steps).map(([key,title,body])=>{
 const failed=key===r.stage&&r.status==='failed',done=key in r.times&&!failed,active=!done&&key===r.stage&&r.status==='running';
 return '<li class="'+(done?'pass':active?'now':failed?'fail':'')+'"><span>'+ic(done?'check':active?'loops':failed?'hold':'dot')+'</span><div><b>'+esc(title)+'</b><small>'+esc(failed?(stepText[key]||'This check stopped. Review the failure before retrying.'):body)+'</small></div><small>'+esc(done?elapsed(r.times[key]):active?'Running':failed?'Failed':'Pending')+'</small></li>';
 }).join('')+'</ol>';
}
function trust(){
 const level=a.data?.review?.trust;
 return '<div class="trust">'+ic('review')+'<div><b>Repository trust level · '+(level==='new'?'New':level==='proven'?'Proven':'Not recorded')+'</b><small>'+(level==='proven'?'Normal review rules apply. Sensitive changes still need a person.':level==='new'?'More changes need human review. Only the owner can raise trust after an audit.':'No trust setting found for this project. Passing checks cannot grant automatic merge rights.')+'</small></div></div>';
}
function qaView(q){
 const g=q.G4, current=q.M002, first=q.M001;
 const rows=[
 [first.state==='done','Can an interrupted import recover?',first.controls_passed+' checks and '+first.interruptions_passed+' interruptions passed.'],
 [current.state==='done','Were the individual stages checked?',q.verified+' files checked in separate stages with human review.'],
 [q.continuous_import_verified===true,'Can it run from start to finish?',q.continuous_import_verified===true?'End-to-end import verified.':'Still unconfirmed. A person stepped in during the staged checks.'],
 [g.state==='done','Can it extract the right data on its own?',g.checked+' files scored · '+g.exact_files+' exact matches · '+g.local_fallback+' used a fallback.']
 ];
 const ticket=/^MAR-\d+$/.test(g.ticket)?link('https://linear.app/teamgw/issue/'+g.ticket,'View '+g.ticket+' in Linear'):'';
 return '<div class="eyebrow">Historical QA report · '+esc(when(q.at))+'</div><h2>'+esc(scopeName())+'</h2><p class="sub">Local project evidence · '+esc(String(q.head).slice(0,7))+' · Saved results only</p>'+
 '<ol class="timeline report">'+rows.map(([ok,title,body])=>'<li class="'+(ok?'pass':'fail')+'"><span>'+ic(ok?'check':'hold')+'</span><div><b>'+esc(title)+'</b><small>'+esc(body)+'</small></div><small>'+ (ok?'Passed':'Unverified')+'</small></li>').join('')+'</ol>'+
 (g.state!=='done'?'<h3>Checks still needed</h3><p class="sub">'+esc((g.open||[]).join(' · '))+'</p>':'')+
 ((ticket||Number.isInteger(q.draft_pr))?'<details class="shipFold"><summary>Linear ticket and pull request</summary><div class="cta">'+ticket+(Number.isInteger(q.draft_pr)?link('https://github.com/Gorilla-Works/FBO/pull/'+q.draft_pr,'Draft PR #'+q.draft_pr):'')+'</div></details>':'');
}
let pilotReport=null,checkingPilot=false;
async function showTimings(){
 const seq=modal('Dashboard response times','<p id="timingResults" role="status">Loading measurements…</p>');
 try{
  const data=await api('diagnostics');
  if(seq!==modalSeq)return;
  const metrics={runs:'Run updates',fleet:'Machine list','worker-status':'Worker status',finish:'Release machine',reconcile:'Confirm release'};
  const duration=ms=>ms<1000?Math.round(ms)+' ms':(ms/1000).toFixed(1)+' s';
  $('timingResults').outerHTML='<div class="timingList">'+Object.entries(metrics).map(([key,name])=>{
   const r=data[key];
   return '<div><strong>'+name+'</strong><span>'+(r?duration(r.last):'No samples')+'</span>'+
    (r?'<small>95th percentile '+duration(r.p95)+' · '+r.count+' requests · '+r.errors+' errors</small>':'')+'</div>';
  }).join('')+'</div><p class="sub">Latest service times and up to 120 samples per action since startup. Opening this view makes no calls to the runner.</p>';
 }catch{if(seq===modalSeq)$('timingResults').textContent='Measurements unavailable. Try again.'}
}
function pilotStatus(){
 const r=pilotReport?.error?pilotReport:a.runs?.notesRoute?.health||pilotReport;
 const button='<button class="outline" id="checkPilot" '+(checkingPilot||!a.runs?.enabled?'disabled':'')+'>'+ic('refresh')+(checkingPilot?'Checking Arc…':'Check runner')+'</button>';
 const header='<div class="between"><h2>Runner diagnostics</h2>'+button+'</div><button class="link" id="timings">View response times</button>';
 if(!r)return '<section class="pilot">'+header+'<p>'+esc(a.runs.build.host)+' · Check the Codex environment and last recorded phase. This does not start a build.</p></section>';
 if(r.error)return '<section class="pilot">'+header+'<p class="gold">'+esc(r.error)+'</p></section>';
 const issues=[];
 if(!r.branch||!r.contract)issues.push('Check the feature branch and acceptance plan.');
 if(r.sandbox==='loopback')issues.push('Linux blocked local networking in the Codex sandbox.');
 else if(r.runtime&&!r.runtime.ok)issues.push(explanation(r.runtime.code)||'Verification tools unavailable.');
 else if(r.sandbox!=='passed')issues.push(r.sandbox==='loopback'?'Codex cannot start the sandbox network. Ask IT to check Linux loopback support.':'Browser check failed inside the Codex sandbox.');
 if(!r.login)issues.push('Check the current Codex profile under Machines → '+esc(a.runs.build.host)+'.');
 if(!r.controls)issues.push('Confirm subscription only for both models.');
 if(r.paused)issues.push('Worker paused. Starting a new run requires approval.');
 if(!r.sameHead&&r.phase!=='not-started')issues.push('The checkout has moved since the last report. Recheck this revision.');
 const phase={'not-started':'No build started',ship:'Implementing',sweep:'Checking the app',review:'Independent review',verifying:'Running acceptance tests',recovering:'Recovering',stopped:'Stopped',ready:'Reported ready · confirm evidence'};
 const counts=r.builds+' builds · '+r.sweeps+' sweeps · '+r.reviews+' reviews · '+r.sessions+' sessions';
 return '<section class="pilot">'+header+'<p><b>'+esc(phase[r.phase]||'Unknown phase')+'</b> · '+esc(counts)+'</p>'+
 (issues.length?'<ul>'+issues.map(s=>'<li>'+esc(s)+'</li>').join('')+'</ul>':'<p>Environment checks passed. This is not release approval.</p>')+
 (r.controls&&r.controlsUntil?'<p class="passed">Subscription only · Confirmed until '+when(r.controlsUntil*1000)+'</p>':!r.controls&&a.runs?.build?.info?.history?.length?spendingAction(r.host,checkingPilot):'')+
 (r.runtime?.ok?'<p class="passed">UI verifier passed on a test page at 390 and 1440 px.</p>':'')+'<small>'+esc(a.runs.build.host)+' · '+esc(r.head.slice(0,8))+' · Engine '+esc(r.engine.slice(0,8))+' · Checked '+when(r.checked*1000)+(r.updated?' · Last phase update '+when(r.updated*1000):'')+'</small></section>';
}
async function checkPilot(){
 if(checkingPilot)return;
 checkingPilot=true;loops();
 try{
  const host=a.runs.build.host;
  const report=await api('notes-health',{project:notes});
  if(report.host===host&&host===a.runs?.build?.host)pilotReport=report;
  await poll();
 }
 catch(e){pilotReport={error:e.message==='409'?'Runner is occupied or reserved. Try again after release.':'Status unknown. Check Arc, VPN and the staged pilot.'}}
 finally{checkingPilot=false;if(a.area==='loops'&&a.scope===notes&&!sim)loops()}
}
function guidanceKey(){return 'owner-guidance.'+notes+'.'+a.runs?.build?.host+(a.runs?.build?.tracker?'.notes-feature-v2-auto':'')}
function direction(){return a.runs?.build?.guidance?.text||get(guidanceKey(),'')}
function steerFeature(fromApproval=false){
 if(a.scope!==notes||!a.runs?.enabled||sim)return;
 const b=a.runs.build,run=b.job?.run,shared=b.guidance;
 // The save is bound to this machine and assignment revision. A later move makes the server refuse it.
 const bound={host:b.host,rev:a.runs.notesRoute?.rev};
 const ready=!!shared&&b.info?.guidanceVersion===1;
 const canPause=run&&b.job.state==='running'&&!b.control&&!b.uncertain;
 const findings=b.info?.activity?.findingsCurrent&&b.info?.activity?.findingsHead===b.info?.head?b.info.activity.findings:[];
 const review=fromApproval&&ready&&!run;
 const localKey=guidanceKey();
 const pending=get(localKey,'');
 const description=ready?(run?'This applies to the next approved run. The current run will keep its original instructions.':'Saving keeps the worker paused. You can review the updated plan before approving it.') :
  'This worker version cannot receive prompts. Save a draft in this browser or copy it to your development chat. Nothing is sent to the active run.';
 const seq=modal('Give the Notes builder instructions',
  '<p class="sub">'+esc(description)+'</p>'+
  (findings?.length?'<details class="approvalDetails"><summary>View '+findings.length+' findings'+ic('down')+'</summary>'+repairList(findings,esc)+'</details>':'')+
  '<label for="ownerNote">What should the builder focus on?</label>'+
  '<textarea id="ownerNote" maxlength="1200" rows="5" placeholder="'+(findings?.length?'For example, fix the blocking issues first. Keep the existing layout and add a regression test for each fix.':'For example, check that retrying a save never creates a duplicate note.')+'">'+esc(direction())+'</textarea>'+
  '<small>Guidance goes to the builder and its repairs. Required fixes and independent review still apply. Leave out secrets and personal data.</small>'+
  '<div id="directionStatus" role="status">'+(shared?.text?'Saved for approval':pending?'Local draft · Not sent':shared?.approved?'Included in approval '+esc(shared.approved.slice(0,8)): '')+'</div>'+
  '<div class="flex"><button class="primary" id="saveDirection">'+(review?'Save &amp; review':ready?'Save for next approval':'Save draft')+'</button><button id="copyDirection">Copy prompt</button><button id="clearDirection">Clear</button></div>'+
  (canPause?'<div class="pauseDirection"><small>Need to intervene before the next step? The current model call can finish. Resuming requires approval.</small><button class="outline" id="pauseDirection">Save &amp; pause</button></div>':''),'steerDialog');
 const field=$('ownerNote'),status=$('directionStatus');
 const value=()=>field.value.trim();
 const controls=()=>{for(const id of ['saveDirection','copyDirection','pauseDirection'])if($(id))$(id).disabled=!value()};
 field.oninput=()=>{status.textContent='Unsaved changes';controls()};controls();
 $('copyDirection').onclick=async()=>{
  try{await navigator.clipboard.writeText('Notes search · '+(b.info?.head||'').slice(0,8)+'\n'+value());status.textContent='Copied for your development chat.'}
  catch{field.select();status.textContent='Copy the selected text.'}
 };
 async function persist(clear,pause){
  const text=clear?'':value();
  if(!clear&&!text)return;
  if(pause&&a.runs.build.job?.run!==run){status.textContent='Run changed. Reopen this panel.';return}
  field.disabled=true;
  const buttons=Array.from($('modal').querySelectorAll('button'));
  buttons.forEach(el=>el.disabled=true);
  try{
   if(ready||clear&&shared?.text){
    if(typeof bound.rev!=='number')throw Error('Assignment unknown');
    const saved=await api('build',{op:'guidance',project:notes,revision:shared.revision,text,host:bound.host,rev:bound.rev});
    if(saved.error||saved.text!==text)throw Error('Refresh and reopen this panel before saving.');
    a.runs.build.guidance=saved;save(localKey,'');
   }else{
    save(localKey,text);
    if(get(localKey,'')!==text)throw Error('Storage unavailable. Use Copy prompt instead.');
   }
   if(seq!==modalSeq||a.scope!==notes||a.area!=='loops')return;
   close();loops();toast(clear?'Guidance cleared.':ready?'Saved for the next approval.':'Local draft saved. Nothing sent.');
   if(pause)await buildAction('pause',run);
   else if(review&&!clear)await buildAction('plan');
  }catch{status.textContent='Could not save. Refresh and reopen the panel, or copy the prompt.'}
  finally{field.disabled=false;buttons.forEach(el=>el.disabled=false);if(seq===modalSeq)controls()}
 }
 $('saveDirection').onclick=()=>persist(false,false);
 $('clearDirection').onclick=()=>persist(true,false);
 if(canPause)$('pauseDirection').onclick=()=>persist(false,true);
 field.focus();
}
function openShot(head,index){
 if(a.scope!==notes)return;
 const info=a.runs?.build?.info;
 const row=previewRows(info).find(r=>r.head===head);
 const frame=index===1?row?.alternate:row;
 if(!hasCapture(frame))return toast('The preview changed. Select the latest image.');
 const stamp=when(frame.captured*1000);
 modal('Notes · '+head.slice(0,8),'<div class="photoHeader"><small>'+esc(previewLabel(frame)+' · '+stamp)+'</small>'+
  (row.alternate?'<button class="link" id="otherShot">View '+esc(previewLabel(index?row:row.alternate))+'</button>':'')+
  '<button class="link" id="saveShot">Save PNG</button></div>'+
  '<canvas class="fullShot" data-evidence="'+esc(head)+'" data-frame="'+index+'" aria-label="Notes screenshot"></canvas>'+
  (info.revisions.some(r=>r.head===head)?'<button class="link" data-revision="'+esc(head)+'">Inspect commit '+esc(head.slice(0,8))+'</button>':''),'wide shotDialog');
 paintEvidence($('modal'),[row]);
 if($('otherShot'))$('otherShot').onclick=()=>openShot(head,1-index);
 $('saveShot').onclick=async()=>{
  const link=document.createElement('a');
  let url;
  try{url=URL.createObjectURL(await captureBlob(frame))}catch{return toast('Capture unavailable. Refresh and try again.')}
  link.href=url;link.download='notes-'+head.slice(0,8)+'-'+(frame.width||390)+'-'+Math.floor(frame.captured)+'.png';
  link.click();setTimeout(()=>URL.revokeObjectURL(url),30000);
 };
}
let handoffEdit,followingPause,waitingCheckpoint;
function syncHandoffPicker(b){
 const w=waitingCheckpoint;
 if(!w)return;
 if(w.seq!==modalSeq||!$('dialog').open||a.scope!==notes||w.host!==b?.host||
    w.run!==b.info?.history?.[0]?.run||w.head!==b.info?.head){waitingCheckpoint=null;return}
 if(!b.resumable||b.operation||b.job||b.uncertain||b.info.active)return;
 waitingCheckpoint=null;
 switchBuilder();
}
function syncPauseDialog(b){
 const f=followingPause;
 if(!f)return;
 if(f.seq!==modalSeq||!$('dialog').open||a.scope!==notes||b?.host!==f.host){followingPause=null;return}
 const same=(b.job?.run||b.info?.history?.[0]?.run)===f.run;
 const state=same&&pauseSummary(b,f.posting);
 if(state?.saved){
  if(f.posting||b.operation||a.runs.notesRoute?.rev>a.fleet?.rev)return;
  followingPause=null;
  switchBuilder();
  return;
 }
 const title=state?.title||(f.posting?'Requesting pause…':'Check pause status');
 const count=b.info?.active===f.run&&!b.notice&&Date.now()/1000-b.info.checked<75?b.info.activity?.agents?.length:0;
 const detail=state?.pending?launchClock(f.at)+' · '+
  (count&&b.job?.state==='running'&&b.control==='pause'?count+(count===1?' agent is':' agents are')+' still finishing work.':state.detail)
  :(state?.detail||(f.posting?'Waiting for the worker.':'Open Build & tests for the latest report. Keep this machine assigned.'));
 if($('modal-title').textContent!==title)$('modal-title').textContent=title;
 if($('pauseProgress').textContent!==detail)$('pauseProgress').textContent=detail;
}
async function pauseForHandoff(b){
 if(b.job?.run!==a.runs.build?.job?.run||!handoffWindow(a.runs.build)){
  close();toast('This ticket changed. Hand off when another ticket is active.');return
 }
 const sent=buildAction('pause',b.job.run);
 const seq=modal('Requesting pause…','<p class="approvalHost">'+esc(b.host)+' · '+esc(profileLabel(a.fleet,b.host,b.info.slot))+'</p><p id="pauseProgress" role="status">Waiting for the worker.</p><button id="hidePause" class="outline">Follow in Build &amp; tests</button>','steerDialog');
 $('hidePause').onclick=close;
 const f=followingPause={seq,host:b.host,run:b.job.run,posting:true,at:Date.now()};
 await sent;
 f.posting=false;
 if(followingPause===f)syncPauseDialog(a.runs.build);
}
function profileLabel(fleet,host,slot){
 if(slot==='primary')return 'Primary';
 return fleet?.accounts?.find(p=>p.host===host&&p.profile===1&&p.id===slot)?.label||'Unknown profile';
}
function profileProof(fleet,b){
 if(!b?.host||!b.info)return '';
 const host=b.host,i=b.info,row=fleet?.machines?.find(m=>m.host===host&&m.scope==='project/'+notes&&m.profile===1);
 if(!row)return '';
 const assigned=profileLabel(fleet,host,row.slot||'primary');
 const worker=profileLabel(fleet,host,i.slot);
 const active=b.job?.state==='running'&&b.job.run&&b.job.run===i.active&&!i.paused&&
  !b.uncertain&&!b.notice&&i.activity?.agents?.length>0&&Date.now()/1000>=i.checked&&Date.now()/1000-i.checked<75;
 const rows=[['Saved assignment',assigned],[active?'Running profile':'Last worker profile',worker]];
 return '<dl class="profileProof">'+rows.map(([k,v])=>'<div class="between"><dt>'+k+'</dt><dd>'+esc(v)+'</dd></div>').join('')+'</dl>';
}
function claudeFeedback(b){
 const brief=feedbackBrief(b);
 if(!brief)return toast('The checkpoint changed. Reopen Hand off.');
 const original=b.info,run=b.tracker.run,boundRev=a.runs.notesRoute?.rev;
 const note=b.guidance?.text||'',prefix='Claude feedback for '+original.head.slice(0,8)+' · ';
 const room=1200-prefix.length-note.length-(note?2:0);
 const seq=modal('Claude feedback','<p>Copy this brief into your Claude chat. The worker stays paused on Codex. No files or logins are shared.</p>'+
  '<details class="approvalDetails"><summary>Preview the feedback sent to Claude</summary><textarea aria-label="Checkpoint brief" readonly rows="5" id="feedbackBrief"></textarea></details>'+
  '<button class="outline" id="copyBrief">Copy brief</button>'+
  (room>0?'<label for="feedbackText">Your instructions for Codex</label><textarea rows="4" id="feedbackText" maxlength="'+room+'" placeholder="Review Claude’s feedback and enter only what you want applied."></textarea>':'<p>Shorten the current guidance before adding feedback.</p>')+
  '<p id="feedbackStatus" class="sub" role="status">The next run still needs your approval.</p>'+
  '<div class="transferButtons"><button id="backToPicker" class="link">Back</button>'+(room>0?'<button id="saveFeedback" class="primary" disabled>Save for Codex</button>':'')+'</div>','steerDialog transferDialog');
 $('feedbackBrief').value=brief;
 $('backToPicker').onclick=switchBuilder;
 $('copyBrief').onclick=async()=>{
  try{await navigator.clipboard.writeText(brief);toast('Brief copied. Paste it into Claude.')}
  catch{if(seq===modalSeq){$('feedbackBrief').closest('details').open=true;$('feedbackBrief').select()}}
 };
 const field=$('feedbackText'),save=$('saveFeedback'),status=$('feedbackStatus');
 if(!field)return;
 field.oninput=()=>save.disabled=!field.value.trim();
 save.onclick=async()=>{
  const now=a.runs.build;
  if(!field.value.trim()||save.disabled)return;
  if(feedbackBrief(now)!==brief||now.tracker.run!==run||now.host!==b.host||
     now.guidance?.revision!==b.guidance?.revision){
    status.textContent='Checkpoint or guidance changed. Reopen Hand off.';return
  }
  const text=[note,prefix+field.value.trim()].filter(Boolean).join('\n\n');
  field.disabled=save.disabled=true;
  const result=await api('build',{op:'feedback',project:notes,revision:b.guidance.revision,text,
     host:b.host,rev:boundRev,run,head:original.head}).catch(()=>null);
  if(seq!==modalSeq)return;
  if(!result||result.error||result.text!==text){
   field.disabled=save.disabled=false;status.textContent='Could not confirm the save. Check the latest guidance.';return
  }
  await poll();
  if(seq===modalSeq){close();toast('Saved for Codex. Review before resuming.')}
 };
}
function switchBuilder(){
 if(a.scope!==notes||sim||!a.fleet||!a.runs?.build?.info?.head)return;
 const b=a.runs.build,i=b.info,host=b.host,source=i.slot||'primary',fleet=a.fleet;
 const choices=[{id:'primary',label:'Primary'},...fleet.accounts.filter(c=>c.host===host&&c.profile===1)];
 const options=choices.filter(c=>c.id!==source);
 const name=choices.find(c=>c.id===source)?.label||'Current profile';
 const paused=pauseSummary(b);
 const block=paused?.hold||handoffBlock(b),canPause=handoffWindow(b);
 const note=b.guidance?.text||'',remaining=1200-(note.length?note.length+2:0);
 const saved=handoffEdit?.key===i.digest&&handoffEdit?.revision===b.guidance?.revision&&handoffEdit?.source===source&&handoffEdit?.run===i.history?.[0]?.run&&handoffEdit?.host===host?handoffEdit:null;
 const seed=saved?.text??handoffDraft(i);
 const prior=note?'<details><summary>Saved guidance included</summary><p class="sub">'+esc(note)+'</p></details>':'';
 const pick=options.length?'<label>Next Codex account<select id="nextAccount">'+options.map(x=>opt(x.id,x.label,saved?.slot)).join('')+'</select></label>':'<p class="sub">No second Codex profile on this machine.</p>';
 const canManage=!b.job&&!i.active&&!b.uncertain&&!busy(host);
 const ready=b.resumable&&!block&&options.length&&remaining>=160;
 const pending=paused?.saved&&paused.hold&&!paused.terminal;
 const status='<div class="transferRoute"><div><strong>'+esc(host)+'</strong><small>Codex · '+esc(name)+'</small></div><span>'+esc(i.head.slice(0,8))+'</span></div>';
 const topic=paused?.ids?.length?'<p class="nextTickets">Next · '+esc(paused.ids.join(', '))+'</p>':'';
 const prompt='<details class="approvalDetails transferDraft"><summary>Instructions for the next agent</summary>'+
  '<textarea aria-label="Handoff prompt" id="transferText" rows="5" '+(block?'readonly':'maxlength="'+Math.max(0,remaining)+'"')+'></textarea>'+prior+
  '<button id="copyTransfer" class="link">Copy prompt</button></details>';
 const title=canPause?'Pause for handoff':pending?'Checking checkpoint':paused?.terminal?'Checkpoint needs attention':paused?.saved?'Switch account':'Hand off Notes search';
 const seq=modal(title,status+
  (canPause?'<p>Pausing can take a few minutes. Integrated changes and reviews stay saved. The next profile may repeat unfinished tickets.</p>':
   pending?'<p>Paused · Your work and tickets are saved.</p>':
   paused?.saved?'<p class="passed">Checkpoint saved · Prior reviews kept</p>':'')+
  (!block?pick:'')+
  '<p class="sub" id="transferStatus" role="status">'+esc(pending?'Waiting for matching worker and ticket reports. The account picker will appear here when ready.':canPause?'':paused?.terminal?paused.hold:block||(remaining<160?'Shorten the saved guidance first.':''))+'</p>'+
  (canPause?'':topic)+
  '<div class="transferButtons">'+
  (canPause?'<button id="pauseTransfer" class="primary">Pause for handoff</button>':'')+
  (pending?'<button id="checkHandoff" class="outline">Check again</button>':'')+
  ((!block&&options.length&&remaining>=160)?'<button id="transferReview" class="primary">Review handoff</button>':'')+
  (canManage?'<button id="manageTransfer" class="link">Manage accounts</button>':'')+'</div>'+
  (canPause?'':prompt+(feedbackBrief(b)?'<button id="claudeFeedback" class="link">Get Claude feedback</button>':'')+'<details class="approvalDetails"><summary>Current and target accounts</summary>'+profileProof(fleet,b)+
  '<p class="sub">This Notes worker supports Codex profiles on '+esc(host)+'. Claude requires a compatible worker and verified subscription.</p></details>'),'steerDialog transferDialog');
 waitingCheckpoint=pending?{seq,host,head:i.head,run:i.history?.[0]?.run}:null;
 if(canPause){$('pauseTransfer').onclick=()=>pauseForHandoff(b);return}
 if($('claudeFeedback'))$('claudeFeedback').onclick=()=>claudeFeedback(b);
 if($('checkHandoff'))$('checkHandoff').onclick=async()=>{
  const btn=$('checkHandoff');btn.disabled=true;
  $('transferStatus').textContent='Checking the saved checkpoint…';
  try{await poll()}finally{
   if(modalSeq===seq){btn.disabled=false;$('transferStatus').textContent='Still waiting for matching reports. Your tickets are saved.'}
  }
 };
 if(ready){
  const updateProfile=()=>{
   const id=$('nextAccount').value,route=a.runs?.notesRoute;
   const until=route?.profileControls?.['profile-controls/'+host+'/'+id]||(id==='primary'&&route?.health?.controls?route.health.controlsUntil:0);
   $('transferStatus').textContent=until*1000>Date.now()?'Subscription only · Confirmed for this profile':'Subscription will be checked before approval.';
  };
  $('nextAccount').onchange=updateProfile;
  updateProfile();
 }
 const field=$('transferText');
 field.value=block?seed:shortHandoff(seed,Math.max(0,remaining));
 const text=()=>[field.value.trim(),note].filter(Boolean).join('\n\n');
 $('copyTransfer').onclick=async()=>{
  try{await navigator.clipboard.writeText(text());toast('Handoff prompt copied.')}
  catch{field.select();toast('Select Copy to copy the draft.')}
 };
 if($('pauseTransfer'))$('pauseTransfer').onclick=()=>pauseForHandoff(b);
 if($('manageTransfer'))$('manageTransfer').onclick=()=>manage(host,'Add a profile, sign in and check sign-in. Close this window without saving the assignment to keep the current builder.');
 if($('transferReview'))$('transferReview').onclick=()=>{
  const now=a.runs.build;
  if(now.operation==='refresh'){
   $('transferStatus').textContent='Finishing a status check. Try Review handoff when it clears.';return
  }
  if(now.operation||now.job||now.uncertain){
   $('transferStatus').textContent=now.operation==='plan'?'Checking this handoff. Please wait.':'Waiting for the current operation to finish.';return
  }
  if(now.host!==host||now.info.head!==i.head||now.info.digest!==i.digest||now.info.slot!==i.slot||
    now.info.history?.[0]?.run!==i.history?.[0]?.run||now.resumable!==b.resumable||handoffBlock(now)||now.guidance?.revision!==b.guidance?.revision||a.fleet.rev!==fleet.rev){
   $('transferStatus').textContent='Worker or guidance changed. Reopen Hand off to review the latest checkpoint.';return
  }
  if(!field.value.trim()||text().length>1200){field.closest('details').open=true;return field.focus()}
  const slot=$('nextAccount').value;
  handoffEdit={key:i.digest,source,host,run:i.history?.[0]?.run,revision:b.guidance.revision,text:field.value.trim(),slot};
  const button=$('transferReview');
  button.disabled=true;
  buildAction('plan',{slot,from:source,rev:fleet.rev,revision:b.guidance.revision,digest:i.digest,text:text()})
    .finally(()=>{if(button.isConnected)button.disabled=false});
 };
}
function commitHistory(){
 const {rows}=proofHistory(a.runs?.build);
 if(!rows.length||a.scope!==notes)return;
 modal(commitLabel(rows),'<p class="sub">codex/notes-search · Since the Notes starter · Newest first</p><div class="historyRows">'+
  rows.slice().reverse().map(row=>{
   const diff=row.changes.find(c=>c.file==='server.mjs');
   const lines=diff?'+'+diff.added+' / −'+diff.removed+' app lines':'No app change';
   return '<button data-revision="'+esc(row.head)+'"><code>'+esc(row.head.slice(0,8))+'</code><small>'+esc(when(row.committed*1000))+'</small><span>'+esc(lines)+'</span><span>'+esc(sweepLabel(row))+'</span></button>';
  }).join('')+'</div>','revisionDialog');
}
function inspectRevision(head){
 const {rows}=proofHistory(a.runs?.build);
 const row=rows.find(r=>r.head===head);
 if(!row||a.scope!==notes)return;
 const n=rows.indexOf(row);
 const nav=(i,label)=>'<button '+(rows[i]?'data-revision="'+esc(rows[i].head)+'"':'disabled')+'>'+label+'</button>';
 const list=nav(n-1,'← Older')+'<button id="backToHistory">History · '+esc(head.slice(0,8))+'</button>'+nav(n+1,'Newer →');
 const files=row.changes.map(c=>{
  const title='<span class="between"><code>'+esc(c.file)+'</code><span>+'+esc(c.added)+' / −'+esc(c.removed)+'</span></span>';
  if(!c.patch)return title;
  const patch=c.patch.split('\n').map(line=>'<span class="'+(line.startsWith('+')?'added':line.startsWith('-')?'removed':'')+'">'+esc(line)+'</span>').join('\n');
  return '<details class="patch"><summary>'+title+'</summary><pre tabindex="0">'+patch+'</pre>'+(c.partial?'<small>First 10 KB of this patch.</small>':'')+'</details>';
 }).join('');
 const last=previewRows(a.runs.build.info).sort((a,b)=>b.captured-a.captured)[0];
 const capture=hasCapture(row)?'<div><button id="zoomEvidence" data-shot="'+esc(head)+'" aria-label="Enlarge capture"><canvas data-evidence="'+esc(head)+'"></canvas></button><small>'+esc(previewLabel(row)+' · '+when(row.captured*1000))+'</small></div>':
  '<div><p>'+(row.hasEvidenceFolder?'No preview loaded for this commit.':'No screenshot linked to this commit.')+'</p>'+(last?'<button class="link" data-shot="'+esc(last.head)+'">View capture from '+esc(last.head.slice(0,8))+'</button>':'')+'</div>';
 const issues=(row.findings||row.observations)?.map(f=>'<li><b>'+esc(f.severity)+'</b> '+esc(f.title)+'</li>').join('');
 const tests=row.changes.some(f=>f.file!=='server.mjs');
 modal('Notes changes and test results','<div class="revTabs">'+list+'</div><div class="revBody">'+capture+'<div><h3>Changes since '+esc(row.base.slice(0,8))+'</h3>'+(row.committed?'<small>Committed '+esc(when(row.committed*1000))+'</small>':'')+files+
  '<p class="sub">'+(tests?'Tests also changed. Inspect the test diff before trusting a pass.':'No changes to the two tracked test files.')+'</p>'+
  (row.protectedChanges?'<p class="sub">'+(row.protectedChanges.length?'Changed criteria · '+esc(row.protectedChanges.join(', ')):'The committed spec, golden cases, baseline check and search driver match the starter.')+'</p>':'')+
  '<h3>Issues found during the app check</h3><p class="sub">'+esc(sweepLabel(row))+'</p>'+(issues?'<ul class="proofFindings">'+issues+'</ul>':'')+
  '</div></div>','revisionDialog');
 paintEvidence($('modal'),rows);

}
let proofSelection={scope:null,key:''},proofTimer;
function watchEvidence(build){
 clearTimeout(proofTimer);
 if(!build?.info?.checked||build.info.verified)return;
 const thresholds=[build.info.checked*1000+(build.job?75000:120000)];
 if(build.job)thresholds.push(Date.parse(build.info.updated)+600000);
 const due=thresholds.filter(ms=>ms>Date.now()).sort((a,b)=>a-b)[0];
 if(due)proofTimer=setTimeout(()=>{
  if(a.area==='loops'&&a.scope===notes&&!sim)loops();
 },Math.max(50,due-Date.now()+100));
}
function evidenceMap(){
 const pilot=a.scope===notes;
 return verificationPanel({repairAction:pilot&&a.runs?.enabled?repairAction:null,build:pilot?a.runs?.build:null,report:pilot?null:a.data?.review?.qa,trust:pilot?null:a.data?.review?.trust,esc,ic,
  selected:proofSelection.scope===a.scope?proofSelection.key:'',canSteer:pilot&&a.runs?.enabled,hasNote:pilot&&!!direction()});
}
// Project verification uses the server's scoped offer. Tokens stay in memory.
function projectExpiry(v){
 if(typeof v==='number'&&Number.isFinite(v)&&v>0&&v<=8640000000000)return v*1000;
 return typeof v==='string'&&/(?:Z|[+-]\d\d:\d\d)$/.test(v)?Date.parse(v):NaN;
}
function projectOffer(v,project,now=Date.now()){
 const text=s=>typeof s==='string'&&s.trim().length>0;
 const machine=Array.isArray(v?.machines)?v.machines.find(m=>m?.host===v.host):null;
 if(project==='61338758-fba1-4b8b-a7a1-ccdb324de6a1'||v?.fullRunRequired||v?.project!==project||v.delivery===true||v.included_only===false||v.state!=='ready'||!machine||!text(machine.model)||!text(machine.effort)||
    ![v.token,v.host,v.repository,v.branch,v.revision].every(text)||!(/^[a-f0-9]{40}(?:[a-f0-9]{24})?$/i.test(v.revision))||
    !Array.isArray(v.tickets)||!v.tickets.length||!v.tickets.every(t=>text(t)&&/^[a-z0-9_-]+-\d+$/i.test(t))||
    !Array.isArray(v.checks)||!v.checks.length||v.checks.some(c=>c?.ok!==true)||!(projectExpiry(v.expires)>now)||!((v.validUntil==null?Infinity:projectExpiry(v.validUntil))>now))return null;
 return {project,host:v.host,token:v.token,repository:v.repository,branch:v.branch,revision:v.revision,
  tickets:v.tickets.slice(),validUntil:v.validUntil,expires:v.expires,model:machine.model,effort:machine.effort};
}
const projectTasks=new Map(),uncertainStarts=new Set();
let mountedProject;
async function ownerReview(number,historyOnly=false){
 const title=number===3679?'Review Angular lint fixes':'Review shared-file exceptions';
 const seq=modal(title+' · #'+number,'<p role="status">Checking the GitHub account, revisions and every changed file…</p>','ownerReview');
 const active=()=>modalSeq===seq&&$('dialog').open&&a.scope===pdf;
 const call=(op,fields={})=>api('owner-review',{op,number,project:pdf,...fields}).catch(()=>null);
 const messages={owner:'Open North Star in the Windows session that runs it.',identity:'Sign in to GitHub CLI with the registered project owner account.',
  busy:'A review is already being checked. Try again shortly.',audit:'The audit history could not be verified. Decisions are locked.',
  reason:'Enter a short reason on one line.',changed:'The PR, account or target changed. Reopen the diff before deciding.',
  conflict:'Another decision was recorded. Check the history before continuing.',expired:'This review has expired or was already used. Reopen the diff.',
  incomplete:'GitHub did not return a complete supported text diff. Approval is locked.',unavailable:'Could not verify GitHub. Check your connection and sign-in.'};
 const names={approve:'Approved locally',decline:'Changes requested locally',revoke:'Revoked locally',stale:'Revision changed',pending:'Awaiting your decision'};
 const modalBody=$('modal');
 const result=await call(historyOnly?'history':'inspect');
 if(!active())return;
 const error=messages[result?.error]||'Review unavailable. Try again.';
 if(!result||result.error){
  modalBody.innerHTML='<p role="alert">'+esc(error)+'</p><div class="ownerActions"><button id="ownerRetry" class="outline">Try again</button>'+
    (!historyOnly?'<button class="link" id="ownerHistory">Local history</button>':'')+'</div>';
  $('ownerRetry').onclick=()=>ownerReview(number,historyOnly);
  if($('ownerHistory'))$('ownerHistory').onclick=()=>ownerReview(number,true);
  return;
 }
 const {manifest:m,history,patches,state}=result,last=history[0];
 const log=history.map(row=>'<li><b>'+esc(names[row.decision])+'</b> · '+esc(row.actor)+
   '<small>'+esc(new Date(row.when).toLocaleString())+' · '+esc(row.head.slice(0,8))+' into '+esc(row.base.slice(0,8))+' · '+row.count+' files</small>'+
   '<p>'+esc(row.reason)+'</p><details><summary>Decision ID</summary><code>'+esc(row.seal)+'</code></details></li>').join('');
 const ledger='<details class="ownerAudit" '+(historyOnly?'open':'')+'><summary>Owner decisions · '+history.length+'</summary>'+
   (log?'<ol>'+log+'</ol>':'<p>No local decisions yet.</p>')+'</details>';
 const canRevoke=last?.decision==='approve';
 const sameRevision=!!m&&last?.head===m.head&&last?.base===m.base;
 const posting=sameRevision&&last.decision==='revoke'?'revoke':state;
 const withdrawal=number===3680?'<p class="ownerHint">A local withdrawal leaves GitHub unchanged. Post the withdrawal here or comment <code>/revoke-pdf-guard</code> on '+link('https://github.com/Gorilla-Works/FBO/pull/3680','#3680')+' and rerun the guard.</p>':'';
 function decision(op){
  const cancel=()=>ownerReview(number,historyOnly);
  const subject=op==='revoke'?last:m;
  const phrase=op+' '+number+' '+subject.head.slice(0,8);
  const verb={approve:'Approve exact changes',decline:'Request changes',revoke:'Revoke approval'}[op];
  modalBody.innerHTML='<div class="ownerFlow"><h3>'+verb+'</h3><p>'+subject.count+' files · <code>'+esc(subject.head.slice(0,8))+
   '</code> into <code>'+esc(subject.base.slice(0,8))+'</code> on feature/mar-581</p>'+
   '<p class="ownerHint">This saves your decision on this PC. GitHub checks, independent review and the build hold remain in effect.</p>'+
   '<label for="ownerWhy">Reason for your decision</label><input id="ownerWhy" autocomplete="off" maxlength="400" placeholder="Briefly explain why" />'+
   '<label for="ownerConfirm">Type <code>'+esc(phrase)+'</code> to confirm</label><input id="ownerConfirm" autocomplete="off" autocapitalize="off" spellcheck="false" />'+
   '<div role="status" id="ownerMessage"></div><div class="ownerActions"><button class="outline" id="ownerBack">Back</button>'+
   '<button class="primary" id="ownerSave" disabled>'+verb+'</button></div></div>';
  $('dialog').scrollTop=0;
  const why=$('ownerWhy'),field=$('ownerConfirm'),save=$('ownerSave'),back=$('ownerBack');
  const validate=()=>save.disabled=!why.value.trim()||field.value!==phrase;
  why.oninput=field.oninput=validate;back.onclick=cancel;why.focus();
  save.onclick=async()=>{
   if(!active()||save.disabled)return;
   save.disabled=field.disabled=why.disabled=back.disabled=true;
   $('ownerMessage').textContent=op==='revoke'?'Checking the last receipt…':'Rechecking the PR and the exact diff…';
   const reply=await call(op,{proof:op==='revoke'?last.seal:result.token,phrase:field.value,reason:why.value.trim()});
   if(!active())return;
   if(!reply?.saved){
    $('ownerMessage').textContent=messages[reply?.error]||'Save unconfirmed. Check decision history before retrying.';
    back.disabled=false;back.textContent='Check history';back.onclick=()=>ownerReview(number,true);return;
   }
   const saved=reply.saved;
   modalBody.innerHTML='<div class="ownerFlow"><h3>'+esc(names[saved.decision])+'</h3><p>Recorded for '+esc(saved.head.slice(0,8))+' · '+esc(saved.actor)+
    '</p>'+(saved.decision==='revoke'?withdrawal:number===3680&&saved.decision==='approve'?'<p>Reopen the review to post this decision to GitHub.</p>':'<p>No GitHub changes.</p>')+'<small>Receipt '+esc(saved.seal.slice(0,16))+'</small>'+
    '<div class="ownerActions"><button class="link" id="ownerHistory">History</button><button class="outline" id="ownerRecheck">Reopen review</button><button class="primary" id="ownerDone">Done</button></div></div>';
   $('ownerRecheck').onclick=()=>ownerReview(number);
   $('ownerDone').onclick=close;$('ownerHistory').onclick=()=>ownerReview(number,true);
  };
 }
 if(historyOnly){
  modalBody.innerHTML='<p>History on this PC. Open the diff to check the current revision.</p>'+withdrawal+ledger+
   '<div class="ownerActions">'+(canRevoke?'<button id="ownerRevoke" class="outline">Revoke approval</button>':'')+
   '<button id="ownerRetry" class="primary">Open diff</button></div>';
  $('ownerRetry').onclick=()=>ownerReview(number);
  if(canRevoke)$('ownerRevoke').onclick=()=>decision('revoke');
  return;
 }
 const risk=path=>path.startsWith('.github/')||path.endsWith('/pdf-shared-allowlist.txt')?'Policy':
   /\/(invoice|vms-daily-timesheet|transaction\/vms-[^/]+)\//.test(path)?'VMS':'';
 const files=[...m.files].sort((x,y)=>Number(!!risk(y.path))-Number(!!risk(x.path)));
 const count=files.filter(f=>risk(f.path)).length;
 const rows=files.map((f,i)=>{
  const k=f.path.lastIndexOf('/'),r=risk(f.path);
  return '<details data-owner-file="'+i+'"><summary><span>'+(r?'<em>'+r+'</em>':'')+esc(f.path.slice(k+1))+
   '<small>'+esc(f.path.slice(0,k+1))+'</small></span><code>+'+f.added+' −'+f.deleted+'</code></summary></details>';
 }).join('');
 const checks={guard:'Guard failed',failed:'Checks failed',pending:'Checks running',incomplete:'Incomplete',passed:'Reported checks passed'};
 const peers={changes:'Changes requested',recorded:'Approval recorded',none:'No peer approval'};
 const warning=number===3680?'These entries would cover later edits to the same paths until removed. The feature branch owner can post a saved decision to GitHub.':
   'Only this exact diff is covered. A change to either revision requires a new decision.';
 modalBody.innerHTML='<div class="ownerFlow"><div class="ownerState"><b>'+esc(names[state])+'</b><small>'+esc(result.actor)+'</small></div>'+
  '<p><code>'+esc(m.head.slice(0,8))+'</code> → '+esc(m.base_ref)+' <code>'+esc(m.base.slice(0,8))+'</code>'+(m.draft?' · Draft':'')+'</p>'+
  '<div class="ownerSignals"><span><small>GitHub checks</small>'+esc(checks[result.signals.checks]||'Unverified')+'</span>'+
  '<span><small>GitHub review</small>'+esc(peers[result.signals.reviews]||'Unverified')+'</span>'+
  '<button class="link" id="ownerRecheck">Recheck</button></div>'+
  '<p class="ownerHint">'+esc(warning)+' A local decision cannot clear GitHub checks or start a build.</p>'+
  (state==='stale'?'<p role="alert">The previous decision is for a different version.</p>':'')+
  (number===3680&&['approve','revoke'].includes(posting)?'<button class="primary" id="postGuard">'+
    (posting==='approve'?'Post approval to GitHub…':'Post withdrawal to GitHub…')+'</button>':'')+
  '<div class="ownerStats"><b>'+files.length+' files</b> · '+count+' sensitive · +'+m.added+' −'+m.deleted+'</div>'+
  '<input type="search" id="ownerFilter" aria-label="Find a changed file" placeholder="Filter files by path" />'+
  '<div class="ownerFiles">'+rows+'<p id="noOwnerFile" hidden>No matching file.</p></div>'+
  '<details class="ownerAudit"><summary>Commit IDs and file list digest</summary><small>'+esc(m.branch)+'</small><code>'+esc(m.head)+'</code><small>'+esc(m.base_ref)+'</small><code>'+esc(m.base)+'</code><small>Scope digest</small><code>'+esc(result.scope)+'</code></details>'+
  ledger+'<div class="ownerActions">'+(canRevoke&&sameRevision?'<button id="ownerRevoke" class="outline">Revoke approval</button>':
   '<button class="outline" id="ownerDecline">Request changes</button><button class="primary" id="ownerApprove">Approve…</button>')+'</div></div>';
 if($('postGuard'))$('postGuard').onclick=()=>{
  const phrase='post '+posting+' 3680 '+m.head.slice(0,8);
  const command=posting==='approve'?'/approve-pdf-guard feature/mar-581 #3680 '+m.head+' '+m.base:'/revoke-pdf-guard';
  modalBody.innerHTML='<div class="ownerFlow"><h3>Post your decision on PR #3680?</h3>'+
   '<p>GitHub will show this comment to everyone with access to FBO. Your private reason stays here.</p><code style="overflow-wrap:anywhere">'+esc(command)+'</code>'+
   '<p>This changes the next guard result. It does not merge or start a build. Rerun the guard after posting.</p>'+
   '<label for="postPhrase">Type <code>'+esc(phrase)+'</code></label><input autocomplete="off" id="postPhrase">'+
   '<div role="status" id="postStatus"></div><div class="ownerActions"><button class="outline" id="postCancel">Back</button>'+
   '<button class="primary" disabled id="postConfirm">Post to GitHub</button></div></div>';
  const field=$('postPhrase'),button=$('postConfirm'),back=$('postCancel');
  back.onclick=()=>ownerReview(number);
  field.oninput=()=>button.disabled=field.value!==phrase;
  button.onclick=async()=>{
   if(!active()||button.disabled||field.value!==phrase)return;
   field.disabled=button.disabled=back.disabled=true;
   $('postStatus').textContent='Rechecking the exact files, branch and account…';
   const reply=await call('publish-guard',{token:result.token,seal:last.seal,phrase});
   if(!active())return;
   const ok=reply?.comment&&/^[1-9][0-9]*$/.test(reply.comment);
   const url='https://github.com/Gorilla-Works/FBO/pull/3680';
   $('postStatus').innerHTML=ok?'Posted. '+link(url+'#issuecomment-'+reply.comment,'View decision')+' · '+link(url+'/checks','Rerun the guard in GitHub'):
    esc(messages[reply?.error]||({policy:'Feature owner policy is not installed for this revision.',duplicate:'Already attempted. Inspect GitHub before taking another action.'}[reply?.error])||'Result unconfirmed. Check GitHub before retrying.')+' '+link(url,'Open #3680');
   back.disabled=false;back.textContent='Back to review';
  };
 };
 const boxes=[...modalBody.querySelectorAll('[data-owner-file]')];
 $('ownerRecheck').onclick=()=>ownerReview(number);
 for(const box of boxes)box.ontoggle=()=>{
  if(!box.open||box.querySelector('pre'))return;
  const pre=document.createElement('pre');
  for(const line of patches[files[Number(box.dataset.ownerFile)].path].split('\n')){
   const el=document.createElement('span');el.className=line.startsWith('+')?'add':line.startsWith('-')?'del':'';
   el.textContent=line+'\n';pre.append(el);
  }
  box.append(pre);
 };
 $('ownerFilter').oninput=e=>{
  const term=e.target.value.trim().toLowerCase();
  boxes.forEach((box,i)=>box.hidden=!files[i].path.toLowerCase().includes(term));
  $('noOwnerFile').hidden=boxes.some(box=>!box.hidden);
 };
 if($('ownerApprove'))$('ownerApprove').onclick=()=>decision('approve');
 if($('ownerDecline'))$('ownerDecline').onclick=()=>decision('decline');
 if($('ownerRevoke'))$('ownerRevoke').onclick=()=>decision('revoke');
}
function planSummary(a){
 if(!a||!Array.isArray(a.items))return '';
 return JSON.stringify([a.base,a.revision,a.open_prs,a.items,a.queue,a.holds,a.planning?.actions]);
}
function preparationPanel(v,lastCheck){
 const r=v.repairs, a=r.report, p=a?.planning, q=a?.queue;
 const host=(v.machines||[]).map(m=>m.host).join(', ')||'No machine assigned';
 const lead=r.busy?'Refreshing the ticket plan…':r.error?'Ticket plan refresh failed':v.state==='held'?'Machine build on hold':'Linear ticket plan';
 const compared=lastCheck&&lastCheck.checked!==r.checked&&lastCheck.summary&&a&&!r.busy;
 const feedback=r.error==='timeout'?'The live checks timed out. Retry when both services are available.':r.error?'Could not verify the checkout or live services. Try again.':
   r.busy?'Reading Linear and GitHub. You can leave this page.':compared?(lastCheck.summary===planSummary(a)?'Check complete. No changes to the plan, queue or open PR list.':'Check complete. The plan, queue or open PR list changed.'):'';
 const status=v.state!=='held'?'<p class="scopeNotice">'+esc(v.reason||v.state)+'</p>':'';
 const header='<div class="fullScope"><div class="eyebrow">'+esc(host)+'</div><h2 role="status">'+lead+'</h2>'+status+
   '<p>Compare tickets and pull requests. Refreshing the plan leaves the build paused.</p>'+
   '<div class="pdfTools"><button id="pdfPrepare" class="outline" '+(r.busy?'disabled aria-busy="true"':'')+'>'+(r.busy?'Checking…':r.checked?'Refresh tickets':'Check tickets')+'</button>'+
   (r.checked?'<small>Checked '+esc(new Date(r.checked).toLocaleString())+'</small>':'')+'</div><div role="status" id="pdfFeedback">'+esc(feedback)+'</div>';
 if(!a||r.busy||r.error)return header+'</div>';
 const names={queued:'Build queue',verify_existing_pr:'Review existing PR',verify_integration:'Verify existing work',recover_work:'Recover existing work',owner_acceptance:'Owner acceptance',resolve_multiple_prs:'Compare overlapping pull requests',reconcile_scope:'Check changed scope',parked:'Parked in the plan'};
 const github='https://github.com/'+a.repository.split('/').map(encodeURIComponent).join('/')+'/';
 const pr=n=>'<a target="_blank" rel="noopener noreferrer" href="'+github+'pull/'+encodeURIComponent(n)+'">#'+esc(String(n))+'</a>';
 const first=new Set(Object.values(q?.first||{}).flat());
 const queued=a.items.filter(t=>t.route==='queued');
 const consistent=Array.isArray(a.items)&&a.items.length===p.open_count&&queued.length===p.queued&&new Set(a.items.map(t=>t.id)).size===a.items.length&&[...first].every(id=>queued.some(t=>t.id===id));
 if(!consistent)return header+'<p class="scopeNotice">The issue counts changed. Check again before planning.</p></div>';
 const issue=id=>'<a target="_blank" rel="noopener noreferrer" href="https://linear.app/teamgw/issue/'+encodeURIComponent(id)+'">'+esc(id)+'</a>';
 const show=t=>{
   const reasons=[...new Set([...(q?.holds?.[t.id]||[]),...(q?.deferred?.[t.id]||[])])];
   const evidence=[...(t.prs||[]).map(x=>pr(x.number)+' '+esc(x.state)),...(t.commits||[]).map(c=>'<a target="_blank" rel="noopener noreferrer" href="'+github+'commit/'+encodeURIComponent(c)+'">'+esc(c.slice(0,8))+'</a>')];
   return '<li>'+issue(t.id)+(t.assigned?' · assigned':'')+
    (first.has(t.id)?' · eligible when the build starts':reasons.length?' · '+esc(reasons.join(', ').replaceAll('_',' ')):'')+
    (evidence.length?' · '+evidence.join(' · '):'')+'</li>';
 };
 const states=new Map();
 for(const item of a.items){
   if(!states.has(item.state))states.set(item.state,new Map());
   const groups=states.get(item.state);
   if(!groups.has(item.route))groups.set(item.route,[]);
   groups.get(item.route).push(item);
 }
 const order=['Backlog','Todo','In Progress','In Review'];
 const rank=s=>order.includes(s)?order.indexOf(s):order.length;
 const sections=[...states].sort(([x],[y])=>rank(x)-rank(y)).map(([state,groups])=>{
   const rows=[...groups].sort(([k],[l])=>Number(l==='queued')-Number(k==='queued'));
   const total=rows.reduce((n,[,items])=>n+items.length,0);
   const title=k=>Object.hasOwn(names,k)?names[k]:'Check changed scope';
   const split=rows.map(([k,items])=>items.length+' '+title(k).toLowerCase()).join(' · ');
   return '<details class="scopeList"><summary>'+esc(state)+' · '+total+'<small>'+esc(split)+'</small></summary>'+
    rows.map(([k,items])=>'<div><b>'+esc(title(k))+' · '+items.length+'</b><ul>'+items.map(show).join('')+'</ul></div>').join('')+'</details>';
 }).join('');
 const fbo=a.project===pdf&&a.repository==='Gorilla-Works/FBO'&&a.feature==='feature/mar-581';
 const tracked=a.open_prs.filter(n=>!fbo||!['closed','merged'].includes(v.pulls?.items?.[n]?.state));
 return header+
   '<h3>'+a.items.length+' open Linear tickets</h3>'+
   '<p>'+queued.length+' queued · '+(a.items.length-queued.length)+' tracked separately</p>'+
   (q?'<p><strong>'+first.size+' candidates for the first build</strong> · '+(queued.length-first.size)+' queued for later'+
     (first.size?'<br>'+[...first].map(issue).join(', '):'')+'</p>':
     '<p>Check '+esc([...p.actions,...a.holds].join(', ').replaceAll('_',' '))+'</p>')+sections+
   '<details class="scopeList"><summary>Plan revision and open pull requests</summary><p>Plan '+esc(a.revision.slice(0,8))+' · GitHub '+esc(a.base.slice(0,8))+'. '+
   (a.revision!==a.base?'The plan and feature branch differ. ':'')+'</p>'+
   (q?'<p>'+p.worker_proposals+' mapped to a worker · '+p.host_proposals.length+' mapped to this PC. Mapping does not start work.</p>':'')+
   '<p>'+tracked.length+' open PRs into '+esc(a.feature)+' '+tracked.map(pr).join(', ')+'</p><small>PRs and commits still need verification.</small></details></div>';
}
let pdfOrbit=null,lastPdfRun=null;
// The PDF full run reuses the Notes Agent activity renderer; desk_pdf_run.py builds the same snapshot shape.
function pdfOrbitPanel(r){
 if(!r?.orbit||typeof agentOrbit!=='function')return '';
 pdfOrbit??=agentOrbit({a,esc,ic,modelTitles,when});
 try{return pdfOrbit(r.orbit)}catch{return ''}
}
// Trust ladder and review rounds for the PDF run, from the same snapshot (PR reviews, CI and merges).
function pdfEvidencePanels(r){
 const b=r?.orbit;lastPdfRun=r;if(!b?.info)return '';
 let html='';
 try{html+=roundChart(b.info,esc,b.tracker?.assignments)}catch{}
 try{html+=verificationPanel({build:b,report:null,trust:null,esc,ic,selected:proofSelection.scope===pdf?proofSelection.key:'',canSteer:false,hasNote:false,repairAction:null})}catch{}
 return html;
}
function pdfRunPanel(v){
 const r=v.run||{state:'unknown',reason:'Status not read yet.'},ship=r.ship||{};
 const running=r.state==='running';
 const counts=ship.state?'<p class="sub">Runner '+esc(ship.state)+(ship.builds!==undefined?' · builds '+esc(ship.builds)+' · sweeps '+esc(ship.sweeps)+' · reviews '+esc(ship.reviews):'')+(ship.head?' · head '+esc(String(ship.head).slice(0,8)):'')+'</p>':'';
 return pdfOrbitPanel(r)+pdfEvidencePanels(r)+'<section class="envPanel" id="pdfRunPanel"><p class="eyebrow">'+esc(r.host||'minisforum4')+' · Full run</p><h2 role="status">'+
  (running?'Full PDF run is working · '+(r.agents||[]).length+' agents':r.state==='paused'?'Full PDF run paused':'Full PDF run')+'</h2><p>'+esc(r.reason||'')+'</p>'+counts+
  '<p class="envNote">Claude Opus 5.5 on '+esc(r.host||'minisforum4')+'. Merges ticket work into feature/mar-581 and updates Linear. Never touches main or sprint.</p>'+
  '<div class="flex">'+(running?'<button data-pdf-run="run-pause">Pause after current step</button>':r.state==='unknown'?'':'<button class="primary" data-pdf-run="run-start">Start full run</button>')+
  '<button class="link" data-pdf-run="run-status">Refresh run status</button></div>'+
  ((r.followups||[]).length?'<details><summary>Follow-ups the run recorded · '+r.followups.length+'</summary><ul>'+r.followups.map(f=>'<li>'+esc(f)+'</li>').join('')+'</ul></details>':'')+
  ((r.agents||[]).length?'<ul class="runAgents">'+r.agents.map(x=>'<li><b>'+esc(x.ticket||x.id||'')+'</b> '+esc(x.department||x.role||'')+' · '+esc(x.state||'')+(x.note?' · '+esc(x.note):'')+'</li>').join('')+'</ul>':'')+
  (r.tail?'<details><summary>Latest runner output'+(r.log?' · '+esc(r.log):'')+'</summary><pre class="runTail">'+esc(r.tail)+'</pre></details>':'')+
  '<div role="status" id="pdfRunFeedback"></div></section>';
}
document.addEventListener('click',async e=>{
 const b=e.target.closest?.('[data-pdf-run]');if(!b)return;
 const op=b.dataset.pdfRun,fb=document.getElementById('pdfRunFeedback');
 if(op==='run-start'&&!confirm('Start the full PDF Timesheet Import run on minisforum4? It merges into feature/mar-581 and updates Linear.'))return;
 b.disabled=true;if(fb)fb.textContent=op==='run-start'?'Starting on minisforum4…':op==='run-pause'?'Pausing…':'Checking minisforum4…';
 const res=await api('project-build',{op,project:pdf}).catch(()=>null);
 b.disabled=false;
 if(fb)fb.textContent=res?.run?(res.run.reason||res.run.state):'minisforum4 did not confirm. Check status.';
});
function githubPrereqs(v){
 const state=v.pulls||{},items=state.items||{};
 const rows=[[3680,'Shared-file exceptions'],[3679,'Lint cleanup']].map(([n,label])=>{
  const pr=items[n]||{},url='https://github.com/Gorilla-Works/FBO/pull/'+n;
  let action,desc;
  if(pr.state==='merged'){
   action='<strong class="good">Merged</strong>';
   desc='Merged into feature/mar-581 · '+esc(pr.sha.slice(0,8));
  }else if(pr.state==='open'){
   desc=n===3680?'Check the latest owner decision and GitHub checks.':'Review the changed files and CI results.';
   action='<button class="outline" data-owner-review="'+n+'">'+(n===3680?'Review exceptions':'Review cleanup')+'</button>';
  }else{
   desc=pr.state==='closed'?'Closed without merging.':pr.state==='conflict'?'Merge conflict. Check the PR before review.':
    (state.busy?'Checking GitHub…':'Status unavailable. Refresh GitHub to check again.');
   action=link(url,'Open PR');
  }
  return '<li><span><b>'+link(url,label+' · #'+n)+'</b><small>'+desc+'</small></span>'+action+'</li>';
 });
 return '<section class="envBox"><div class="envTop"><h2>GitHub prerequisites</h2><button class="outline" id="checkPrereqs" '+
 (state.busy?'disabled':'')+'>'+(state.busy?'Checking…':'Refresh GitHub')+'</button></div><ul>'+rows.join('')+'</ul>'+
 '<details class="ownerAudit"><summary>Local decision history</summary><button class="link" data-owner-log="3680">Exceptions · #3680</button> <button class="link" data-owner-log="3679">Cleanup · #3679</button></details></section>';
}
function claudeSetup(v,e,disabled){
 const m=(v.machines||[]).find(x=>x.host==='minisforum4'&&x.model?.startsWith('claude-'));
 if(!m)return '';
 const match=m.model==='claude-opus-5-5'&&m.effort==='high';
 if(!match)return '<section class="envBox"><h2>Set up Claude on minisforum4</h2><p>In Machines, select Claude Primary, Opus 5.5 and High effort for PDF Import.</p></section>';
 const testing=e.busy&&e.phase==='test-claude',checking=e.busy&&e.phase==='check-claude';
 const ok=e.claude?.state==='passed',sample=e.sample?.state==='passed';
 const issue=x=>({held:'Check Claude sign-in, usage controls and the worker package.',uncertain:'No confirmed response. Check the VPN and machine before retrying.',busy:'Machine reserved. Wait for the active check to finish.'})[x?.state];
 const time=x=>esc(new Date(x.checked).toLocaleString());
 const off=disabled?'disabled':'',live=v.run?.state==='running';
 return '<section class="envBox" aria-label="Claude worker"><div class="envTop"><div><small>MINISFORUM4 · PRIMARY</small><h2>Claude Opus 5.5 · High</h2></div>'+
 '<button class="outline" id="claudeCheck" '+off+'>'+(checking?'Checking…':'Check worker')+'</button></div>'+
 '<ul><li><span><b>PDF worker</b><small>'+(checking?'Checking subscription, sandbox and ticket scope…':issue(e.claude)||
 (ok?'Last check '+time(e.claude)+' · '+esc(e.claude.revision)+' · '+esc(e.claude.tickets)+' eligible tickets':'Verify Claude, the sandbox and the staged PDF files.'))+'</small></span>'+
 '<strong class="'+((ok||live)&&!checking?'good':'')+'">'+(checking?'Checking':live?'Running':ok?'Verified':'Paused')+'</strong></li>'+
 '<li><span><b>Sample build and review</b><small>'+(testing?'Claude is editing a disposable file and checking the result…':issue(e.sample)||
 (sample?'Failed before the fix, passed after it. Separate review clean · '+time(e.sample):'Tests the connection using a disposable task. Uses two Claude sessions.'))+
 '</small></span><button class="outline" id="claudeTest" '+off+'>'+(testing?'Testing…':sample?'Test again':'Test Claude')+'</button></li></ul>'+
 '<p class="envNote">'+(live?'Full PDF run is working on minisforum4. Progress is under Full run above and in Tickets and Progress.':'PDF Import is paused. Start the full run above. The sample leaves GitHub and Linear untouched.')+'</p></section>';
}
function pdfSetup(v){
 const e=v.environment;
 if(v.project!==pdf||!e)return '';
 const r=e.access, busy=e.busy, testing=busy&&e.phase==='test-copy',checking=busy&&e.phase==='environment';
 const disabled=busy||v.verification?.status==='running'||v.state!=='held';
 const row=(label,ok,details)=>'<li><span><b>'+esc(label)+'</b><small>'+esc(details)+'</small></span><strong class="'+
   (ok===true?'good':ok===false?'warn':'')+'">'+(ok===true?'Verified':ok===false?'Check setup':'Unchecked')+'</strong></li>';
 const dbText={unchecked:'Test a temporary copy of the stopped Phoenix database. The original stays read-only.',
   passed:'Tables opened. The copy was removed and the original stayed unchanged.',
   failed:'The copy was removed. Database checks failed. Check the local Phoenix files before retrying.',
   unavailable:'Check Docker Desktop, the installed SQL images and the stopped dev-sql-server. North Star will never stop it.',
   uncertain:'Cleanup or original data could not be verified. Inspect the local SQL sandbox before another attempt.'};
 const db=e.db||'unchecked';
 const route=(v.machines||[]).some(m=>m.host==='minisforum4');
 return claudeSetup(v,e,disabled)+'<section class="envBox" aria-label="PDF environment"><div class="envTop"><div><small>PDF IMPORT · THIS PC</small>'+
  '<h2>Set up the test environment</h2></div><button class="outline" id="envCheck" '+(disabled?'disabled':'')+'>'+
  (checking?'Checking…':r?'Recheck access':'Check access')+'</button></div>'+
  '<p>'+(route?'Builds are assigned to minisforum4. ':'Check the minisforum4 assignment in Machines. ')+
  'The database and credentials stay on this PC. Keep it on for private tests.</p>'+
  '<div role="status" id="envFeedback">'+(checking?'Checking GitHub and the Linear project…':testing?'Testing a private database copy. Cleanup runs automatically.':
    r?'Access checked '+esc(new Date(e.checked).toLocaleString()):'Use the accounts already signed in on this PC.')+'</div>'+
  '<ul>'+row('GitHub',r?!!r.github:null,r?.github?'Feature owner and branch confirmed.':'Uses the GitHub CLI work account with FBO access.')+
  row('Linear',r?!!r.linear:null,r?.linear?'PDF Import project readable. Write access is untested.':'Uses the Windows user variable LINEAR_API_KEY.')+
  '<li><span><b>FBO test login</b><small>FBO_LOCAL_EMAIL and FBO_LOCAL_PASSWORD are used only for isolated final QA.</small></span><strong>'+
  (!r?'Unchecked':r.login?'Saved':'Missing')+'</strong></li></ul>'+
  '<details class="envDb" '+(testing||db==='uncertain'?'open':'')+'><summary>Database copy · '+
  (testing?'Testing…':({passed:'Test passed',failed:'Test failed',uncertain:'Check cleanup',unavailable:'Unavailable'}[db]||'Not tested'))+'</summary>'+
  '<p>'+esc(dbText[db]||dbText.uncertain)+'</p>'+
  (e.tested?'<small>Last attempt '+esc(new Date(e.tested).toLocaleString())+'</small>':'')+
  '<p>Uses about 2 GB of temporary storage in Docker with networking disabled. Only the copy is deleted.</p>'+
  '<button class="outline" id="envCopy" '+(disabled||db==='uncertain'?'disabled':'')+'>'+(testing?'Testing…':'Create, test and remove copy')+'</button></details>'+

  '<p class="envNote">Full QA still requires isolated app services and signed-in tests. These setup checks cannot start a build.</p></section>';
}


function pdfVerification(v){
 const x=v.verification;
 if(!x||v.project!==pdf)return '';
 const busy=x.status==='running',startable=v.state==='held'&&!busy&&!v.environment?.busy&&v.pulls?.items?.[3679]?.state==='open';
 if(!x.id&&!startable)return '';
 const steps=[['source','Check the PR commits'],['bundle','Match the app to the PR'],['M059','Answer questions and retry',20],
   ['M064','Preview pages and recover errors',12],['GW2','Find and open PDFs',20],['M401','Accept and submit timesheets',28],
   ['integrity','Check for missing results'],['recheck','Recheck PR commits and CI']];
 const events=x.events||[],last=events.at(-1),failed=x.status==='failed'||x.status==='unverified'||x.status==='stale';
 const status={running:'Testing PDF Import',stale:'The tested PR is out of date',unverified:'Test result unconfirmed',failed:'PDF browser test run stopped',
   held:'Browser tests passed · Delivery on hold',checked:'PDF browser tests passed'};
 const clock=iso=>esc(new Date(iso).toLocaleTimeString());
 const details=steps.map(([key,label,total],i)=>{
  const row=events.find(e=>e.name===key),current=x.phase===key,problem=current&&failed;
  const item=problem?'problem':row?'ok':current&&busy?'active':'';
  const result=row?(row.passed?row.passed+' / '+total:clock(row.when)):problem?'Stopped':current&&busy?'<time data-loop-since="'+esc(last?.when||x.started)+'">Running</time>':total?total+' checks':'Pending';
  return '<li class="'+item+'"><i aria-hidden="true">'+(row?'✓':problem?'!':i+1)+'</i><span>'+label+'</span><small>'+result+'</small></li>';
 }).join('');
 const ci={guard:'At the last check, GitHub blocked the lint fixes under the shared-file rule.',failed:'GitHub reports a failing check.',pending:'GitHub checks are running.',incomplete:'GitHub checks are incomplete.',passed:'Reported head checks passed.',unavailable:'GitHub checks are unavailable.'};
 const peer={changes:'A reviewer requested changes.',none:'No peer approval on this revision.',recorded:'GitHub shows a peer approval.',unavailable:'Peer review status unavailable.'};
 const message=x.status==='stale'?'The pinned revision has changed. The browser test package must be rebuilt before another run.':
   last?.name==='recheck'?(ci[last.checks]||'')+' '+(peer[last.reviews]||''):failed?'No verified result for this round. Review the stopped step and retry.':'';
 const history=(x.history||[]).map(h=>'<li>'+esc(new Date(h.started).toLocaleString())+' · '+esc(h.passed)+' / 80 · '+esc(status[h.status]||h.status)+'</li>').join('');
 return '<section class="pdfLoop" aria-label="PDF browser verification">'+
  '<div class="loopHeading"><div><small>LOCAL BROWSER TESTS · THIS PC</small><h2 role="status">'+esc(status[x.status]||'Test PDF Import before delivery')+'</h2></div>'+
  (startable?'<button class="primary" id="pdfVerify">'+(x.id?'Rerun tests':'Run browser tests')+'</button>':'')+'</div>'+
  '<p>Tests the app in English and French on phone and desktop layouts. The service responses are simulated.</p>'+
  (x.id&&!busy?'<p class="envNote">Saved result for PR #3679 at '+esc((x.head||'').slice(0,8))+' against '+esc((x.base||'').slice(0,8))+'. This does not verify the latest feature branch.</p>':'')+
  (!x.id?'<p>80 checks on PR #3679. This won’t start a machine build or change tickets.</p>':
   '<div class="loopCounts"><b>'+esc(x.passed)+' / 80</b><span>PR #3679 · '+esc(x.head.slice(0,8))+'</span><span>'+esc(new Date(x.started).toLocaleString())+'</span></div>'+
   (busy?'<p role="status">'+esc(({source:'Checking that GitHub still has the expected changes.',bundle:'Comparing the local app files with PR #3679.',M059:'Testing saved answers and retrying a failed request.',M064:'Testing zoom, page loading and error recovery.',GW2:'Testing PDF navigation with touch and keyboard controls.',M401:'Testing submission and checking that retries do not submit twice.',integrity:'Confirming all four test groups finished and the app stayed unchanged.',recheck:'Checking for new commits and reading GitHub results again.'})[x.phase]||'Finishing the test run.')+' Counts update after each group.</p>':'')+'<progress max="80" value="'+Number(x.passed)+'" aria-label="Browser checks passed"></progress><ol>'+details+'</ol>'+
   (message?'<p class="loopResult">'+esc(message)+'</p>':'')+
   '<details><summary>Tested commits'+(history?' and past runs':' and build details')+'</summary><small>Round '+esc(x.id)+'<br>Head '+esc(x.head)+'<br>Base '+esc(x.base)+
   (events[1]?.bundle?'<br>Build digest '+esc(events[1].bundle):'')+'</small>'+
   '<p>Counts include overlapping scenarios across the four groups. Integrated QA and delivery still require separate checks.</p>'+(history?'<ul>'+history+'</ul>':'')+'</details>')+
   (x.unsaved?'<p>History could not be saved.</p>':'')+'<div role="status" id="loopFeedback"></div></section>';
}
function fullRunPanel(v,lastCheck){
 if(v?.repairs?.registered)return (v.project===pdf?pdfRunPanel(v)+githubPrereqs(v):"")+pdfSetup(v)+pdfVerification(v)+preparationPanel(v,lastCheck);
 const inv=v?.inventory;
 if(!inv||!Array.isArray(inv.open)||!v.fullRunRequired)
  return '<h2 role="status">Project build unavailable</h2><p>Cannot verify the complete plan. No build can start.</p><button id="projectRefresh" class="link">Refresh status</button>';
 const groups=[['eligible','Eligible for ticket checks'],['waiting','Waiting on dependencies or scope'],
  ['missing','No ticket test'],['mock','Prototype checks only'],['unmapped','Tests need a worker mapping'],
  ['building','In progress'],['review','In review'],['parked','Parked']];
 const open=inv.open,all=open.length,eligible=open.filter(t=>t.group==='eligible');
 const num=keys=>open.filter(t=>keys.includes(t.group)).length;
 const link=t=>'<a target="_blank" rel="noopener noreferrer" href="https://linear.app/teamgw/issue/'+encodeURIComponent(t.id)+'">'+esc(t.id)+'</a>';
 const totalMissing=num(['missing','mock','unmapped']);
 const labels=[[eligible.length,'eligible'],[num(['waiting']),'waiting'],[totalMissing,'need tests or mapping'],[num(['building','review']),'active or in review'],[num(['parked']),'parked']];
 const host=(v.machines||[]).map(m=>m.host).join(', ')||'No machine assigned';
 const returned=v.state==='returned'&&v.qa_ready===false&&v.returned;
 const receipt=returned?'<div class="scopeNotice"><b>Ticket changes returned to this PC</b><p>'+esc(returned.tickets.join(', '))+' · '+esc(returned.revision.slice(0,8))+'</p>Full QA, merge and Linear completion are unconfirmed.</div>':
  ['uncertain','running','checking'].includes(v.state)?'<div class="scopeNotice">'+esc(v.reason)+'</div>':'';
 const r=v.repairs||{},g=r.git,t=r.tracker,s=r.samples,busy=r.busy;
 const external=(url,label)=>'<a target="_blank" rel="noopener noreferrer" href="'+url+'">'+label+' ↗</a>';
 const download=(name,label)=>r.names?.includes(name)?'<button class="pdfFile" data-pdf-file="'+name+'">'+label+'</button>':'';
 const state=(key,name)=>'<li class="'+(!Object.hasOwn(r,key)?'pending':r[key]?'observed':'failed')+'">'+name+'</li>';
 const issue=id=>link({id});
 const row=(title,detail,actions,open=false)=>'<details class="repairRow"'+(open?' open':'')+'><summary>'+title+'</summary><p>'+detail+'</p><div class="pdfTools">'+actions+'</div></details>';
 const pr=external('https://github.com/Gorilla-Works/FBO/pull/3641','Review PR #3641');
 const stale=r.stale||g&&g.head!==inv.github;
 const brief=r.names?.includes('repairs.md')?
  'Continue PDF Timesheet Import in Gorilla-Works/FBO at '+g.head+'. Read the North Star repair drafts in ~/.gwstack-runner/desk/repair-drafts/'+v.project+'/'+r.key+'/. Review coverage.patch against the pinned contract, then work through repairs.md. Keep private verification on this PC. Confirm who owns each ticket before making changes. Qualify the full queue with host QA, GitHub CI and Linear readback. Use the pinned engine_ci workflow inventory for feature/mar-581. Keep GitHub settings unchanged. This handoff grants no permission to launch or merge.':'';
 const parts=[];
 if(g){
  parts.push(row('Engine checks for feature PRs', 'Use the engine to verify CI and independent reviews before automatically merging eligible low-risk PRs into feature/mar-581. No GitHub settings change is needed. Full delivery is still on hold.', '',true));
  parts.push(row('Check the isolation fix', 'PR #3641 · '+esc(g.pr)+' · '+esc(g.commit.slice(0,8))+' · '+g.green.length+' of 2 expected checks passed. '+(g.pr==='merged'?'Verify CI on the landed revision.':'The fix has not landed. Leave promotion and merge to the release owner.'),pr,false));
 }else if(r.checked)parts.push(row('GitHub check unavailable','Verify GitHub CLI access on this PC, then check again.',pr,true));
 if(t){
  const parents=Object.entries(t.parents);
  const list=parents.map(([id,children])=>'<span class="pdfParent">'+issue(id)+' → '+children.map(issue).join(', ')+'</span>').join('');
  parts.push(row('Check who owns each Linear ticket',t.matched+' of '+all+' open issues matched. '+t.additional+' other open issues are outside this plan. '+
   (parents.length?'Review children of these closed or canceled parents with their owners.'+list:'No closed parents found on the queued items. ')+
   (t.assigned.length?'Already assigned · '+t.assigned.map(issue).join(', ')+'. ':'')+
   (t.missing.length?'<br>Closed or missing · '+t.missing.map(issue).join(', '):'')+
   (t.changed.length?'<br>Queue state changed · '+t.changed.map(issue).join(', '):''),''));
 }else if(r.checked)parts.push(row('Linear check unavailable','Reconnect the Linear account on this PC and check again. No tickets were edited.',''));
 if(r.checked&&!stale){
  parts.push(row('Repair test coverage',r.names?.includes('coverage.patch')?
   'Verified 11 proposed mappings against the local test definitions. Two are new, '+issue('MAR-1111')+' and '+issue('MAR-1085')+'. This is a local draft. Applying it after review would leave 43 gaps. The repair list includes the seven missing test files for 19 journey checks.':
   'The mapping patch requires current GitHub, Linear and local profile checks. Check again after restoring access.',download('coverage.patch','Download patch')+download('repairs.md','Download repair list')));
 }
 if(r.checked)parts.push(row('Verify private samples on this PC',s?
    s.handled+' of 25 processed · '+s.reopened+' verified reopens. '+(s.eligible?'This replay alone cannot approve QA.':'Investigate the unverified results on the original PC and refresh the evidence. Check again here.'):
    'Replay unavailable. Check the original local checkout and private evidence, then check again.',''));
 const title=busy?'Preparing full build…':r.checked?'Full build on hold':'Prepare the full build';
 const explain=busy?'Reading GitHub and Linear and replaying saved samples on this PC.':
  r.checked?'The full run is waiting for engine integration and verification. No build has started.':
  'Check GitHub and Linear, replay the 25 private samples here and prepare local fixes for review.';
 const feedback=stale?'The published branch changed. Refresh the engine’s plan before using a repair patch.':
  r.error?'Could not verify the plan or save the draft. Recheck the local profile and checkout.':'';
 return '<div class="fullScope"><div class="eyebrow">PDF Timesheet Import · '+esc(host)+'</div>'+
  '<h2 role="status">'+title+'</h2><p>'+explain+'</p>'+receipt+
  '<div class="pdfTools"><button class="primary" id="pdfPrepare" '+(busy?'disabled aria-busy="true"':'')+'>'+(busy?'Checking…':r.checked?'Check again':'Prepare full build')+'</button>'+
  '<small>'+(r.checked?'Last checked '+esc(new Date(r.checked).toLocaleTimeString()):'No uploads, ticket edits or merges')+'</small></div>'+
  '<div id="pdfFeedback" role="status">'+feedback+'</div>'+
  (busy?'<ul class="pdfProgress">'+state('git','GitHub')+state('tracker','Linear')+state('samples','Private replay')+'</ul>':parts.join(''))+
  '<div class="scopeNotice"><b>Start is unavailable</b><p>North Star still needs to connect private QA to the feature PR and Linear workflow. The full queue stays on hold. No partial launch or sprint merge.</p>'+
   (brief?'<div class="pdfTools"><button class="pdfFile" data-pdf-brief>Copy engine handoff</button><small>Local drafts and next steps</small></div><span class="pdfBrief" hidden>'+esc(brief)+'</span>':'')+'</div>'+
  '<h3>Tickets covered by the build plan</h3><p><strong>'+eligible.length+' of '+all+' open items</strong> have worker checks ready. Plan '+esc(inv.owner.slice(0,8))+' · '+esc(inv.date)+'</p>'+
  '<svg class="scopeBar" aria-hidden="true" viewBox="0 0 '+all+' 1" preserveAspectRatio="none">'+labels.map(([n],i)=>'<rect x="'+labels.slice(0,i).reduce((a,b)=>a+b[0],0)+'" y="0" width="'+n+'" height="1"/>').join('')+'</svg>'+
  '<ul class="scopeKey">'+labels.map(([n,s])=>'<li><b>'+n+'</b> '+s+'</li>').join('')+'</ul>'+
  '<details class="scopeList"><summary>Explore all '+all+' open items</summary><p class="sub">'+inv.total+' plan entries · '+inv.closed+' done or cancelled. '+open.filter(t=>t.reserved).length+' reserved by the reader experiment.'+'</p>'+
  groups.map(([k,s])=>{const list=open.filter(t=>t.group===k);return '<details><summary>'+s+' ('+list.length+')</summary>'+
   list.map(t=>'<div>'+link(t)+' '+esc(t.title)+(t.reserved?' <small>Reader experiment</small>':'')+'</div>').join('')+'</details>'}).join('')+'</details>'+
  '</div>';
}
function notesRoute(){
 const route=a.runs?.notesRoute;
 if(!route)return null;
 if(a.fleet&&a.fleet.rev>route.rev)return {release:route.release,targets:[],stale:true};
 return route;
}
function setupNotes(){
 const route=notesRoute();
 return route&&(route.stale||route.targets.length!==1||!route.targets[0].release);
}
function moveButton(route){
 const i=a.runs?.build?.info;
 if(i?.history?.length||i?.dirty||i?.active||i?.head&&i.head!==i.starter)return '';
 return route?.targets?.length===1&&route.targets[0].release&&route.targets[0].slot==='primary'?
 '<button class="outline" data-move-notes="1">Move Notes</button>':'';
}
async function moveNotes(){
 const route=notesRoute(),m=route?.targets?.[0];
 if(!m?.release||route.targets.length!==1)return;
 const fleet=await api('fleet').catch(()=>null);
 if(!fleet||fleet.rev!==route.rev)return toast('Assignments changed. Refresh and try again.');
 const free=fleet.hosts.filter(h=>!fleet.machines.some(x=>x.host===h)&&!a.runs.occupied?.includes(h)&&!a.runs.reserved?.[h]);
 modal('Move Notes from '+m.host,'<p>Choose an unassigned machine. North Star will check for saved work before moving the assignment. The new machine will use its own Primary account and stay paused.</p>'+
 (free.length?'<label>Destination<select id="notesDestination">'+free.map(h=>opt(h,h,'')).join('')+'</select></label><p>Only a clean starter can move. If the destination needs the project files, use Set up machine after moving.</p><button id="confirmNotesMove" class="primary">Check and move</button>':'<p>No free machines. Release an unused assignment first.</p>')+'<p id="moveFeedback" role="status"></p>');
 const button=$('confirmNotesMove');
 if(button)button.onclick=async()=>{
  const dest=$('notesDestination').value;
  button.disabled=true;button.textContent='Checking both machines…';
  const response=await api('notes-setup',{project:notes,op:'move',rev:route.rev,host:m.host,destination:dest,starter:route.starter}).catch(()=>null);
  if(response?.moved){
   close();await gotoNotes();return;
  }
  if($('moveFeedback'))$('moveFeedback').textContent=response?.error==='checkpoint'?'Previous work needs a verified handoff. The Notes demo has no Git remote. Your assignment was preserved.':'Could not confirm the move. Refresh to check availability and assignment.';
 };
}
function spendingAction(host,disabled=false){
 const route=notesRoute(),m=route?.targets?.[0],h=route?.health;
 if(!m?.release||route.targets.length!==1||route.release!==host||host!==m.host||
    m.profile!==1||m.slot!=='primary'||m.model!=='gpt-6.2-sol'||m.effort!=='high'||!a.runs?.enabled)return '';
 if(h?.host===host&&h.controls&&h.controlsUntil*1000>Date.now())
  return '<small class="passed">Subscription only · Confirmed until '+when(h.controlsUntil*1000)+'</small>';
 if(!h?.paused||!h.login||h.host!==host||h.checked*1000<=Date.now()-3600000)return '';
 return '<button class="primary" data-spending="'+esc(host)+'" '+(disabled||busy(host)||a.runs.reserved?.[host]?'disabled':'')+'>Confirm subscription only</button>';
}
function confirmSpending(host){
 const route=notesRoute(),h=route?.health;
 if(!h||h.controls||!spendingAction(host)||busy(host)||a.runs.reserved?.[host])return toast('Check the saved assignment and machine first.');
 const back=$('dialog').open&&$('mscope')?prefs():null;
 const seq=modal('Confirm subscription-only usage',
  '<div class="spendTarget"><strong>'+esc(host)+' · Codex Primary</strong><small>GPT-6.2 Sol High and GPT-6.3 Astra High</small></div>'+
  '<p>Check the ChatGPT account signed in on this machine. North Star records your confirmation for this profile for 24 hours. It cannot read or change billing settings.</p>'+
  '<details><summary>Where to check billing settings</summary><p>Plus or Pro · Open ChatGPT → Settings → Usage. Check that no credits are available and auto-reload is off. Existing credits can be used automatically.</p>'+
  '<p>Business · Ask the workspace owner to verify that this seat has included usage and cannot spend shared credits or incur overages.</p>'+
  '<a href="https://help.openai.com/en/articles/12642688-chatgpt-rate-card-for-plus-pro-and-business" target="_blank" rel="noopener noreferrer">OpenAI usage guide ↗</a></details>'+
  '<div id="spendChecks">'+['This is the dedicated ChatGPT login for this worker.','Paid overages and credit spending are disabled for this account.','Work must stop at the plan limit, with no paid or API fallback.'].map(t=>'<label><input type="checkbox"><span>'+t+'</span></label>').join('')+'</div>'+
  '<p id="spendMessage" role="status">If you’re unsure, leave this unconfirmed. No build will start.</p>'+
  '<div class="flex"><button class="primary" id="saveSpending" disabled>Confirm for 24 hours</button><button id="cancelSpending">Cancel</button></div>','spending');
 const fields=[...$('spendChecks').querySelectorAll('input')],button=$('saveSpending'),message=$('spendMessage');
 const ready=()=>fields.every(x=>x.checked);
 $('spendChecks').onchange=()=>{button.disabled=!ready()};
 $('cancelSpending').onclick=()=>back?manage(host,'',back):close();
 button.onclick=async()=>{
  if(!ready()||posting||seq!==modalSeq||button.disabled)return;
  posting=true;
  fields.forEach(x=>x.disabled=true);
  button.disabled=true;$('cancelSpending').disabled=true;
  message.textContent='Checking the login and saving your confirmation on '+host+'…';
  try{
   const result=await api('notes-setup',{op:'confirm-subscription',project:notes,host,rev:route.rev,head:h.head,
    checked:h.checked,slot:'primary',models:['gpt-6.2-sol','gpt-6.3-astra'],effort:'high',
    dedicated:fields[0].checked,noCredits:fields[1].checked,stopAtLimit:fields[2].checked}).catch(()=>null);
   pilotReport=null;
   await poll();
   if(seq!==modalSeq||!$('dialog').open)return;
   if(result?.confirmed&&result.host===host){
    close();
    toast(host+' · Confirmed until '+when(result.until*1000)+'. No build started.');
   }else{
    message.textContent=result?.error==='refresh'||result?.error==='recheck'?'The machine is busy or its check changed. Close and check the machine again.':'Could not verify the save. Check the machine before trying again. An existing confirmation for another profile cannot be replaced.';
    $('cancelSpending').disabled=false;$('cancelSpending').textContent='Close';
   }
  }finally{posting=false}
 };
}
function readinessPanel(route,build){
 if(!route||!build?.info||build.job||build.operation||build.uncertain||build.info.active||
    build.info.dirty||build.info.history?.length||!route.targets?.[0]?.release)return '';
 const m=route.targets[0],h=route.health;
 if(m.host!==build.host||m.slot!=='primary'||build.info.slot!=='primary')return '';
 const busy=route.setup?.busy||checkingPilot;
 const current=h&&h.head===build.info.head&&h.host===m.host&&h.checked*1000>Date.now()-3600000;
 const needsIT=current&&h.sandbox==='loopback';
 const failures=[];
 if(current){
  if(!h.login)failures.push('Sign in to ChatGPT under Edit assignment.');
  if(needsIT)failures.push('Linux blocked local networking. Browser tests cannot start inside the Codex sandbox. Check the Ubuntu Bubblewrap AppArmor profile on this machine.');
  else if(h.sandbox!=='passed'||!h.runtime?.ok)failures.push('The browser test failed in the sandbox. Recheck the runner diagnostics.');
  if(!h.controls)failures.push('Confirm that Codex Primary stops at the plan limit without spending credits.');
  if(!h.branch||!h.contract)failures.push('Verify the branch and acceptance tests.');
 }
 if(!busy&&current&&!failures.length)return '';
 const spending=current?spendingAction(m.host,busy):'';
 const onlySpending=!busy&&current&&failures.length===1&&!h.controls&&spending;
 const text=busy?'Checking machine…':onlySpending?'Confirm ChatGPT usage':current?'Setup needs attention':'Check this machine';
 return '<section class="shipBox"><strong>'+ic('fleet')+' Notes search · '+esc(m.host)+'</strong><h2>'+text+'</h2>'+
 '<p>Checkout '+esc(build.info.head?.slice(0,8)||'')+' · '+esc(modelTitles[m.model]||m.model)+' · '+esc(m.effort)+(current&&h.login?' · ChatGPT signed in':'')+'</p>'+
 (failures.map(f=>'<p>'+esc(f)+'</p>').join('')||'<p>Check login, subscription controls and browser tests before starting.</p>')+
 (onlySpending?'<p class="passed">Sandbox and browser checks passed</p>':'')+
 '<div class="flex">'+spending+'<button class="'+(spending?'outline':'primary')+'" id="recheckNotes" '+(busy?'disabled':'')+'>'+(busy?'Checking…':'Check machine')+'</button>'+
 (needsIT?'<button class="outline" id="copyNotesIT">Copy IT request</button>':'')+
 moveButton(route)+'<button class="link" data-host="'+esc(m.host)+'">Edit assignment</button></div>'+
 '<small>Setup is separate from approval. No build has started.</small></section>';
}
function notesSetupPanel(route){
 if(route.stale)return '<p role="status">Refreshing Notes assignment…</p>';
 if(!route.targets.length)return '<section class="shipBox"><h2>Assign Notes to a machine</h2><p>No machine has this project assigned.</p><button class="primary" data-area="fleet">Machines</button></section>';
 return route.targets.map(m=>{
  const account=m.profile!==1?'Choose a Codex profile':m.slot==='primary'?'Primary':
   a.fleet?.accounts?.find(x=>x.host===m.host&&x.id===m.slot&&x.profile===m.profile)?.label||'Saved profile';
  const required=(modelTitles[m.target.model]||m.target.model)+' · High';
  const mismatch=m.profile!==1||m.model!==m.target.model||m.effort!=='high';
  const setup=route.setup?.host===m.host?route.setup:null;
  const canInstall=!m.release&&route.targets.length===1&&m.profile===1&&m.slot==='primary'&&
    m.model==='gpt-6.2-sol'&&['medium','high'].includes(m.effort)&&!!route.starter;
  const action=canInstall?'<button class="primary" data-prepare-notes="'+esc(m.host)+'" '+(setup?.busy?'disabled':'')+'>'+(setup?.busy?'Setting up…':'Set up machine')+'</button>':'';
  const next=canInstall?'Install the approved starter '+esc(route.starter.slice(0,8))+', pinned engine and browser tests. Notes will stay paused.':
    route.targets.length>1?'Keep one machine assigned to Notes.':'Choose the Primary Codex profile and Sol High to prepare this starter.';
  return '<section class="shipBox" aria-label="Notes assignment"><strong>'+ic('fleet')+' Notes · '+esc(m.host)+'</strong>'+
   '<h2>'+(setup?.busy?'Setting up Notes':canInstall?'Prepare this machine':'Update the builder settings')+'</h2>'+
   '<p>'+esc(account)+' · '+esc(modelTitles[m.model]||m.model||'No model')+' · '+esc(m.effort||'Unset')+'</p>'+
   (mismatch?'<p>Notes requires '+esc(required)+'. '+(canInstall?'Setup will switch this assignment to High.':'')+'</p>':'')+
   '<p>'+next+'</p><div class="flex">'+action+'<button class="outline" data-host="'+esc(m.host)+'">Edit assignment</button></div>'+
   '<p role="status" id="setupFeedback">'+esc(setup?.phase||'')+'</p></section>';
 }).join('');
}
function projectPanel(){
 const id=a.scope,name=scopeName();
 if(id===notes||!project())return;
 const node=$('projectWorker');
 if(!node)return;
 if(mountedProject?.id===id&&mountedProject.node!==node&&mountedProject.seq===seq){
  node.replaceWith(mountedProject.node);
  mountedProject.refresh();
  return;
 }
 const current=()=>a.scope===id&&a.area==='loops'&&!sim&&node.isConnected&&mountedProject?.node===node;
 const stateTitles={returned:'Ticket changes returned to this PC',preparing:'Setting up worker…',unassigned:'Assign a machine',unconfigured:'Setup required',held:'Needs attention',idle:'Ready to check',
  checking:'Checking the runner…',ready:'Ready for approval',running:'Build in progress','qa-ready':'Ready for human QA',uncertain:'Confirm worker status'};
 let update=0,timer,selected='',view=null,notice='',loading=false,dialogId=0,prior='',lastCheck=null;
 function schedule(delay){
  clearTimeout(timer);
  if(current())timer=setTimeout(refresh,delay);
 }
 function draw(){
  if(!current())return;
  const v=view||{},machines=v.machines||[],task=projectTasks.get(id);
  if(id===pdf||v.repairs?.registered){
   const html=fullRunPanel(v,lastCheck);
   if(html!==prior){
    const openPanels=new Set([...node.querySelectorAll('details[open]')].map(d=>d.querySelector('summary')?.textContent));
    prior=html;node.innerHTML=html;
    for(const d of node.querySelectorAll('details'))if(openPanels.has(d.querySelector('summary')?.textContent))d.open=true;
    if($('projectRefresh'))$('projectRefresh').onclick=refresh;
    const prs=$('checkPrereqs');
    if(prs)prs.onclick=async()=>{
     if(!current()||id!==pdf||prs.disabled)return;
     prs.disabled=true;prs.textContent='Checking…';
     ++update;clearTimeout(timer);
     const result=await api('owner-review',{op:'refresh-prs',project:id}).catch(()=>null);
     if(!current())return;
     if(!result?.items){prs.disabled=false;prs.textContent='Retry GitHub';schedule(3000);return}
     view={...view,pulls:result};prior='';draw();schedule(1200);
    };
    for(const [element,op] of [['envCheck','environment'],['envCopy','test-copy'],['claudeCheck','check-claude'],['claudeTest','test-claude']]){
     const trigger=$(element);
     if(trigger)trigger.onclick=async()=>{
      if(!current()||id!==pdf||trigger.disabled||projectTasks.has(id))return;
      if(op==='test-claude'&&!window.confirm('Run a sample build and a separate review with Claude Primary on minisforum4? This uses your Claude subscription. No PDF tickets will start.'))return;
      projectTasks.set(id,op);++update;clearTimeout(timer);
      for(const key of ['envCheck','envCopy','pdfVerify','claudeCheck','claudeTest'])if($(key))$(key).disabled=true;
      if(op.includes('claude'))trigger.textContent=op==='test-claude'?'Testing…':'Checking…';
      $('envFeedback').textContent=op.includes('claude')?'Contacting minisforum4…':op==='environment'?'Checking accounts…':'Starting the isolated copy…';
      const result=await api('owner-review',{op,project:id}).catch(()=>null);
      projectTasks.delete(id);if(!current())return;
      if(!result||result.error){
       if($('envFeedback'))$('envFeedback').textContent=result?.error==='owner'?'Use the Windows session running North Star.':
        result?.error==='assignment'?'Select Primary, Opus 5.5 and High on minisforum4.':result?.error==='busy'?'Check the minisforum4 assignment and wait for active tests to finish.':'Setup unconfirmed. Checking the last result…';
       prior='';schedule(3500);return;
      }
      view={...view,environment:result};prior='';draw();schedule(result.busy?1000:15000);
     };
    }
    const verify=$('pdfVerify');
    if(verify)verify.onclick=async()=>{
     if(!current()||verify.disabled||id!==pdf)return;
     verify.disabled=true;verify.textContent='Starting…';
     const result=await api('owner-review',{op:'verify',project:id}).catch(()=>null);
     if(!current())return;
     if(result?.id){
      view={...view,verification:result};draw();schedule(900);
     }else{
      if($('loopFeedback'))$('loopFeedback').textContent=result?.error==='owner'?'Use the Windows account running North Star.':
       result?.error==='busy'?'The project is busy. Check the current run first.':'Start unconfirmed. Checking for an existing round…';
      verify.disabled=false;verify.textContent='Run verification';schedule(1200);
     }
    };
    for(const button of node.querySelectorAll('[data-owner-review],[data-owner-log]')){
     button.onclick=()=>{if(current()&&id===pdf)ownerReview(Number(button.dataset.ownerReview||button.dataset.ownerLog),!!button.dataset.ownerLog)};
    }
    const prepare=$('pdfPrepare');
    const feedback=text=>{if(current()&&$('pdfFeedback'))$('pdfFeedback').textContent=text};
    if(prepare)prepare.onclick=async()=>{
     if(!current()||prepare.disabled)return;
     prepare.disabled=true;prepare.textContent='Checking…';
     if(v.repairs?.registered){
      lastCheck={checked:v.repairs.checked,summary:planSummary(v.repairs.report)};
      feedback('Requesting a fresh plan…');
     }
     projectTasks.set(id,'prepare');++update;clearTimeout(timer);
     const result=await api(v.repairs?.registered?'project-prepare':'pdf-repairs',{op:'prepare',project:id}).catch(()=>null);
     projectTasks.delete(id);
     if(!current())return;
     if(!result||(result.error&&!result.registered)){
      prepare.disabled=false;prepare.textContent='Try again';
      feedback(result?.error==='owner'?'Use the Windows account running North Star.':'Could not confirm preparation. Refresh the page before retrying.');
      schedule(1600);return;
     }
     const same=result.checked&&result.checked===view?.repairs?.checked;
     view={...view,repairs:result};prior='';draw();schedule(result.busy?1000:15000);
     if(same)feedback('Just checked. Wait 15 seconds before checking again.');
    };
    for(const btn of node.querySelectorAll('[data-pdf-file]'))btn.onclick=async()=>{
     const name=btn.dataset.pdfFile;
     btn.disabled=true;
     try{
      const result=await api('pdf-repairs',{op:'download',project:id,name,key:v.repairs.key});
      if(!current()||!btn.isConnected)return;
      if(typeof result.text!=='string')throw Error();
      const a=document.createElement('a');
      a.download=name;a.href=URL.createObjectURL(new Blob([result.text],{type:'application/octet-stream'}));
      a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
     }catch{feedback('The draft is unavailable. Check again for current files.')}
     finally{btn.disabled=false}
    };
    for(const copy of node.querySelectorAll('[data-pdf-brief]'))copy.onclick=async()=>{
     const text=node.querySelector('.pdfBrief');
     try{await navigator.clipboard.writeText(text.textContent);copy.textContent='Copied'}
     catch{text.hidden=false;copy.textContent='Select the text to copy'}
    };

   }
   const elapsed=node.querySelector('time[data-loop-since]');
   if(elapsed){
    const seconds=Math.max(0,Math.floor((Date.now()-Date.parse(elapsed.dataset.loopSince))/1000));
    elapsed.textContent='Running · '+Math.floor(seconds/60)+'m '+String(seconds%60).padStart(2,'0')+'s';
   }
   return;
  }
  const locked=uncertainStarts.has(id);
  const status=task==='check'?'checking':locked?'uncertain':v.state;
  const active=task||['checking','running','preparing','uncertain','qa-ready'].includes(status);
  const options=machines.map(m=>[m.host,[m.host,modelTitles[m.model]||m.model,m.effort].filter(Boolean).join(' · ')]);
  if(!machines.some(m=>m.host===selected)||active)selected=machines.find(m=>m.host===v.host)?.host||machines[0]?.host||'';
  const different=!active&&v.host&&selected!==v.host;
  const setup=!active&&['idle','held','unconfigured'].includes(status)&&machines.some(m=>m.host===selected&&m.needsSetup);
  const offer=different?null:projectOffer(v,id);
  const title=task==='start'?'Starting approved build…':setup?'Set up this worker':different?'Check this machine':status==='ready'&&!offer?'Check the runner again':stateTitles[status]||'Worker status unavailable';
  const reason=setup?'Assignment saved. Prepare a verified copy of '+name+' on '+selected+' to run checks.':different?'This machine needs a separate preflight.':locked?'Start was sent. Confirm the worker outcome before trying again.':
   notice||(status==='ready'&&!offer?'The offer expired or is incomplete. Check the runner again.':v.reason||'');
  const assignment=options.length>1&&!active?'<label>Assigned machine<select id="projectMachine">'+options.map(([key,label])=>opt(key,label,selected)).join('')+'</select></label>':
   '<p class="sub">'+esc(options.find(([h])=>h===selected)?.[1]||v.host||(v.state==='unassigned'?'No machine assigned':'No assignment reported'))+'</p>';
  const checks=(different||setup?[]:v.checks||[]).filter(c=>c.ok||c.detail!==reason).map(c=>'<li><span class="'+(c.ok?'passed':'')+'">'+ic(c.ok?'check':'hold')+'</span><div><b>'+esc(c.name)+'</b>'+(c.detail?'<small>'+esc(c.detail)+'</small>':'')+'</div></li>').join('');
  const actions=task?'':status==='unassigned'?'<button class="outline" data-machines="1">Open Machines</button>':
   setup?'<button class="primary" id="projectSetup">Set up worker</button>':
   offer&&!locked&&selected===offer.host?'<button class="primary" id="projectApprove">Review &amp; start…</button>':
   !active&&selected?'<button class="outline" id="projectCheck">Check runner</button>':'';
  const html='<div class="eyebrow">'+esc(name)+'</div><h2 role="status">'+esc(title)+'</h2>'+assignment+
   (reason?'<p class="workerReason">'+esc(reason)+'</p>':'')+
   (!different&&v.run?'<small>Run '+esc(v.run)+'</small>':'')+
   (!different&&v.branch&&v.revision?'<p class="sub">'+esc([v.repository,v.branch,v.revision.slice(0,10)].filter(Boolean).join(' · '))+'</p>':'')+
   '<div class="flex">'+actions+(!task&&status!=='checking'?'<button id="projectRefresh" class="link">Refresh status</button>':'')+'</div>'+
   (checks?'<ul class="workerChecks">'+checks+'</ul>':'');
  if(html===prior)return;
  prior=html;node.innerHTML=html;
  if($('projectMachine'))$('projectMachine').onchange=e=>{selected=e.target.value;draw()};
  if($('projectRefresh'))$('projectRefresh').onclick=refresh;
  if($('projectSetup'))$('projectSetup').onclick=()=>setupWorker(selected);
  if($('projectCheck'))$('projectCheck').onclick=()=>submit('check',selected);
  if($('projectApprove'))$('projectApprove').onclick=()=>confirmStart(projectOffer(view,id));
 }
 function apply(value){
  if(value?.project!==id||!Object.hasOwn(stateTitles,value.state)||!Array.isArray(value.machines)||!Array.isArray(value.checks)||
     value.machines.some(m=>!m||typeof m.host!=='string')||value.checks.some(c=>!c||typeof c.name!=='string')||
     value.revision!=null&&typeof value.revision!=='string'){
   view=null;notice=value?.error==='owner'?'Use the dashboard owner’s Windows session.':'Could not read the project worker. Refresh status to check again.';
  }else{
   view=value;notice='';
   if(['running','qa-ready','held'].includes(value.state))uncertainStarts.delete(id);
  }
  draw();
 }
 async function refresh(){
  if(!current())return;
  if(loading||projectTasks.has(id)||document.hidden||dialogId&&modalSeq===dialogId&&$('dialog').open)return schedule(1500);
  loading=true;const request=++update;
  const value=await requestData('project-build/'+id).catch(()=>null);
  loading=false;
  if(!current())return;
  if(request===update&&!projectTasks.has(id)&&!(dialogId&&modalSeq===dialogId&&$('dialog').open))apply(value);
  schedule(view?.pulls?.busy||view?.environment?.busy||view?.repairs?.busy||view?.verification?.status==='running'?1000:['checking','preparing'].includes(view?.state)?1600:view?.state==='running'||uncertainStarts.has(id)?5000:15000);
 }
 async function submit(op,host,token){
  if(id===pdf||!current()||projectTasks.has(id)||uncertainStarts.has(id))return;
  const packet={op,project:id,host};
  if(op==='start')packet.token=token;
  ++update;projectTasks.set(id,op);notice='';draw();
  const response=await api('project-build',packet).catch(()=>null);
  projectTasks.delete(id);
  if(op==='start'&&response?.error!=='owner'&&
     (response?.project!==id||!['checking','running','qa-ready','held'].includes(response.state)))uncertainStarts.add(id);
  if(!current())return;
  selected=host;
  apply(response);
  schedule(1600);
 }
 function setupWorker(host){
  const session=dialogId=modal('Prepare the build machine',
   '<p class="sub">'+esc(name)+' · '+esc(host)+'</p><div id="setupBody" aria-live="polite"></div>'+
   '<p class="setupBoundary">'+ic('check')+'<span>Setup only. No build, push or merge. Merging into sprint stays manual.</span></p>'+
   '<div class="flex"><button id="setupClose">Close</button><button class="primary" hidden id="setupAction"></button></div>',
   'shipApproval projectConsent workerSetup');
  const valid=()=>current()&&selected===host&&modalSeq===session&&$('dialog').open;
  const body=$('setupBody'),action=$('setupAction');
  $('setupClose').onclick=()=>{close();refresh()};
  function next(text,handler){
   action.hidden=false;action.disabled=false;action.textContent=text;action.onclick=handler;
  }
  async function fix(op='status',confirmation,offer){
   if(!valid())return;
   const labels={verify:'Checking private evidence on this PC…',release:'Updating the project pause…',prepare:'Preparing the source package…',send:'Sending the reviewed copy to '+host+'…'};
   action.hidden=true;action.disabled=true;
   body.textContent=labels[op]||'Checking the local project…';
   const packet={op,project:id,host};
   if(confirmation!==undefined)Object.assign(packet,{confirmation,offer});
   const v=await api('project-prepare',packet).catch(()=>null);
   if(!valid())return;
   if(v?.project!==id||v.host!==host){
    body.textContent=v?.error==='owner'?'Use the dashboard owner’s Windows session.':'Could not confirm the action. Check status before trying again.';
    next('Check status',()=>fix());return;
   }
   if(v.busy){
    const step=v.busy==='preflight'?(v.phase==='prepare'?'2 of 2 · ':'1 of 2 · '):'';
    body.innerHTML='<p role="status">'+esc(step+(labels[v.phase]||labels[v.busy]||'Checking progress…'))+'</p><small>You can close this window. Preparation will continue.</small>';
    setTimeout(()=>{if(valid())fix()},1800);return;
   }
   if(!v.offer){
    body.textContent=v.warning||'Refresh the worker to see current status.';
    next('Refresh',()=>inspect());return;
   }
   const check=v.verify,pack=v.prepare,sent=v.send;
   if(!check&&!pack&&!v.warning){
    body.innerHTML='<h3>Prepare PDF Import on this PC</h3><p>Check the private samples and assemble a copy for '+esc(host)+'. Nothing leaves this computer until you review the files.</p>';
    next('Prepare & check',()=>fix('preflight'));return;
   }
   const local=check?check.handled+'/25 responded · '+check.reopened+'/25 saved results verified. '+
     (check.eligible?'Stored evidence passed. Final QA is separate.':'Final QA stays on this PC. Ticket work can proceed separately.'):
     'Replay stored results on this PC. Samples stay here.';
   const pause=v.paused?'Paused on '+v.branch+' · '+v.revision.slice(0,8)+'.':'Cleared on '+v.branch+'. No build started by setup.';
   const source=sent?'Source copied to '+host+'. '+(!sent.dotnet||!sent.node?'Check the missing '+[!sent.dotnet?'.NET':'',!sent.node?'Node':''].filter(Boolean).join(' and ')+ ' runtime. ':'')+'Review the prepared checkout before activation.':
     pack?pack.count+' files · '+(pack.size/1048576).toFixed(1)+' MB on this PC. '+(pack.tickets||[]).join(', ')+(v.paused?' · Clear the pause to send.':''):
     'Build a local package from the isolated test copy. Review it before sending.';
   function row(label,text,key,cta){
    return '<section><b>'+label+'</b><small>'+esc(text)+'</small>'+(cta?'<button class="outline" id="prep-'+key+'">'+cta+'</button>':'')+'</section>';
   }
   body.innerHTML=(v.warning?'<p role="alert">'+esc(v.warning)+'</p>':'')+
    row('Private samples',local,'verify',check?'Recheck samples':'Run local checks')+
    row('Project pause',pause,'release',v.paused&&v.canRelease?'Review pause…':'')+
    row('Worker copy',source,pack?'send':'prepare',sent||pack&&v.paused?'':pack?'Review &amp; send…':'Prepare local copy');
   function confirmStep(key,title,intro,extra,identity,cta){
    action.hidden=true;action.disabled=true;
    body.innerHTML='<h3>'+title+'</h3><p>'+esc(intro)+'</p>'+extra+
     '<div class="flex"><button class="link" id="prepBack">Back</button><button class="primary" id="prepConfirm">'+esc(cta)+'</button></div>';
    $('prepBack').onclick=()=>fix();
    const confirm=$('prepConfirm');
    confirm.onclick=()=>{
     if(confirm.disabled||!valid())return;
     confirm.disabled=true;
     fix(key,identity,v.offer);
    };
    $('prepBack').focus();
   }
   $('prep-verify').onclick=()=>fix('verify');
   if($('prep-release'))$('prep-release').onclick=()=>confirmStep('release','Clear the owner pause?',
    'Allow eligible tickets on '+v.branch+' at '+v.revision.slice(0,8)+' to resume. This changes the project status on this PC. '+host+' stays on standby.',
    '<p>Only confirm if you own this pause. The reader experiment stays reserved.</p><details><summary>Source branch and commit</summary><small>'+esc(v.revision)+'</small><small>.engine/status.json</small></details>',
    'resume '+v.revision.slice(0,8),'Clear pause');
   if($('prep-prepare'))$('prep-prepare').onclick=()=>fix('prepare');
   if($('prep-send'))$('prep-send').onclick=()=>confirmStep('send','Send this copy to '+host+'?',
    'Copy the selected code, plan, requirements, tests, engine and runtime from '+v.candidate.slice(0,8)+' over Azure Arc and prepare a separate checkout. No PDFs, production settings or Git history. Final QA stays on this PC.',
    '<p>'+esc((pack.tickets||[]).join(', '))+'</p><details><summary>Review '+pack.count+' files</summary><div class="fileNames">'+pack.paths.map(esc).join('<br>')+'</div></details>'+
    '<details><summary>Files and runtime for this machine</summary><small>Source '+esc(pack.digest)+'</small><small>Worker '+esc(pack.worker)+'</small></details>','send '+pack.worker.slice(0,8),'Send & prepare');
   if($('prep-release')&&pack)$('prep-release').hidden=true;
   if($('prep-send'))$('prep-send').hidden=true;
   if(sent)next('Review checkout…',()=>inspect());
   else if(v.paused&&v.canRelease&&pack)next('Review pause…',()=>$('prep-release').click());
   else if(pack&&!v.paused)next('Review & send…',()=>$('prep-send').click());
   else next('Prepare & check',()=>fix('preflight'));
  }
  async function inspect(digest){
   if(!valid())return;
   action.disabled=true;action.hidden=true;
   body.textContent=digest?'Reserving the machine…':'Looking for a verified package…';
   const packet={op:digest?'stage':'status',project:id,host};
   if(digest)packet.digest=digest;
   const result=await api('project-setup',packet).catch(()=>null);
   if(!valid())return;
   if(result?.project!==id||result.host!==host){
    body.textContent=result?.error==='owner'?'Open North Star in the local dashboard owner’s session.':
     digest?'Setup was sent. Check its status before continuing.':'Could not read setup. Check again.';
    next('Check status',()=>inspect());return;
   }
   if(result.state==='preparing'){
    body.textContent='Preparing the checkout on '+host+'… You can close this window while it finishes.';
    setTimeout(()=>inspect(),2000);return;
   }
   if(result.state==='installed'){
    close();submit('check',host);return;
   }
   if(result.state==='available'&&!digest&&/^[a-f0-9]{64}$/.test(result.digest)){
    const portable=result.branch?.startsWith('codex/portable-');
    const rows=[['Repository',result.repository],['Branch',result.branch],['Revision',result.revision],['Package',result.digest]];
    body.innerHTML='<h3>Ready to prepare</h3><p>'+(portable?'Register this isolated checkout for ticket builds. Final QA stays on your PC.':'Use the verified source on this machine. North Star will check the runner after setup.')+'</p>'+
     '<dl>'+rows.map(([k,v])=>'<dt>'+k+'</dt><dd>'+esc(v)+'</dd>').join('')+'</dl>'+
     (result.reason?'<p>'+esc(result.reason)+'</p>':'');
    next(portable?'Register & check':'Prepare checkout',()=>inspect(result.digest));return;
   }
   const title=result.state==='missing'?'Waiting for a verified package':result.state==='uncertain'?'Confirm setup on the worker':'Setup blocked';
   if(id===pdf&&host==='minisforum2'&&result.state==='held'&&result.holds?.some(k=>['private_qa','source','paused'].includes(k))){
    $('dialog').classList.add('pdfPrepare');return fix();
   }
   const steps={
    private_qa:['Verify private samples','Run full QA on the original computer. Keep the samples there.'],
    paused:['Confirm the project is cleared','Ask the project owner to lift the pause when the work is ready.'],
    source:['Prepare the worker copy','Have the runner operator stage the approved code and checks on '+host+'.'],
    dependencies:['Verify dependencies','Check that the required tools are installed on '+host+'.']
   };
   const holds=Array.isArray(result.holds)&&result.holds.every(k=>Object.hasOwn(steps,k))?result.holds.map(k=>steps[k]):[];
   const reason=result.reason||'Check the package and machine assignment.';
   body.innerHTML=holds.length?'<h3>Before you can prepare this worker</h3><ol>'+holds.map(([key,detail])=>
    '<li><b>'+esc(key)+'</b><small>'+esc(detail)+'</small></li>').join('')+'</ol>':'<h3>'+title+'</h3><p>'+esc(reason)+'</p>';
   if(['held','missing'].includes(result.state)){
    body.insertAdjacentHTML('beforeend','<button class="link" id="copySetup">Copy setup request</button>');
    const copy=$('copySetup');
    copy.onclick=async()=>{
     const message=['Please help prepare '+name+' on '+host+' for North Star.', 'Project '+id,
      ...(holds.length?holds.map(([key,detail])=>'- '+key+' — '+detail):[reason]),
      'Setup only. Keep private data on the original computer. Leave build approval and merging to me.'].join('\\n');
     try{await navigator.clipboard.writeText(message);copy.textContent='Copied'}
     catch{const field=document.createElement('textarea');field.value=message;field.readOnly=true;field.setAttribute('aria-label','Setup request');copy.replaceWith(field);field.select()}
    };
   }
   if(result.state==='missing')body.innerHTML+='<p class="sub">Once the release is available, check again here to prepare the checkout.</p>';
   next('Check again',()=>inspect());
  }
  inspect();
 }
 function confirmStart(offer){
  if(!offer||offer.host!==selected){draw();return}
  if(projectTasks.has(id)||uncertainStarts.has(id))return;
  const expiry=projectExpiry(offer.expires);
  const details=[['Project',name],['Project ID',id],['Repository',offer.repository],['Machine',offer.host],
   ['Builder', (modelTitles[offer.model]||offer.model)+' · '+offer.effort],['Branch',offer.branch],['Revision',offer.revision],
   ['Tickets',offer.tickets.join(', ')],
   ...(offer.validUntil?[['Approve by',new Date(projectExpiry(offer.validUntil)).toLocaleString(undefined,{timeZoneName:'short'})]]:[]),
   ['Grant ends',new Date(expiry).toLocaleString(undefined,{timeZoneName:'short'})]];
  dialogId=modal('Approve this build?', '<dl>'+details.map(([key,value])=>'<dt>'+key+'</dt><dd>'+esc(value)+'</dd>').join('')+'</dl>'+
   '<p>Included subscription usage only. No paid or API fallback.</p><p>Delivery is off. No push, merge, release or Linear changes.</p>'+
   '<p id="offerStatus" role="status"></p><div class="flex"><button id="cancelProject">Cancel</button><button id="startProject" class="primary">Approve &amp; start</button></div>','shipApproval projectConsent');
  $('cancelProject').onclick=close;
  const start=$('startProject');
  const valid=()=>current()&&selected===offer.host&&JSON.stringify(projectOffer(view,id))===JSON.stringify(offer);
  function expire(){
   if(dialogId!==modalSeq||!start.isConnected||!$('dialog').open)return;
   if(!valid()){
    start.disabled=true;$('offerStatus').textContent='This approval is no longer current. Close and check the runner again.';return;
   }
   setTimeout(expire,1000);
  }
  expire();
  start.onclick=()=>{
   if(!valid()||start.disabled)return;
   start.disabled=true;close();submit('start',offer.host,offer.token);
  };
 }
 mountedProject={id,node,refresh,seq};
 refresh();
}
function loops(){
 if(sim)return renderDemo();
 const r=a.runs,qa=a.data?.review?.qa;
 const pilot=a.scope===notes;
 if(pilot&&setupNotes()){
  $('page').innerHTML=top('Build and test status','')+notesSetupPanel(notesRoute());
  return;
 }
 if(pilot&&r?.notesRoute){
  const notice=readinessPanel(r.notesRoute,r.build);
  if(notice){
   $('page').innerHTML=top('Build and test status',agentLimitsButton())+notice+
     '<details id="diagnostics" class="shipFold" '+($('diagnostics')?.open?'open':'')+'><summary>Machine connection and checks</summary>'+pilotStatus()+'</details>';
   return;
  }
 }
 const feature=pilot&&r?.build?.tracker?.channel==='linear-progress';
 const practice=feature||pilot&&!r||!pilot&&project()?'':'<button class="outline" id="demo">'+ic('play')+'Practice review</button>';
 let html=top('Build and test status','<div class="flex">'+(pilot&&r?.notesRoute&&!r.build.job&&!r.build.uncertain?moveButton(r.notesRoute):'')+(pilot||a.scope===pdf?agentLimitsButton():'')+practice+'</div>');
 if(pilot&&!r){
  $('page').innerHTML=html+'<p role="status">Waiting for worker status…</p>';
  return;
 }
 if(feature&&r.build.detached&&!r.build.job&&!r.build.uncertain&&!r.build.info?.active){
  proofSelection={scope:null,key:''};
  const assigned=a.fleet?.machines?.some(m=>m.scope==='project/'+notes&&m.host===r.build.host);
  return showVerification(html+'<section class="shipBox"><h2>No active build for Notes</h2>'+
   '<p>'+(assigned?'The machine is assigned. Check the previous run before starting work.':'Assign a machine to get started. Verification results will appear here as work finishes.')+'</p>'+
   '<button class="primary" data-host="'+esc(r.build.host)+'" >'+(assigned?'Manage machine':'Configure machine')+'</button></section>'+
   '<details class="shipFold" id="diagnostics"><summary>Machine connection and checks</summary>'+
   '<p>The previous run stopped without a final receipt. Its evidence is saved. Confirm the pending Linear update before another run.</p></details>');
 }
 const closing=pilot&&r?.enabled&&pendingRelease(r.build);
 if(pilot&&r?.enabled&&!closing)html+=accountStrip(r.build,a.fleet,esc,(...args)=>profileLabel(...args))+pausePanel(r.build,esc,ic);
 if(closing)html+=buildPanel();
 const fresh=feature&&newNotesProject(r.build);
 const completed=pilot&&r?.build?.info?.verified&&completedBuild(r.build);
 if(completed)html+=evidenceMap();
 if(pilot&&r?.enabled){
  watchEvidence(r.build);
  if(!fresh){
   const recorded=closing?{...r.build,job:null}:r.build;
   html+=notesTracker(recorded,esc);
   if(!feature||r.build?.info?.revisions?.length)html+=appEvidence(recorded,esc,when);
   html+=roundChart(r.build?.info||{},esc,r.build?.tracker?.assignments);
   requestAnimationFrame(()=>paintEvidence($('page'),previewRows(r.build?.info)));
  }
 }
 if(pilot&&!closing&&!completed&&!fresh&&(!feature||r.build?.info?.head))html+=evidenceMap();
 if(pilot){
  html+=(closing?'':buildPanel())+(fresh?'':usagePanel())+'<details class="shipFold" id="diagnostics" '+(checkingPilot||$('diagnostics')?.open?'open':'')+'><summary>Machine connection and checks</summary>'+pilotStatus()+'</details>';
  if(feature){
   if(fresh)proofSelection={scope:null,key:''};
   return showVerification(html);
  }
  html+='<details class="shipFold" id="rehearse" '+(posting||activeRun||$('rehearse')?.open?'open':'')+'><summary>Test the saved Notes app on minisforum4</summary>'+projectActions()+receipt(recent());
 }
 if(a.scope!==notes){
 if(project())html+='<section id="projectWorker" class="shipBox" aria-label="Project worker"><p role="status">Reading project assignment…</p></section>';
 html+=usagePanel();
 if(qa)html+='<details class="shipFold" id="savedProjectQA" '+($('savedProjectQA')?.open?'open':'')+'><summary>Previous QA results · '+esc(String(qa.head).slice(0,8))+'</summary>'+evidenceMap()+qaView(qa)+'</details>';
 if(!project())html+='<p class="sub">Choose a project to see its assigned worker and verification checks.</p><button class="outline" data-pick="1">Choose project</button>';
 $('page').innerHTML=html+(project()?trust():'');
 if(project())projectPanel();
 return;
 }
 const reserved=r.reserved[r.host],runs=r.records.filter(x=>x.app),selected=r.records.find(x=>x.id===activeRun)||runs[0];
 html+='<div class="between"><div><h2>Notes search</h2><p class="sub">'+esc(r.host)+' · App '+esc(r.appRevision)+' · '+link('https://linear.app/teamgw/issue/'+r.ticket,r.ticket)+'</p></div>'+
 '<button id="verify" class="primary" '+(!r.enabled||r.busy||reserved||posting?'disabled':'')+'>'+ic('play')+(!r.enabled?'Checks disabled':r.busy?'Checking…':reserved?'Reserved for SSH':'Test prepared app')+'</button></div>'+
 '<p class="sub">Runs the saved Notes app in a temporary copy on the runner. Tests at 390 and 1440 px. Leaves Linear and your notes untouched.</p>';
 if(selected){
 const result=selected.status==='running'?'In progress':selected.status==='passed'?'Passed':'Stopped';
 html+='<section class="block"><div class="between"><h2 class="'+selected.status+'">'+(selected.app?'App checks':'Old mock checks')+' · '+result+'</h2><small>'+when(selected.start*1000)+(selected.end?' · '+esc(elapsed(selected.end-selected.start)):'')+'</small></div>'+
 (selected.app?'':'<p class="sub">This earlier run tested the prototype and starter app only.</p>')+timeline(selected)+'</section>';
 }
 html+=trust()+'<section class="block"><h2>Previous test runs</h2>'+r.records.map(row=>'<button class="run" data-run="'+row.id+'" aria-pressed="'+(selected===row)+'"><span class="'+row.status+'">'+ic(row.status==='passed'?'check':row.end?'hold':'loops')+(row.app?'App':'Mock')+' · '+esc(row.status)+'</span>'+when(row.start*1000)+'<small>'+esc(row.end?elapsed(row.end-row.start):'Running')+'</small>'+ic('right')+'</button>').join('')+'</section>';
 showVerification(html+'</details>');
}
function showVerification(html){
 const expanded=new Set(Array.from($('page').querySelectorAll?.('.ticketLane[open]')||[],x=>x.dataset.lane));
 const focusedLane=document.activeElement?.closest?.('.ticketLane')?.dataset.lane;
 const guideOpen=$('page').querySelector('.ticketLoops .reviewLayers')?.open;
 const ledger=$('page').querySelector('.ruleLedger');
 const position=ledger?.scrollTop;
 const focus=document.activeElement?.dataset?.proofView;
 $('page').innerHTML=html;
 const refreshed=$('page').querySelector('.ruleLedger');
 const guide=$('page').querySelector('.ticketLoops .reviewLayers');
 if(guide&&guideOpen)guide.open=true;
 for(const lane of $('page').querySelectorAll?.('.ticketLane')||[]){
  lane.open=expanded.has(lane.dataset.lane);
  if(focusedLane===lane.dataset.lane)lane.querySelector('summary').focus({preventScroll:true});
 }
 if(refreshed&&position&&refreshed.dataset.head===ledger.dataset.head)refreshed.scrollTop=position;
 if(focus!==undefined)$('page').querySelector('[data-proof-view="'+focus+'"]')?.focus({preventScroll:true});
}
async function verify(){
 if(posting)return;posting=true;activeRun=null;loops();
 try{a.runs={...a.runs,...await api('app-check',{run:crypto.randomUUID()})};toast('Dispatched the Notes checks to minisforum4.')}
 catch{toast('Could not start. Check machine availability.')}
 finally{posting=false;if(a.area==='loops')loops();shell();poll()}
}
function demo(n=0){
 sim={step:n};renderDemo();
}
function renderDemo(){
 const rows=[
 ['Search · Clean pass','Type “mIlK”. Only Buy milk and MILK again appear. The reviewer found no blocker.','Next ticket'],
 ['Delete · Fix requested','Deleting Buy milk also removed Call Sam. The reviewer sends this back to the builder. No action needed from you.','See the fix'],
 ['Delete · Rechecked','The builder now deletes by exact ID. The reviewer repeats the test with two identical titles. Only the selected note disappears.','Review a decision'],
 ['Save failed · Needs you','A save timed out. The note might already be saved. Should Retry reuse the original request or create a second note?','Record answer'],
 ['Clear the hold','Your decision is on the practice ticket. Remove the block and add agent-ready so the planner can resume this ticket.','Resume ticket'],
 ['Retry · Rechecked','The same save ran twice and created just one note. Tests passed. A protected change would still wait for a human to merge its reviewed PR.','Finish practice']
 ];
 const n=sim.step,[title,body,action]=rows[n];
 $('page').innerHTML=top('Practice resolving a blocked ticket','<button data-area="loops">Exit practice</button>')+
 '<p class="eyebrow">Notes simulation · '+(n+1)+' / '+rows.length+'</p><progress aria-label="Practice progress" max="6" value="'+(n+1)+'"></progress>'+
 '<div class="practice"><h2>'+title+'</h2><p class="ask">'+body+'</p>'+
 (n===3?'<label>Decision<select id="answer"><option value="">Choose how to retry…</option><option value="new">Create a new note</option><option value="same">Reuse the original request</option></select></label>':n===4?'<label><input type="checkbox" id="clearHold"> Remove agent-blocked</label><label><input type="checkbox" id="ready"> Add agent-ready</label>':'')+
 '<p class="gold" id="hint" role="status"></p><div class="cta"><button class="primary" id="nextDemo">'+action+ic('right')+'</button>'+(n?'<button id="prevDemo">Back</button>':'')+'</div></div>'+
 '<p class="sub">Practice only. No machine runs, Linear updates or changes to trust.</p>';
}
function advance(){
 if(sim.step===3&&$('answer').value!=='same'){$('hint').textContent='A new request can save the same note twice. Pick the option that avoids duplicates.';return}
 if(sim.step===4&&(!$('clearHold').checked||!$('ready').checked)){$('hint').textContent='Both steps are required to release the ticket.';return}
 if(sim.step===5)return mode('loops');
 demo(sim.step+1);
}
function busy(host){return a.runs?.occupied?.includes(host)}
function signingIn(host,runs=a.runs){
 if(Array.isArray(runs?.signingIn))return runs.signingIn.includes(host);
 return !!runs?.occupied?.includes(host)&&pendingLogins.has(host);
}
function recoveryFor(host,runs=a.runs){
 const route=runs?.notesRoute,b=runs?.build;
 const offline=route?.offline?.[host];
 if(offline)return {op:'check-offline',run:offline};
 if(route?.canDetach&&host===b?.host&&b.uncertain&&!b.job&&!b.control&&route.canDetach===b.tracker?.run)
  return {op:'remove-offline',run:route.canDetach};
}
function occupancy(host){
 const recovery=recoveryFor(host);
 if(recovery)return '<strong class="load hold">'+(recovery.op==='check-offline'?'Offline hold':'Launch interrupted')+'</strong>';
 const pr=a.runs?.pdfRun;
 if(pr&&host===pr.host&&pr.state==='running')return '<strong class="load used">Occupied · PDF full run · '+(pr.agents||[]).length+' agents</strong>';
 if(host===a.runs?.build?.host&&pendingRelease(a.runs?.build))return '<strong class="load hold">Release pending</strong>';
 const until=a.runs?.reserved[host];
 if(host===a.runs?.build?.host&&a.runs?.build?.job)return '<strong class="load used">Occupied · Notes /ship</strong>';
 if(host===a.runs?.build?.host&&a.runs?.build?.uncertain)return '<strong class="load hold">Check run status</strong>';
 if(signingIn(host))return '<strong class="load used">Waiting for sign-in</strong>';
 if(busy(host))return '<strong class="load used">Occupied · '+(host===a.runs?.host&&running()?'Notes checks':'North Star activity')+'</strong>';
 if(until)return '<strong class="load hold">SSH reserved · until '+esc(new Date(until*1000).toLocaleTimeString([],{hour:'numeric',minute:'2-digit'}))+'</strong>';
 return a.runs?'<strong class="load">No North Star activity</strong>':'Checking availability…';
}
// Concurrency governs simultaneous ticket work. Session allowances pay for the whole run.
function limitEstimate(builders,run,daily,used){
 const finite=value=>Number.isSafeInteger(value)&&value>0;
 const auto=builders==='auto',limit=v=>v==='continuous'?Infinity:v;
 if((!auto&&!finite(builders))||![run,daily].every(v=>v==='continuous'||finite(v)))return null;
 const available=Math.max(0,Math.min(limit(run),limit(daily)-used));
 const fits=Math.max(0,Math.floor((available-2)/2));
 return {available,fits,required:auto?null:2*builders+2,over:!auto&&builders>fits};
}
function sameRouting(a,b){
 return !!a&&!!b&&['builder','review','sweep'].every(key=>a[key]===b[key]);
}
function modelRouting(start,local,changed){
 const presets={
  Economy:{builder:'sol',review:'sol',sweep:'sol'},
  Balanced:{builder:'sol',review:'astra',sweep:'astra'},
  Quality:{builder:'astra',review:'astra',sweep:'astra'}
 };
 const names={sol:'Sol High',astra:'Astra High'};
 let choice=start&&{...start};
 const box=$('modelRouting');
 const row=(title,key,editable)=>'<div><label for="route-'+key+'">'+title+'</label>'+(editable?
  '<select id="route-'+key+'">'+opt('sol',names.sol,choice?.[key])+opt('astra',names.astra,choice?.[key])+'</select>':
  '<output id="route-'+key+'"></output>')+'</div>';
 box.innerHTML='<div class="routePresets">'+Object.keys(presets).map(k=>'<button type="button" data-preset="'+k+'">'+k+'</button>').join('')+'</div>'+
  '<p class="sub" id="routeSummary" aria-live="polite"></p><div class="routeRoles">'+
  row('Planner & replanning','plan',false)+row('Parallel builders','builder',true)+row('Routine repairs','fix',false)+
  row('Independent review','review',true)+row('Escalated repairs','escalate',false)+row('Final sweep','sweep',local)+'</div>'+
  '<p class="sub">The planner schedules ready tickets without a model call. Routine repairs use the builder.'+
  (local?'':' The sweep uses the reviewer. Saving updates the builder for the assigned Notes machine.')+'</p>'+
  '<p class="sub" id="routeNotice"></p>';
 function display(){
  let selected='';
  box.querySelectorAll('[data-preset]').forEach(b=>{
   const on=sameRouting(choice,presets[b.dataset.preset]);
   if(on)selected=b.dataset.preset;
   b.setAttribute('aria-pressed',String(on));
  });
  $('routeSummary').textContent=({Economy:'Sol handles standard work. Astra is reserved for escalation.',
   Balanced:'Sol builds and repairs. Astra reviews and sweeps the integrated app.',
   Quality:'Astra High for every model session.'})[selected]||(choice?'Custom routing':'Current routing is outside these presets. Choose a preset to replace it.');
  const value=k=>choice?names[choice[k]]:'—';
  $('route-plan').textContent='Automatic';
  $('route-fix').textContent=value('builder');
  $('route-escalate').textContent=!choice?'—':choice.builder==='sol'?names.astra:'Human review';
  if(!local)$('route-sweep').textContent=value('review');
  $('routeNotice').textContent=choice?.builder==='astra'?'Astra High is the highest supported tier. If the engine requests a stronger model, it stops for human review.':'';
  box.querySelectorAll('select').forEach(el=>{el.disabled=!choice;el.value=choice?.[el.id.slice(6)]||''});
 }
 box.querySelectorAll('[data-preset]').forEach(b=>b.onclick=()=>{
  choice={...presets[b.dataset.preset]};display();changed();
 });
 box.querySelectorAll('select').forEach(el=>el.onchange=()=>{
  choice[el.id.slice(6)]=el.value;if(!local)choice.sweep=choice.review;display();changed();
 });
 display();
 return ()=>choice&&!sameRouting(choice,start)?{...choice}:null;
}
function agentLimitsButton(){
 return '<button class="outline" id="agentLimits">'+(a.scope===pdf&&a.area==='loops'?'Local agent settings':'Agent settings')+'</button>';
}
function settingsProject(){
 const assigned=a.fleet?.machines?.find(m=>m.scope==='project/'+notes)?.scope;
 if(a.area==='fleet'&&[notes,pdf].some(p=>'project/'+p===assigned))return assigned.slice(8);
 return a.scope===notes?notes:pdf;
}
async function runLimitsPanel(seq){
 const box=()=>seq===modalSeq?$('runLimits'):null;
 const names={reader:'Reader',service:'Service',web:'Web',qa:'QA'};
 async function load(op,body){
  const r=await api('project-build',{op,project:pdf,...body}).catch(()=>null);
  const el=box();if(!el)return;
  const l=r?.limits;
  if(!l){el.querySelector('[role=status]').textContent=r?.error||'minisforum4 did not answer. Try again.';return}
  const cap=l.department_cap||8,max=l.agent_cap||12;
  el.innerHTML='<strong>Live run on '+esc(l.host)+'</strong><p class="sub">Applies at the run’s next dispatch, when an agent finishes. Running agents are not stopped.</p>'+
   '<div class="sessionLimits">'+Object.keys(names).filter(k=>k in l.departments).map(k=>'<label>'+names[k]+' at once<input type="number" min="1" max="'+cap+'" step="1" data-dept="'+k+'" value="'+Number(l.departments[k])+'"></label>').join('')+
   '<label>Agents in total<input type="number" min="1" max="'+max+'" step="1" id="runMax" value="'+Number(l.max_agents)+'"></label></div>'+
   '<div class="limitActions"><span role="status" id="runLimitsMsg">'+(op==='run-limits-set'?'Saved on '+esc(l.host)+'.':'')+'</span><button class="primary" id="runLimitsSave">Save run limits</button></div>';
  const msg=$('runLimitsMsg');
  $('runLimitsSave').onclick=()=>{
   const departments={};let bad=false;
   for(const i of el.querySelectorAll('[data-dept]')){const v=i.valueAsNumber;if(!Number.isInteger(v)||v<1||v>cap)bad=true;departments[i.dataset.dept]=v}
   const total=$('runMax').valueAsNumber;if(!Number.isInteger(total)||total<1||total>max)bad=true;
   if(bad){msg.textContent='Use whole numbers: 1–'+cap+' per department, 1–'+max+' in total.';return}
   $('runLimitsSave').disabled=true;msg.textContent='Saving on '+l.host+'…';
   load('run-limits-set',{limits:{departments,max_agents:total}});
  };
 }
 load('run-limits',{});
}
async function agentLimits(project=settingsProject(),message='',advanced=false){
 const local=project===pdf;
 const seq=modal('Agent limits and models','<label>Runner<select id="limitProject">'+
  opt(pdf,'PDF Timesheet Import · This PC (local /ship only)',project)+opt(notes,'Notes search · '+(notesRoute()?.targets.map(m=>m.host).join(', ')||'Unassigned'),project)+'</select></label>'+
  (local&&a.runs?.pdfRun?.state==='running'?'<section class="runLimits" id="runLimits"><strong>Live run on '+esc(a.runs.pdfRun.host||'minisforum4')+'</strong><p class="sub" role="status">Reading the run’s limits…</p></section><h3 class="sub">This PC · local /ship</h3>':'')+'<div id="limitFields" role="status">Reading limits…</div>','limitDialog');
 $('limitProject').onchange=e=>agentLimits(e.target.value,'',advanced);
 if(local&&a.runs?.pdfRun?.state==='running')runLimitsPanel(seq);
 if(!local&&setupNotes()){
  $('limitFields').innerHTML=notesSetupPanel(notesRoute());
  return;
 }
 const data=await api('limits/'+project).catch(()=>null);
 if(seq!==modalSeq)return;
 const area=$('limitFields');
 if(!data||data.error||data.project!==project){
  area.textContent='Couldn’t read the runner settings. Check the local configuration and reopen this panel.';return
 }
 const max=data.ceiling;
 const sessionInput=(id,title,value)=>'<label>'+title+'<input id="'+id+'" '+(value==='continuous'?'type="text" value="Continuous" disabled':'type="number" min="1" step="1" inputmode="numeric" value="'+esc(value)+'"')+'></label>';
 area.removeAttribute('role');
 area.innerHTML='<fieldset '+(data.busy?'disabled':'')+'><div class="routeSwitch"><button id="widthTab" type="button">Agent limits</button><button id="routeTab" type="button">Model routing</button></div><div id="agentWidth"><div class="limitHead"><label for="builderLimit">Parallel builders</label>'+
  '<label class="limitAuto"><input id="builderAuto" type="checkbox" '+(data.builders==='auto'?'checked':'')+'> Auto</label></div>'+
  '<div class="limitStep"><button id="lessBuilders" aria-label="Decrease builders">−</button>'+
  '<input id="builderLimit" type="number" step="1" min="1" '+(max==='auto'?'':'max="'+max+'"')+' inputmode="numeric">'+
  '<button id="moreBuilders" aria-label="Increase builders">+</button></div>'+
  '<p class="sub" id="widthHint"></p>'+
  (local?'<div class="sessionLimits">'+sessionInput('limitRun','Sessions per run',data.run)+sessionInput('limitDaily','Sessions per day',data.daily)+'</div>'+
   '<small>'+esc(data.used)+' sessions used today · Resets at midnight UTC</small>':'')+
  '<div class="limitEstimate" aria-live="polite" id="limitEstimate"></div></div><div id="modelRouting"></div>'+
  (local&&data.controls===false?'<p class="routeWarn">Included-only subscription access is unconfirmed. Verify the runner account before changing models or starting a build.</p>':'')+'<p class="sub">'+(local?'For the next local /ship run.':'For the next approved Notes plan. Existing approvals stay unchanged.')+' Saving does not start a build.</p></fieldset>'+
  '<div id="limitMessage" role="status"></div><div class="limitActions"><button id="limitCancel">Close</button><button class="primary" id="limitSave" disabled>Save settings</button></div>';
 const auto=$('builderAuto'),count=$('builderLimit'),save=$('limitSave'),status=$('limitMessage'),summary=$('limitEstimate');
 const minus=$('lessBuilders'),plus=$('moreBuilders'),ceiling=max==='auto'?Infinity:max;
 const suggested=local?data.tickets??limitEstimate('auto',data.run,data.daily,data.used)?.fits:max;
 let sending=false,locked=data.busy,last=data.builders==='auto'?Math.min(ceiling,Number.isFinite(suggested)?Math.max(1,suggested):1):data.builders;
 const read=id=>$(id).type==='number'?$(id).valueAsNumber:'continuous';
 function tab(on){
  advanced=on;
  $('widthTab').setAttribute('aria-pressed',String(!on));
  $('routeTab').setAttribute('aria-pressed',String(on));
  $('modelRouting').hidden=!on;$('agentWidth').hidden=on;
 }
 $('widthTab').onclick=()=>tab(false);$('routeTab').onclick=()=>tab(true);tab(advanced);
 const selectedRoute=modelRouting(data.routing,local,render);
 if(data.controls===false)for(const el of $('modelRouting').querySelectorAll('select,button'))el.disabled=true;
 function draft(){
  const d={project,revision:data.revision,builders:auto.checked?'auto':count.valueAsNumber};
  if(local){d.run=read('limitRun');d.daily=read('limitDaily')}
  const route=selectedRoute();if(route)d.routing=route;
  return d;
 }
 function render(){
  const d=draft(),n=d.builders,isAuto=n==='auto';
  const widthOK=isAuto||(Number.isSafeInteger(n)&&n>=1&&n<=ceiling);
  const estimate=limitEstimate(n,local?d.run:'continuous',local?d.daily:'continuous',local?data.used:0);
  const badBudget=local&&Number.isInteger(d.run)&&Number.isInteger(d.daily)&&d.run>d.daily;
  count.disabled=isAuto;count.placeholder=isAuto?'Auto':'';
  minus.disabled=isAuto||!(n>1);plus.disabled=isAuto||!(n<ceiling);
  const tickets=local?data.tickets:max;
  const mapped=Number.isSafeInteger(tickets)&&tickets>0;

  $('widthHint').textContent=(mapped?tickets+' configured ticket'+(tickets===1?'':'s')+'. ':'')+
   (isAuto?'Only independent tickets run together.':mapped&&n>tickets?'Extra slots stay idle.':'One builder per independent ticket.')+
   (local&&max!=='auto'?' Project limit · '+max+'.':'');
  const error=!widthOK?'Choose a whole number from 1'+(max==='auto'?' or higher.':' to '+max+'.'):
   !estimate?'Enter positive whole numbers.':badBudget?'Sessions per run cannot exceed the daily limit.':'';
  save.disabled=!!error||!!(d.routing&&data.controls===false)||locked||sending||!Object.keys(d).some(k=>d[k]!==data[k]);
  status.classList.remove('passed');status.textContent=locked?(data.busy?'Editing is locked while the runner is busy. Pause it and reopen this panel.':''):'';
  summary.classList.toggle('tight',!!error);
  if(error){if(advanced)status.textContent='Agent limits · '+error;summary.textContent=error;return}
  const available=estimate.available,reviews=data.reviews||1;
  const total=mapped?tickets:isAuto?null:n;
  const need=total===null?null:total*(1+reviews)+2;
  const room=available-need;
  const possible=Math.min(ceiling,total??Infinity,Math.max(0,Math.floor((available-2)/(1+reviews))),isAuto?Infinity:n);
  const title=Number.isFinite(possible)?(possible?'Up to '+possible+' builder'+(possible===1?'':'s')+' at once':'Too few sessions to start'):'Automatic scheduling';
  const breakdown=need===null?'Each ticket needs a builder and review.':need+' sessions minimum · '+total+' build'+(total===1?'':'s')+' + '+(total*reviews)+' review'+(total*reviews===1?'':'s')+' + final sweep and review.';
  summary.classList.toggle('tight',!!need&&room<=0);
  summary.innerHTML='<strong>'+esc(title)+'</strong><span>'+esc(breakdown)+'</span><span>'+
   (!Number.isFinite(available)?'No local session cap. Provider quotas apply.':!need?available+' sessions available.':room<0?(-room)+' more sessions needed for the whole plan.':room===0?'All '+available+' sessions allocated. None left for repairs.':room+' spare session'+(room===1?'':'s')+' for repairs and rechecks.')+'</span>';
  if(local&&need&&room>=0&&room<4&&Number.isFinite(available)){
   const add=document.createElement('button');add.type='button';add.className='link';
   add.textContent='Allow 4 spare sessions for repairs';
   add.onclick=()=>{
    if(d.run!=='continuous')$('limitRun').value=Math.max(d.run,need+4);
    if(d.daily!=='continuous')$('limitDaily').value=Math.max(d.daily,need+4+data.used);
    render();
   };
   summary.append(add);
  }
  if(local&&need&&room<0&&d.run!=='continuous'&&need>d.run&&(d.daily==='continuous'||need<=d.daily-data.used)){
   const fit=document.createElement('button');fit.className='link';fit.type='button';fit.textContent='Set per-run limit to '+need;
   fit.onclick=()=>{$('limitRun').value=need;render()};summary.append(fit);
  }
 }
 count.value=auto.checked?'':last;
 auto.onchange=()=>{if(auto.checked&&count.validity.valid&&count.value)last=count.value;count.value=auto.checked?'':last;render()};
 count.oninput=render;
 minus.onclick=()=>{count.stepDown();render()};
 plus.onclick=()=>{count.stepUp();render()};
 if(local)$('limitRun').oninput=$('limitDaily').oninput=render;
 $('limitCancel').onclick=close;
 save.onclick=async()=>{
  if(sending||locked||save.disabled)return;
  const packet=draft();
  sending=true;save.disabled=true;save.textContent='Saving…';area.querySelector('fieldset').disabled=true;$('limitProject').disabled=true;
  const answer=await api('limits',packet).catch(()=>null);
  if(seq!==modalSeq)return;
  if(answer?.project===project&&Object.keys(packet).every(k=>k==='revision'||(k==='routing'?sameRouting(answer.routing,packet.routing):answer[k]===packet[k]))){
   if(!local&&packet.routing){
    const refreshed=await api('fleet').catch(()=>null);
    if(seq!==modalSeq)return;
    if(refreshed?.machines)a.fleet=refreshed;
    if(a.area==='fleet'&&refreshed?.machines)fleet();
   }
   return agentLimits(project,'Saved for the next run.',advanced);
  }
  sending=false;locked=true;save.textContent='Save settings';$('limitProject').disabled=false;
  status.textContent=({busy:'Runner busy. Wait for it to stop before editing.',changed:'These settings changed elsewhere. Reopen the panel to review them.',
   owner:'Use the dashboard owner’s Windows session to save.',budget:'Review the session limits.',routing:'The worker cannot honor these model choices.',controls:'Verify included-only access to the selected models first.'})[answer?.error]||'Save unconfirmed. Reopen the panel to check the current values.';
 };
 render();
 if(message&&!data.busy){status.classList.add('passed');status.textContent=message}
}
function fleet(){
 const f=a.fleet;if(!f){$('page').innerHTML='<p class="empty">Reading machines…</p>';return}
 const hosts=[...f.hosts].sort((x,y)=>x[0]===y[0]?x.localeCompare(y,'en',{numeric:true}):y.localeCompare(x));
 const active=hosts.filter(busy).length,held=Object.keys(a.runs?.reserved||{}).length;
 $('page').innerHTML=top('Machine assignments','<div class="flex">'+agentLimitsButton()+'<button id="sshInfo">SSH access</button></div>')+
 '<p class="sub">Assignments are shared across teams. Saving a project selects where work should go. A connected machine still needs a compatible worker.</p>'+
 metrics([['Online in Azure Arc',a.arc?.hosts&&!a.arc.error?Object.values(a.arc.hosts).filter(x=>x==='Connected').length+' / '+hosts.length:'—'],['In use',active],['Reserved for SSH',held]])+
 '<div class="machines">'+hosts.map(h=>{
 const m=f.machines.find(x=>x.host===h),arc=a.arc?.hosts?.[h],live=arc==='Connected'&&!a.arc?.error;
 const scope=m?scopeNames.get(m.scope)||'Project '+m.scope.slice(8,15):'Unassigned';
 const assignment=m?.profile===1&&m.scope==='project/'+notes?'<small>Assigned · '+esc(profileLabel(f,h,m.slot||'primary'))+'</small>':'';
 return '<button data-host="'+h+'" class="machine '+(busy(h)||a.runs?.reserved[h]?'locked':'')+'"><span class="hardware">'+ic('fleet')+'</span><span><b>'+h+'</b><small>'+occupancy(h)+'</small></span><span><small class="'+(live?'passed':'')+'">'+esc(a.arc?.error?'Unknown':arc||'Checking Arc…')+'</small><small>'+esc(scope)+'</small>'+assignment+(m?.scope==='project/'+pdf?'<small>Assigned · See Build &amp; tests</small>':'')+(m?.model?'<small>'+esc(modelTitles[m.model]||m.model)+' · '+esc(m.effort)+'</small>':'')+'</span>'+ic('right')+'</button>';
 }).join('')+'</div><p class="sub">Select a machine to edit its assignment. Other SSH sessions are invisible to North Star.</p>';
}
const loginReports=new Map();
const pendingLogins=new Map(),checkingLogins=new Map();
function refreshLogin(which){
 const id=[which.host,which.profile,which.slot].join('/');
 if(!checkingLogins.has(id)){
 const task=api('sign-in-status',which).then(report=>{
 loginReports.set(id,report);
 return report;
 }).finally(()=>checkingLogins.delete(id));
 checkingLogins.set(id,task);
 }
 return checkingLogins.get(id);
}
const modelTitles={'gpt-6.2-sol':'GPT-6.2 Sol','gpt-6.3-astra':'GPT-6.3 Astra','gpt-6.1-terra':'GPT-6.1 Terra','claude-sonnet-5-5':'Sonnet 5.5','claude-opus-5-5':'Opus 5.5','claude-haiku-5-5':'Haiku 5.5'};
const {buildAction,buildPanel,correctRoute,explanation,repairAction,syncLaunch}=notesControls({a,notes,modelTitles,api,esc,ic,when,elapsed,modal,close,toast,loops,poll,$,get modalSeq(){return modalSeq},get sim(){return sim},direction,steerFeature,switchBuilder});
function prefs(){
 const choice={scope:$('mscope').value,profile:+$('mprofile').value};
 if(choice.profile){choice.slot=$('slot').value;choice.model=$('model').value;choice.effort=$('effort').value}
 return choice;
}
function accountPanel(host,value){
 const profile=$('mprofile').value,models=a.fleet.models[profile];
 $('custom').hidden=!models;
 if(!models)return;
 const choices=Object.keys(models);
 $('model').innerHTML=choices.map(k=>opt(k,modelTitles[k]||k,value.model)).join('');
 const effort=()=>{
 const supported=models[$('model').value];
 $('effort').innerHTML=supported.map(k=>opt(k,k==='xhigh'?'Extra high':k[0].toUpperCase()+k.slice(1),supported.includes(value.effort)?value.effort:'medium')).join('');
 };
 effort();
 $('model').onchange=()=>{effort();$('mscope').onchange()};
 $('effort').onchange=()=>$('mscope').onchange();
 const account=profile==='1'?'codex':'claude';
 const list=()=>{const slots=[{id:'primary',label:'Primary'},...a.fleet.accounts.filter(c=>c.host===host&&c.profile===+profile)];
 $('slot').innerHTML=slots.map(c=>opt(c.id,c.label,value.slot)).join('')};
 list();
 const target=()=>({host,profile:+profile,slot:$('slot').value});
 const key=()=>[host,profile,$('slot').value].join('/');
 const show=()=>{
 const last=[loginReports.get(key()),a.fleet.checks?.[key()],$('slot').value==='primary'?recent(host):null].filter(Boolean).sort((a,b)=>b.start-a.start)[0];
 let state=last?.state||last?.accounts?.[account];
 if(state==='waiting'&&!signingIn(host))state=null;
 const labels={plan:profile==='2'?'Claude subscription signed in':'ChatGPT signed in',unavailable:'CLI not installed', 'signed-out':'Sign in required',unverified:'Billing unverified',waiting:'Complete sign-in in the terminal'};
 $('authMessage').textContent=(labels[state]||'Sign-in not checked')+(state?' · '+when(last.start*1000):'');
 $('authMessage').className=state==='plan'?'passed':'gold';
 $('profileSpend')?.remove();
 const selected=$('slot').value,route=a.runs?.notesRoute,build=a.runs?.build;
 if(state==='plan'&&profile==='1'&&build?.host===host&&build.info?.head&&!build.job&&!build.uncertain&&
     route?.targets?.some(m=>m.host===host&&m.release)&&!busy(host)){
  const next=document.createElement('div');
  next.id='profileSpend';
  const until=route.profileControls?.['profile-controls/'+host+'/'+selected]||
    (selected==='primary'&&route.health?.controls?route.health.controlsUntil:0);
  if(until*1000>Date.now()){
   next.innerHTML='<small class="passed">Subscription only · Confirmed until '+esc(when(until*1000))+'</small>';
  }else{
   next.innerHTML='<button type="button" class="outline">Confirm subscription only</button>';
   next.firstChild.onclick=()=>{
    const label=profileLabel(a.fleet,host,selected);
    modal('Confirm subscription-only usage','<h3>'+esc(host+' · '+label)+'</h3><label class="attest"><input type="checkbox" id="profileConsent">This dedicated ChatGPT login has paid credits and overages disabled. Stop at plan limits, with no API fallback.</label><p>Saved for this profile for up to 24 hours. This does not start a build.</p><button class="primary" id="confirmProfile" disabled>Confirm for 24 hours</button><p id="profileResult" role="status"></p>');
    const consent=$('profileConsent'),button=$('confirmProfile'),result=$('profileResult'),seq=modalSeq;
    consent.onchange=()=>button.disabled=!consent.checked;
    button.onclick=async()=>{
     if(!consent.checked||button.disabled)return;
     consent.disabled=button.disabled=true;
     result.textContent='Checking this profile on '+host+'…';
     const reply=await api('notes-setup',{op:'profile-confirm',project:notes,slot:selected,host,rev:route.rev,
       head:build.info.head,dedicated:true,includedOnly:true,stopAtLimit:true}).catch(()=>null);
     if(!reply?.confirmed){result.textContent='Could not confirm this profile. Check sign-in and the saved assignment.';return}
     await poll();
     if(seq===modalSeq&&$('dialog').open)manage(host,'Subscription confirmed for '+label+'. Open Build & tests to switch accounts.',{...value,slot:selected});
    };
   };
  }
  $('authMessage').after(next);
 }
 const fresh=state==='plan'&&Date.now()/1000-last.start<300;
 $('openLogin').hidden=fresh||!a.runs?.enabled||busy(host)||host!=='minisforum4';
 $('checkLogin').hidden=host!=='minisforum4';
 if(host!=='minisforum4')$('authMessage').textContent='Runner sign-in is enabled on minisforum4 only.';
 $('openLogin').textContent=state==='unavailable'?'Install and sign in':'Sign in';
 const shared=a.fleet.shared?.[key()];
 $('sharedProfile').textContent=shared?'Team profile checked '+when(shared*1000)+'. Check your own runner sign-in separately.':a.fleet.sharing?'Share the nickname and last successful check with your team. Credentials stay private.':'Profile labels and checks are local. No shared folder configured.';
 $('publishProfile').hidden=!a.fleet.sharing||!fresh||shared===last?.start;
 $('loginHelp').hidden=true;
 $('addForm').hidden=true;
 };
 show();
 $('slot').onchange=()=>{show();$('mscope').onchange()};
 $('addAccount').onclick=()=>{$('addForm').hidden=!$('addForm').hidden;$('newLabel').focus()};
 $('createAccount').onclick=async()=>{
 const token=modalSeq,label=$('newLabel').value.trim();
 if(!label)return;
 try{
 const saved=await api('account',{host,profile:+profile,label});
 a.fleet.accounts.push(saved);
 if(token!==modalSeq||+$('mprofile').value!==saved.profile)return;
 value.slot=saved.id;list();$('slot').onchange();$('newLabel').value='';
 $('openLogin').focus();
 }catch{$('addHint').textContent='Choose a different short name using letters, numbers or spaces.'}
 };
 const check=async()=>{
 const token=modalSeq,identity=key(),b=$('checkLogin');
 b.disabled=true;b.textContent='Checking…';
 $('authMessage').textContent='Verifying sign-in on '+host+'…';$('authMessage').className='sub';
 try{
 const report=await refreshLogin(target());
 if(token===modalSeq&&key()===identity&&$('mprofile').value===profile)show();
 return report.state;
 }catch{if(token===modalSeq)$('authMessage').textContent='Could not verify. Check Arc and VPN.'}
 finally{b.disabled=false;b.textContent='Check sign-in'}
 };
 $('checkLogin').onclick=check;
 $('publishProfile').onclick=async()=>{
  const identity=key(),token=modalSeq;
  try{
   const r=await api('account',target());
   a.fleet.shared[identity]=r.checked;
   if(token===modalSeq&&identity===key()&&$('mprofile').value===profile)show();
  }catch{toast('Check sign-in again and verify access to the shared folder.')}
 };
 $('openLogin').onclick=async()=>{
 const token=modalSeq,identity=key(),which=target();
 const state=await check();
 if(!state||state==='plan'||token!==modalSeq||identity!==key()||$('mprofile').value!==profile)return;
 const install=state==='unavailable',box=$('loginHelp');
 box.hidden=false;
 box.innerHTML='<p>Use your own '+(profile==='1'?'ChatGPT':'Claude')+' subscription for <b>'+esc($('slot').selectedOptions[0].text)+'</b> on '+host+'. '+(install?'This installs the official CLI in your private runner folder. ':'')+'Finish in the terminal, then check sign-in here. Never paste codes into North Star.</p><button id="launchLogin" class="primary">'+(install?'Install and sign in':'Open sign-in terminal')+'</button>';
 $('launchLogin').onclick=async e=>{
 e.currentTarget.disabled=true;
 try{
 await api('sign-in',{...which,install});
 pendingLogins.set(host,which);
 loginReports.set(identity,{state:'waiting',start:Date.now()/1000});
 if(token===modalSeq&&key()===identity)show();
 poll();
 }catch{box.textContent='Could not open sign-in. Check machine availability and try again.'}
 };
 box.scrollIntoView({block:'nearest'});
 };
}
// The machine row as it was when its editor opened. Saves and removals are checked against it, so a
// poll that changes this machine (for example an account switch) can never be overwritten by an old form.
let editorBase=null;
const machineRow=host=>JSON.stringify(a.fleet?.machines.find(x=>x.host===host)||null);
function manage(host,note='',draft=null){
 if(!draft||editorBase?.host!==host)editorBase={host,row:machineRow(host)};
 const f=a.fleet,m=f.machines.find(x=>x.host===host),held=!!a.runs?.reserved[host],used=busy(host);
 const recovery=recoveryFor(host),checking=recovery?.op==='check-offline';
 const removePaused=!recovery&&m&&m.scope==='project/'+notes&&host===a.runs?.build?.host&&m.paused&&
  a.runs?.build?.removable&&!a.runs.build.job&&!held&&!signingIn(host);
 const value={...(draft||m||{scope:'',profile:0})};
 const disabled=used||held||!a.runs?'disabled':'';
 const choices=[...new Set([...a.projects.map(p=>'project/'+p.id),...(value.scope.startsWith('project/')?[value.scope]:[])])];
 const groups='<option value="">Choose a team or project…</option><optgroup label="Whole teams">'+a.teams.map(t=>opt('team/'+t.id,teamName(t),value.scope)).join('')+'</optgroup><optgroup label="'+esc(teamName(a.team))+' projects and current assignment">'+choices.map(k=>opt(k,scopeNames.get(k)||'Current project · '+k.slice(8,15),value.scope)).join('')+'</optgroup>';
 const hint=checking?'Notes is unassigned. You can use another machine now. This one stays reserved until it confirms the build never started.':
 recovery?'The connection failed before dispatch. Remove Notes to use another machine. This machine will stay reserved.':signingIn(host)?'Finish sign-in in PowerShell or close that window to cancel. You can check sign-in here while you wait.':used?'Assignments unlock when the current job ends. If you started sign-in, finish it in PowerShell or close that window.':held?'Release your reservation before changing the assignment.':'Other SSH sessions may be active.';
 modal(host,'<div class="machineState">'+occupancy(host)+'<small>'+(removePaused?'The run paused without a final receipt. Removing this assignment checks the worker and keeps the run evidence.':hint)+'</small></div>'+
 (recovery?'<button id="recoverAssignment" class="primary">'+(checking?'Check and release':'Remove assignment')+'</button>':'')+
 (removePaused?'<button id="removePaused" class="outline">Remove assignment</button>':'')+
 (host===a.runs?.build?.host?profileProof(f,a.runs.build):'')+
 '<div id="saved" role="status" class="passed">'+esc(note)+'</div><h3>'+(m?'Edit assignment':'Assign work')+'</h3>'+
 '<p class="sub">Choose where to send work. Saving does not start a build.</p>'+
 '<fieldset '+disabled+'><label>Team or project<select id="mscope">'+groups+'</select></label><label>Provider<select id="mprofile">'+[[0,'No model'],[1,'Codex · ChatGPT'],[2,'Claude · subscription']].map(([i,p])=>opt(i,p,({3:2,4:1})[value.profile]??value.profile)).join('')+'</select></label>'+
 '<div id="custom"><div class="accountRow"><label>Account on '+host+'<select id="slot"></select></label><button id="addAccount" class="outline">+ Add</button></div><div id="addForm" hidden><label>Account nickname<input maxlength="32" id="newLabel" placeholder="Work"></label><small id="addHint">Use a label only. Sign in separately.</small><button class="link" id="createAccount">Add profile</button></div><small id="authMessage" role="status"></small><div class="flex"><button class="link" id="openLogin">Sign in</button><button class="link" id="checkLogin">Check sign-in</button></div><small id="sharedProfile"></small><button class="link" id="publishProfile" hidden>Share profile label and check</button><div id="loginHelp" hidden></div><div class="selectors"><label>Model<select id="model"></select></label><label>Effort<select id="effort"></select></label></div></div><div class="between"><button class="primary" data-save="'+host+'" '+(!value.scope?'disabled':'')+'>Save assignment</button>'+(m?'<button id="unassign">Remove assignment</button>':'')+'</div></fieldset>'+
 '<div id="machineSpending" class="spendMachine"></div>'+
 '<div id="shipRoute"></div><div id="routeAction">'+(m?.scope==='project/'+notes?'<button class="outline" data-handoff="'+host+'" '+disabled+'>Rehearse handoff '+ic('right')+'</button>':'')+'</div>'+
 '<section class="block between"><h3>Reserve for SSH access</h3><button class="outline" '+(used||!a.runs?'disabled':'')+' data-reserve="'+host+'">'+(held?'Release reservation':'Reserve for SSH · 1 hr')+'</button></section><p class="sub">Stops North Star from sending work for one hour. You still connect over SSH yourself.</p>'+
 '<button id="gotoNotesFromMachine" class="link" hidden>Open Notes build '+ic('right')+'</button>','editor');
 accountPanel(host,value);
 if(recovery){
  if($('unassign'))$('unassign').hidden=true;
  const button=$('recoverAssignment'),seq=modalSeq,rev=f.rev;
  let confirmed=checking;
  button.onclick=async()=>{
   if(posting)return;
   if(!confirmed){
    confirmed=true;
    button.textContent='Confirm removal';
    $('saved').textContent='Remove Notes from '+host+'? The checkout and run history will stay intact.';
    return;
   }
   posting=true;
   button.disabled=true;
   button.textContent=checking?'Checking machine…':'Removing assignment…';
   try{
    const result=await api('notes-setup',{...recovery,project:notes,host,rev});
    [a.runs,a.fleet]=await Promise.all([api('runs'),api('fleet')]);
    if(a.area==='fleet')fleet();
    if(a.area==='loops')loops();
    const message=result.removed?'Notes removed. You can assign it to another machine.':result.released?'Machine released.':checking?'Could not confirm the machine is idle. Try again when it reconnects.':'Removal unconfirmed. Check the latest run status.';
    if(seq===modalSeq&&$('dialog').open)manage(host,message);
    else toast(message);
   }catch{
    if(seq===modalSeq&&$('dialog').open)manage(host,'Could not confirm the result. Refresh before trying again.');
   }finally{posting=false}
  };
 }
 if(removePaused){
  const run=a.runs.build.info.history[0].run, rev=f.rev, seq=modalSeq;
  $('unassign').hidden=true;
  $('removePaused').onclick=()=>{
   $('removePaused').textContent='Confirm removal';
   $('saved').textContent='Only this machine assignment will be removed. Pending tracker updates stay unresolved.';
   $('removePaused').onclick=async()=>{
    if(posting)return;
    posting=true;
    $('removePaused').disabled=true;
    $('saved').textContent='Checking stopped worker and assignment…';
    try{
     const answer=await api('build',{op:'detach-paused',project:notes,run,rev});
     [a.runs,a.fleet]=await Promise.all([api('runs'),api('fleet')]);
     if(!answer.removed)throw Error('hold');
     if(seq===modalSeq&&$('dialog').open)close();
     if(a.area==='fleet')fleet();
     if(a.area==='loops')loops();
     toast('Assignment removed. Run evidence preserved.');
    }catch{
     if(seq===modalSeq&&$('dialog').open)$('saved').textContent='Removal unconfirmed. Refresh to recheck worker status and assignment.';
    }finally{posting=false}
   };
  };
 }
 if(used&&value.profile&&a.fleet.models[value.profile]){
 const panel=document.querySelector('.machineState');
 panel.append($('authMessage'),$('checkLogin'));
 }
 $('mprofile').onchange=()=>{accountPanel(host,{});$('mscope').onchange()};
 function routing(){
 const staged=host===notesRoute()?.release,isNotes=$('mscope').value==='project/'+notes;
 $('gotoNotesFromMachine').hidden=!isNotes||m?.scope!=='project/'+notes;
 const linked=staged&&isNotes&&$('mprofile').value==='1';
 const savedPrimary=linked&&m?.scope==='project/'+notes&&$('slot').value==='primary'&&notesRoute()?.targets.some(t=>t.host===host&&t.slot==='primary'&&t.release);
 const usage=savedPrimary?spendingAction(host,used||held):'';
 $('machineSpending').innerHTML=usage;
 const target=notesRoute()?.targets.find(t=>t.host===host)?.target;
 for(const key of ['model','effort']){
  $(key).disabled=linked;
  if(linked)$(key).value=target?.[key]||a.fleet.notesTarget?.[key]||(key==='model'?'gpt-6.2-sol':'high');
 }
 if(!isNotes){
  if($('mprofile').value==='2'&&$('mscope').value==='project/'+pdf){
   const saved=host==='minisforum4'&&m?.profile===2&&m.scope===$('mscope').value&&m.model==='claude-opus-5-5'&&m.effort==='high'&&(m.slot||'primary')==='primary';
   $('shipRoute').innerHTML=saved?'<button class="outline" data-verify-project="'+esc(host)+'">Open verification '+ic('right')+'</button><p class="sub">Check Claude or run a sample build and review. PDF Import stays paused.</p>':'<p class="sub">For PDF Import, save Claude Primary with Opus 5.5 and High effort on minisforum4.</p>';
   return;
  }
  const assigned=m&&m.scope===$('mscope').value&&m.scope.startsWith('project/')&&a.projects.some(p=>'project/'+p.id===m.scope);
  $('shipRoute').innerHTML=assigned?'<button class="outline" data-verify-project="'+esc(host)+'">Open verification '+ic('right')+'</button><p class="sub">Check this machine and approve a single build. Saving alone leaves it paused.</p>':'';
  return;
 }
 if(staged&&m?.scope==='project/'+notes&&pauseSummary(a.runs?.build)?.saved){
  $('shipRoute').innerHTML='<p class="sub">Paused · To switch the builder, open Build &amp; tests and choose Hand off. Saving an assignment does not resume this build.</p>';
  return;
 }
 if(savedPrimary&&(!notesRoute()?.health?.controls||!usage)){
  $('shipRoute').innerHTML=usage?'<p class="sub">Confirm usage for the saved account before starting.</p>':'<button class="outline" id="gotoNotes">Check setup in Build &amp; tests</button>';
  return;
 }
 $('shipRoute').innerHTML=staged&&correctRoute({...prefs(),host})&&a.runs?.enabled?'<button class="primary" data-save="'+host+'" data-launch="1" '+disabled+'>Save &amp; start build…</button><p class="sub">Change the builder under Project settings → Model routing. Review subscription usage before starting.</p>':'<p class="sub">'+(staged?'Choose Notes search and a Codex account. Set the builder under Project settings → Model routing.' : 'Notes needs Codex and High effort. Set up a verified Notes release on '+esc(host)+' before starting.')+'</p>';
 }
 function updateSave(){
  const heldProfile=m?.scope==='project/'+notes&&a.runs?.build?.host===host&&pauseSummary(a.runs.build)?.saved&&
   $('mscope').value===m.scope&&(+$('mprofile').value!==m.profile||$('slot').value!==(m.slot||'primary'));
  document.querySelector('[data-save]').disabled=!$('mscope').value||!!heldProfile;
  if(heldProfile)$('routeAction').textContent='You are viewing a profile. The saved assignment stays unchanged.';
 }
 routing();updateSave();
 $('mscope').onchange=()=>{routing();$('routeAction').textContent='Save changes to update the destination.';updateSave();$('saved').textContent=''};
 if(m)$('unassign').onclick=()=>{
 $('unassign').outerHTML='<button class="gold" data-detach="'+host+'">Confirm removal</button>';
 $('saved').textContent='Only the assignment for '+host+' will be removed.';
 };
}
async function configure(data){
 if(posting)return;
 const host=data.save||data.detach||data.reserve, token=modalSeq;
 const draft=prefs();
 posting=true;
 let note='',saved=false;
 try{
 if(data.reserve){
 a.runs={...a.runs,...await api('reserve',{host,start:!a.runs.reserved[host]})};
 note=a.runs.reserved[host]?'Reserved for one hour.':'Reservation released.';
 }else{
 if(editorBase?.host!==host||editorBase.row!==machineRow(host)){
  posting=false;
  return manage(host,'This machine changed while the editor was open. Showing its current settings. Review and save again.');
 }
 const ms=a.fleet.machines.filter(m=>m.host!==host);
 if(data.save)ms.push({host,...draft,paused:true});
 a.fleet=await api('fleet',{rev:a.fleet.rev,machines:ms});
 saved=true;
 if(data.save&&draft.scope==='project/'+notes)openingBuild=true;
 note=data.save?'Saved · '+(scopeNames.get(draft.scope)||'Assignment')+' on '+host+'.':'Assignment removed. Choose a new one below.';
 }
 }catch{
 note='Availability or assignments changed. Check the current settings and try again.';
 try{[a.runs,a.fleet]=await Promise.all([api('runs'),api('fleet')])}catch{a.runs=null}
 }finally{
 posting=false;
 if(a.area==='fleet')fleet();
 if(token===modalSeq&&$('dialog').open){
 if(saved&&data.save&&draft.scope==='project/'+notes&&!data.launch){
 await gotoNotes();
 }else if(saved&&data.launch){
 await gotoNotes();
 if(a.scope===notes&&a.area==='loops'&&!setupNotes()){
 if(!await buildAction('refresh'))return;
 if(a.runs?.build?.info.dirty)await buildAction('diff');
 else await buildAction('plan');
 }
 }else manage(host,note,data.reserve?draft:null);
 }
 }
}
let arcUpdated=0;
async function loadArc(force=false){
 if(!force&&Date.now()-arcUpdated<240000)return;
 try{
  a.arc=await api('arc');arcUpdated=Date.now();
  if(a.area==='fleet'&&!$('dialog').open)fleet();
 }catch{if(a.area==='fleet')toast('Arc status unavailable.')}
}
async function reloadFleet(){
 if(a.area==='fleet')loadArc(true);
 try{
  const before=a.fleet;
  a.fleet=await api('fleet');
  if(a.area==='fleet'&&!$('dialog').open)fleet();
  if(a.runs&&a.area==='loops'&&!sim&&a.scope===notes&&before?.rev!==a.fleet.rev&&!a.runs.build?.info?.verified)loops();
 }catch{toast('Machine settings unavailable.')}
}
function stopSimulation(){clearTimeout(demotimer);sim=null}
async function prepareNotes(button){
 const route=notesRoute(),host=button.dataset.prepareNotes;
 if(!route||route.stale||route.setup?.busy||route.targets.length!==1||route.targets[0].host!==host)return;
 button.disabled=true;
 button.textContent='Setting up…';
 const result=await api('notes-setup',{project:notes,op:'prepare',host,rev:route.rev,starter:route.starter,effort:'high'}).catch(()=>null);
 if(!result||result.error){
  button.disabled=false;button.textContent='Set up machine';
  return toast('Could not confirm setup. Refresh the assignment before retrying.');
 }
 await poll();
}
async function gotoNotes(){
 history.replaceState(null,'','#notes-build');
 await poll();
 close();stopSimulation();a.area='loops';activeRun=null;
 if(!a.team){openingBuild=true;a.scope=notes;shell();paint();return}
 if(a.team.id!==mars){
  const target=a.teams.find(t=>t.id===mars);
  if(!target)return toast('Notes is unavailable.');
  return team(target,notes);
 }
 if(!a.projects.some(p=>p.id===notes))return toast('Notes is unavailable.');
 if(!a.pins.includes(notes))a.pins.push(notes);
 if(a.scope===notes&&a.data){shell();paint();return}
 await scope(notes);
}
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b||b.disabled)return;
 const d=b.dataset,k=b.id;
 if(k==='close')return close();
 if(k==='agentLimits')return agentLimits();
 if(['switchBuilder','openPausedHandoff','pausedDetails','liveHandoff'].includes(k))return switchBuilder();
 if(k==='commitHistory'||k==='backToHistory')return commitHistory();
 if(d.shot)return openShot(d.shot,d.frame==='1'?1:0);
 if(d.revision)return inspectRevision(d.revision);
 if(d.round!==undefined)return modal('App checks and independent reviews',roundDetails((a.scope===pdf?lastPdfRun?.orbit?.info:a.runs?.build?.info)||{},Number(d.round),esc),'wide');
 if(k==='steerFeature')return steerFeature();
 if(d.proofView!==undefined){
  const id=d.proofView,box=b.closest('.proofMap');
  proofSelection={scope:a.scope,key:b.getAttribute('aria-expanded')==='true'?'closed':id};
  box.outerHTML=evidenceMap();
  document.querySelector('[data-proof-view="'+id+'"]')?.focus({preventScroll:true});
  return;
 }
 if(k==='handoff'||d.handoff){return handoff(d.handoff)}
 if(d.machines){close();return mode('fleet')}
 if(d.deliver)return deliver(d.deliver);
 if(k==='local')return localApp();
 if(k==='approveQA')return reviewQA(a.runs.build);
 if(k==='runRepo')return runRepo();
 if(d.build)return buildAction(d.build);
 if(d.spending)return confirmSpending(d.spending);
 if(k==='copyNotesIT'){
  const msg='Please check sandbox loopback on '+a.runs.build.host+'. Codex cannot run the Notes browser checks. The Linux sandbox reports bwrap: loopback: Failed RTM_NEWADDR: Operation not permitted. Please verify local networking inside the supported sandbox without disabling isolation.';
  return navigator.clipboard.writeText(msg).then(()=>toast('IT request copied')).catch(()=>modal('Request machine access','<p>'+esc(msg)+'</p>'));
 }
 if(k==='checkPilot'||k==='recheckNotes')return checkPilot();
 if(k==='timings')return showTimings();
 if(k==='teamDemo')return teamDemo();
 if(k==='refresh'){invalidateViews();reloadFleet();poll();stopSimulation();if(a.team)return team(a.team,project()?a.scope:null);return init()}
 if(k==='team')return teamPicker();
 if(d.team){openingBuild=false;close();stopSimulation();a.area='work';return team(a.teams.find(t=>t.id===d.team))}
 if(d.area)return mode(d.area);
 if((k==='context'||d.pick||d.add)&&!a.team)return toast('Loading team projects…');
 if(k==='context'||d.pick)return modal('Choose a project',projects());
 if(d.add)return pinPicker();
 if(d.pin||d.scope){close();stopSimulation();if(d.pin&&!a.pins.includes(d.pin))a.pins.push(d.pin);
 if(a.area==='fleet'||(!d.pin&&['bugs','team'].includes(d.scope)))a.area='work';
 return scope(d.pin||d.scope)}
 if(k==='unpin'){close();a.pins=a.pins.filter(x=>x!==a.scope);return scope('team')}
 if(k==='resources')return resources();
 if(d.mock)return mock(+d.mock);
 if(d.filter||k==='mine'){close();if(k==='mine'){a.mine=!a.mine;remember()}a.filter=d.filter||null;a.selected=null;a.more=false;return work()}
 if(k==='more'){a.more=!a.more;if(!a.more)a.selected=null;work();if(!a.more)$('more').scrollIntoView({block:'nearest'});return}
 if(d.issue){a.selected=d.issue;const i=a.data.issues.find(x=>x.uuid===d.issue);
 if(window.matchMedia('(min-width:1120px)').matches){document.querySelectorAll('.issue').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));detail(i,false)}
 else detail(i,true);return}
 if(d.day){$('day').textContent=d.day;return}
 if(d.run){activeRun=d.run;loops();return}
 if(k==='demo')return demo(0);
 if(k==='nextDemo')return advance();
 if(k==='prevDemo')return demo(sim.step-1);
 if(k==='verify')return verify();
 if(k==='verifyProject'&&project()){
  const route={team:a.team.id,id:a.scope};
  history.replaceState(null,'','#project-build/'+route.team+'/'+route.id);
  return openVerification(route);
 }
 if(d.verifyProject){
  const current=a.fleet?.machines.find(m=>m.host===d.verifyProject);
  const id=current?.scope?.slice(8);
  if(!current?.scope?.startsWith('project/')||id===notes||!a.projects.some(p=>p.id===id))return toast('Choose this project in its Linear team.');
  const route={team:a.team.id,id};
  history.replaceState(null,'','#project-build/'+route.team+'/'+id);
  return openVerification(route);
 }
 if(d.moveNotes)return moveNotes();
 if(d.prepareNotes)return prepareNotes(b);
 if(k==='gotoNotes'||k==='gotoNotesFromMachine')return gotoNotes();
 if(d.host){
 if(!a.fleet||a.fleet.rev<notesRoute()?.rev){
  return api('fleet').then(next=>{
   if(!next?.machines||next.rev<notesRoute()?.rev)return toast('Refresh machine assignments and try again.');
   a.fleet=next;manage(d.host);
  }).catch(()=>toast('Refresh machine assignments and try again.'));
 }
 return manage(d.host);
}
 if(d.save||d.detach||d.reserve)return configure(d);
 if(k==='sshInfo')return modal('Check machine availability before SSH','<p class="ask">Reserve a machine first. Use your own Linux login, Claude profile and separate Git worktree. Coordinate ports and test databases with other users.</p><p>North Star can only see jobs and holds registered here. A machine with no North Star job can still have other users. Holds expire after one hour.</p>');
});
window.matchMedia('(min-width:1120px)').addEventListener('change',()=>{if(a.area==='work'&&a.data)work()});
$('refresh').innerHTML=ic('refresh');
$('proposalLink').addEventListener('click',()=>{
 $('proposalBack').href=(a.area==='loops'&&a.scope===notes)||openingBuild?'/#notes-build':'/#';
 $('proposalBack').textContent=a.area==='loops'||openingBuild?'← Back to Build & tests':'← Back to Tickets';
});
window.addEventListener('hashchange',event=>{
 if(projectLink()){if(a.teams.length)openVerification(projectLink());return}
 if(location.hash==='#ticket-plan'){document.title='Ticket proposal · North Star';window.scrollTo(0,0);return}
 if(new URL(event.oldURL).hash==='#ticket-plan'){
  document.title='North Star';
  $('proposalLink').focus();
  return;
 }
 if(location.hash==='#notes-build'){
  openingBuild=true;
  showPlanLink();
  if(a.team)gotoNotes();
 }
});
if(projectLink())a.area='loops';
if(openingBuild){a.scope=notes;a.area='loops';$('context').textContent='Notes search'}
document.addEventListener('visibilitychange',()=>{if(!document.hidden)poll()});
shell();init();reloadFleet();poll();
})();
