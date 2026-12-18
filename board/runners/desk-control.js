'use strict';
// Generic project control: one Start for any project, what blocks it and how to clear each block,
// machine readiness with sign-ins, the decisions inbox and the live run. Server: runner/desk_control.py.
function projectControl(ctx){
const {api,esc,modal,close,toast,$}=ctx;
const states={running:'Running',paused:'Paused',idle:'Ready to start',checking:'Checking the machine…',unknown:'Machine unreachable'};
const spells={ship:'Build the plan (/ship)',sweep:'Sweep and fix (/sweep)',ticket:'Plan tickets (/ticket)'};
const toolNames={gh:'GitHub CLI',claude:'Claude Code',codex:'Codex'};
let mounted=null;

function since(ts){
 if(!ts)return '';
 const s=Math.max(0,Date.now()/1000-(typeof ts==='number'?ts:Date.parse(ts)/1000));
 return s<90?Math.round(s)+'s':s<5400?Math.round(s/60)+'m':Math.floor(s/3600)+'h '+Math.round(s/60%60)+'m';
}
function duration(s){
 if(s==null)return '';
 return s<3600?Math.max(1,Math.round(s/60))+' min':Math.floor(s/3600)+' h '+Math.round(s/60%60)+' min';
}
// Holds that stop Start. Soft holds (rate limits) and the decisions inbox only inform.
function blocking(v){return (v.holds||[]).filter(h=>!h.soft&&(h.id.startsWith('ready:')||['unconfigured','unreachable','assignment'].includes(h.id)))}

function header(v){
 if(!v.configured)return '<div class="ctlTop"><div><p class="eyebrow">Project control</p><h2 role="status">Set up this project</h2>'+
  '<p>Tell North Star which machine runs it and where. Then Start, Pause and every blocker live here.</p></div>'+
  '<div class="flex"><button class="primary" data-ctl="configure">Set up project</button></div></div>';
 const r=v.run||{},state=r.state||'checking',block=blocking(v);
 const start=state!=='running'&&state!=='checking';
 return '<div class="ctlTop"><div><p class="eyebrow">'+esc(v.config.name)+' · '+esc(v.config.host)+' · '+esc(spells[v.config.spell]||v.config.spell)+'</p>'+
  '<h2 role="status">'+esc(states[state]||state)+'</h2><p>'+esc(r.reason||'')+'</p></div><div class="flex">'+
  (state==='running'?'<button class="outline" data-ctl="pause">Pause after current step</button>':'')+
  (start?'<button class="primary" data-ctl="start" '+(block.length?'disabled aria-describedby="ctlBlocked"':'')+'>'+(state==='paused'?'Resume':'Start')+'</button>':'')+
  '<button class="link" data-ctl="refresh">'+(v.checking?'Checking…':'Refresh')+'</button>'+
  '<button class="link" data-ctl="configure">Settings</button></div></div>'+
  (start&&block.length?'<p class="ctlBlocked" id="ctlBlocked">Clear '+(block.length===1?'the blocker':'the '+block.length+' blockers')+' below to start.</p>':'');
}

function fixButton(h){
 const f=h.fix;if(!f)return '';
 const data=' data-ctl="'+esc(f.op)+'"'+(f.tool?' data-tool="'+esc(f.tool)+'"':'')+(f.hold?' data-hold="'+esc(f.hold)+'"':'');
 return '<button class="'+(h.soft?'link':'outline')+'"'+data+'>'+esc(f.label)+'</button>';
}
function holds(v){
 const list=v.holds||[];
 if(!v.configured||!list.length)return v.configured?'<section class="ctlBox"><h3>Nothing is blocking this project</h3></section>':'';
 return '<section class="ctlBox" aria-label="What is blocking"><h3>What is blocking'+(list.length>1?' · '+list.length:'')+'</h3><ul class="ctlList">'+
  list.map(h=>'<li class="'+(h.soft?'soft':'')+'"><span>'+esc(h.reason)+'</span>'+fixButton(h)+'</li>').join('')+'</ul></section>';
}

function live(v){
 const r=v.run||{};
 if(!v.configured||!['running','paused','idle'].includes(r.state))return '';
 const total=Number(r.total)||0,done=Number(r.done)||0,agents=r.agents||[],working=agents.filter(x=>x.state==='working');
 const limits=r.rateLimits||{};
 const ship=r.ship||{};
 const counts=Object.entries(r.tickets||{}).map(([k,n])=>esc(n)+' '+esc(k.replaceAll('_',' '))).join(' · ');
 const facts=[['Agents working',working.length+(agents.length>working.length?' of '+agents.length:'')],
  ['Tickets done',total?done+' of '+total:'—'],['Time left',r.state==='running'?(r.eta!=null?'about '+duration(r.eta):'estimating'):'—'],
  ['Rate-limit hits',String(limits.count||0)]];
 const slider='<div class="ctlSlider"><label for="ctlConcurrency">Agents at once <output id="ctlConcurrencyValue">'+esc(r.concurrency||6)+'</output></label>'+
  '<input type="range" id="ctlConcurrency" min="1" max="12" step="1" value="'+esc(r.concurrency||6)+'">'+
  '<button class="outline" data-ctl="concurrency">Apply</button>'+
  '<small>'+(r.liveConcurrency?'Applies at the next dispatch. Lower it if you see rate limits or share the usage limit with other work.':
   'The engine on this machine applies it at the next Start. Update the engine there to change it live.')+(r.override?' Set from North Star.':' From the project config.')+'</small></div>';
 return '<section class="ctlBox" aria-label="Live run"><div class="between"><h3>Live run</h3><small>'+(r.checked?'Updated '+esc(since(r.checked))+' ago':'')+'</small></div>'+
  '<div class="ctlFacts">'+facts.map(([k,x])=>'<div><small>'+esc(k)+'</small><strong>'+esc(x)+'</strong></div>').join('')+'</div>'+
  (total?'<progress max="'+total+'" value="'+done+'" aria-label="Tickets done"></progress><p class="sub">'+counts+'</p>':'')+
  (limits.count?'<p class="ctlWarn">Last rate-limit message: '+esc(limits.last)+'</p>':'')+
  (agents.length?'<table class="ctlAgents"><thead><tr><th>Agent</th><th>Ticket</th><th>Model</th><th>State</th><th>For</th></tr></thead><tbody>'+
   agents.map(x=>'<tr><td>'+esc(x.id)+(x.role?' <small>'+esc(x.role)+'</small>':'')+'</td><td>'+esc(x.ticket||'—')+'</td><td>'+esc(x.model||'—')+'</td><td>'+esc(x.state||'')+
    (x.note?' <small>'+esc(x.note)+'</small>':'')+'</td><td>'+esc(since(x.started_at))+'</td></tr>').join('')+'</tbody></table>':
   '<p class="sub">'+(r.state==='running'?'No agent rows yet. The runner records them as work starts.':'No agents running.')+'</p>')+
  (ship.state?'<p class="sub">Runner '+esc(ship.state)+(ship.builds!=null?' · builds '+esc(ship.builds)+' · sweeps '+esc(ship.sweeps)+' · reviews '+esc(ship.reviews):'')+(ship.head?' · head '+esc(String(ship.head).slice(0,8)):'')+'</p>':'')+
  slider+
  (r.tail?'<details class="ctlTail"><summary>Latest runner output'+(r.log?' · '+esc(r.log):'')+'</summary><pre>'+esc(r.tail)+'</pre></details>':'')+'</section>';
}

function readiness(v){
 if(!v.configured)return '';
 const rd=v.readiness||{},items=rd.items||[];
 const failing=items.filter(i=>!i.ok&&i.required!==false).length;
 const body=rd.error?'<p>'+esc(v.config.host)+' did not answer the readiness check. Check that it is on and connected to Arc.</p>':
  !items.length?'<p role="status">Checking '+esc(v.config.host)+'…</p>':
  '<ul class="ctlList ctlChecks">'+items.map(i=>'<li class="'+(i.ok?'ok':i.required===false?'soft':'bad')+'"><i aria-hidden="true">'+(i.ok?'✓':i.required===false?'•':'!')+'</i><span><b>'+esc(i.label)+'</b><small>'+esc(i.detail)+'</small></span>'+
   (!i.ok&&i.fix?.startsWith('login:')?'<button class="outline" data-ctl="login" data-tool="'+esc(i.fix.slice(6))+'">Sign in</button>':'')+'</li>').join('')+'</ul>';
 return '<details class="ctlBox ctlReady" '+(failing||!items.length?'open':'')+'><summary><h3>Machine readiness · '+esc(v.config.host)+'</h3><span>'+
  (rd.error?'Unreachable':!items.length?'Checking':failing?failing+' to fix':'All set')+'</span></summary>'+body+
  '<div class="flex"><button class="link" data-ctl="ready">Check again</button>'+(rd.checked?'<small>Checked '+esc(since(rd.checked))+' ago</small>':'')+'</div></details>';
}

function decisions(v){
 if(!v.configured)return '';
 const list=v.decisions||[];
 if(!list.length)return '<section class="ctlBox" id="ctlDecisions"><h3>Decisions</h3><p class="sub">No tickets are waiting on you. Parked tickets and Linear issues labelled needs-owner show up here.</p></section>';
 return '<section class="ctlBox" id="ctlDecisions" aria-label="Decisions inbox"><h3>Decisions · '+list.length+'</h3>'+
  '<p class="sub">Your answer goes to the Linear ticket as a comment and into the plan under Owner decisions. A parked ticket goes back to the queue.</p>'+
  list.map(d=>'<article class="ctlDecision" data-ticket="'+esc(d.id)+'"><div class="between"><b>'+(d.url?'<a target="_blank" rel="noopener noreferrer" href="'+esc(d.url)+'">'+esc(d.id)+' ↗</a>':esc(d.id==='run'?'Runner question':d.id))+'</b><small>'+
   esc([d.state,d.source==='plan'?'plan.md':d.source==='report'?'last run report':'Linear',...(d.labels||[])].filter(Boolean).join(' · '))+'</small></div>'+
   '<p>'+esc(d.title)+'</p>'+(d.pending?'<p class="passed">Answer recorded. It reaches the plan at the next Start.</p>':
   '<label class="sr" for="ans-'+esc(d.id)+'">Your decision for '+esc(d.id)+'</label><textarea id="ans-'+esc(d.id)+'" rows="2" maxlength="1500" placeholder="Your decision"></textarea>'+
   '<div class="flex"><button class="outline" data-ctl="decide" data-ticket="'+esc(d.id)+'">Record decision</button></div>')+'</article>').join('')+'</section>';
}

function render(v){
 return '<div class="ctl">'+header(v)+holds(v)+live(v)+readiness(v)+decisions(v)+'<div role="status" id="ctlFeedback" class="sub"></div></div>';
}

// Sign-in runs on the worker. The dashboard shows the one-time code or link and, for Claude, takes the code back.
function login(m,tool){
 const v=m.view,host=v.config.host;
 const seq=modal('Sign in to '+(toolNames[tool]||tool)+' on '+host,'<div id="loginBody" aria-live="polite"><p>Starting sign-in on '+esc(host)+'…</p></div>'+
  '<div class="flex"><button id="loginClose">Close</button></div>','ctlLogin');
 const valid=()=>ctx.modalSeq()===seq&&$('dialog').open;
 $('loginClose').onclick=()=>{close();m.refresh(true)};
 let timer;
 function show(r){
  if(!valid())return;
  const body=$('loginBody');
  if(!r||r.state==='unavailable'){body.innerHTML='<p>'+esc(toolNames[tool]||tool)+' is not installed on '+esc(host)+', or the machine did not answer.</p>';return}
  if(r.state==='done'){body.innerHTML='<p class="passed">Signed in on '+esc(host)+'.</p>';m.refresh(true);return}
  if(r.state==='failed'){body.innerHTML='<p>Sign-in did not finish.</p>'+(r.tail?'<pre class="ctlPre">'+esc(r.tail)+'</pre>':'')+'<button class="outline" id="loginRetry">Try again</button>';$('loginRetry').onclick=()=>begin();return}
  const steps=[];
  if(r.code)steps.push('<li>Copy this one-time code<div class="ctlCode"><code>'+esc(r.code)+'</code><button class="link" id="loginCopy">Copy</button></div></li>');
  if(r.url)steps.push('<li>Open <a target="_blank" rel="noopener noreferrer" href="'+esc(r.url)+'">'+esc(r.url.replace(/^https:\/\//,'').slice(0,60))+(r.url.length>68?'…':'')+' ↗</a> and sign in'+(r.code?' with the code':'')+'.</li>');
  if(tool==='claude')steps.push('<li>If the page shows a code, paste it here.<div class="flex"><input id="loginCode" autocomplete="off" spellcheck="false" aria-label="Code from the sign-in page"><button class="primary" id="loginSend">Send code</button></div></li>');
  body.innerHTML=steps.length?'<ol class="ctlSteps">'+steps.join('')+'</ol><p class="sub" role="status">Waiting for sign-in to finish on '+esc(host)+'…</p>':
   '<p role="status">Waiting for '+esc(host)+' to show the sign-in link…</p>'+(r.tail?'<pre class="ctlPre">'+esc(r.tail)+'</pre>':'');
  if($('loginCopy'))$('loginCopy').onclick=async()=>{try{await navigator.clipboard.writeText(r.code);$('loginCopy').textContent='Copied'}catch{}};
  if($('loginSend'))$('loginSend').onclick=async()=>{
   const code=$('loginCode').value.trim();if(!code)return;
   $('loginSend').disabled=true;
   const res=await api('control',{op:'login-send',project:v.project,tool,code}).catch(()=>null);
   if(!valid())return;
   if(!res?.login){$('loginSend').disabled=false;toast('The machine did not take the code. Try again.');return}
   show(res.login);
  };
  clearTimeout(timer);timer=setTimeout(poll,3000);
 }
 async function poll(){
  if(!valid()||$('loginCode')===document.activeElement&&$('loginCode').value)return void(timer=setTimeout(poll,3000));
  const res=await api('control',{op:'login-poll',project:v.project,tool}).catch(()=>null);
  if(valid())show(res?.login);
 }
 async function begin(){
  const res=await api('control',{op:'login',project:v.project,tool}).catch(()=>null);
  show(res?.login||(res?.error==='owner'?{state:'unavailable'}:null));
 }
 begin();
}

function configure(m){
 const v=m.view,c=v.config||{name:ctx.projectName(),host:v.suggested||'',home:'~/',spell:'ship',brief:'',launcher:'run.sh'};
 const hosts=v.hosts||[];
 const seq=modal(v.configured?'Project settings':'Set up '+ctx.projectName(),
  '<p class="sub">North Star starts the project with <code>&lt;folder&gt;/'+esc(c.launcher)+' &lt;run&gt; spell &lt;spell&gt; &lt;brief&gt;</code> on the machine. Saving does not start anything.</p>'+
  '<label>Name<input id="cfgName" maxlength="80" value="'+esc(c.name)+'"></label>'+
  '<label>Machine<select id="cfgHost">'+hosts.map(h=>'<option '+(h===c.host?'selected':'')+'>'+esc(h)+'</option>').join('')+'</select></label>'+
  ((v.assigned||[]).length?'<small>Machines assigns this project to '+esc(v.assigned.join(', '))+'.</small>':'')+
  '<label>Project folder on the machine<input id="cfgHome" maxlength="120" value="'+esc(c.home)+'" spellcheck="false"></label>'+
  '<label>What to run<select id="cfgSpell">'+Object.entries(spells).map(([k,t])=>'<option value="'+k+'" '+(k===c.spell?'selected':'')+'>'+esc(t)+'</option>').join('')+'</select></label>'+
  '<label>Brief for the run<textarea id="cfgBrief" rows="5" maxlength="2000">'+esc(c.brief)+'</textarea></label>'+
  '<details><summary>Advanced</summary><label>Launcher script in the folder<input id="cfgLauncher" maxlength="40" value="'+esc(c.launcher)+'"></label></details>'+
  '<p id="cfgStatus" role="status" class="sub"></p><div class="flex"><button id="cfgCancel">Cancel</button><button class="primary" id="cfgSave">Save</button></div>','ctlConfig');
 $('cfgCancel').onclick=close;
 $('cfgSave').onclick=async()=>{
  const config={name:$('cfgName').value.trim(),host:$('cfgHost').value,home:$('cfgHome').value.trim(),spell:$('cfgSpell').value,
   brief:$('cfgBrief').value.trim(),launcher:$('cfgLauncher').value.trim()};
  if(!config.name||!config.brief||!/^~\/[A-Za-z0-9._\/-]+$/.test(config.home)){$('cfgStatus').textContent='Add a name, a brief and a folder under ~/ such as ~/my-project.';return}
  $('cfgSave').disabled=true;
  const res=await api('control',{op:'configure',project:v.project,config}).catch(()=>null);
  if(ctx.modalSeq()!==seq)return;
  if(!res?.configured){$('cfgSave').disabled=false;$('cfgStatus').textContent=res?.error==='owner'?'Use the Windows session running North Star.':'Check the fields and try again ('+esc(res?.error||'no answer')+').';return}
  close();m.apply(res);toast('Saved. Checking '+config.host+'…');
 };
}

function confirmStart(m){
 const v=m.view,c=v.config;
 const seq=modal((v.run?.state==='paused'?'Resume ':'Start ')+c.name+'?',
  '<dl class="ctlDl"><dt>Machine</dt><dd>'+esc(c.host)+'</dd><dt>Folder</dt><dd>'+esc(c.home)+'</dd><dt>Run</dt><dd>'+esc(spells[c.spell]||c.spell)+'</dd></dl>'+
  '<details><summary>Brief</summary><p>'+esc(c.brief)+'</p></details>'+
  ((v.decisions||[]).some(d=>d.pending)?'<p>Recorded decisions are written to the plan first.</p>':'')+
  '<p class="sub">The run follows the project’s runner config, including its protected branches.</p>'+
  '<div class="flex"><button id="startCancel">Cancel</button><button class="primary" id="startGo">'+(v.run?.state==='paused'?'Resume':'Start')+'</button></div>','ctlConfirm');
 $('startCancel').onclick=close;
 $('startGo').onclick=()=>{if(ctx.modalSeq()===seq){close();m.send({op:'start'},'Starting on '+c.host+'…')}};
}

function create(node,key){
 const m={key,node,view:null,timer:0,busy:false,seq:0};
 m.live=()=>mounted===m&&m.node.isConnected;
 m.draw=()=>{
  if(!m.live()||!m.view)return;
  const open=new Set([...m.node.querySelectorAll('details[open]')].map(d=>d.querySelector('summary')?.textContent));
  const closed=new Set([...m.node.querySelectorAll('details:not([open])')].map(d=>d.querySelector('summary')?.textContent));
  const drafts=new Map([...m.node.querySelectorAll('textarea[id^="ans-"]')].map(t=>[t.id,t.value]));
  const focus=document.activeElement?.id;
  const slider=$('ctlConcurrency')?.dataset.touched?$('ctlConcurrency').value:null;
  const feedback=$('ctlFeedback')?.textContent||'';
  m.node.innerHTML=render(m.view);
  for(const d of m.node.querySelectorAll('details')){const s=d.querySelector('summary')?.textContent;if(open.has(s))d.open=true;if(closed.has(s))d.open=false}
  for(const [id,value] of drafts)if($(id))$(id).value=value;
  if(slider&&$('ctlConcurrency')){$('ctlConcurrency').value=slider;$('ctlConcurrency').dataset.touched='1';$('ctlConcurrencyValue').textContent=slider}
  if($('ctlFeedback'))$('ctlFeedback').textContent=feedback;
  if(focus&&$(focus))$(focus).focus();
  if($('ctlConcurrency'))$('ctlConcurrency').oninput=e=>{e.target.dataset.touched='1';$('ctlConcurrencyValue').textContent=e.target.value};
 };
 m.apply=value=>{
  if(!value||value.project!==key)return;
  m.view=value;m.draw();
 };
 m.say=text=>{if($('ctlFeedback'))$('ctlFeedback').textContent=text};
 m.schedule=()=>{
  clearTimeout(m.timer);
  if(!m.live())return;
  const r=m.view?.run?.state;
  m.timer=setTimeout(()=>m.refresh(),document.hidden?60000:m.view?.checking||r==='checking'?2500:r==='running'?6000:20000);
 };
 m.refresh=async(fresh=false)=>{
  if(!m.live())return;
  if(m.busy||($('dialog').open&&!fresh))return m.schedule();
  const seq=++m.seq;
  const value=fresh?await api('control',{op:'refresh',project:key}).catch(()=>null):await api('control/'+key).catch(()=>null);
  if(seq!==m.seq||!m.live())return;
  if(value?.project===key)m.apply(value);
  else if(!m.view)m.node.innerHTML='<p>Project control is unavailable. <button class="link" data-ctl="refresh">Try again</button></p>';
  m.schedule();
 };
 m.send=async(packet,pending)=>{
  if(m.busy)return;
  m.busy=true;m.say(pending);
  for(const b of m.node.querySelectorAll('[data-ctl]'))b.disabled=true;
  const res=await api('control',{...packet,project:key}).catch(()=>null);
  m.busy=false;
  if(!m.live())return;
  const errors={owner:'Use the Windows session running North Star.','not-ready':'Clear the blockers first.',uncertain:'The machine did not confirm. Refresh before trying again: it may have started.',
   unreachable:'The machine did not answer. Check its Arc connection.',ticket:'That ticket is no longer waiting. Refresh.',text:'Write a short answer first.',unconfigured:'Set up the project first.'};
  if(!res||res.error){m.say(errors[res?.error]||'Not confirmed. Refresh to see the current state.');m.draw();m.say(errors[res?.error]||'Not confirmed. Refresh to see the current state.');return m.schedule()}
  const result=res.result||{};
  m.apply(res);
  m.say(packet.op==='start'?(result.started?'Started '+(result.log||'')+'.':result.reason==='already running'?'Already running.':'Start was not confirmed: '+(result.reason||'unknown')):
   packet.op==='pause'?'Pause requested. The run stops after its current step.':packet.op==='concurrency'?(result.live?'Set to '+result.value+'. Applies at the next dispatch.':'Saved '+result.value+'. Applies at the next Start on this machine.'):
   packet.op==='decide'?(result.linear?'Comment added in Linear. ':'')+(result.applied?'Written to the plan.':'Queued for the plan at the next Start.'):
   packet.op==='unhold'?(result.ok?'Hold cleared.':'Nothing to clear. Refresh.'):'Updated.');
  m.schedule();
 };
 m.node.addEventListener('click',e=>{
  const b=e.target.closest('[data-ctl]');
  if(!b||b.disabled||!m.view&&b.dataset.ctl!=='refresh')return;
  const op=b.dataset.ctl;
  if(op==='refresh'||op==='ready')return void m.send({op},'Checking '+(m.view?.config?.host||'the machine')+'…');
  if(op==='configure')return configure(m);
  if(op==='start')return confirmStart(m);
  if(op==='pause')return void m.send({op},'Asking the run to pause…');
  if(op==='login')return login(m,b.dataset.tool);
  if(op==='decisions'){$('ctlDecisions')?.scrollIntoView({behavior:'smooth'});$('ctlDecisions')?.querySelector('textarea')?.focus();return}
  if(op==='concurrency'){
   const input=$('ctlConcurrency');
   if(!input){$('ctlDecisions')?.previousElementSibling?.scrollIntoView();return}
   if(!b.closest('.ctlSlider')){input.scrollIntoView({behavior:'smooth'});input.focus();return}
   return void m.send({op,value:Number(input.value)},'Saving…');
  }
  if(op==='unhold'){
   if(!window.confirm('Clear this hold on '+m.view.config.host+'? The runner can continue past it at the next step.'))return;
   return void m.send({op,hold:b.dataset.hold},'Clearing the hold…');
  }
  if(op==='decide'){
   const ticket=b.dataset.ticket,field=$('ans-'+ticket),answer=field?.value.trim();
   if(!answer){field?.focus();m.say('Write your decision first.');return}
   return void m.send({op,ticket,answer},'Recording your decision…');
  }
 });
 return m;
}

// Keep one live node per project so polling and redraws of the page keep drafts and open sections.
function mount(placeholder,key){
 if(!placeholder)return;
 if(mounted?.key===key){
  placeholder.replaceWith(mounted.node);
  mounted.draw();mounted.schedule();
  return;
 }
 if(mounted)clearTimeout(mounted.timer);
 placeholder.innerHTML='<p role="status">Reading project control…</p>';
 mounted=create(placeholder,key);
 mounted.refresh();
}
return {mount,render,blocking};
}
if(typeof module!=='undefined')module.exports={projectControl};
