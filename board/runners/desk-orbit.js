// Assignment keys identify work, not sessions. A builder and reviewer keep separate seats.
function subagentLanes(build,snapshot,issues=[]){
 const t=build.tracker,i=build.info,run=t?.run;
 if(!run||build.detached||!t.assignments||build.job&&build.job.run!==run||i.active&&i.active!==run||i.history?.[0]?.run&&i.history[0].run!==run)return [];
 const title=new Map((issues||[]).map(x=>[x.id,x.title]));
 const lanes=[];
 for(const [key,ids] of Object.entries(t.assignments)){
  if(!Array.isArray(ids)||!ids.length||!ids.every(k=>/^MAR-\d+$/.test(k)&&t.tasks?.includes(k)))continue;
  const matches=s=>s.ticket===key&&(s.run?s.run===run:i.history?.length===1&&i.history[0].run===run);
  const sessions=(i.ledger||[]).filter(s=>s.launched&&matches(s)&&['ship','review','repair','builder'].includes(s.spell));
  const active=snapshot.agents.filter(s=>s.ticket===key);
  const builder=active.find(s=>s.role==='builder'||s.role==='repair');
  const reviewer=active.find(s=>s.role==='review');
  const builds=sessions.filter(s=>s.spell!=='review');
  const reviews=sessions.filter(s=>s.spell==='review');
  const sent=builds.at(-1);
  const receipts=(i.ticketReviews||[]).filter(s=>s.ticket===key&&(!s.run||s.run===run));
  const rounds=(i.ticketRounds||[]).filter(s=>s.ticket===key&&(!s.run||s.run===run));
  const last=reviews.at(-1);
  const report=rounds.at(-1)||receipts.at(-1);
  const currentReview=last&&(!sent||sessions.indexOf(last)>sessions.indexOf(sent))&&(!sent?.head||sent.head===last.head)?last:null;
  const review=currentReview||(!last&&(!sent||sent.head&&sent.head===report?.head)?report:null);
  const revision=sent?.head||review?.head;
  const receipt=receipts.findLast(s=>s.head===revision&&s.integrated&&s.verdict==='clean');
  const landed=receipt&&!builder&&!reviewer&&!['failed','blocked'].includes(sent?.outcome)&&(!review||review.verdict==='clean')?receipt.integrated:null;
  const blocked=['blocked','failed'].includes(sent?.outcome);
  const needsFix=review?.verdict==='changes';
  const fixing=builder&&(builder.role==='repair'||needsFix||builds.length>0);
  const held=build.job&&!snapshot.fresh;
  const builderState=builder?fixing?'Revising':'Building':blocked?'Blocked':sent?.outcome==='done'?'Submitted':sent?'Partial':receipt?'Submitted':'Waiting';
  const reviewState=reviewer?'Reviewing':builder||blocked?'Waiting':needsFix?'Needs fixes':review?.verdict==='clean'||landed?'Clean':review?'Held':'Waiting';
  const result=builder?fixing?'Revising':'Building':reviewer?'Reviewing':blocked?'Build blocked':landed?'Integrated':needsFix?'Changes requested':
   reviewState==='Clean'?'Review clean':review?'Review held':sent?.outcome==='done'?'Submitted':sent?'Partial':held?'Last snapshot':'Queued';
  const hasEvidence=!!(builder||reviewer||sessions.length||report||receipt);
  const name=ids.length===1?title.get(ids[0]):null;
  const waiting=(t.needs?.[key]||[]).filter(k=>!(i.ticketReviews||[]).some(x=>x.ticket===k&&x.integrated&&x.verdict==='clean'));
  lanes.push({key,ids,name:name|| (ids.length>1?'Integration · '+ids.length+' tickets':ids[0]),titles:ids.map(id=>title.get(id)||''),
   sessions,builds,reviews,builder,reviewer,revision,landed,receipt,report,review,blocked,needsFix,fixing,hasEvidence,waiting,
   builderState,reviewState,result,active:!!(builder||reviewer)});
 }
 return lanes.some(l=>l.hasEvidence)?lanes:[];
}

function crewPortrait(review){
 const face=review?
  '<path d="M11 21 15 12 26 7 37 12 41 21 38 36 26 41 14 36Z" fill="#7560bd" stroke="#dac7ff" stroke-width="1.7"/><path d="m16 16 10-6 10 6-10-2Z" fill="#e3d7ff"/><rect x="13" y="18" width="26" height="17" rx="8.5" fill="#211832"/><circle cx="26" cy="26" r="7" fill="#b59bfa"/><circle cx="26" cy="26" r="4.6" fill="#302357"/><circle cx="27" cy="25" r="2.7" fill="#f5eaff"/><path d="m32 32 6 6" stroke="#fff0ff" stroke-width="3" stroke-linecap="round"/>':
  '<path d="M26 13V6" stroke="#9ffff0" stroke-width="2"/><circle cx="26" cy="5" r="2.7" fill="#aaffed"/><rect x="7" y="21" width="38" height="11" rx="4" fill="#4ea6ae"/><rect x="10" y="12" width="32" height="27" rx="9" fill="#47bfb3" stroke="#acffed" stroke-width="1.6"/><path d="M16 16h20" stroke="#b4fff2" stroke-width="2" stroke-linecap="round"/><rect x="13" y="19" width="26" height="15" rx="6" fill="#082536"/><path d="m21 23-4 3.5 4 3.5m10-7 4 3.5-4 3.5m-4-8-2 9" stroke="#9bffeb" stroke-width="1.9" stroke-linejoin="round" stroke-linecap="round" fill="none"/>';
 return '<svg aria-hidden="true" viewBox="0 0 52 52"><ellipse cx="26" cy="47" rx="13" ry="2" fill="currentColor" opacity=".18"/><path d="M18 37v6m16-6v6" stroke="currentColor" stroke-width="5" stroke-linecap="round"/>'+face+'</svg>';
}
function crewMap(lanes,chosen,esc){
 const seat=(l,review)=>{
  const status=review?l.reviewState:l.builderState;
  const active=review?l.reviewer:l.builder;
  return '<span class="crewSeat '+(review?'lens':'coder')+(active?' powered':status==='Waiting'?' vacant':'')+'">'+crewPortrait(review)+
   '<span><b>'+(review?'Reviewer':'Builder')+'</b><em>'+esc(status)+'</em></span></span>';
 };
 return '<div class="crewGroup"><div class="crewRoot"><span>Ticket handoffs</span></div>'+
  lanes.map(l=>'<button type="button" data-crew="'+esc(l.key)+'" class="crewLane'+(l.active?' working':l.blocked?' stalled':'')+(!l.hasEvidence?' queued':'')+'" aria-pressed="'+(chosen===l.key)+'">'+
   '<span class="crewLabel"><b>'+esc(l.key)+'</b><span>'+esc(l.name)+'</span>'+(l.ids.length===1&&l.name!==l.ids[0]?'<small>'+esc(l.ids[0])+'</small>':'')+'</span>'+
   (l.hasEvidence?'<span class="crewPair">'+seat(l,false)+'<span class="crewLink'+(l.fixing?' returning':l.reviewer?' handing':'')+'"><span></span><code>'+
    esc(l.blocked&&!l.active?'No handoff':l.fixing?'Repair':l.revision?.slice(0,8)|| (l.builder?'Editing':'Pending'))+'</code></span>'+seat(l,true)+'</span>':
    '<span class="crewDependency">'+esc(l.waiting.length?'Requires '+l.waiting.join(' + '):'No agent observed')+'</span>')+'</button>').join('')+'</div>';
}
function crewDetails(l,esc,label,fmt){
 const state=l.builder?l.fixing?'The builder is revising this assignment.':'The builder is working on the linked scope.':l.reviewer?'The reviewer is inspecting the submitted change.':
  l.blocked?'The builder stopped before review.':l.landed?'Integrated at '+l.landed.slice(0,8)+'. Feature verification is separate.':l.needsFix?'Review sent this revision back for changes.':
  l.reviewState==='Clean'?'The review passed. Integration is unconfirmed.':!l.hasEvidence?'No worker session recorded for this assignment.':'Waiting for the next recorded result.';
 const links=l.ids.map((id,n)=>'<a href="https://linear.app/teamgw/issue/'+esc(id)+'" target="_blank" rel="noopener noreferrer">'+esc(id)+' ↗'+(l.titles[n]?'<span>'+esc(l.titles[n])+'</span>':'')+'</a>').join('');
 const entry=(s,review,live,n)=>{
  const name=review?'Reviewer':'Builder',model=label(s.model);
  const status=live?'Active':review?({changes:'Changes requested',clean:'Clean'}[s.verdict]||'Held'):({done:'Submitted',progress:'Partial',blocked:'Blocked',failed:'Failed'}[s.outcome]||'Recorded');
  return '<li class="'+(review?'lens':'coder')+(live?' powered':'')+'"><b>'+name+' '+n+'</b><span>'+esc(status)+'</span><small>'+
   esc([model,s.effort,live?null:s.head?.slice(0,8),live||!Number.isFinite(s.seconds)?null:fmt(s.seconds),live?'Tokens pending':sessionTokens(s)===null?null:sessionTokens(s).toLocaleString('en-US')+' tokens'].filter(Boolean).join(' · '))+'</small></li>';
 };
 let b=0,r=0;
 const past=l.sessions.map(s=>entry(s,s.spell==='review',false,s.spell==='review'?++r:++b));
 if(l.builder)past.push(entry(l.builder,false,true,b+1));
 if(l.reviewer)past.push(entry(l.reviewer,true,true,r+1));
 return '<small class="orbitKicker">'+esc(l.key)+' / HANDOFF</small><h3>'+esc(l.result)+'</h3><div class="crewLinks">'+links+'</div><p>'+esc(state)+'</p>'+
  '<ol class="orbitLedger crewTrail">'+past.reverse().join('')+'</ol>';
}

// Track observed time in this tab only. A returned CLI receipt is authoritative for duration and tokens.
const observedAgents=new Map();
function observeAgents(scope,agents,ledger,now=Date.now(),run=null){
 const old=observedAgents.get(scope)||new Map(),active=new Map();
 const result=agents.map(agent=>{
  const previous=ledger.filter(s=>s.launched&&(s.ticket||'')===(agent.ticket||''));
  const key=JSON.stringify([run,agent.ticket,agent.role,agent.model,agent.effort,previous.length,previous.at(-1)?.at]);
  const start=old.get(key)??now;
  active.set(key,start);
  return {...agent,observed:start};
 });
 observedAgents.set(scope,active);
 return result;
}
function sessionTokens(s){
 return [s.tokens_in,s.tokens_out].every(n=>Number.isFinite(n)&&n>=0)?s.tokens_in+s.tokens_out:null;
}
function reasonForEscalation(s,prior){
 if(!s.ticket)return 'A finding or defect pattern recurred after a repair.';
 if(prior?.sizeHold)return 'The previous change exceeded the automated review size limit.';
 return 'The ticket needed a stronger repair. The worker did not record the exact trigger.';
}
function usageByRole(ledger){
 const groups=new Map(),previous=new Map(),reasons=[];
 for(const {role,session:s} of agentTimeline({ledger})){
  if(!s)continue;
  const prev=previous.get(s.ticket);
  const build=['ship','builder','repair'].includes(role);
  const escalated=build&&s.escalated;
  const name=escalated?'Escalated repairs':(role==='repair'||s.repair&&build)?'Routine repairs':build?'Builders':role==='review'?'Reviewers':'App sweep';
  if(escalated)reasons.push([[s.ticket||'Integrated app',s.head?.slice(0,8)||'Session '+(ledger.indexOf(s)+1)].join(' · '),reasonForEscalation(s,prev)]);
  const key=JSON.stringify([name,s.model,s.effort]);
  if(!groups.has(key))groups.set(key,{name,model:s.model,effort:s.effort,count:0,seconds:0,tokens:0,timed:0,metered:0});
  const g=groups.get(key),tokens=sessionTokens(s);
  g.count++;
  if(tokens!==null){g.tokens+=tokens;g.metered++}
  if(Number.isFinite(s.seconds)&&s.seconds>=0){g.seconds+=s.seconds;g.timed++}
  previous.set(s.ticket,s);
 }
 return {groups:[...groups.values()],reasons};
}
function usageMarkup(packet,esc){
 const {ledger=[],agents=[],escalated}=packet;
 if(packet.byProfile){
  const groups=new Map();
  for(const row of ledger.filter(x=>x.launched)){
   if(!groups.has(row.account))groups.set(row.account,[]);
   groups.get(row.account).push(row);
  }
  if(agents.length&&!groups.has(packet.currentProfile))groups.set(packet.currentProfile,[]);
  if(groups.size)return [...groups].map(([profile,rows])=>{
   const total=rows.map(sessionTokens),measured=total.filter(x=>x!==null);
   const tokens=measured.length?measured.reduce((a,b)=>a+b,0).toLocaleString('en-US')+(total.length!==measured.length?'*':'')+' tokens':'Tokens pending';
   return '<section class="profileUsage"><div class="between"><strong>Codex · '+esc(profile)+'</strong><small>'+tokens+'</small></div>'+
    usageMarkup({ledger:rows,agents:profile===packet.currentProfile?agents:[],escalated},esc)+'</section>';
  }).join('')+'<small>Grouped by runner profile. Profiles using the same ChatGPT login share one subscription.</small>';
 }
 const {groups,reasons}=usageByRole(ledger);
 const time=n=>n>=60?Math.floor(n/60)+'m '+Math.floor(n%60)+'s':Math.floor(n)+'s';
 const label=s=>[({'gpt-6.2-sol':'Sol','gpt-6.3-astra':'Astra'})[s.model]||s.model||'Model unknown',s.effort].filter(Boolean).join(' · ');
 const live=agents.map(s=>{
  const role=({builder:'Builder',repair:'Repair',review:'Reviewer',sweep:'App sweep'})[s.role]||'Agent';
  const reason=escalated&&!s.ticket&&['builder','repair'].includes(s.role)?'<small>'+esc(reasonForEscalation(s))+'</small>':'';
  return '<div class="usageLive"><b>'+esc([s.ticket,role].filter(Boolean).join(' · '))+'</b><span>'+esc(label(s))+'</span><time data-observed="'+s.observed+'"></time>'+reason+'</div>';
 }).join('');
 const value=(v,n,count)=>n?v+(n<count?'*':''):'—';
 const table=groups.length?'<table><thead><tr><th>Role / CLI model</th><th>Calls</th><th>Time</th><th>Tokens</th></tr></thead><tbody>'+groups.map(g=>
  '<tr><th scope="row">'+esc(g.name)+'<small>'+esc(label(g))+'</small></th><td>'+g.count+'</td><td>'+value(time(g.seconds),g.timed,g.count)+'</td><td>'+value(g.tokens.toLocaleString('en-US'),g.metered,g.count)+'</td></tr>').join('')+'</tbody></table>'+
  '<small>Recent sessions · Time adds parallel calls. Tokens include input and output. * Partial total, — unavailable.</small>':'';
 const why=reasons.length?'<details class="usageWhy"><summary>Why the model changed · '+reasons.length+'</summary>'+reasons.map(([ticket,reason])=>'<p>'+esc(ticket)+' · '+esc(reason)+'</p>').join('')+'</details>':'';
 return (live?live+'<small>Time observed in this tab. Tokens appear when a session ends.</small>':'')+table+why||
  '<small>No model sessions recorded for this project yet.</small>';
}

// A returned builder report still needs verification.
function agentTimeline(info){
 const rows=[],act=info.activity||{};
 const checks={passed:'Passed',failed:'Failed',incomplete:'Incomplete'}[act.checks];
 let repairing=false;
 const ticketRepairs=new Set();
 for(const s of info.ledger||[]){
  if(!s.launched||!['ship','builder','repair','sweep','review'].includes(s.spell))continue;
  const role=s.spell==='ship'&&(s.ticket?ticketRepairs.has(s.ticket):repairing)?'repair':s.spell;
  if(role==='sweep'&&s.hostPassed&&!(s.head===info.head&&checks)){
   rows.push({role:'verifying',status:'Reported pass',head:s.head,text:'The sweeper reported passing checks. No separate runner result was recorded.'});
  }
  let status='Recorded',text='No final result was reported.',attention=false;
  if(s.outcome==='blocked'||s.outcome==='failed'){
   status=s.outcome==='blocked'?'Blocked':'Failed';
   text='The session stopped without a usable result.';
   attention=true;
  }else if(role==='sweep'){
   if(s.bugs>0){
    status=s.bugs+(s.bugs===1?' finding':' findings');
    text='The sweeper flagged '+s.bugs+(s.bugs===1?' issue':' issues')+' for the builder to address before independent review.';
    attention=repairing=true;
   }else if(s.clean===true&&s.outcome==='done'){
    status='Clean sweep';text='The sweep reported no open findings. Independent review is a separate step.';
   }else if(s.clean===false||s.outcome==='progress'){
    status='Incomplete';text='The sweep did not confirm a clean revision.';
   }
  }else if(role==='review'){
   if(s.verdict==='changes'){
    status='Changes requested';text='The independent reviewer sent this revision back for changes.';
    attention=true;
    if(s.ticket)ticketRepairs.add(s.ticket);else repairing=true;
   }else if(s.verdict==='clean'&&s.outcome==='done'){
    if(s.ticket)ticketRepairs.delete(s.ticket);
    status=s.ticket?'Ticket reviewed':'Clean review';
    text=s.ticket?'Only '+s.ticket+' was reviewed. Integration checks and a separate feature review are still required.':'The reviewer found no blockers. North Star still checks the final QA receipt.';
   }
  }else if(s.outcome==='progress'){
   status='In progress';text='The builder reported partial progress.';
  }else if(s.outcome==='done'){
   status=role==='repair'?'Fix submitted':'Submitted';
   text='The builder handed this revision to verification.';
  }
  rows.push({role,status,text,attention,head:s.head,seconds:s.seconds,model:s.model,effort:s.effort,session:s});
 }
 if(checks){
  const idx=rows.findIndex(row=>row.head===info.head&&['sweep','review'].includes(row.role));
  rows.splice(idx<0?rows.length:idx,0,{role:'verifying',status:checks,head:info.head,attention:checks==='Failed',
   text:'Runner checks '+checks.toLowerCase()+' for this revision.'});
 }
 return rows;
}

// Only the evidence available at the selected replay step may affect its label.
function applyRevisionStatus(rows,end,head,active,verified,act){
 const builds=new Map();
 for(let n=0;n<=end;n++){
  const row=rows[n];
  if(!row?.head)continue;
  if(['ship','builder','repair'].includes(row.role)){
   if(row.session.outcome==='done')builds.set(row.head,row);
   else builds.delete(row.head);
   continue;
  }
  const build=builds.get(row.head);
  if(!build)continue;
  if(row.attention){
   build.status=row.status==='Failed'&&row.role==='verifying'?'Checks failed':
    (row.role==='sweep'&&row.session.bugs>0||row.session?.verdict==='changes')?'Changes needed':'On hold';
   build.attention=true;
   build.text=row.text;
  }else if(!build.attention){
   if(row.status==='Clean sweep')build.status='Awaiting review';
   if(row.status==='Clean review')build.status='Reviewed';
   if(row.status==='Ticket reviewed')build.status='Ticket reviewed';
   if(row.status==='Passed')build.status='Checks passed';
   if(row.status==='Incomplete')build.status='Unverified';
  }
 }
 const latest=builds.get(head);
 if(!latest)return;
 if(verified){
  Object.assign(latest,{status:'Verified',attention:false,text:'The final QA receipt matches this revision.'});
 }else if(act.reviewHeld||act.findingsCurrent&&act.findings?.length){
  Object.assign(latest,{status:'Changes needed',attention:true,text:'This revision has unresolved findings.'});
 }else if(!latest.attention){
  if(active==='sweep'||active==='verifying'){
   latest.status='Under test';
   latest.text=active==='sweep'?'The sweeper is testing this revision.':'The runner is checking this revision.';
  }else if(active==='review'){
   latest.status='In review';
   latest.text='Independent review is underway.';
  }
 }
}

// The server matches the saved receipt to the run, engine, revision and proof.
// The age of a worker heartbeat only describes live activity.
function completedBuild(b){
 const i=b?.info,r=i?.history?.[0];
 const activity=i?.activity;
 return i?.verified===true&&activity?.checks!=='failed'&&!activity?.reviewHeld&&
  !(activity?.findingsCurrent&&activity.findings?.length)&&i.phase==='ready'&&i.paused===true&&!i.active&&!i.dirty&&
  !b.job&&!b.uncertain&&!b.closeout&&(!b.notice||b.notice==='offline')&&
  r?.state==='qa-ready'&&r.head===i.head&&!!r.run&&/^[a-f0-9]{64}$/.test(r.proof)&&
  (!b.tracker?.run||b.tracker.run===r.run);
}
function approvedQA(build){
 if(!completedBuild(build))return false;
 const {qa,info}=build,receipt=info.history[0];
 return qa?.approved===true&&qa.run===receipt.run&&qa.head===receipt.head&&
  qa.proof===receipt.proof&&qa.engine===info.engine;
}
function agentSnapshot(data,replayIndex=null){
 const i=data.info,act=i.activity||{},age=Date.now()/1000-i.checked;
 const fresh=!!data.job?.run&&i.active===data.job.run&&!i.paused&&!data.detached&&!data.uncertain&&!data.notice&&age>=0&&age<75&&
  (!data.tracker?.run||data.tracker.run===i.active);
 const verified=completedBuild(data);
 const agents=fresh?act.agents||[]:[];
 const active=agents[0]?.role||(fresh&&act.checks==='running'?'verifying':'');
 const rows=agentTimeline(i);
 // Some final feature reviews have a verdict without a separate outcome field.
 // Only the verified revision may resolve that ambiguity, never an earlier replay.
 if(verified&&replayIndex===null){
  const final=rows.findLast(r=>r.head===i.head&&r.role==='review'&&!r.session?.ticket);
  if(final?.session.verdict==='clean'&&final.session.outcome==null&&final.status==='Recorded'){
   final.status='Clean review';
   final.text='The independent reviewer returned a clean verdict for the verified revision.';
  }
 }
 const replay=replayIndex!==null;
 const index=replay?Math.min(replayIndex,rows.length-1):rows.length-1;
 applyRevisionStatus(rows,index,replay?null:i.head,active,verified,act);
 return {i,act,fresh,verified,agents,active,rows};
}

// The renderer uses North Star snapshots. Replays and the illustrative swarm stay in this tab.
function agentOrbit({a,esc,ic,modelTitles,when}){
 const roles={ship:'Builder',builder:'Builder',repair:'Repair',verifying:'Checks',sweep:'Sweeper',review:'Reviewer',ready:'QA'};
 const colors={ship:'#54e1cb',builder:'#54e1cb',repair:'#54e1cb',verifying:'#80bcff',sweep:'#ffc07d',review:'#c2a3ff',ready:'#91efb1'};
 const reduce=matchMedia('(prefers-reduced-motion: reduce)');
 const demo=[
  ['Build swarm','Three builders divide the work','Search, saving and deletion each get a separate builder and checkout.'],
  ['Review swarm','Reviewers take the handoff','Each reviewer checks one change against its acceptance criteria.'],
  ['Pair up','Findings return to their builders','The reviewer sends a reproduction to the builder who owns each change.'],
  ['Repair loop','Builders return the fixes','Reviewers rerun the failing cases on each new revision.'],
  ['Ship','All three pairs are clear','The changes join one release after final checks and approval. This demo ships no code.']
 ];
 const fmt=s=>{s=Math.max(0,Math.floor(Number(s)||0));return s>=60?Math.floor(s/60)+'m '+String(s%60).padStart(2,'0')+'s':s+'s'};
 const label=x=>modelTitles[x]?.replace(/^GPT-\S+ /,'')||x||'';
 const duration=4400;
 let chosen='',pinnedView='',mode='run',offset=0,started=0,playing=false,choice=null,selected='',data,raf,lastFrame=0,hover=-1,targets=[];
 function current(){
  const ex=mode==='demo',replay=mode==='replay';
  const t=offset+(playing?performance.now()-started:0);
  const step=Math.max(0,Math.floor(t/duration));
  const {i,act,fresh,verified,agents,active,rows}=agentSnapshot(data,replay?step:null);
  const issues=act.findings||[],blocks=issues.filter(x=>x.severity!=='polish').length;
  const choices=ex?demo:rows;
  const index=Math.max(0,Math.min(choices.length-1,step));
  const focus=replay?rows[index]:choice!==null?rows[choice]:null;
  const role=replay?focus?.role:active;
  const latest=rows.findLast(r=>r.head===i.head&&['ship','builder','repair'].includes(r.role));
  const headline=agents.length>1?agents.length+' agents working':role==='sweep'&&latest?.role==='repair'?'Rechecking fixes':
   role==='repair'?'Builder repairing':role==='review'?(agents[0]?.ticket?'Reviewing '+agents[0].ticket:'Independent review'):role==='verifying'?'Running checks':roles[role]+' working';
  const attempts=rows.filter(r=>['ship','builder','repair'].includes(r.role)).length;
  const cycle=Math.max(attempts,Number(act.cycle||0))+(active==='repair'||active==='builder'?1:0);
  const showFindings=!!issues.length&&(replay?focus?.role==='sweep'&&focus.head===act.findingsHead:
   selected||act.findingsCurrent||focus&&act.findingsHead&&focus.head===act.findingsHead);
  const phase=ex?demo[index][1]:replay?roles[role]+' · '+focus?.status:
   data.uncertain?'Waiting for confirmation':data.job?!fresh?'Connecting to runner':role?headline:'Preparing next step':
   verified?(approvedQA(data)?'Human QA approved':'Ready for human QA'):i.verified?'Refresh to confirm QA':i.active?'External run':cycleStop(i)?cycleTitle(i):humanHold(i)?humanHold(i)[0]:issues.length&&act.findingsCurrent?'Awaiting repair':act.reviewHeld?'Review needs changes':i.phase==='stopped'?'Run stopped':'Standing by';
  const lanes=subagentLanes(data,{agents,fresh},a?.data?.issues);
  const parentActive=active&&!agents[0]?.ticket;
  const crew=!!(lanes.length&&!ex&&!replay&&(pinnedView==='crew'||!pinnedView&&!parentActive&&!verified));
  const lane=lanes.find(l=>l.key===chosen)||lanes.find(l=>l.reviewer)||lanes.find(l=>l.active)||lanes.find(l=>l.blocked||l.needsFix)||lanes[0];
  return {i,act,agents,issues,blocks,rows,cycle,showFindings,ex,replay,choices,t,index,focus,role,phase,fresh,verified,crew,lanes,lane};
 }
 function tabs(x){
  return [...(x.lanes.length?[['crew','Sub-agents'],['run','Overview']]:[['run',data.job?'Live':'Run']]),['replay','Replay'],['demo','Simulation']].map(([id,title])=>
    '<button data-orbit="'+id+'" aria-pressed="'+((x.crew?'crew':mode)===id)+'" '+(id==='replay'&&!x.rows.length?'disabled':'')+'>'+title+'</button>').join('');
 }
 function details(x){
  const {i,ex,replay,rows,act,agents,index,issues,blocks,focus}=x;
  if(x.crew)return crewDetails(x.lane,esc,label,fmt);
  if(ex)return '<small class="orbitKicker">SIMULATION ONLY · '+(index+1)+' / 5</small><h3>'+demo[index][1]+'</h3><p>'+demo[index][2]+'</p><div class="orbitDemoRoles">'+['Search','Save','Delete'].map((r,n)=>'<div><span>B'+(n+1)+' · '+r+'</span><span>'+['Building','Checking','Fix requested','Retesting','Cleared'][index]+'</span><span>R'+(n+1)+'</span></div>').join('')+'</div>';
  let note=focus?(focus.head?focus.head.slice(0,8)+' · ':'')+focus.text:'';
  if(focus&&focus.model)note+=' '+label(focus.model)+' · '+focus.effort+'.';
  if(focus?.session&&sessionTokens(focus.session)!==null)note+=' '+sessionTokens(focus.session).toLocaleString('en-US')+' tokens.';
  const selectedIssue=issues.find(f=>f.id===selected);
  const liveRows=replay?'':agents.map(agent=>'<div class="orbitSession running"><b>'+esc((agent.ticket?agent.ticket+' · ':'')+roles[agent.role])+'</b><span>'+esc(label(agent.model))+' · '+esc(agent.effort)+'</span><time>Active</time></div>').join('');
  const showFindings=x.showFindings;
  const tool=!replay&&act.checks==='running'&&x.fresh?'<div class="orbitSession running"><b>Checks</b><span>Runner</span><time data-clock="'+esc(i.updated)+'"></time></div>':'';
  const visible=rows.slice(0,replay?index+1:rows.length);
  const list=visible.map((r,n)=>{
   const separator=r.head&&visible[n+1]?.head&&r.head!==visible[n+1].head?
    '<div class="orbitRevision">Earlier revision · '+esc(r.head.slice(0,8))+'</div>':'';
   return separator+'<button class="orbitSession'+(r.attention?' needsWork':'')+'" data-orbit-step="'+n+'" aria-pressed="'+(focus===r)+'"><b>'+esc(roles[r.role])+'</b><span>'+esc((r.session?.ticket?r.session.ticket+' · ':'')+r.status)+'</span><time>'+esc(r.seconds==null?'—':fmt(r.seconds))+'</time></button>';
  }).reverse().join('');
  const annotations=selectedIssue&&showFindings?'<p class="findingText"><b>'+esc(selectedIssue.id)+'</b> '+esc(selectedIssue.title)+'</p>':note?'<p>'+esc(note)+'</p>':'';
  return '<small class="orbitKicker">'+(replay?'REPLAY · '+esc(focus?.head?.slice(0,8)||'RECORDED'):x.fresh?'LIVE'+(x.cycle?' · CYCLE '+x.cycle:'')+' · '+esc(i.head.slice(0,8))+(act.escalated?' · ESCALATED':''):data.job?'WAITING FOR SIGNAL':'LAST RUN · '+esc(i.head.slice(0,8)))+'</small><h3>'+esc(x.phase)+'</h3>'+
   liveRows+tool+'<div class="orbitLedger">'+list+'</div>'+
   (showFindings&&issues.length?'<div class="orbitIssues"><small>'+(act.findingsCurrent?'':'Previous revision · ')+blocks+' blocking · '+(issues.length-blocks)+' polish</small><div>'+issues.map(v=>'<button data-finding="'+esc(v.id)+'" aria-pressed="'+(v.id===selected)+'" class="'+(v.severity==='polish'?'polish':'blocking')+'" title="'+esc(v.title)+'">'+esc(v.id)+'</button>').join('')+'</div></div>':'')+
   (annotations||(showFindings?'<p>Pick a finding to trace its handoff.</p>':''));
 }
 function transport(x){
  if(x.crew)return '<span class="orbitCaption">'+(x.fresh?'Live · '+esc(when(x.i.checked*1000)):data.job?'Worker update overdue · Last recorded activity':'Recorded activity · '+esc(when(x.i.checked*1000)))+'</span><span class="orbitCaption">Select an assignment to inspect its handoffs</span>';
  if(mode==='run')return '<span class="orbitCaption">'+(x.fresh?'Runner telemetry · '+esc(when(x.i.checked*1000)):data.job?'Waiting for current telemetry':'Recorded activity · '+esc(fmt(x.rows.reduce((s,r)=>s+(r.seconds||0),0)))+' model time')+'</span><button data-orbit="demo">'+ic('play')+'Play simulation</button>';
  return '<button data-orbit="toggle" aria-label="'+(playing?'Pause animation':'Play animation')+'">'+ic(playing?'pause':'play')+'</button><div class="orbitSteps">'+x.choices.map((s,n)=>'<button aria-pressed="'+(n===x.index)+'" data-orbit-step="'+n+'">'+esc(x.ex?s[0]:roles[s.role])+'</button>').join('')+'</div><button data-orbit="restart" aria-label="Restart animation">'+ic('refresh')+'</button>';
 }
 function render(){
  const box=document.getElementById('orbit');
  if(!box||!data)return;
  const x=current();
  const oldScroll=box.dataset.lane===(x.crew?x.lane.key:'')?box.querySelector('.orbitLedger')?.scrollTop||0:0;
  const map=box.querySelector('.crewMap');
  const focused=document.activeElement?.dataset?.crew;
  box.dataset.lane=x.crew?x.lane.key:'';
  box.dataset.crew=String(x.crew);
  if(map)map.innerHTML=x.crew?crewMap(x.lanes,x.lane.key,esc):'';
  if(focused)Array.from(box.querySelectorAll('[data-crew]')).find(n=>n.dataset.crew===focused)?.focus?.({preventScroll:true});
  box.querySelector('.orbitInfo').innerHTML=details(x);
  const ledger=box.querySelector('.orbitLedger');
  if(ledger&&mode==='run')ledger.scrollTop=oldScroll;
  box.querySelector('.orbitBar').innerHTML=transport(x);
  box.querySelector('.orbitTabs').innerHTML=tabs(x);
  box.querySelector('.orbitTag').textContent=x.ex?'Simulation · No models':x.replay?'Replay · Recorded sessions':x.fresh?'Live · '+x.agents.length+' active':data.job?'Connecting':x.i.active?'Worker occupied':x.verified?(approvedQA(data)?'QA approved':'Ready for QA'):x.i.paused?'Paused · 0 active':'Idle · 0 active';
  if(x.crew)box.querySelector('.orbitTag').textContent=x.fresh?'Live · '+x.agents.filter(v=>v.ticket).length+' active':data.job?'Last snapshot':'Recorded';
  box.dataset.mode=mode;
  box.dataset.frame=x.index;
  box.dataset.fresh=String(x.fresh);
  box.dataset.verified=String(x.verified);
  clock(box);
 }
 function clock(box){
  box.querySelectorAll('[data-clock]').forEach(n=>{n.textContent=fmt((Date.now()-Date.parse(n.dataset.clock))/1000)});
 }
 function action(k,n,id){
  if(id){selected=selected===id?'':id;choice=null}
  else if(n!==undefined){
   selected='';
   if(mode==='run')choice=choice===n?null:n;
   else{offset=n*duration+duration*.52;playing=false}
  }else if(k==='toggle'){
   if(playing)offset+=performance.now()-started;
   else{if(offset>=current().choices.length*duration-1)offset=0;started=performance.now()}
   playing=!playing;
  }else{
   if(k!=='restart'){
    pinnedView=k==='crew'?'crew':k==='run'?'run':'';
    mode=k==='crew'?'run':k;
   }
   choice=null;selected='';offset=0;playing=mode!=='run';started=performance.now();
  }
  render();
 }
 document.addEventListener('click',e=>{
  const b=e.target.closest('#orbit button');if(!b||b.disabled)return;
  const d=b.dataset;
  if(d.crew){
   chosen=d.crew;pinnedView='crew';render();
   const box=document.getElementById('orbit');
   if(box?.clientWidth&&box.clientWidth<=740)box.querySelector('.orbitInfo')?.scrollIntoView({block:'nearest'});
   return
  }
  action(d.orbit,d.orbitStep===undefined?undefined:Number(d.orbitStep),d.finding);
 });
 let observed;
 function attach(){
  observed?.disconnect();
  const box=document.getElementById('orbit');
  if(!box)return;
  render();
  const canvas=box.querySelector('canvas');
  const hit=e=>{const r=canvas.getBoundingClientRect();return targets.findIndex(p=>Math.hypot(p.x-(e.clientX-r.left),p.y-(e.clientY-r.top))<p.radius)};
  canvas.onpointermove=e=>{hover=hit(e);canvas.classList.toggle('pointing',hover>=0)};
  canvas.onpointerleave=()=>hover=-1;
  canvas.onclick=e=>{const p=targets[hit(e)];if(p)action('',p.n,p.id)};
  cancelAnimationFrame(raf);
  let lastClock=0,visible=true,lastStatic='';
  const observer=typeof IntersectionObserver==='function'?new IntersectionObserver(entries=>{
   visible=entries[0].isIntersecting;
  },{rootMargin:'120px'}):null;
  observed=observer;
  observer?.observe(box);
  function frame(now){
   if(!canvas.isConnected){observer?.disconnect();return}
   raf=requestAnimationFrame(frame);
   if(!visible||document.hidden)return;
   if(now-lastFrame<(playing?32:data.job||hover>=0?65:160))return;
   lastFrame=now;
   if(now-lastClock>1000){clock(box);lastClock=now}
   const x=current();
   if(playing&&x.t>=x.choices.length*duration){offset=x.choices.length*duration-1;playing=false;render()}
   else if(Number(box.dataset.frame)!==x.index||box.dataset.fresh!==String(x.fresh)||box.dataset.verified!==String(x.verified))render();
   if(!x.crew){
    // Completed/reduced-motion views only need another draw for an interaction or resize.
    const paused=!playing&&(reduce.matches||x.verified);
    const signature=paused?[canvas.clientWidth,canvas.clientHeight,hover,x.index,mode,selected,choice,devicePixelRatio].join(':'):'';
    if(!paused||signature!==lastStatic)draw(canvas,x,paused?0:now/1000);
    lastStatic=signature;
   }else lastStatic='';
  }
  raf=requestAnimationFrame(frame);
 }
 function panel(b){
  if(b.job&&b.job.run!==data?.job?.run||b.tracker?.run!==data?.tracker?.run){chosen='';pinnedView='';mode='run';playing=false;selected='';choice=null}
  data=b;
  requestAnimationFrame(attach);
  return '<section id="orbit" aria-label="Agent activity"><div class="orbitHead"><b>'+ic('loops')+'Agent activity</b><div class="orbitTabs"></div></div><div class="orbitBody"><div class="orbitSpace"><div class="crewMap"></div><span class="orbitTag"></span><canvas aria-label="Agent handoffs. Select a session or finding in the adjacent list for details."></canvas></div><div class="orbitInfo"></div></div><div class="orbitBar"></div></section>';
 }

 function draw(canvas,x,t){
  const w=canvas.clientWidth,h=canvas.clientHeight;if(!w||!h)return;
  const dpr=Math.min(2,devicePixelRatio||1),small=w<510;
  if(canvas.width!==Math.round(w*dpr)||canvas.height!==Math.round(h*dpr)){canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr)}
  const c=canvas.getContext('2d');c.setTransform(dpr,0,0,dpr,0,0);
  const {sin,cos,PI}=Math,TAU=PI*2,cx=w*.5,cy=h*.52,scale=Math.min(1,w/545),r=42*scale;
  targets=[];
  const dot=(px,py,radius,color)=>{c.fillStyle=color;c.beginPath();c.arc(px,py,radius,0,TAU);c.fill()};
  const ring=(px,py,rx,ry,color,tilt=0,width=1)=>{c.strokeStyle=color;c.lineWidth=width;c.beginPath();c.ellipse(px,py,rx,ry,tilt,0,TAU);c.stroke()};
  const rect=(px,py,width,height,rad,color)=>{c.fillStyle=color;c.beginPath();c.roundRect(px,py,width,height,rad);c.fill()};
  const text=(s,px,py,color,size=12,weight=600)=>{c.font=weight+' '+size+'px "Segoe UI",system-ui,sans-serif';c.textAlign='center';c.textBaseline='middle';c.fillStyle=color;c.fillText(s,px,py)};
  const glow=(px,py,radius,color)=>{const g=c.createRadialGradient(px,py,0,px,py,radius);g.addColorStop(0,color);g.addColorStop(1,'transparent');dot(px,py,radius,g)};
  const g=c.createLinearGradient(0,0,w,h);g.addColorStop(0,'#0d162d');g.addColorStop(.6,'#181a39');g.addColorStop(1,'#0a1629');c.fillStyle=g;c.fillRect(0,0,w,h);
  glow(cx,cy,Math.max(w*.4,180),'#51438877');
  let seed=4321;const rnd=()=>((seed=seed*16807%2147483647)/2147483647);
  for(let k=0;k<w*.43;k++){
   const px=rnd()*w,py=rnd()*h;
   c.globalAlpha=.35+.18*sin(t*.9+k);dot(px,py,rnd()*.97+.18,'#c4deff');
   if(k%31===0){rect(px-.5,py-3,1,6,0,'#a2c9ff');rect(px-3,py-.5,6,1,0,'#a2c9ff')}
  }
  c.globalAlpha=1;
  for(let k=0;k<4;k++)ring(cx,cy,w*(.22+k*.11),h*(.18+k*.078),'#999dde21',-.19);
  for(let sign of [-1,1])for(let k=-2;k<=2;k++)rect(cx+sign*(w*.5-15),cy+k*9,k?3:8,1,0,'#7897bc55');
  const progress=Math.min(1,(x.t/duration)%1),motion=x.ex||x.replay?x.t*.001:t;
  function planet(px,py,rad){
   c.save();c.translate(px,py);c.rotate(-.28);
   glow(0,0,rad*2.4,'#f683535c');
   ring(0,0,rad*1.66,rad*.37,'#d5987c99',0,1.6);
   const sun=c.createRadialGradient(-rad*.5,-rad*.7,0,0,0,rad*1.25);
   sun.addColorStop(0,'#ffe3a4');sun.addColorStop(.32,'#fb9b59');sun.addColorStop(.61,'#de6749');sun.addColorStop(.85,'#80354a');sun.addColorStop(1,'#341e45');
   dot(0,0,rad,sun);c.save();c.clip();
   for(let k=0;k<13;k++){
    const y=-rad+rad*k*.17;
    c.beginPath();c.moveTo(-rad,y);c.bezierCurveTo(-rad*.22,y+rad*.22,rad*.26,y-rad*.19,rad,y+rad*.05);
    c.lineWidth=rad*(k%3?.046:.108);c.strokeStyle=k%2?'#8733433b':'#ffdd913b';c.stroke();
   }
   for(let k=0;k<15;k++)dot((rnd()-.5)*rad*1.66,(rnd()-.5)*rad*1.78,rad*rnd()*.1,'#59244224');
   c.restore();c.strokeStyle='#ffc68f';c.lineWidth=2;c.beginPath();c.ellipse(0,0,rad*1.66,rad*.37,0,0,PI);c.stroke();
   ring(0,0,rad,rad,'#ffd49966');
   c.restore();
  }
  function route(a,b,color,active,bend=0){
   const mx=(a[0]+b[0])/2,my=(a[1]+b[1])/2+bend;
   c.beginPath();c.moveTo(...a);c.quadraticCurveTo(mx,my,...b);
   c.strokeStyle=color+(active?'aa':'48');c.lineWidth=active?1.65:1;c.setLineDash(active?[]:[4,5]);c.stroke();c.setLineDash([]);
   if(active)for(let k=0;k<3;k++){
    const p=(motion*.4+k/3)%1,q=1-p,px=a[0]*q*q+2*mx*p*q+b[0]*p*p,py=a[1]*q*q+2*my*p*q+b[1]*p*p;
    glow(px,py,9,color+'a0');dot(px,py,2.2,color);dot(px,py,1.1,'#fff');
   }
  }
  function robot(px,py,color,active,review,dim=false,size=1){
   c.save();c.translate(px,py+(active?sin(motion*2+py)*2:0));c.scale(size,size);
   if(dim)c.globalAlpha=.55;
   if(active){glow(0,0,48,color+'55');ring(0,0,23+3*sin(motion*2),23+3*sin(motion*2),color+'99')}
   ring(0,0,22,22,color+'42');dot(0,0,19,'#131a30');
   rect(-1,-14,2,7,1,color);dot(0,-14,2.2,color);rect(-16,-5,32,10,4,color);
   rect(-13,-10,26,21,review?11:7,color);rect(-10,-6,20,13,6,'#101b32');
   if(review){ring(0,0,5,5,color,0,1.3);dot(0,0,2.5,'#fff')}
   else for(const dir of [-1,1])rect(dir*4-1.5,-3,3,6,1.5,'#f5ffff');
   rect(-5,12,10,2,1,color);c.restore();
  }
  function rocket(p){
   c.save();c.translate(cx,cy+30-p*100);c.rotate(.4);glow(0,20,32,'#ff905cbb');
   for(let n=0;n<12;n++)dot(sin(n*9)*3,21+n*2.7+3*sin(motion*10+n),5-n*.3,n%2?'#ffc67b':'#ff8254');
   c.fillStyle='#fb8861';c.beginPath();c.moveTo(-17,17);c.lineTo(0,-9);c.lineTo(17,17);c.closePath();c.fill();
   c.fillStyle='#edf8ff';c.beginPath();c.moveTo(0,-28);c.quadraticCurveTo(16,-11,8,16);c.lineTo(-8,16);c.quadraticCurveTo(-16,-11,0,-28);c.fill();
   dot(0,-4,6,'#32477b');dot(0,-4,4,'#60e1d1');c.restore()
  }
  if(x.ex){
   const m=x.index,lerp=Math.min(1,progress*2),pull=m===2?lerp:m===3?1-lerp:m===4?lerp*.83:0;
   const cy0=cy+6;
   for(let j=0;j<3;j++){
    const py=cy0+(j-1)*h*.277,dx=w*(.31-.19*pull);
    const a=[cx-dx,py],b=[cx+dx,py],color=colors.ship,rc=colors.review;
    const join=[cx,py];
    if(m===4){route(a,[cx,cy],color,true,-24);route(b,[cx,cy],rc,true,24)}
    else{
     route(m===2?join:a,m===2?a:join,color,true,-15);
     route(m===2?b:join,m===2?join:b,rc,m>=1,15);
     rect(cx-30,py-12,60,24,8,'#2a3553');text(m===2?'Fix '+(j+1):m===3?'Retest':['Search','Save','Delete'][j],cx,py,m===2?'#ffb47c':'#f0f4ff',11);
    }
    robot(...a,color,m!==1,false,false,small?.78:.95);robot(...b,rc,m>0,true,m===0,small?.78:.95);
    text('B'+(j+1),a[0]-(small?29:37),py,color,11);text('R'+(j+1),b[0]+(small?29:37),py,rc,11);
   }
   if(m===4)rocket(progress);
   return;
  }
  const dist=Math.min(w*.33,255),left=cx-dist,right=cx+dist,up=h*.265,down=h*.7;
  const nodes=[[left,up,'ship'],[right,up,'verifying'],[right,down,'sweep'],[left,down,'review']];
  const match=(a,b)=>a===b||(['builder','repair'].includes(a)&&b==='ship');
  const currentRole=x.role;
  const waiting=x.issues.length>0&&x.act.findingsCurrent&&!data.job&&!x.replay;
  for(let n=0;n<4;n++){
   const [px,py,role]=nodes[n],next=nodes[(n+1)%4];
   const running=match(currentRole,role)||!x.replay&&x.agents.some(v=>match(v.role,role));
   route([px,py],[next[0],next[1]],colors[role],running,n===0?-54:n===2?54:0);
   if(running)route([px,py],[cx,cy],colors[role],true,n%2?24:-24);
  }
  if(!x.replay&&(waiting||x.act.repair||x.act.reviewHeld)){
   const reviewer=x.act.reviewHeld;
   route([reviewer?left:right,down],[left,up],reviewer?colors.review:colors.sweep,x.act.repair&&x.fresh,-18);
  }
  planet(cx,cy,r);
  if(x.verified&&!x.replay){
   rect(cx-40,cy-13,80,26,10,'#132d32');
   text(approvedQA(data)?'Approved':'Human QA',cx,cy,colors.ready,12);
  }
  if(x.showFindings&&x.act.findingsHead===(x.replay?x.focus?.head:x.i.head)){
   const issues=x.issues.slice(0,12);
   for(let n=0;n<issues.length;n++){
    const f=issues[n],angle=TAU*n/issues.length-PI*.5;
    const px=cx+cos(angle)*Math.min(w*.19,94),py=cy+sin(angle)*Math.min(h*.282,93);
    const col=f.severity==='polish'?'#c5afff':'#ffab7a',chosen=selected===f.id||hover===targets.length;
    if(chosen){route([right,down],[px,py],col,true,19);route([px,py],[left,up],col,true,-14)}
    targets.push({x:px,y:py,radius:18,id:f.id});
    glow(px,py,22,col+'44');rect(px-16,py-10,32,20,8,chosen?col:'#22243d');text(f.id.slice(0,4),px,py,chosen?'#12192a':col,10,700);
   }
  }
  nodes.forEach(([px,py,role],n)=>{
   const revision=x.replay?x.focus?.head:x.i.head;
   const active=x.replay?match(currentRole,role):x.agents.some(v=>match(v.role,role))||match(currentRole,role),idx=x.rows.findLastIndex((v,k)=>match(v.role,role)&&v.head===revision&&(!x.replay||k<=x.index)),row=x.rows[idx];
   const col=colors[role],used=!!row||active,focus=match(x.focus?.role,role);
   const agent=x.agents.find(v=>match(v.role,role));
   if(row){
    if(hover===targets.length||focus)ring(px,py,27,27,col,0,1.5);
    targets.push({x:px,y:py,radius:33,n:idx});
   }
   if(role==='verifying'){
    dot(px,py,22,'#192b4e');ring(px,py,21,21,col+'88');
    for(let j=0;j<3;j++){rect(px-10,py-8+j*7,4,3,1,col);rect(px-3,py-8+j*7, j===1?13:10,3,1,col)}
   }else robot(px,py,col,active,n>=2,!used,small?.88:1);
   const title=roles[active?(x.replay?currentRole:agent?.role||currentRole):row?.role||role];
   const detail=active?(x.replay?'Replay':label(agent?.model)||'Running'):!row?'Waiting':({ 'Changes needed':'Needs fixes','Changes requested':'Needs fixes','Reported pass':'Reported','Awaiting review':'Review next','Fix submitted':'Submitted','Checks passed':'Checked' }[row.status]||row.status);
   rect(px-42,py+26,84,36,8,'#121b34ed');
   text(title,px,py+36,used?'#f2f6ff':'#a6b2cc',small?11:12);
   text(detail,px,py+52,used?col:'#98a7bf',10,500);
  });
 }
 return panel;
}

function cycleStop(i){
 return i.phase==='stopped'&&['cycle-limit','round-limit'].includes(i.reason)&&!i.active;
}
function cycleTitle(i){
 return i.cycleLimit==='continuous'?'Ready to resume repairs':i.reason==='round-limit'?'Verification round limit reached':'Build cycle limit reached';
}
function humanHold(i){
 if(i.phase!=='stopped'||i.active)return null;
 return ({
  stalled:['Repair needs investigation','The builder could not make progress. Inspect the last change and its failing case before retrying. A parked repair needs a different fix.'],
  'review-browser':['Browser evidence missing','The reviewer could not launch Chromium. Run both the original browser checks and the new regression tests in the worker verification step before review.'],
  'review-held':['Independent review blocked','The reviewer could not approve the change. Check the review evidence before retrying.'],
  'search-focus':['Decision needed','After a failed replacement search, should focus stay in Search titles or move to Retry? The approved mock keeps focus in Search titles. Retry must stay keyboard accessible.'],
  'owner-decision':['Decision needed','The worker requested an owner decision. Inspect the current revision and provide guidance.'],
  requirements:['Decision needed','The sweep found conflicting requirements. Resolve the conflict before another repair.'],
  'prevention-check':['Check the reproduction','A regression check is missing or could not reproduce the original defect. Inspect the test and its expected result.'],
  approval:['Approval required','The last approval changed or expired. Review the current revision before restarting.']
 })[i.reason]||null;
}
function cycleSummary(i){
 const count=Number.isInteger(i.builds)&&i.builds>0?i.builds+' build cycle'+(i.builds===1?'':'s'):'the build cycle limit';
 if(i.cycleLimit==='continuous')return 'The previous run stopped after '+count+'. Approve once to resume. Repairs and verification repeat automatically within this approval.';
 return 'This run stopped after '+count+'. Session allowance is separate. Review the remaining findings before approving another run.';
}

// Verification is scoped to one revision. A previous pass never fills in a missing gate.
function verificationEvidence(build,report){
 const stage=(state,label,detail)=>({state,label,detail});
 const wait=detail=>stage('wait','Waiting',detail);
 const gates=[
  wait('The runner must execute the project checks on this revision. A working test environment alone proves nothing about the change.'),
  wait('Exercise the app and try to break the user flow. A passing test suite can still miss a real defect.'),
  wait('A separate reviewer must examine the same revision. A code change requires fresh review.'),
  wait('A person inspects the evidence before deciding whether to accept the change. North Star does not merge this build.')
 ];
 const plan={gates,caption:'How verification works',title:'No run evidence yet',loop:'Builder',source:1,example:true,findings:[]};
 if(!build?.info?.head){
  if(!report)return plan;
  const ok=report.continuous_import_verified===true;
  const done=report.M002.state==='done';
  const recovered=report.M001.state==='done';
  const exact=report.G4.state==='done';
  plan.caption='Saved QA report · '+String(report.head||'').slice(0,8);
  plan.title=ok?'End-to-end import verified':'Full PDF import still needs testing';
  plan.saved=true;
  plan.labels=['Recovery','Stages','Full import','Accuracy'];
  plan.gates=[
   stage(recovered?'pass':'warn',recovered?'Passed':'Open',report.M001.controls_passed+' control checks and '+report.M001.interruptions_passed+' interruptions passed.'),
   stage(done?'pass':'warn',done?'Checked':'Open',report.verified+' files were checked in stages with human help.'),
   stage(ok?'pass':'warn',ok?'Passed':'Open',ok?'The saved report confirms a continuous run.':'Passing individual stages does not establish that an uninterrupted import works.'),
   stage(exact?'pass':'warn',exact?'Passed':'Open',report.G4.exact_files+' exact matches from '+report.G4.checked+' files. '+report.G4.local_fallback+' used a fallback.')
  ];
  return plan;
 }
 const {i,act,active,rows,verified,fresh}=agentSnapshot(build);
 const lost=!verified&&(build.uncertain||build.notice||build.job&&!fresh||i.active&&!build.job||Date.now()/1000-i.checked>120);
 const here=rows.filter(r=>r.head===i.head);
 const sweep=here.findLast(r=>r.role==='sweep');
 const review=here.findLast(r=>r.role==='review'&&!r.session?.ticket);
 const ticketReview=active==='review'&&act.agents?.[0]?.ticket;
 const checks=here.findLast(r=>r.role==='verifying');
 const findings=act.findingsCurrent&&act.findingsHead===i.head?act.findings||[]:[];
 const issues=findings.length||sweep?.session.bugs||0;
 const changes=act.reviewHeld||review?.session.verdict==='changes';
 const pass=(label,detail)=>stage('pass',label,detail);
 const warn=(label,detail)=>stage('warn',label,detail);
 const running=detail=>stage('active','Running',detail);
 if(active==='verifying')gates[0]=running('The runner is executing checks. Results will apply only to this revision.');
 else if(act.checks==='passed')gates[0]=pass('Passed','The runner recorded passing checks for this revision. North Star does not have individual command logs in this view.');
 else if(checks)gates[0]=stage(checks.status==='Reported pass'?'reported':'warn',checks.status,checks.text);
 if(act.checks==='failed'&&act.failedCheck?.label){
  const f=act.failedCheck;
  gates[0].detail='Failed check · '+f.label+(Number.isInteger(f.expected)&&Number.isInteger(f.actual)?' (expected exit '+f.expected+', received '+f.actual+')':'');
 }
 if(active==='sweep')gates[1]=running('The sweeper is checking the app. Earlier findings stay on their original revision until retested.');
 else if(issues)gates[1]=warn(issues+(issues===1?' finding':' findings'),'The sweeper flagged issues on this revision. Open a finding in Agent activity for its title. A new revision needs another sweep.');
 else if(sweep)gates[1]=sweep.status==='Clean sweep'?pass('Clean',sweep.text):warn(sweep.status,sweep.text);
 if(ticketReview)gates[2]=stage('wait','Waiting','Reviewing '+ticketReview+' now. Feature review follows integration checks and the sweep.');
 else if(active==='review')gates[2]=running('The independent reviewer is examining this revision. No verdict has arrived yet.');
 else if(changes)gates[2]=warn('Changes','The reviewer requested a repair. The next revision must be checked again.');
 else if(review)gates[2]=review.status==='Clean review'?pass('Clean',review.text):warn(review.status,review.text);
 const accepted=approvedQA(build);
 if(accepted)gates[3]=pass('Approved','Human QA was approved locally on '+new Date(build.qa.at*1000).toLocaleString()+'. No merge or deployment was performed.');
 else if(verified)gates[3]=stage('ready','Ready','The final worker receipt matches this revision. Human acceptance is still pending.');
 const blocked=gates.slice(0,3).some(g=>g.state==='warn');
 const source=changes?2:issues?1:gates[0].state==='warn'?0:2;
 const working=active==='repair'||active==='builder';
 const revision=i.revisions?.find(r=>r.head===i.head);
 const turn=revision?.attempt?'Revision '+revision.attempt+' · ':'';
 const limited=!verified&&!build.job&&cycleStop(i);
 const hold=!verified&&!build.job&&humanHold(i);
 const loop=limited?(i.cycleLimit==='continuous'?'Resume repairs':'Cycle limit reached'):hold?'Needs attention':lost?'Last snapshot':verified?'Ready for QA':active==='repair'?'Builder repairing':active==='builder'?'Builder working':
  active==='verifying'?'Rechecking':active==='sweep'?(act.checks==='failed'?'Investigating failure':'Sweeping'):
  active==='review'?'Reviewing':blocked?'Needs repair':'Awaiting results';
 const title=limited?(i.cycleLimit==='continuous'?cycleTitle(i):'Stopped at the build cycle limit'):hold?hold[0]:lost?'Confirm runner status':accepted?'Human QA approved':verified?'Build complete':active==='repair'?'Fixes in progress':
  active==='builder'?'Building the change':active==='verifying'?'Running checks':active==='sweep'?'Testing the app':
  ticketReview?'Reviewing '+ticketReview:active==='review'?'Independent review in progress':changes?'Review requested changes':issues?'App sweep found issues':
  blocked?'Verification on hold':i.phase==='stopped'?'Run stopped':build.job?'Waiting for the next result':'Awaiting verification';
 return {gates,source,loop:turn+loop,working,blocked,title,findings,example:false,verified,lost,active,
  caption:(verified?(revision?.attempt?'Revision '+revision.attempt:'Verified revision'):lost?'Last snapshot':fresh?'Live': 'Recorded')+' · '+i.head.slice(0,8),
  detail:limited?cycleSummary(i):hold?hold[1]:lost?'Refresh the worker before relying on this snapshot.':verified?'A matching receipt is available for human review.':
   working?'The builder can change the code. Checks and review must run on the resulting revision.':
   active==='sweep'&&act.checks==='failed'?'A runner check failed. The sweep is investigating this revision before another repair.':
   blocked?'Resolve the failure and rerun checks before asking for review.':'A failure sends work back to the builder. The new revision needs fresh evidence.'};
}

// Label only causes present in the current runner inventory. Unfamiliar causes keep their own wording.
const regressionLabels=new Map([
 ['collapsed-query-whitespace','The no-results message drops spaces from the search query'],
 ['collapsed-title-whitespace','Extra spaces disappear from note titles'],
 ['delete-label-collision','Delete buttons for different notes have the same accessible name'],
 ['dialog-description-folds-whitespace','A screen reader announces differently spaced titles the same way before deletion'],
 ['lost-retry-coverage','Changes to Retry go untested'],
 ['notice-insertion-shifts-results','A save notification pushes search results down'],
 ['result-height-displaces-notice','Refreshing results moves the Show all button offscreen'],
 ['trim-only-blank-validation','A title made of invisible characters saves as a blank note'],
 ['warning-resizes-centered-dialog','An error message moves the dialog and its Retry button']
]);
function regressionRow(item,esc){
 const name=regressionLabels.get(item.cause)||item.cause.replaceAll('-',' ');
 const layer=new Map([['architecture','Architecture'],['type','Type check'],['lint','Lint'],['test','Test'],['runtime','Runtime']]).get(item.layer)||'Check';
 const label=item.missing?item.missing+(item.missing===1?' case needs a check':' cases need checks'):
  !item.layer?'Observed only':(item.added?'New · ':'')+layer+(item.cases>1?' · '+item.cases+' cases':'');
 return '<li><span title="'+esc(item.cause)+'">'+esc(name)+'</span><b class="'+
  (item.missing?'missing':item.added&&item.layer?'added':'')+'">'+esc(label)+'</b></li>';
}

// Revision evidence can regress. Repository permissions stay independent of these indicators.
function liveProof(build,v,level,esc){
 const i=build.info,head=i.head,short=head.slice(0,8);
 const row=i.revisions?.find(r=>r.head===head);
 const changes=row?.protectedChanges;
 const initial=!Array.isArray(changes)?['wait','No comparison']:changes.length?['warn','Criteria changed']:['pass','Unchanged'];
 const steps=[['Acceptance files',...initial],...v.gates.slice(0,3).map((g,n)=>[['Runner checks','App sweep','Independent review'][n],g.state,g.label])];
 const passes=steps.filter(s=>s[1]==='pass').length;
 const failed=steps.find(s=>s[1]==='warn');
 const checking=steps.find(s=>s[1]==='active');
 const phase=failed?failed[2]==='Failed'?'Checks failed':failed[2]:checking?['','Testing','Sweeping','Reviewing'][steps.indexOf(checking)]:
  v.working?'Building':approvedQA(build)?'QA approved':v.verified?'QA ready':passes===4?'Receipt pending':'Pending';
 const trustLabel=passes+'/4 · '+(v.lost?'Last snapshot':phase);
 const next=v.lost?'Worker update overdue. Showing the last recorded revision.':
  failed?failed[0]+' need attention before this revision can be accepted.':
  approvedQA(build)?'Human QA is approved for this revision.':v.verified?'A verified receipt is available. Human acceptance is pending.':
  checking?checking[0]+' in progress. A new commit needs its own evidence.':
  v.working?'The builder is editing the app. The next commit starts a new comparison.':
  'A matching final receipt is required before human QA.';
 const trustBody='<h3>Evidence for '+esc(short)+'</h3><p>'+esc(next)+'</p>'+
  '<ol class="proofLadder measured">'+steps.map(([name,state,label],n)=>'<li class="'+state+'"><i>'+(n+1)+'</i><b>'+name+'</b><span>'+esc(label)+'</span></li>').join('')+'</ol>'+
  '<p>Repository trust · '+level+'. Evidence applies to this revision only. Only the owner can raise permissions.</p>';
 const p=i.prevention?.head===head?i.prevention:null;
 const items=(p?.items||[]).slice().sort((a,b)=>b.missing-a.missing||Number(b.added)-Number(a.added)||b.observed-a.observed);
 const rules=items.filter(x=>x.layer),added=rules.filter(x=>x.added).length;
 const missing=items.reduce((sum,x)=>sum+x.missing,0);
 const cases=rules.reduce((sum,x)=>sum+x.cases,0);
 const state=v.gates[0].state;
 const summary=!p?'No data for this revision':!items.length?'No checks recorded':
  rules.length+(rules.length===1?' check':' checks')+(missing?' · '+missing+' missing':added?' · '+added+' new':cases?' · '+cases+(cases===1?' case':' cases'):'');
 const layers=[['Architecture',['architecture']],['Types & lint',['type','lint']],['Tests',['test']],['Runtime',['runtime']]];
 const counts=layers.map(([,keys])=>rules.filter(x=>keys.includes(x.layer)).length);
 const result=v.lost?'Last saved snapshot.':state==='warn'?(i.activity?.failedCheck?.label?v.gates[0].detail:'The suite did not pass. Individual rule results are unavailable.'):
  state==='pass'?'Runner checks passed for this revision.':state==='active'?'The runner is checking this revision.':'Waiting for runner checks on this revision.';
 const preventBody=!p?'<h3>Regression results unavailable</h3><p>The runner hasn’t reported regression checks for revision '+esc(short)+'.</p>':
  !items.length?'<h3>No checks recorded</h3><p>The runner listed no regression checks for revision '+esc(short)+'.</p>':
  '<h3>Past bugs and regression checks</h3><p>Revision '+esc(short)+' · '+esc(result)+'</p>'+
  (missing?'<p class="gold">'+missing+(missing===1?' case still needs a check.':' cases still need checks.')+'</p>':'')+
  '<ul class="ruleLedger" tabindex="0" aria-label="Regression coverage by issue" data-head="'+esc(head)+'">'+items.map(item=>regressionRow(item,esc)).join('')+'</ul>'+
  '<details class="regressionLayers"><summary>How the checks work</summary>'+
  '<p>'+esc(p.first?'Each confirmed bug needs a check.':'Repeated bugs need a check.')+' The labels show which safeguards exist. The result above covers the whole suite.</p>'+
  '<div class="proofPyramid measured">'+layers.map(([label],n)=>'<span class="'+(counts[n]?'present':'')+'">'+esc(label)+' · '+counts[n]+'</span>').join('')+'</div></details>';
 return {trustLabel,trustBody,summary,preventBody,steps:steps.map(s=>s[1]),counts};
}

// Adapted from the four gates and two feedback loops in the verification proposal, p. 16.
function repairList(findings,esc){
 const blocking=f=>['blocking','critical','major'].includes(f.severity);
 return '<ul class="repairList">'+[...findings].sort((a,b)=>Number(blocking(b))-Number(blocking(a))).map(f=>
  '<li><b class="'+(blocking(f)?'blocking':'')+'">'+esc(f.id)+' · '+esc(f.severity)+'</b><span>'+esc(f.title)+'</span></li>').join('')+'</ul>';
}
function verificationPanel({build,report,trust,esc,ic,selected,canSteer,hasNote,repairAction}){
 const v=verificationEvidence(build,report);
 const held=!v.example&&v.findings.length>0&&build.info.phase==='stopped'&&build.info.paused&&
  !build.info.active&&!build.job&&!build.uncertain&&!build.info.dirty&&!build.info.verified;
 if(held&&!selected)selected='builder';
 const labels=v.labels||['Checks','App review','Peer review','Human QA'];
 const icons=['doc','preview','review','user'];
 const control=(id,inner,cls,extra='')=>'<button class="'+cls+'" data-proof-view="'+id+'" aria-expanded="'+(selected===id)+'" aria-controls="proofDetail" '+extra+'>'+inner+'</button>';
 const stages=v.gates.map((g,n)=>control(String(n),
  '<i>'+ic(g.state==='pass'?'check':g.state==='warn'?'hold':icons[n])+'</i><b>'+labels[n]+'</b><span>'+esc(v.example&&!v.saved?'Stage '+(n+1):g.label)+'</span>',
  'proofStage '+g.state)).join('');
 const from=[12.5,37.5,62.5,87.5][v.source];
 const arrow=v.source===0?'M10 0 V20 Q10 48 15 48 H50 M50 48 H21 Q15 48 15 20 V0':
  'M'+from+' 0 V20 Q'+from+' 48 '+(from-6)+' 48 H18 Q12.5 48 12.5 20 V0';
 const route=v.saved||v.verified?'':'<div class="proofReturn '+(v.working?'flow':v.blocked?'blocked':'')+'">'+
  '<svg viewBox="0 0 100 60" preserveAspectRatio="none" aria-hidden="true"><path vector-effect="non-scaling-stroke" d="'+arrow+'"/></svg>'+
  '<span class="proofArrow">↑</span>'+control('builder',ic('loops')+esc(v.loop),'proofBuilder')+'</div>';
 const level=trust==='proven'?'Proven':trust==='new'?'New':'Unrated';
 const live=v.example?null:liveProof(build,v,level,esc);
 const sketch=(cls,title,detail,bars)=>'<div class="trustSketch"><div class="'+cls+'" aria-hidden="true">'+
  [0,1,2,3].map(n=>'<i class="'+(bars?.[n]||'')+'"></i>').join('')+'</div><div><b>'+title+'</b><small>'+esc(detail)+'</small></div></div>';
 const ladder=sketch('stepArt','Verification progress',live?.trustLabel||(v.saved?'Saved QA · '+v.gates.filter(g=>g.state==='pass').length+'/4':'Guide · '+level),live?.steps);
 const pyramid=sketch('pyramidArt','Regression protection',live?.summary||(v.saved?'No checks listed':'How it works'),live?.counts.map(n=>n?'present':'wait'));
 let body='';
 if(selected==='trust'&&live)body=live.trustBody;
 else if(selected==='prevent'&&live)body=live.preventBody;
 else if(selected==='trust'){
  const levels=[['Observe','Inspect each change and its evidence.'],['Delegate','Let the builder work and a separate reviewer challenge it.'],['Sample','Audit lower-risk work after a track record of verified changes.'],['Automate','Only allow merges under an explicit repository policy.']];
  body='<h3>What each check proves</h3><ol class="proofLadder">'+levels.map(([name,desc],n)=>'<li><i>'+(n+1)+'</i><div><b>'+name+'</b><span>'+desc+'</span></div></li>').join('')+'</ol>'+
   '<p><b>'+level+' repository.</b> '+(level==='Proven'?'Sensitive changes still require a person.':level==='New'?'A repository owner must audit the work before raising trust.':'North Star has no recorded trust level here.')+
   (canSteer?' Notes can only edit and commit locally.':'')+' This illustration grants no permissions.</p>';
 }else if(selected==='prevent'&&v.saved){
  const {controls_passed:controls,interruptions_passed:interruptions}=report.M001;
  const totals=[Number.isInteger(controls)?controls+' control checks':'',Number.isInteger(interruptions)?interruptions+' interruption tests':''].filter(Boolean);
  body='<h3>No regression checks listed</h3><p>This saved QA report doesn’t list automated checks for past bugs.</p>'+
   (totals.length?'<p>Recovery results · '+esc(totals.join(' and '))+' passed.</p>':'');
 }else if(selected==='prevent'){
  body='<h3>How regression checks prevent repeat bugs</h3>'+
   '<div class="correctFlow"><b>Reproduce</b>'+ic('right')+'<b>Fix the cause</b>'+ic('right')+'<b>Retest</b></div>'+
   '<p>When the same failure recurs, choose the strongest safeguard that fits. Show that it catches the old bug and passes on the fix.</p>'+
   '<div class="proofPyramid"><span>Architecture</span><span>Types &amp; lint</span><span>Tests</span><span>Docs</span></div>'+
   '<p><b>Example</b> · If deleting one note removes two with the same title, use a unique ID and keep a test with duplicate titles. Repeated sweep counts alone cannot prove a recurring bug.</p>';
 }else if(v.verified&&selected==='result'){
  const result=build.info.history[0];
  body='<h3>Verified build results</h3><p>'+(approvedQA(build)?esc(v.gates[3].detail):'This revision is ready for human QA. Human acceptance and release are separate steps.')+'</p>'+
   '<p>Run <code>'+esc(result.run)+'</code></p><p>Revision <code>'+esc(result.head)+'</code></p>'+
   '<p>Verification digest <code>'+esc(result.proof)+'</code></p>';
 }else if(held&&selected==='builder'){
  const i=build.info;
  body='<div class="between"><h3>Issues to fix</h3><small>'+esc(i.head.slice(0,8))+'</small></div>'+
   repairList(v.findings,esc)+'<p>'+esc(humanHold(i)||cycleStop(i)?v.detail:'The builder will pick up these findings, add missing regression checks and rerun verification. Independent review follows a clean sweep.')+'</p>'+
   (repairAction?'<div class="repairNext">'+repairAction(build)+'<span>'+(i.cycleLimit==='continuous'?'One approval covers routine repairs.':'Requires your approval before launch.')+'</span></div>':'');
 }else if(selected==='builder'&&!v.saved&&!v.verified){
  body='<h3>Fixes and repeat checks</h3><p>'+esc(v.detail||'When a check fails, reproduce the failure, fix its cause and verify the new revision.')+'</p>';
 }else if(/^[0-3]$/.test(selected)){
  const g=v.gates[Number(selected)];
  body='<h3>'+labels[Number(selected)]+' · '+esc(v.example&&!v.saved?'Example':g.label)+'</h3><p>'+esc(g.detail)+'</p>';
  if(selected==='1'&&v.findings.length)body+=repairList(v.findings,esc)+(held&&repairAction?'<div class="repairNext">'+repairAction(build)+'</div>':'');
  if(selected==='3'&&v.verified)body+='<p>Select View proof for the revision and verification digest.</p>';
 }
 if(selected==='trust'||(selected==='prevent'&&v.example&&!v.saved))body+='<small>Concepts adapted from <a href="https://www.youtube.com/watch?v=kGXnNfmvhv4" target="_blank" rel="noopener noreferrer">Lauren Tan’s masterclass</a> and the engine proposal, pp. 16 and 22–24.</small>';
 const merge=v.verified&&approvedQA(build)?'<div class="qaMerge"><strong>Merge feature branch manually</strong>'+
  '<span>'+esc(build.tracker?.branch||'Feature branch unavailable')+' → Target branch not configured</span>'+
  '<small>Confirm the destination in your repository. North Star has not pushed or merged this build.</small></div>':'';
 const actions=v.verified?'<div class="qaActions">'+
  (build.previewAvailable?'<button id="local" class="qaRun">'+ic('play')+'Run locally</button>':'<button id="local" class="qaRun">Open unverified preview</button>')+
  (approvedQA(build)?'<span class="qaSigned">'+ic('check')+esc((build.qa.reviewer?build.qa.reviewer+' · ':'')+new Date(build.qa.at*1000).toLocaleString())+'</span>':
   '<button id="approveQA" class="qaAccept" '+(build.operation?'disabled':'')+'>Approve QA</button>')+'</div>':'';
 return '<section class="proofMap" aria-label="Verification evidence"><div class="proofHeading"><div><small>'+esc(v.caption)+'</small><h2>'+(v.verified?'<span class="proofDone">'+ic('check')+'</span>':'')+esc(v.title)+'</h2></div>'+
  (v.verified?control('result',ic('doc')+'View proof','proofResult'):canSteer?'<button id="steerFeature" class="outline">'+ic('doc')+(hasNote?'Edit guidance':'Steer build')+'</button>':'')+'</div>'+
  '<div class="proofCircuit"><div class="proofStages">'+stages+'</div>'+route+'</div>'+actions+merge+
  '<div class="proofConcepts">'+control('trust',ladder+ic('down'),'concept')+control('prevent',pyramid+ic('down'),'concept')+'</div>'+
  '<div id="proofDetail" '+(body?'':'hidden')+'>'+body+'</div></section>';
}

// Real Notes captures come only from the local runner's revision-scoped snapshot.
const roundNames={red:'Blockers',yellow:'Required fixes',blue:'Nitpicks',polish:'Legacy polish',unknown:'Unclassified'};
function ticketHistory(info,esc,assignments={}){
 const groups=new Map(),history=reviewRounds(info);
 function add(key,s){
  if(!/^[A-Za-z0-9_-]{1,48}$/.test(key||''))return;
  if(!groups.has(key))groups.set(key,[]);
  groups.get(key).push(s);
 }
 let index=-1;
 for(const s of info.ledger||[]){
  if(!s.launched)continue;
  if(['sweep','review'].includes(s.spell))index++;
  if(s.spell==='ship'){
   const size=s.sizeHold;
   const held=size?'Size limit exceeded \u00b7 '+size.lines+' lines (limit '+size.limit+')':'Build held';
   add(s.ticket,{label:s.outcome==='done'?'Built':held});
  }
  if(s.spell==='review'){
   const attempt=history[index];
   add(s.ticket,{index,attempt});
   if(s.verdict==='clean'&&['risky','unknown'].includes(s.risk))add(s.ticket,{label:'Risk review required'});

  }
 }
 if(info.active&&Date.now()/1000-info.checked<75)for(const x of info.activity?.agents||[])add(x.ticket,{label:x.role==='review'?'Reviewing…':'Building…'});
 if(!groups.size)return '<p>No ticket-level review history on this run.</p>';
 return '<div class="unitHistory"><h3>Review results by ticket</h3>'+Array.from(groups,([key,list])=>
  '<div><strong>'+esc(key)+'</strong>'+(Array.isArray(assignments?.[key])?'<span>'+esc(assignments[key].join(', '))+'</span>':'')+list.map(x=>x.index==null?'<span>'+esc(x.label)+'</span>':
   roundResult(x.attempt,x.index,esc)).join(' → ')+'</div>').join('')+
  '<small>A reviewed ticket still needs integration checks.</small></div>';
}
function reviewRounds(info){
 const rounds=[],numbers={sweep:0,review:0};
 for(const s of info.ledger||[]){
  if(!s.launched||!['sweep','review'].includes(s.spell))continue;
  const kind=s.spell,slot=kind==='review'&&s.ticket?'review:'+s.ticket:kind,number=numbers[slot]=(numbers[slot]||0)+1,name=(kind==='review'?'Review ':'Sweep ')+number;
  const partial=!!s.timedOut||(kind==='sweep'?s.outcome!=='done'||typeof s.clean!=='boolean':!['changes','clean'].includes(s.verdict));
  const items=Array.isArray(s.roundFindings)?s.roundFindings.map(f=>({...f})):null;
  const counts={red:0,yellow:0,blue:0,polish:0,unknown:0};
  const total=items?.length??(kind==='sweep'&&Number.isInteger(s.bugs)?s.bugs:null);
  if(items)for(const f of items){
   const level=f.level==='blocking'?'red':f.level;
   counts[Object.hasOwn(counts,level)?level:'unknown']++;
  }else counts.unknown=total||0;
  const summary=Object.keys(counts).filter(k=>counts[k]).map(k=>roundNames[k]+' '+counts[k]).join(' · ')||
   (total===0&&!partial?'No findings':kind==='review'&&partial&&!s.timedOut&&s.outcome==null&&s.live?'Reviewing now':'No confirmed count');
  const running=kind==='review'&&partial&&!s.timedOut&&s.outcome==null&&s.live;
  const status=s.timedOut?'Timed out':running?'In review':partial?'Incomplete':kind==='review'?(s.verdict==='clean'?'Clean':'Changes requested'):s.clean?'Clean':'Findings';
  rounds.push({ticket:s.ticket,risk:s.risk,name:s.repairReview?name+' · Repair':s.ticket&&/^[A-Za-z0-9_-]{1,48}$/.test(s.ticket)?name+' · '+s.ticket:name,kind,number,partial,items,counts,total,summary,status,head:s.head||'',seconds:s.seconds});
 }
 return rounds;
}
function roundResult(r,index,esc){
 const name=r.ticket&&r.kind==='review'?'Review '+r.number:r.name;
 const clear=!r.partial&&r.status==='Clean'&&r.total===0&&(r.kind==='sweep'||r.risk==='low');
 const text=clear?name+' passed · No findings':[name,r.status,r.summary].join(' · ');
 return '<button class="roundResult'+(clear?' clearRound':'')+'" data-round="'+index+'">'+
  (clear?'<span aria-hidden="true">✓</span> ':'')+esc(text)+'</button>';
}
function roundChart(info,esc,assignments){
 const rounds=reviewRounds(info);
 if(!rounds.length)return ticketHistory(info,esc,assignments);
 const sweeps=rounds.filter(r=>r.kind==='sweep'),reviews=rounds.length-sweeps.length;
 const latest=rounds.at(-1),max=Math.max(1,...rounds.map(r=>r.total||0));
 const sum=sweeps.reduce((n,r)=>n+(r.seconds||0),0);
 const controls=info.prevention?.head===info.head?info.prevention?.items:null;
 const proofLine=Array.isArray(controls)&&controls.length?'<p>Regression coverage · '+controls.reduce((n,r)=>n+r.cases,0)+
  ' cases · '+controls.filter(r=>r.added).length+' new rules · '+controls.reduce((n,r)=>n+r.missing,0)+
  ' missing · Checks '+esc(info.activity?.checks||'pending')+'</p>':'';
 const comparable=sweeps.filter(r=>!r.partial&&r.items&&!r.counts.unknown).slice(-5);
 const trend=comparable.length>1?'<p>Blockers in the last '+comparable.length+' graded sweeps · <strong>'+
  comparable.map(r=>r.counts.red).join(' → ')+'</strong></p>':'';
 const bars=rounds.map((r,index)=>{
  let y=64;
  const stack=Object.entries(r.counts).map(([k,v])=>{
   const height=v*60/max;y-=height;
   return v?'<rect class="rc-'+k+'" x="2" y="'+y+'" width="18" height="'+height+'"/>':'';
  }).join('');
  const label=r.name+' · '+r.status+' · '+r.summary;
  return '<button data-round="'+index+'" title="'+esc(label)+'" aria-label="'+esc(label)+'">'+
   '<b>'+(r.partial&&!r.total?'–':r.total??'–')+(r.partial?'*':'')+'</b><svg aria-hidden="true" viewBox="0 0 22 66">'+stack+
   '<path d="M1 65H21" stroke="currentColor"/></svg><span>'+(r.kind==='review'&&r.ticket?esc(String(r.ticket).replace(/^MAR-/,''))+' ':'')+(r.kind==='review'?'R':'S')+r.number+'</span></button>';
 }).join('');
 const key=Object.entries(roundNames).filter(([k])=>!['polish','unknown'].includes(k)||rounds.some(r=>r.counts[k]))
  .map(([k,n])=>'<span><i class="rc-'+k+'"></i>'+n+'</span>').join('');
 const current=info.phase==='sweep'&&info.active?' · Sweep in progress':info.phase==='review'&&info.active?' · Review in progress':'';
 const count=(n,word)=>n+' '+word+(n===1?'':'s');
 const stats=[reviews?count(reviews,'independent review'):'No independent reviews yet',
  sweeps.length?count(sweeps.length,'sweep')+' ('+Math.max(1,Math.round(sum/60))+' min)':'No feature sweeps yet'];
 const counted=rounds.filter(r=>!r.partial&&r.total!==null);
 const graph=counted.length>1&&counted.some(r=>r.total>0);
 const overview=graph?'<div class="roundKey">'+key+'</div><div class="roundBars">'+bars+'</div>'+trend+
  '<p><strong>'+esc(latest.name+' \u00b7 '+latest.status)+'</strong> \u00b7 '+esc(latest.summary)+'</p>'+
  '<small>Select a bar to inspect the findings. Counts alone cannot prove a fix.</small>':
  rounds.map((r,i)=>r.ticket&&r.kind==='review'?'':
   '<p>'+roundResult(r,i,esc)+'</p>').join('');
 return '<section class="roundChart" aria-label="Findings by review round"><div class="between"><h2>Findings by review round</h2>'+
  '<button class="link" data-round="'+(rounds.length-1)+'">'+(rounds.length===1?'View details':'View all rounds')+'</button></div>'+
  '<p>'+stats.join(' \u00b7 ')+current+'</p>'+ticketHistory(info,esc,assignments)+proofLine+overview+
  (rounds.some(r=>r.partial)?'<small>Partial results cannot establish a pass.</small>':'')+
  (rounds.some(r=>r.counts.polish)?'<small>Older sweeps did not separate required fixes from optional polish.</small>':'')+'</section>';
}
function roundDetails(info,index,esc){
 const rounds=reviewRounds(info);
 const selected=rounds[index];
 if(!selected)return '';
 const prior=new Map();
 for(const r of rounds){
  for(const f of r.items||[]){
   const key=f.invariant;
   if(key&&prior.has(key)&&prior.get(key)!==r.name)f.previousRound=prior.get(key);
  }
  for(const f of r.items||[])if(f.invariant)prior.set(f.invariant,r.name);
 }
 return [selected,...rounds.slice().reverse().filter(r=>r!==selected)].map(r=>{
  const items=(r.items||[]).map(f=>{
   const k=f.level==='blocking'?'red':Object.hasOwn(roundNames,f.level)?f.level:'unknown';
   return '<li><i class="rc-'+k+'"></i><strong>'+roundNames[k]+'</strong> · '+esc(f.title)+
    (f.evidence?'<br><small>'+esc(f.evidence)+'</small>':'')+
    (f.previousRound?'<br><small>Same product rule as '+f.previousRound+' · '+esc(f.invariant)+'</small>':'')+'</li>';
  }).join('');
  return '<details class="roundDetail" '+(r===selected?'open':'')+'><summary>'+r.name+' · '+esc(r.head.slice(0,8)||'Unknown revision')+
   ' · '+r.status+' · '+esc(r.summary)+'</summary><p>'+Math.round(r.seconds||0)+' seconds'+(r.head===info.head?' · Current revision':' · Earlier attempt')+'</p>'+
   (items?'<ul>'+items+'</ul>':r.items&&r.total===0&&!r.partial?'No findings.':'Detailed evidence unavailable. No pass inferred.')+'</details>';
 }).join('');
}
function blockerCount(row){
 return row.findings.filter(f=>['blocking','critical','major'].includes(f.severity)).length;
}
function proofHistory(build){
 const info=build?.info||{};
 const rows=info.revisions||[];
 const sweeps=(info.ledger||[]).filter(x=>x.launched&&x.spell==='sweep');
 const reasons=[];
 const latest=rows.at(-1),previous=rows.at(-2);
 const completed=rows.filter(r=>r.reported&&Array.isArray(r.findings));
 const last=completed.at(-1),prior=completed.at(-2);
 const norm=f=>f.title.toLowerCase().replace(/[^a-z0-9]+/g,' ').trim();
 const repeats=(last?.findings||[]).filter(f=>prior?.findings.some(old=>norm(old)===norm(f)));
 if(repeats.length)reasons.push('The last two reports repeat '+repeats.length+' finding title'+(repeats.length===1?'':'s')+'.');
 if(latest?.app&&rows.slice(0,-1).some(row=>row.app===latest.app))reasons.push('This revision has the same app code as an earlier attempt.');
 if(sweeps.length>=2&&sweeps.at(-1).head&&sweeps.at(-2).head===sweeps.at(-1).head)reasons.push('Two consecutive sweeps checked the same revision.');
 if(last&&prior&&blockerCount(last)>blockerCount(prior))
  reasons.push('Blockers rose from '+blockerCount(prior)+' to '+blockerCount(last)+' in the last two sweeps.');
 if(last&&prior&&last.findings.length>0&&last.findings.length>=prior.findings.length&&prior.findings.length>0)
  reasons.push('Findings have not decreased in two reports. Compare the issue lists before another repair.');
 if(build?.job&&(build.notice||build.uncertain||Date.now()/1000-info.checked>75))reasons.push('Runner status is stale. The timeline may be out of date.');
 else if(build?.job&&Date.now()-Date.parse(info.updated)>600000)reasons.push('No phase change for 10 minutes. Check the worker before waiting longer.');
 if(latest?.protectedChanges?.length)reasons.push('Acceptance files changed from the starter. Inspect the criteria before trusting a pass.');
 if(latest?.changes.some(c=>c.file!=='server.mjs'&&c.removed>0))reasons.push('Test lines were removed or replaced. Review those changes.');
 return {rows,latest,previous,reasons};
}

function previewRows(info){
 return [...(info?.revisions||[]),info?.earlierPreview].filter(hasCapture);
}
function previewLabel(frame){
 return frame.width?frame.width+' × '+frame.height:'390 px';
}
function sweepLabel(row){
 if(Array.isArray(row.findings))return row.findings.length?blockerCount(row)+' blocking · '+row.findings.length+' total':'Sweep finished · 0 findings';
 const n=row.observations?.length;
 const detail=n?' · '+n+' provisional':'';
 if(row.sweepState==='running')return 'Sweeping'+detail;
 if(row.sweepState==='incomplete')return 'Sweep incomplete'+detail;
 if(row.sweepState==='unavailable'||row.reported)return 'Report unverified'+detail;
 return 'No recorded sweep';
}
function commitLabel(rows){
 const n=rows.at(-1)?.commitCount;
 return !n?'Recent local commits':(n>rows.length?'Latest '+rows.length+' of ':'')+n+' local commit'+(n===1?'':'s');
}
function appEvidence(build,esc,when){
 const {rows,reasons}=proofHistory(build);
 const info=build?.info;
 if(!info?.head)return '';
 const last=previewRows(info).sort((a,b)=>b.captured-a.captured)[0];
 const same=last?.head===info.head;
 const label=last?(same?'Latest capture':'Previous capture')+' · '+last.head.slice(0,8):'';
 const frames=last?[last,last.alternate].filter(hasCapture):[];
 const pictures=frames.map((frame,n)=>{
  const size=previewLabel(frame);
  return '<button class="proofShot '+(frame.width>=700?'landscape':'portrait')+'" data-shot="'+esc(last.head)+'" data-frame="'+n+'" aria-label="Enlarge Notes capture '+esc(size+' from '+when(frame.captured*1000))+'">'+
   '<span><canvas data-evidence="'+esc(last.head)+'" data-frame="'+n+'"></canvas></span><small>'+esc(size)+' · '+esc(when(frame.captured*1000))+'</small></button>';
 }).join('');
 const current=rows.find(r=>r.head===info.head);
 const cards=rows.slice(-3).reverse().map(row=>{
  const diff=row.changes.find(c=>c.file==='server.mjs');
  const summary=diff?'+'+diff.added+' / −'+diff.removed+' app lines':'No app change';
  const bugs=row.findings;
  const result=sweepLabel(row);
  const tests=row.changes.some(c=>c.file!=='server.mjs');
  return '<button data-revision="'+esc(row.head)+'"><span><b>'+esc(row.head.slice(0,8))+'</b>'+(row===current?'<em>Current</em>':'')+'</span>'+
   '<small>'+esc(row.committed?when(row.committed*1000):'')+'</small><span>'+esc(summary)+(tests?' · Tests edited':'')+'</span>'+
   '<small class="'+(bugs&&blockerCount(row)?'hasBlockers':'')+'">'+esc(result)+'</small></button>';
 }).join('');
 const note=!last?'Waiting for the first screenshot from a matched sweep.':!same?'No screenshot yet for '+info.head.slice(0,8)+'. Showing '+last.head.slice(0,8)+'.':'';
 const local=(info.dirty?info.dirty+' uncommitted file'+(info.dirty===1?'':'s')+' · ':'')+(build.tracker?'Local commits · Linear progress only · No GitHub push':'Local commits only · No GitHub pushes or Linear updates');
 return '<section class="appProof" aria-label="App changes"><div class="between"><h2>App changes by commit</h2><div class="flex"><small>'+esc(info.checked?'Checked '+when(info.checked*1000):'')+'</small>'+(build.tracker?.channel==='linear-progress'?'':'<button class="outline" id="switchBuilder">Hand off</button>')+'</div></div>'+
  (pictures?'<div class="photoHeader"><strong>'+esc(label)+'</strong><small>Select to enlarge</small></div><div class="proofShots">'+pictures+'</div>':'')+
  (note?'<p class="photoNote">'+esc(note)+'</p>':'')+
  '<div class="commitHeader"><strong>'+esc(commitLabel(rows))+'</strong>'+(rows.length>3?'<button class="link" id="commitHistory">View history →</button>':'<small>Select to inspect changes</small>')+'</div>'+
  (cards?'<div class="revisionGrid">'+cards+'</div>':'<small>No revision details in this snapshot.</small>')+
  '<small class="commitScope">'+esc(local)+'</small>'+
  (reasons.length?'<div class="evidenceWarning" role="status">'+esc(reasons.join(' '))+
   (build.job?.state==='running'&&!build.control&&!build.uncertain?' <button class="link" data-build="pause">Pause after this step</button>':'')+'</div>':'')+'</section>';
}
function decodeCapture(png){
 if(typeof Uint8Array.fromBase64==='function')return Uint8Array.fromBase64(png);
 const raw=atob(png),bytes=new Uint8Array(raw.length);
 for(let i=0;i<raw.length;i++)bytes[i]=raw.charCodeAt(i);
 return bytes;
}
function hasCapture(frame){return !!(frame?.png||frame?.captureDigest)}
const captureCache=new Map();
async function captureBlob(frame){
 if(frame.png)return new Blob([decodeCapture(frame.png)],{type:'image/png'});
 const id=frame.captureDigest;
 if(!/^[0-9a-f]{64}$/.test(id))throw Error('Invalid image');
 if(captureCache.has(id))return captureCache.get(id);
 const task=(async()=>{
  const response=await fetch('/api/capture/'+id,{headers:{'X-Desk':'read'},signal:AbortSignal.timeout(10000)});
  if(!response.ok)throw Error('Capture unavailable');
  const bytes=await response.arrayBuffer();
  const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),v=>v.toString(16).padStart(2,'0')).join('');
  if(hash!==id)throw Error('Capture changed');
  return new Blob([bytes],{type:'image/png'});
 })();
 captureCache.set(id,task);
 if(captureCache.size>12)captureCache.delete(captureCache.keys().next().value);
 try{return await task}catch(error){if(captureCache.get(id)===task)captureCache.delete(id);throw error}
}
async function paintEvidence(parent,rows){
 for(const canvas of parent.querySelectorAll('canvas[data-evidence]')){
  const source=rows?.find(r=>r.head===canvas.dataset.evidence);
  const row=canvas.dataset.frame==='1'?source?.alternate:source;
  if(!hasCapture(row))continue;
  try{
   if(!canvas.isConnected)return;
   const bitmap=await createImageBitmap(await captureBlob(row));
   if(canvas.isConnected){
    canvas.width=bitmap.width;canvas.height=bitmap.height;
    canvas.getContext('2d').drawImage(bitmap,0,0);
   }
   bitmap.close();
  }catch{canvas.replaceWith('Capture unavailable')}
 }
}
