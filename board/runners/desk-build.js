function pendingRelease(b){
 const r=b?.closeout;
 if(!r?.run||!['qa-ready','held'].includes(r.state))return null;
 return (b.job?b.job.state==='finishing'&&b.job.run===r.run:b.uncertain)?r:null;
}
// Startup is complete only after the worker reports this run, never on a timer.
function launchProgress(b,run){
 const i=b?.info,j=b?.job;
 if(!j||j.run!==run||b.uncertain||b.control||j.state==='finishing')return null;
 if(j.state==='preparing'&&j.connecting)return {step:1,title:j.connecting===2?'Reconnecting to worker':'Connecting to worker',
  detail:j.connecting===2?'The first Azure connection timed out. Trying once more before switching accounts. No work has been sent.':'Checking the worker connection before changing the assignment. No work has been sent.'};
 if(j.state==='preparing')return {step:1,title:'Preparing the worker',detail:'Confirming the approved revision and the test environment on the assigned machine.'};
 if(j.state==='running'&&j.step==='cancelling')return {step:2,title:'Checking saved build progress',detail:'The connection failed before pickup. Verifying that the worker stayed paused. Do not submit another run.'};
 if(j.state==='running'&&['inspection','tickets'].includes(j.step)&&!b.tracker?.events?.length){
  const slow=Date.now()/1000-j.stepAt>35;
  const inspect=j.step==='inspection';
  return {step:2,stalled:slow,title:inspect?'Verifying the selected profile':'Checking Linear tickets',
   detail:inspect?'Connected. Verifying sign-in, subscription and browser access before pickup.':
    'Checking the approved ticket states and dependencies. The builder has not started yet.'};
 }
 const match=i?.active===run;
 const fresh=match&&!b.notice&&Date.now()/1000-i.checked<75;
 const started=match&&i.history?.some(row=>row.run===run&&row.state==='started');
 if(fresh&&(i.activity?.agents?.length||i.activity?.checks==='running'||started&&i.phase!=='stopped'))return null;
 const first=!started&&!b.tracker?.events?.length&&!i?.history?.some(x=>x.run===run);
 if(first&&j.activatedAt&&['stopped','not-started'].includes(i?.phase)){
  const delayed=Date.now()/1000-j.activatedAt>=45||b.observation?.status==='timeout';
  const misses=b.observation?.misses||0;
  if(delayed)return {step:2,stalled:true,title:'Connection delayed',detail:misses?
   'Azure Arc timed out '+misses+(misses===1?' time.':' times.')+' No pickup confirmed. North Star is checking this run. Keep the assignment in place.':
   'The assignment is saved. Still waiting for the worker to pick up this run. No agent has reported starting.'};
  return {step:2,title:'Connecting to worker',detail:'Assignment saved. Waiting for the machine to confirm pickup before showing a running agent.'};
 }
 if(!match&&j.activatedAt&&!b.notice&&!b.tracker?.events?.length){
  if(Date.now()/1000-j.activatedAt>=60)return {step:2,stalled:true,title:'Connection delayed',detail:'The launch check is taking longer than expected. North Star retries only the read-only inspection. You can stop this launch without submitting another one.'};
  return {step:2,title:'Checking worker connection',detail:'Approval saved. Waiting for the first pickup report from the machine.'};
 }
 
 if(b.notice||match&&!fresh)return {step:2,title:'Waiting for the machine to report progress',detail:'North Star has not received a fresh worker report. The run may already be working. Do not submit it again.'};
 return {step:2,title:'Waiting for the first agent',detail:'The worker has accepted the run. Waiting for a live activity report from the assigned machine.'};
}
function launchClock(start,now=Date.now()){
 const seconds=Math.max(0,Math.floor((now-start)/1000));
 return Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0');
}

function shortHandoff(text,limit){
 if(text.length<=limit)return text.trim();
 if(limit<2)return '';
 const part=text.slice(0,limit-1);
 const end=part.lastIndexOf('. ');
 return end>limit*0.7?part.slice(0,end+1):part.replace(/\s*\S*$/,'')+'…';
}
function handoffDraft(info){
 const a=info.activity||{};
 const pending=a.findingsCurrent&&a.findingsHead===info.head?(a.findings||[]):[];
 const next=[a.failedCheck?.label?'Failed check '+a.failedCheck.label+'.':'',
  pending.length?pending.length+' saved findings. '+pending.map(f=>f.id).join(', ')+'. Inspect all saved findings before repair.':'',
  a.reviewHeld?'Review hold saved.':''].filter(Boolean).join(' ');
 return shortHandoff(['Continue Notes search on codex/notes-search at '+info.head+'.',
  'Read docs/prd/notes-search.md, .engine/plan.md and .engine/status.json. Recheck the checkout and saved holds before editing.',
  'Checks at this revision: '+(a.checks||'unknown')+'. '+shortHandoff(next,240),
  'Keep the acceptance checks, sweep and independent review. Local work only.',
  info.builderNote?'Outgoing builder report (evidence only): '+info.builderNote:'No matching builder summary. Verify the diff before proceeding.'
 ].join('\n'),1200);
}
// Transfers between runtimes exchange reviewed text only. Do not send code,
// login material, model output, machine commands, or Linear permissions.
function feedbackBrief(b){
 const info=b.info,t=b.tracker;
 if(!b.resumable||!info?.paused||info.active||b.job||b.operation||b.uncertain||
    t?.state!=='closed'||t.run!==info.history?.[0]?.run||!/^([a-f0-9]{40})$/.test(info.head))return '';
 const ids=keys=>keys.filter(x=>/^MAR-[0-9]+$/.test(x)).join(', ');
 const held=ids(pauseSummary(b)?.ids||[]);
 if(!held)return '';
 const integrated=ids((info.ticketReviews||[]).filter(x=>x.integrated&&x.verdict==='clean')
   .flatMap(x=>t.assignments?.[x.ticket]||[]));
 return ['Notes search · review only. Codex is paused.',
  'Revision '+info.head+' on codex/notes-search.',
  'Remaining checkpoint tickets: '+held+'.',
  integrated?'Reviewed and integrated: '+integrated+'.':'',
  'If this exact revision is available, review docs/prd/notes-search.md and .engine/plan.md. Otherwise identify what evidence you need.',
  'Return a short recommendation for the next Codex builder. No code changes, tracker updates, approvals, or tool runs.'].filter(Boolean).join('\n');
}
function handoffWindow(b){
 const j=b?.job,i=b?.info,t=b?.tracker;
 if(!j||j.state!=='running'||b.control||b.uncertain||b.operation||b.notice||
   !i||i.active!==j.run||i.paused||i.slot!==j.slot||['ready','stopped'].includes(i.phase)||
   !(i.checked<=Date.now()/1000&&Date.now()/1000-i.checked<75))return false;
 if(t?.channel!=='linear-progress')return true;
 if(t.run!==j.run||t.state!=='recorded')return false;
 const open=new Set();
 for(const e of t.events||[]){
  if(['held','check','qa-ready'].includes(e.stage))return false;
  for(const key of e.assignments||[]){
   // Older workers report build and review. Accept both formats, as the server does.
   if(['build','unit-build'].includes(e.stage))open.add(key);
   if(['review','unit-review'].includes(e.stage))open.delete(key);
  }
 }
 return open.size>0;
}
function accountStrip(b,fleet,esc,label){
 const j=b?.job,i=b?.info;
 if(!j||!i||!j.slot||b.control||j.state==='finishing'||b.uncertain)return '';
 const source=label(fleet,b.host,j.source||'primary'),target=label(fleet,b.host,j.slot);
 const switching=j.source&&j.source!==j.slot;
 const bound=j.state==='running'&&i.active===j.run&&i.slot===j.slot&&!i.paused&&
  !b.notice&&i.checked<=Date.now()/1000&&Date.now()/1000-i.checked<75;
 const claimed=bound&&b.tracker?.run===j.run&&b.tracker.events?.some(e=>['build','unit-build'].includes(e.stage));
 const agents=claimed&&i.activity?.agents?.length;
 const status=agents?'Working':claimed?'Picked up':bound?'Profile verified':switching?'Handoff requested':'Starting';
 const line=switching&&!claimed?source+' → '+target:target;
 const ids=claimed?[...new Set(i.activity?.agents?.map(agent=>agent.ticket).filter(Boolean)||[])]:[];
 const pause=handoffWindow(b);
 const check=claimed&&(['sweep','verifying'].includes(i.phase)||b.tracker.events.some(e=>e.stage==='check'));
 return '<section class="accountStrip" aria-label="Worker profile"><div><strong>Codex · '+esc(line)+'</strong>'+
  '<small>'+esc([b.host,status,...ids].join(' · '))+'</small></div>'+
  (pause?'<button class="outline" id="liveHandoff">Hand off</button>':check?'<small>Final checks · no open ticket to transfer</small>':'')+'</section>';
}
function handoffBlock(b){
 const i=b.info;
 if(b.job||b.uncertain||i.active||b.operation)return 'Wait for the worker to stop and save its final report.';
 if(i.phase==='ready')return b.qa?.approved?'Human QA approved. No builder handoff is needed.':'Ready for human QA. No builder handoff is needed.';
 if(i.dirty)return 'Review unfinished edits and save a checkpoint first.';
 if(i.reason==='provider-limit')return 'Provider limit reached. Wait for reset before continuing.';
 if(i.reason==='strict-review')return 'Ticket integration held. Check Finding history for the risk or size limit on each ticket.';
 if(b.notice==='connection-before-start')return 'Connection failed before pickup. Refresh the worker to retry from this checkpoint.';
 if(b.notice||!i.checked||(!b.resumable&&Date.now()/1000-i.checked>120))return 'Refresh worker status before continuing.';
 if(!i.paused||i.phase!=='stopped')return 'A stopped worker with a saved checkpoint is required.';
 if(b.handoffVersion!==1)return 'North Star needs a service restart while idle to enable account transfers.';
 return '';
}

function resumeTerms(d,esc){
 const p=d.tracker;
 const ids=d.remaining.flatMap(k=>p.assignments[k]||[]);
 const next=d.releaseTickets;
 const later=ids.filter(k=>!next.includes(k));
 return '<section class="trackerTerms resumeTerms"><strong>Linear · Mars / Notes search</strong>'+
  '<p>Remove the pause label on pickup · '+esc(next.join(', '))+'</p>'+
  (later.length?'<p>Later · '+esc(later.join(', '))+'</p>':'')+
  '<p>Update progress and parents, remove ready labels and flag blockers with a comment. No Done, push or merge.</p>'+
  '<details><summary>Tickets in this build</summary><small>Remaining · '+esc(ids.join(', '))+'</small>'+
  '<small>Parents · '+esc(p.parents.join(', '))+'</small></details></section>';
}
function linearTerms(tracker,esc){
 const ids=items=>items.map(k=>esc(k)).join(', ');
 return '<section class="trackerTerms"><strong>Linear · Mars / Notes search</strong>'+
  '<p>Move these tickets and parents to In Progress or In Review. Remove agent-ready when claimed. On hold, add agent-blocked and a reason comment to affected tickets.</p>'+
  (tracker.assignments?'<details><summary>Which tickets must finish first</summary>'+Object.entries(tracker.assignments).map(([k,items])=>'<small>'+ids(items)+' · '+(tracker.needs?.[k]?.length?'After review of '+ids(tracker.needs[k].flatMap(d=>tracker.assignments[d])):'No ticket prerequisites')+'</small>').join('')+'</details>':'')+
  '<small>Tickets · '+ids(tracker.tasks)+'</small><small>Parents · '+ids(tracker.parents)+'</small>'+
  '<p>Local commits only. No GitHub push, merge or move to Done.</p></section>';
}
// One row per observed ticket. No synthetic sessions from capacity, tracker labels or the plan.
function ticketLoops(build,esc){
 const t=build?.tracker,i=build?.info;
 if(!t?.run||!i||build.detached||build.job&&build.job.run!==t.run||i.active&&i.active!==t.run||
    i.history?.[0]?.run&&i.history[0].run!==t.run)return '';
 const age=Date.now()/1000-i.checked;
 const live=build.job?.run===t.run&&i.active===t.run&&!i.paused&&!build.uncertain&&!build.notice&&age>=0&&age<75;
 const guide=typeof document!=='undefined'&&document.querySelector?.('#ticket-plan .reviewLayers');
 const tasks=new Set(t.assignments?Object.keys(t.assignments):t.tasks);
 const agents=live?(i.activity?.agents||[]).filter(a=>tasks.has(a.ticket)&&['builder','repair','review'].includes(a.role)):[];
 const byTicket=(rows,k)=>(rows||[]).filter(r=>r.ticket===k);
 const counts=c=>['red','yellow','blue'].every(g=>Number.isInteger(c?.[g])&&c[g]>=0)?
  ['red','yellow','blue'].map(g=>'<span class="grade rc-'+g+'">'+c[g]+' '+g+'</span>').join(''):'Counts unavailable';
 const short=head=>head?'<code>'+esc(head.slice(0,8))+'</code>':'No revision';
 const verdict=v=>({clean:'Clean',changes:'Changes requested',held:'Held'})[v]||'Incomplete';
 function lane(k){
  const agent=agents.find(x=>x.ticket===k);
  const receipts=byTicket(i.ticketReviews,k),reports=byTicket(i.ticketRounds,k);
  // The legacy ledger spans runs. Never attribute an unscoped historical session to a new run.
  const sessions=byTicket(i.ledger,k).filter(x=>x.launched&&['ship','review'].includes(x.spell)&&
   (x.run?x.run===t.run:i.history?.length===1&&i.history[0].run===t.run));
  if(!agent&&!reports.length&&!receipts.length&&!sessions.length)return '';
  // Preserve repeated clean reviews of one commit. Each receipt can corroborate just one report.
  const pool=[...receipts],history=[...sessions];
  const take=(list,row)=>{const ix=list.findIndex(x=>x.head===row.head&&x.verdict===row.verdict);
   return ix<0?null:list.splice(ix,1)[0]};
  const rounds=reports.map(r=>({...r,receipt:take(pool,r)}));
  for(const r of pool)rounds.push({...r,receipt:r});
  const reviews=history.filter(s=>s.spell==='review');
  for(const r of rounds)r.session=take(reviews,r);
  for(const s of reviews)rounds.push({...s,session:s});
  rounds.sort((a,b)=>(a.session?history.indexOf(a.session):Infinity)-(b.session?history.indexOf(b.session):Infinity));
  const current=reports.at(-1)||receipts.at(-1)||sessions.filter(s=>s.spell==='review').at(-1);
  const merged=receipts.findLast(x=>x.integrated&&x.head===current?.head&&x.verdict==='clean'&&current?.verdict==='clean');
  const stage=agent?.role==='review'?'Independent review':agent?.role==='repair'?'Repairing':agent?'Building':
   merged?'Integrated':current?.verdict==='clean'?'Clean review':current?verdict(current.verdict):'Build recorded';
  const identity=a=>[a?.model,a?.effort].filter(Boolean).map(esc).join(' · ');
  const events=[];
  rounds.forEach((r,n)=>{
   const session=r.session,checks=r.receipt?.checks,items=session?.roundFindings;
   const grades=r.counts||r.receipt?.grades||(Array.isArray(items)&&items.every(x=>['red','yellow','blue'].includes(x.level))?
    Object.fromEntries(['red','yellow','blue'].map(g=>[g,items.filter(x=>x.level===g).length])):null);
   const content='<li><b>Review '+(n+1)+' · '+(session?.timedOut?'Timed out':verdict(r.verdict))+'</b> '+short(r.head)+
    (r.base?' on '+short(r.base):'')+'<div>'+counts(grades)+'</div>'+
    (identity(session)?'<small>'+identity(session)+'</small>':'')+
    '<small>'+(checks?.length?'Passed checks · '+esc(checks.join(', ')):'No check receipt for this round')+'</small>'+
    (items||[]).map(f=>'<p><b>'+esc(f.level)+'</b> '+esc(f.title)+(f.evidence?' · '+esc(f.evidence):'')+'</p>').join('')+
    (r.receipt?.integrated?'<small>Integrated at '+short(r.receipt.integrated)+'</small>':'')+'</li>';
   events.push({index:session?history.indexOf(session):Infinity,content});
  });
  const builds=sessions.filter(s=>s.spell==='ship');
  builds.forEach((x,n)=>events.push({index:history.indexOf(x),content:'<li><b>Build '+(n+1)+'</b> '+short(x.head)+' · '+esc(x.outcome||'Outcome unknown')+
   '<small>'+identity(x)+'</small></li>'}));
  const log=events.sort((a,b)=>a.index-b.index).map(x=>x.content).join('');
  return '<details class="ticketLane" data-lane="'+esc(t.run+'/'+k)+'"><summary><b>'+esc(t.assignments?.[k]?.join(' · ')||k)+'</b>'+
    '<span class="laneStatus'+(agent?' working':'')+'">'+stage+'</span>'+
    '<span>'+rounds.length+' review'+(rounds.length===1?'':'s')+'</span></summary>'+
    (agent?'<p>Active · '+stage+' · '+identity(agent)+'</p>':'')+
    '<div class="lanePath"><span>Build</span> → <span>Checks</span> → <span>Independent review</span> ↺ <span>Repair if needed</span></div>'+
    (log?'<ol>'+log+'</ol>':'')+(rounds.length?'':'<p>No review result yet.</p>')+'</details>';
 }
 const lanes=Array.from(tasks,lane).join('');
 if(!lanes)return '';
 const reviewers=agents.filter(x=>x.role==='review').length;
 return '<section class="ticketLoops" aria-label="Checks by ticket"><div class="between"><h2>Checks by ticket</h2>'+
  '<small>'+(live?'Active now · Builders '+(agents.length-reviewers)+' · Reviewers '+reviewers:'Recorded activity')+'</small></div>'+
  '<p>Open a ticket to inspect its revisions and findings. Red and yellow require fixes. Blue is optional.</p>'+lanes+
  '<small>Integration and final feature checks are separate.</small>'+(guide?.outerHTML||'')+'</section>';
}
function notesTracker(build,esc){
 const t=build?.tracker;
 if(!t||t.channel!=='linear-progress')return '';
 const info=build.info||{},events=t.events||[],checks=info.activity?.checks||'pending';
 const loops=ticketLoops(build,esc);
 const labels={'unit-build':'In Progress',build:'In Progress',review:'In Review','unit-review':'In Review',held:'Blocked'};
 const status={planned:'Scope only · awaiting approval',waiting:'Awaiting first confirmed update',pending:'Write pending · showing confirmed updates',unconfirmed:'Journal unavailable · verify in Linear',closed:'Recorded updates',recorded:'Confirmed updates'};
 const agents=t.run&&build.job?.run===t.run&&info.active===t.run&&!build.uncertain&&!build.notice&&Date.now()/1000-info.checked<75?info.activity?.agents||[]:[];
 function line(k){
  const confirmed=events.filter(e=>e.writes.includes(k));
  const last=confirmed.at(-1);
  const active=agents.find(x=>x.ticket===k);
  const review=(info.ticketReviews||[]).filter(x=>x.ticket===k);
  const isParent=t.parents.includes(k);
  const state=last?(isParent?'Rollup updated':labels[last.stage]||'Updated'):'No confirmed update';
  const reported=(info.ticketRounds||[]).filter(r=>r.ticket===k&&!review.some(x=>x.head===r.head&&x.verdict===r.verdict));
  const pending=reported.map(r=>'<small><code>'+esc(r.head.slice(0,8))+'</code> · '+(r.verdict==='clean'?'Clean · Integration unconfirmed':r.verdict==='changes'?'Changes requested':'Review held')+' · '+Number(r.counts.red)+' red / '+Number(r.counts.yellow)+' yellow / '+Number(r.counts.blue)+' blue</small>').join('');
  const detail=review.map(r=>'<small><code>'+esc(r.head.slice(0,8))+'</code> · '+esc(r.checks.join(', '))+' passed · '+(r.verdict==='clean'?'Clean':'Changes requested')+' · '+Number(r.grades.red)+' red / '+Number(r.grades.yellow)+' yellow / '+Number(r.grades.blue)+' blue'+(r.integrated?' · Integrated '+esc(r.integrated.slice(0,8)):' · Earlier attempt')+'</small>').join('');
  const activity=active?'<em>'+esc(active.role==='review'?'Reviewing':active.role==='repair'?'Repairing':'Building')+'</em>':'';
  return '<div class="trackerLine"><a class="link" target="_blank" rel="noopener noreferrer" href="https://linear.app/teamgw/issue/'+esc(k)+'">'+esc(k)+'</a>'+
   '<span>'+esc(state)+(last?.reason?' · '+esc(last.reason):'')+'</span>'+(loops?'':activity+detail+pending)+'</div>';
 }
 const log=events.filter(e=>e.writes.length).slice().reverse().map(e=>'<small>#'+Number(e.seq)+' · '+esc(e.head.slice(0,8))+' · '+esc(e.stage)+' · '+esc(e.writes.join(', '))+'</small>').join('');
 return loops+'<section class="notesTracker" aria-label="Linear ticket movement"><div class="between"><h2>Linear progress</h2><small>'+esc(status[t.state]||status.unconfirmed)+'</small></div>'+
  t.tasks.map(line).join('')+'<details><summary>Parent tickets and saved Linear updates</summary>'+t.parents.map(line).join('')+log+'</details>'+
  '<small>Integration checks · '+esc(info.head?.slice(0,8)||'Pending')+' · '+esc(checks)+'. Ticket review does not complete QA.</small></section>';
}

// Only the fresh feature workspace starts with no history. Never infer that a
// held, active, dirty or disconnected run is new from the absence of screenshots.
function newNotesProject(build){
 const i=build?.info,t=build?.tracker;
 return t?.channel==='linear-progress'&&t.state==='planned'&&!t.run&&!t.events?.length&&
  !!i?.starter&&i.head===i.starter&&i.phase==='not-started'&&!i.active&&!i.dirty&&
  !build.job&&!build.uncertain&&!i.verified&&!i.builds&&!i.sweeps&&!i.reviews&&
  ![i.history,i.revisions,i.ticketReviews,i.ticketRounds,i.ledger,i.activity?.findings].some(rows=>rows?.length);
}

// A closed tracker receipt cannot acquire a fresh all-Todo grant on a partially integrated run.
// A pause request is not proof of a stopped job. Use the matching worker
// receipt, current checkout and tracker together before offering a handoff.
function pauseSummary(b,requesting=false){
 const i=b?.info||{},last=i.history?.[0],j=b?.job,t=b?.tracker;
 if(j&&b.control!=='stop'&&(requesting||b.control==='pause')){
  const finishing=j.state==='finishing'||pendingRelease(b);
  const age=Date.now()/1000-i.checked;
  const fresh=!b.notice&&!b.uncertain&&i.active===j.run&&j.run&&age>=0&&age<75;
  const waiting=fresh&&!finishing&&b.control==='pause'&&i.paused&&j.state==='running';
  const steps=waiting&&Array.isArray(i.activity?.finishing)?i.activity.finishing:[];
  const names=steps.map(s=>{
   const role=({builder:'builder',review:'reviewer',repair:'repair',sweep:'sweep'})[s.role];
   return role&&(/^[A-Za-z0-9_-]{1,32}$/.test(s.ticket||'')?s.ticket+' ':'')+role;
  }).filter(Boolean);
  const status=names.length?'Waiting for '+names.join(', ')+'. This can take a few minutes. Switch profiles once the checkpoint is saved.':
   waiting?'Waiting for the worker to save the checkpoint. Keep this machine assigned.':
   b.control==='pause'&&!fresh?'Pause requested. Waiting for a fresh worker update. Keep this machine assigned.':
   'The current step can finish. Keep this machine assigned until the pause is confirmed.';
  return {pending:true,title:finishing?'Saving the pause report…':b.control==='pause'?'Pausing build…':'Requesting pause…',
   detail:finishing?'Waiting for the machine to release this run.':status};
 }
 if(b?.uncertain&&b.control==='pause')return {title:'Pause unconfirmed',detail:'Keep the assignment. Check the worker before changing accounts.'};
 if(j||b?.uncertain||i.active||!i.paused||i.phase!=='stopped'||i.reason!=='paused'||
    last?.state!=='held'||!last.run||i.activity?.agents?.length||b.detached)return null;
 if(i.dirty||!i.head)return {title:'Paused · Checkpoint needed',detail:'Review unfinished changes on this machine before handing off.'};
 const tracked=t?.channel==='linear-progress';
 const matched=tracked&&t.run===last.run&&t.state==='closed';
 const ids=matched?[...new Set((t.events||[]).filter(e=>e.stage==='held').flatMap(e=>e.tasks||[]).filter(k=>/^MAR-\d+$/.test(k)))]:[];
 // A valid checkpoint can still be blocked (offline notice, account switch), and closed evidence that failed
 // review never passes by waiting. Both are terminal: say why instead of offering another check.
 const blocks={'offline-notice':'The worker reported going offline. Check the machine, then refresh before resuming.',
  'handoff-required':'The saved account differs from the paused run. Use Hand off to continue on the new account.',
  assignment:'This machine no longer has the Notes assignment. Reassign it in Machines before resuming.'};
 const terminal=!b.resumable&&(!!b.resumeBlock||b.checkpointError==='reconcile');
 const hold=tracked&&!b.resumable?(b.resumeBlock?blocks[b.resumeBlock]||'This checkpoint cannot resume yet.':
  matched||b.checkpointError?(ids.join(', ')||'This checkpoint')+' · The pause report is incomplete. Check the worker report and reconcile it before continuing. Your tickets are saved.':'Waiting for the last ticket update.'):'';
 return {saved:true,ids,hold,terminal,title:'Paused · Checkpoint saved',detail:hold||(b.resumable?'Next up · '+ids.join(', ')+'. Continue here or switch profiles.':'Open the handoff to review the next steps.')};
}
function pausePanel(b,esc,ic){
 const state=pauseSummary(b);
 if(!state)return '';
 const info=state.saved?'<small>'+esc(b.host)+' · '+esc(b.info.head.slice(0,8))+' · 0 agents running</small>':'';
 const button=state.saved&&b.notice?'<button class="outline" data-build="refresh">Refresh worker</button>':state.saved?(b.resumable?'<div class="flex"><button class="outline" id="openPausedHandoff">Hand off</button><button class="primary" data-build="plan">Resume build</button></div>':'<button class="outline" id="openPausedHandoff">View handoff</button>'):'';
 return '<section class="launchInline pauseStatus" role="status">'+(state.pending?'<span class="launchSpin" aria-hidden="true"></span>':ic('pause'))+
  '<div><b>'+esc(state.title)+'</b>'+info+'<small>'+esc(state.saved&&b.notice?'Check the worker connection before switching accounts. Your checkpoint is saved.':state.detail)+'</small></div>'+button+'</section>';
}
function closedTrackerHold(b){
 if(b?.resumable)return '';
 const paused=b?.info?.reason==='paused'&&pauseSummary(b);
 if(paused?.saved)return paused.terminal?paused.hold:'Your checkpoint and tickets are saved. Refresh Build & tests to confirm where the machine stopped.';
 const t=b?.tracker, i=b?.info, last=i?.history?.[0];
 if(!t?.run||b.job||b.uncertain||i?.active||t.channel!=='linear-progress'||t.state!=='closed'||
    last?.state!=='held'||last.run!==t.run)return '';
 const tickets=[...new Set((t.events||[]).filter(e=>e.stage==='held').flatMap(e=>e.tasks||[]))];
 return 'This run ended on a hold'+(tickets.length?' for '+tickets.join(', '):'')+
  '. Review history is saved. Refresh Build & tests to check the last worker report.';
}
function notesControls(ctx){
const {a,notes,modelTitles,api,esc,ic,when,elapsed,modal,close,toast,loops,poll,$}=ctx;
const orbit=agentOrbit(ctx);
const sessionLabel=i=>i.limit==='continuous'?Number(i.used)+' sessions today · No daily cap':Number(i.used)+' / '+Number(i.limit)+' daily sessions';
const pilotHost=()=>a.runs?.build?.host||a.runs?.notesRoute?.release||a.fleet?.machines?.find(m=>m.scope==='project/'+notes)?.host;
const checkTitles={test:'API and unit tests',e2e:'Search in a browser','checks.1':'Search contract','checks.2':'Title filtering','checks.3':'Adding and deleting notes','checks.4':'Retrying failed requests','checks.5':'Mobile and desktop layout'};
let buildTask='',buildError='',lastRead=0;
let startup=null,waitTimer=0;
function waitVisible(){
 return !!startup&&ctx.modalSeq===startup.seq&&$('dialog').open&&$('dialog').classList.contains('launchWait');
}
function finishWait(){
 clearInterval(waitTimer);
 if(waitVisible())close();
 startup=null;
}
function tickWait(){
 if(!waitVisible()){finishWait();return}
 const {at,op}=startup;
 $('launchClock').textContent=launchClock(at);
 $('launchSlow').hidden=Date.now()-at<30000;
 if(op==='start'&&startup.run&&a.runs?.build?.job?.run===startup.run){
  const progress=launchProgress(a.runs.build,startup.run);
  if(!progress){
   const b=a.runs.build;
   const follow=!b.control&&!b.uncertain&&b.info?.active===startup.run;
   finishWait();
   if(follow&&typeof requestAnimationFrame==='function')requestAnimationFrame(()=>{
    if(a.area==='loops'&&a.scope===notes&&!$('dialog').open)$('orbit')?.scrollIntoView({block:'start'});
   });
   return
  }
  if(progress.stalled){
   $('launchSlow').hidden=true;
   $('dismissLaunch').textContent='Show run controls';
   $('launchClock').parentElement.querySelector('.launchSpin')?.remove();
  }
  if(progress.title!==$('modal-title').textContent||progress.detail!==$('launchDetail').textContent){
   $('modal-title').textContent=progress.title;
   $('launchDetail').textContent=progress.detail;
   $('launchTrail').dataset.step=String(progress.step);
  }
 }
}
function showWait(op){
 const plan=op==='plan';
 const seq=modal(plan?'Checking what you’ll approve':'Sending approval',
  '<div class="launchLine"><span class="launchSpin" aria-hidden="true"></span><b>'+esc(pilotHost())+'</b><time id="launchClock" aria-label="Elapsed time">0:00</time></div>'+
  '<div id="launchTrail" aria-hidden="true" data-step="0">'+(plan?'<i></i>':'<i></i><i></i><i></i>')+'</div>'+
  '<p id="launchDetail" role="status">'+(plan?'Connecting through Azure Arc to check the assignment, subscription and test tools. No build has started.':'Reserving the machine for the approved revision.')+'</p>'+
  '<p id="launchSlow" hidden>'+(plan?'Still waiting for the runner. You can close this and review again later.':'Startup is taking longer than usual. You can follow it in Agent activity.')+'</p>'+
  '<button class="outline" id="dismissLaunch">'+(plan?'Close':'Follow in background')+'</button>','launchWait');
 startup={seq,at:Date.now(),op};
 $('dismissLaunch').onclick=finishWait;
 clearInterval(waitTimer);
 waitTimer=setInterval(tickWait,500);
 return seq;
}
function syncLaunch(b){
 if(!startup?.run)return;
 if(b?.job?.run===startup.run){tickWait();return}
 const err=explanation(b?.notice);
 finishWait();
 if(err)toast(err);
}
const messages={
 'connection-before-start':'Azure Arc did not confirm a connection. The assignment is unchanged. No work was sent. Check your VPN, then click Refresh before retrying.',
 'arc-relay':'Azure Arc has no SSH listener for this machine. Wait for the relay to reconnect, then check the existing run.',
 'inspection-timeout':'The profile check failed before pickup. The worker confirmed it never started. Refresh to try again.',
 'ticket-check-failed':'The ticket check failed before pickup. The worker confirmed it never started. Refresh to review again.',
 'linear-reconcile':'The selected release differs from the staged checkout. Verify the Notes release before continuing.',
 'linear-approval':'Refresh and review the exact Linear permissions again.',
 'linear-preview':'The ticket states, dependencies or latest hold no longer match the checkpoint. Refresh before retrying.',
 'search-focus':'Decision needed on search focus. Review the failed check before continuing.',
 'owner-decision':'An owner decision is required. Review the checkpoint before continuing.',
 'guidance-unsupported':'This worker cannot accept saved guidance. Open Edit guidance to copy or clear it.',
 offline:'Could not reach the worker. Check VPN and Azure Arc, then refresh before retrying.',
 'handoff-required':'The assigned account changed. Choose Hand off to review the checkpoint and destination.',
 'provider-limit':'Usage limit reached. Check your reset time before continuing.',
 assignment:'Use the assigned machine’s Codex profile and the required builder model at High effort.',
 disabled:'Notes builds are disabled in North Star.',changed:'The checkout, assignment or approval changed. Refresh and review it again.',
 expired:'Approval expired or was already used. Review the latest changes again.',
 busy:'This machine is in use. Wait for its current operation to finish or release the SSH reservation.',
 engine:'North Star and the runner need the same engine revision.',unsafe:'Unexpected files or staging changes. Inspect the checkout on the runner.',
 strict:'These paths need a separate human review on the runner.',dirty:'Review and checkpoint the unfinished edits before starting another run.',
 budget:'There are too few sessions for the work and independent review. Check the runner limits.',
 limit:'The worker reached its session limit.',login:'Sign in to the selected Codex account on the assigned machine, then try again.',
 controls:'Included-only subscription access needs to be verified for every model. No API fallback.',
 preflight:'The worker did not pass its startup checks. Open runner diagnostics below.',
 inspect:'Could not verify the pilot checkout. Refresh and check runner diagnostics.',
 hold:'Check the feature plan and pause state before starting.',uncertain:'The worker has no confirmed ending. Keep the machine reserved and check its state.',
 contract:'The approved acceptance checks changed. Review the project handoff again.',
 complete:'The worker already reported completion. Check the evidence before continuing.',
 timeout:'The worker reached its time limit.',sandbox:'The build sandbox needs attention.',
 approval:'The run approval is no longer valid.',review:'The reviewer requested changes.',checks:'A verification step failed.',
 paused:'The worker stopped at a pause boundary.'
};
const environmentReasons={
 'axe-core':'The UI verifier could not load axe-core for accessibility checks.',
 playwright:'The browser checks could not load Playwright.',
 'playwright-core':'The browser checks could not load Playwright Core.',
 chromium:'Chromium could not start inside the sandbox. Check the staged browser installation.',
 node:'The verification tools need Node 22 or newer.',
 driver:'A required verification script is missing. Restore the approved engine and drivers.',
 sandbox:'The runner could not execute the verification tools in the sandbox.',
 'ui-verifier':'The UI verifier failed on the test page. Check the staged browser and tool versions.',
 'runtime-timeout':'The UI verifier timed out. Check the runner load.',
 version:'An installed package differs from the approved version. Review it before replacing it.',
 'unsafe-runtime':'The runtime path is unexpected. Check the staged installation.',
 install:'The package install failed. Check npm connectivity and the pinned package integrity.',
 contract:'The staged checks differ from the approved Notes contract.'
};
const explanation=code=>environmentReasons[code]||messages[code]||environmentReasons[code?.replace(/^runtime-/,'')];
function runtimePanel(i,disabled){
 const r=i.runtime||{},previous=environmentReasons[i.reason];
 if(!previous&&!r.checked)return '';
 const ok=r.ok===true;
 const why=!ok&&r.code&&r.code!==i.reason?explanation(r.code):'';
 const repaired=r.lastRepair?.packages?.join(', ');
 const text=ok?'Verified at 390 and 1440 px'+(repaired?' · Restored '+repaired:''):why||'North Star can restore missing approved packages once and retry the check.';
 return '<div class="runtimeBox '+(ok?'healthy':'')+'"><div><b>'+ic(ok?'check':'hold')+(ok?'UI verifier ready':'Check the verification environment')+'</b><small>'+esc(text)+(r.checked?' · '+when(r.checked*1000):'')+'</small></div>'+buildButton('runtime',ok?'Recheck tools':'Check & repair','link',disabled)+'</div>';
}
function candidateUI(ui){
 if(!ui)return '';
 const text=ui.error?'The verifier could not run. Check the environment.':(ui.ok?'Passed':ui.red+' blocking findings')+' · '+ui.amber+' warnings · 390 and 1440 px'+(ui.rules?.length?' · '+ui.rules.join(', '):'');
 return '<div class="between candidateUI"><b>UI check on the edits</b><span class="'+(ui.ok?'passed':'gold')+'">'+esc(text)+'</span></div>';
}
function correctRoute(m){
 return m?.host===pilotHost()&&m?.scope==='project/'+notes&&m.profile===1&&/^(primary|[a-f0-9]{32})$/.test(m.slot||'primary')&&m.model===(a.runs?.notesRoute?.targets?.find(t=>t.host===m.host)?.target?.model||a.fleet?.notesTarget?.model||'gpt-6.2-sol')&&m.effort==='high';
}
const short=v=>esc((v||'').slice(0,9));
const buildButton=(op,title,css='outline',disabled=false)=>'<button class="'+css+'" data-build="'+op+'" '+(disabled||buildTask?'disabled':'')+'>'+title+'</button>';
function repairAction(b){
 if(closedTrackerHold(b))return buildButton('history','Run history','outline');
 const host=a.fleet?.machines.find(m=>m.host===pilotHost());
 if(!host)return '<span>Loading machine assignment…</span>';
 if(!correctRoute(host))return '<button class="primary" data-host="'+pilotHost()+'">Configure machine</button>';
 const busy=b.operation||buildTask||a.runs.reserved[pilotHost()]||a.runs.occupied?.includes(pilotHost());
 const label=buildTask==='plan'?'Checking repair…':busy?'Machine busy':'Review repair';
 return (buildError?'<span role="alert">'+esc(buildError)+'</span>':'')+buildButton('plan',label,'primary',!!busy);
}
function buildHistory(b){
 const info=b.info;
 const runs=info.history.map(x=>'<div class="logRow"><b>'+esc(x.state==='held'?(['search-focus','owner-decision','requirements'].includes(x.reason)?'Decision needed':x.reason==='cycle-limit'?'Build cycle limit':environmentReasons[x.reason]?'Environment · '+x.reason:x.reason==='checks'||x.reason==='review'?'Implementation':'Stopped'):x.state==='qa-ready'?'QA receipt':'Started')+'</b><code>'+short(x.run)+'</code><span>'+esc(x.sessions??'—')+(x.sessions===1?' session':' sessions')+'</span><small>'+when(x.at*1000)+'</small></div>').join('');
 const sessions=agentSnapshot(b).rows;
 const usage=sessions.filter(row=>row.session).reverse().map(({role,status,session:x})=>'<div class="logRow"><b>'+esc(role==='ship'?'builder':role)+'</b><span>'+esc(status)+' · '+esc(elapsed(x.seconds))+'</span><small>'+Number(x.tokens_in||0).toLocaleString()+' in · '+Number(x.tokens_out||0).toLocaleString()+' out</small><small>'+when(x.at)+'</small></div>').join('');
 const log=b.events.map(x=>'<div class="logRow"><b>'+esc(({runtime:'Verification tools',test:'Recovery checks',checkpoint:'Saved checkpoint',receipt:'Worker receipt','human-qa':'Human QA approved',start:'Approved start',pause:'Pause requested',stop:'Stop requested',reconciled:'Reconciled'})[x.kind]||x.kind)+'</b><span>'+esc(x.detail.state||'')+(x.kind==='test'?esc(x.detail.passed)+'/'+esc(x.detail.total||7):'')+'</span><code>'+short(x.detail.checkpoint||x.detail.head||x.detail.run)+'</code><small>'+when(x.at*1000)+'</small></div>').join('');
 modal('Notes build history','<h3>Build runs on the machine</h3>'+(runs||'No worker receipts yet.')+'<h3>ChatGPT subscription</h3><p class="sub">'+sessionLabel(info)+'. '+(info.cap==='continuous'?'Sessions continue while the run is approved.':'Each run allows up to '+Number(info.cap)+'.')+' Token counts describe model activity. North Star cannot see your remaining ChatGPT quota.</p>'+(usage||'No sessions recorded.')+'<h3>North Star activity</h3>'+(log||'No activity recorded.'),'wide')
}
function releasePanel(b,r){
 const busy=buildTask||b.operation,checking=busy==='reconcile';
 const title=b.control==='pause'&&r.state==='held'?'Pause requested · Report saved':r.state==='qa-ready'?'QA-ready result saved':'Build on hold · Result saved';
 const message=b.uncertain?'Machine release is unconfirmed. Confirming release checks the existing run without restarting it.':
  'Waiting for the worker to confirm it has paused and closed this approval. No action needed.';
 const action=b.uncertain?buildButton('reconcile',checking?'Checking release…':'Confirm release','primary',!!busy):'';
 const meta='Run '+short(r.run)+(r.head?' · Revision '+short(r.head):'')+' · '+esc(when(r.at*1000));
 return '<section class="shipBox" aria-label="Run result"><div class="between"><strong>'+ic('fleet')+' '+pilotHost()+'</strong>'+
  buildButton('history','Run history '+ic('right'),'link')+'</div><h2>'+title+'</h2><small>'+meta+'</small>'+
  '<p role="status">'+(b.uncertain?'':'<span class="launchSpin" aria-hidden="true"></span> ')+message+'</p>'+
  (b.uncertain&&buildError?'<p role="alert">Release is still unconfirmed. The saved result is intact.</p>':'')+action+'</section>';
}
function buildPanel(){
 const b=a.runs?.build;
 if(!b||!a.runs.enabled)return '<p class="sub">Notes builds unavailable in North Star.</p>';
 const saved=pendingRelease(b);
 if(saved)return releasePanel(b,saved);
 const {info:i,job:j,proof:p,uncertain,control}=b;
 const verified=i.verified===true&&completedBuild(b);
 const stale=!verified&&Date.now()/1000-(i.checked||0)>120;
 // A saved checkpoint is revalidated on Review. Don't compete with the user's next click.
 if(!j&&!uncertain&&!b.resumable&&!globalThis.document?.hidden&&!buildTask&&!b.operation&&stale&&Date.now()-lastRead>300000&&!$('dialog').open)
  setTimeout(()=>{if(!globalThis.document?.hidden&&!$('dialog').open&&Date.now()-lastRead>300000&&a.runs?.build===b)buildAction('refresh')},0);
 const op=buildTask||b.operation;
 const progress=({runtime:'Checking tools and restoring missing packages…',test:'Testing a disposable copy…',diff:'Reading changes…',plan:'Checking assignment and subscription…',start:'Reserving the worker…',checkpoint:'Saving your checkpoint…',refresh:'Checking the worker…',reconcile:'Checking for a final receipt…',pause:'Requesting pause…',stop:'Revoking approval…'})[op];
 const missed=j&&b.notice==='offline'&&b.observation?.run===j.run&&b.observation.misses;
 const banner=buildError||(verified&&b.notice==='offline'?'Live status unavailable. Showing the verified revision.':
  missed?'Worker update delayed. Status checks continue.':explanation(b.notice));
 const refresh=buildButton('refresh',ic('refresh')+'Refresh','link',!!op);
 if(!i.checked)return '<section class="shipBox"><h2>Notes search · '+pilotHost()+'</h2><p role="status">'+esc(progress||banner||'Check the worker for unfinished builds.')+'</p>'+refresh+'</section>';
 const last=i.history[0],receipt=last;
 const route=correctRoute(a.fleet?.machines.find(m=>m.host===pilotHost()));
 const count=p.checks?.filter(x=>x.ok).length;
 const phases={ship:i.activity?.repair?'Repairing findings':'Building',sweep:i.activity?.findingsHead&&i.activity.findingsHead!==i.head?'Rechecking fixes':'Sweeping for bugs',verifying:'Running checks',review:'Independent review',recovering:'Repairing'};
 const active=j&&j.state==='running'&&i.active===j.run&&!b.notice&&Date.now()/1000-i.checked<75;
 const phase=active?phases[i.phase]:null;
 let title=uncertain?'Check whether the build stopped':j?(control?control==='stop'?'Stop requested':'Pause requested':phase||({preparing:'Preparing the build machine',running:i.active===j.run&&!active?'Waiting for the machine to respond':'Starting the build',finishing:'Saving the result'})[j.state]):i.active?'Machine in use':verified?(approvedQA(b)?'Human QA approved':'Build complete · Ready for human QA'):i.dirty?'Review unfinished changes':i.phase==='ready'?'Confirm completion evidence':last?'Build stopped':'Prepare the Notes build';
 const pending=!!(op||uncertain||i.active||a.runs.reserved[pilotHost()]||a.runs.occupied?.includes(pilotHost()));
 let help='',actions='';
 if(uncertain){
 if(b.removable){
  title='Build paused';
  help='The worker stopped without a final receipt. You can remove its assignment. The run and pending tracker update will be preserved.';
  actions='<button class="primary" data-host="'+pilotHost()+'">Manage assignment</button>'+buildButton('reconcile','Confirm the run outcome','link');
 }else{
  help='North Star lost contact during the run. Check for a matching worker receipt before releasing the machine.';
  actions=buildButton('reconcile','Confirm the run outcome','primary');
  if(a.runs?.notesRoute?.canDetach&&a.runs.notesRoute.canDetach===b.tracker?.run&&!control){
   title='Build did not start';
   help='You can remove the assignment and use a different machine. This machine will stay reserved until it reconnects.';
   actions='<button class="primary" data-host="'+pilotHost()+'">Manage assignment</button>'+buildButton('reconcile','Check connection','link',!!op);
  }else if(b.notice==='arc-relay'){
   title='Machine connection lost';
   help=messages['arc-relay']+' The reservation is still held. Checking will not launch another build.';
   actions=buildButton('reconcile','Check and release','primary',!!op);
  }
 }
 }else if(j){
 help=(control?'The current step can still finish. North Star will wait for confirmation.':'North Star checks the worker throughout the run. Pause takes effect at a phase boundary.')+' Started '+when(j.at*1000)+'.';
 if(j.state==='running')actions=buildButton('pause',ic('pause')+'Pause','outline',!!control)+buildButton('confirmStop','Stop build','outline',control==='stop');
 }else if(i.active)help='A different run owns this checkout. Refresh for its latest status.';
 else if(verified&&approvedQA(b))help='Approved locally on '+new Date(b.qa.at*1000).toLocaleString()+'. No merge or deployment was performed.';
 else if(verified)help='The automated build is complete. Review revision '+i.head.slice(0,8)+' before accepting it.';
 else if(i.dirty){
 help=i.eligible?'The builder left '+i.dirty+' files uncommitted. Check the edits and save a local checkpoint to continue.':messages.unsafe;
 actions=buildButton('diff',ic('review')+'Review changes','primary',pending||!i.eligible)+buildButton('test',count==null?'Run checks':'Recheck edits','outline',pending||!i.eligible);
 }else if(i.phase==='ready')help=stale||b.notice?'Refresh to verify the latest receipt and checkout.':'No matching North Star receipt for this revision. Compare the worker history and checkout.';
 else{
 const checkpoint=b.events.find(e=>e.kind==='checkpoint'&&e.detail.checkpoint===i.head);
 help=checkpoint?'Checkpoint saved. Review the new run before it uses your subscription.':(messages[i.reason]||'Review the selected models and limits before dispatch.');
 actions=route?buildButton('plan',ic('play')+(last?'Resume /ship':'Start /ship'),'primary',pending):'<button class="primary" data-host="'+pilotHost()+'">Configure machine</button>';
 if(!route)help=messages.assignment;
 }
 if(!j&&!uncertain&&!i.active&&!verified&&i.phase==='stopped'&&environmentReasons[i.reason]){
 title='Build stopped before QA';
 help=environmentReasons[i.reason]+' '+(i.runtime?.ok?'The environment is fixed. This run stays closed.':'Run the tool check before using another session.')+(i.dirty?' The '+i.dirty+' edits are still on the runner.':'');
 }
 if(!j&&!uncertain&&!verified&&cycleStop(i)){
 title=cycleTitle(i);
 help=cycleSummary(i)+(i.dirty?' Review unfinished edits first.':!route?' '+messages.assignment:'');
 }
 if(!j&&!uncertain&&!verified&&humanHold(i)){
  [title,help]=humanHold(i);
 }
 const tools=!j&&!i.active&&!uncertain?runtimePanel(i,pending):'';
 if(!j&&!i.active&&!uncertain&&!i.verified&&i.reason==='repair-budget'&&i.activity?.findingsCurrent){
 title='Repair paused';
 help=i.limit==='continuous'?'The previous run stopped at its session cap. The cap is gone. Resume to repair the saved findings, rerun checks and request fresh review.':'The previous run needed three more sessions for repair, sweep and review. The checkout and findings are saved.';
 }
 if(!j&&!uncertain&&i.phase==='stopped'&&!humanHold(i)&&i.reason==='unknown'&&i.history?.[0]?.state==='held'){
  title='Build paused for attention';
  help='The receipt confirms a hold. Its reason is unavailable. Inspect the worker evidence before retrying.';
 }
 if(b.resumable&&!j&&!uncertain){
  title='Build paused';
  help='Continue with the current account or switch profiles at this checkpoint.';
  actions=buildButton('plan','Resume build','primary',pending)+'<button class="outline" id="pausedDetails">Hand off</button>';
 }
 const closed=closedTrackerHold(b);
 if(closed&&!i.dirty){
  const reviewHold=['review-browser','review-held'].includes(i.reason)&&humanHold(i);
  const affected=reviewHold&&(b.tracker.events||[]).filter(e=>e.stage==='held').flatMap(e=>e.tasks||[]).join(', ');
  title=reviewHold?reviewHold[0]:pauseSummary(b)?.saved?'Paused · Check worker':'Check pending Linear updates';
  help=reviewHold?((affected?affected+' · ':'')+reviewHold[1]):closed;
  actions=reviewHold?'':pauseSummary(b)?.saved?'<button class="outline" id="pausedDetails">View handoff</button>':route?'<button class="outline" data-host="'+pilotHost()+'">Manage assignment</button>':'';
 }
 if(i.activity?.failedCheck?.label&&i.activity.checks==='failed')help+=' Failed check · '+i.activity.failedCheck.label;
 const launching=j&&launchProgress(b,j.run);
 if(launching?.stalled){
  title=launching.title;
  help=launching.detail;
  actions=j?.state==='running'?buildButton('confirmStop','Stop stalled launch','outline',!!op):'';
 }else if(!j&&!uncertain&&b.notice==='inspection-timeout'){
  title='Launch timed out';
  help=messages['inspection-timeout'];
 }
 const inline=launching&&!launching.stalled?'<div class="launchInline" role="status"><span class="launchSpin" aria-hidden="true"></span><div><b>'+esc(launching.title)+'</b><small>'+esc(launching.detail)+'</small></div></div>':'';
 const fresh=newNotesProject(b);
 const map=inline+(fresh||launching?.stalled?'':orbit(b));
 const checks=p.checks?'<details class="proofList" id="candidateChecks" '+($('candidateChecks')?.open?'open':'')+'><summary>'+count+'/'+p.checks.length+' recovery checks passed · disposable copy</summary>'+p.checks.map(x=>'<div class="between"><span>'+esc(checkTitles[x.name]||x.name)+'</span><small class="'+(x.ok?'passed':'gold')+'">'+(x.ok?'Passed':'Failed')+' · '+esc(elapsed(x.seconds))+'</small></div>').join('')+'<small>These checks cover the edits only. The worker still needs to run its sweep and independent review.</small></details>':'';
 const first=i.ledger.filter(x=>x.launched).at(-1);
 return map+'<section class="shipBox"><div class="between"><strong>'+ic('fleet')+' Notes search · '+pilotHost()+'</strong>'+refresh+'</div><h2>'+esc(title)+'</h2><p>'+esc(help)+'</p>'+
 tools+'<div class="flex">'+actions+(i.head&&!b.previewAvailable&&route?'<button class="outline" id="local">Run locally</button>':'')+'</div><div role="status" class="shipMsg">'+esc(progress||banner||(stale?'Last known status. Refresh to confirm.':a.runs.reserved[pilotHost()]?'Reserved for SSH. Release the reservation in Machines.':''))+'</div>'+
 checks+candidateUI(p.ui)+
 (verified?'<details><summary>Completed checks and review evidence</summary><p>Head <code>'+esc(i.head)+'</code></p><p>Verification digest <code>'+esc(receipt.proof)+'</code></p></details>':'')+
 (fresh?'<div class="shipMeta"><small>ChatGPT subscription · '+(i.limit==='continuous'?'No daily session cap':sessionLabel(i))+'</small></div>':
 '<div class="between shipMeta"><small>ChatGPT · '+sessionLabel(i)+(first?' · Last session '+Math.floor(first.seconds/60)+'m '+Math.floor(first.seconds%60)+'s':'')+'</small>'+buildButton('history','Run history '+ic('right'),'link')+'</div>')+'<small>Head '+short(i.head)+' · Engine '+short(i.engine)+' · Updated '+when(i.checked*1000)+'</small></section>';
}
function diffView(d){
 const files=d.files.map((x,n)=>'<details class="patch" '+(n===0?'open':'')+'><summary>'+esc(x.name)+'</summary><pre tabindex="0">'+x.diff.split('\n').map(l=>'<span class="'+(l.startsWith('+')?'added':l.startsWith('-')?'removed':'')+'">'+esc(l)+'</span>').join('\n')+'</pre></details>').join('');
 const policy=d.policy;
 const warn=policy.blocked?messages.strict:policy.manual?policy.lines+' counted lines exceed the automatic limit of '+policy.limit+'. Review all files before approving a manual checkpoint.':'Check all files before saving.';
 modal('Review changes','<p>'+esc(warn)+'</p>'+files+(d.token?'<p>After approval, North Star saves these edits as one local commit on <code>codex/notes-search</code>. The machine stays paused. Nothing is pushed.</p><label class="attest"><input type="checkbox" id="attest">I reviewed all '+d.files.length+' files and approve this checkpoint.</label><button class="primary" id="savePoint" disabled>Save reviewed checkpoint</button>':policy.blocked?'':'<p>All configured checks and UI verification must pass before saving. Review any findings on the build page.</p>'+buildButton('test','Run checks','primary')),'wide');
 if(d.token){
 $('attest').onchange=()=>{$('savePoint').disabled=!$('attest').checked};
 $('savePoint').onclick=()=>{if($('attest').checked)buildAction('checkpoint',d.token)};
 }
}
function confirmBuild(d){
 const info=a.runs?.build?.info;
 const tracker=d.tracker;
 const connected=d.channel==='linear-progress';
 if((connected&&(!tracker||tracker.channel!==d.channel||!Array.isArray(tracker.tasks)||!Array.isArray(tracker.parents)||tracker.tasks.length!==6||tracker.parents.length!==3||!(/^[0-9a-f]{64}$/).test(tracker.digest)))||
   (!connected&&(tracker||a.runs?.build?.tracker||d.channel&&d.channel!=='local'))){
   modal('Approval unavailable','<p>Refresh to check the Linear permission scope.</p>');return
 }
 const resume=!!info?.history?.length;
 const activity=info?.head===d.head?info.activity:null;
 const count=activity?.findingsCurrent&&activity.findingsHead===d.head?activity.findings?.length:0;
 const title=d.handoff&&d.resuming?'Switch to '+d.account+'?':d.handoff?'Hand off Notes search?':resume?'Resume Notes search?':'Start Notes search?';
 const action=d.resuming?(d.handoff?'Approve handoff & resume':'Approve & resume'):connected?'Approve build &amp; Linear updates':d.handoff?'Approve &amp; hand off':resume?'Approve &amp; resume':'Approve &amp; start';
 const task=count?'Repair '+count+' saved finding'+(count===1?'':'s')+', rerun checks and request independent review.':
  (resume?'Continue from the saved revision':'Build Notes search')+', run checks and request independent review.';
 const roles={ship:'Builder',sweep:'Sweep',review:'Independent review',repair:'Escalated repair'};
 const targets=Object.entries(d.targets).map(([key,v])=>
  '<dt>'+esc(roles[key]||key)+'</dt><dd>'+esc(modelTitles[v.model]||v.model)+' · '+esc(v.effort)+'</dd>').join('');
 const limits=d.cycleLimit==='continuous'?'Up to 24 hours · Automatic repairs and rechecks':d.available==='continuous'?'Up to 24 hours · No local session cap':
  'Up to 4 hours · '+esc(d.available)+' sessions available';
 const details='<details class="approvalDetails"><summary>Models and run details'+ic('down')+'</summary>'+
  '<dl>'+targets+'</dl>'+(d.targets.repair?'':'<p>Routine repairs use the builder. A stronger model is unavailable for escalation.</p>')+'<dl><dt>Branch</dt><dd>'+esc(d.branch)+'</dd><dt>Revision</dt><dd>'+short(d.head)+
  '</dd><dt>Engine</dt><dd>'+short(d.engine)+'</dd></dl>'+
  '<p class="passed">'+ic('check')+'UI verifier passed at 390 and 1440 px</p>'+
  (d.cycleLimit==='continuous'?'<p>No fixed build, sweep or review count. A repeated failure after escalation, conflicting requirements or an expired approval can stop the run.</p>':'')+
  '<p>North Star verifies subscription access before launch. Provider quotas apply. Pause and stop take effect between worker steps.</p></details>';
 modal(title,
  '<p class="approvalHost">'+ic('fleet')+pilotHost()+' · Codex '+esc(d.account||'Primary')+'</p>'+
  (d.resuming?'':'<p class="approvalTask">'+task+'</p>')+
  (d.resuming?'<p class="resumeSummary">Resume at '+esc(d.head.slice(0,8))+' with prior reviews intact.</p>':'')+
  (!d.resuming&&d.builders!==undefined&&d.builders!==null?'<p>Max parallel builders · '+esc(d.builders==='auto'?'Auto':d.builders)+'</p>':'')+
  (count?'<details class="approvalDetails"><summary>View '+count+' findings'+ic('down')+'</summary>'+repairList(activity.findings,esc)+'</details>':'')+
  (d.ownerGuidance?'<details class="reviewDirection"><summary>Instructions for the builder</summary><p>'+esc(d.ownerGuidance)+'</p></details>':ctx.direction?.()?'<p class="draftNotice">Your local draft is excluded from this approval.</p>':'')+
  '<ul class="approvalTerms"><li>'+ic('user')+'ChatGPT subscription only</li><li>'+ic('clock')+limits+'</li>'+
  (connected?'</ul>'+(d.resuming&&tracker.assignments?resumeTerms(d,esc):linearTerms(tracker,esc)):'<li>'+ic('doc')+'<span>Local edits and commits only. No push, merge or Linear updates.</span></li></ul>')+
  details+'<div class="approvalActions"><button id="cancelShip">Cancel</button>'+
  '<button class="outline" id="steerInstead">'+(d.handoff?'Edit handoff':d.ownerGuidance?'Edit guidance':'Steer build')+'</button>'+
  '<button class="primary" id="confirmShip">'+action+'</button></div>','shipApproval');
 $('cancelShip').onclick=close;
 $('steerInstead').onclick=()=>d.handoff?ctx.switchBuilder():ctx.steerFeature(true);
 $('confirmShip').onclick=()=>buildAction('start',d.token,connected?tracker.digest:null);
}
async function buildAction(op,token,linearApproval){
 if(pendingRelease(a.runs?.build)&&!['history','reconcile','refresh'].includes(op))return;
 if(buildTask||a.area!=='loops'||a.scope!==notes||ctx.sim)return;
 if(op==='history')return buildHistory(a.runs.build);
 const closed=closedTrackerHold(a.runs?.build);
 if(closed&&(op==='plan'||op==='start')){
  modal('Checking where the build can resume','<p>'+esc(closed)+'</p>');
  return;
 }
 if(op==='confirmStop'){const run=a.runs.build.job?.run;modal('Stop this build?','<p>Revoke this run’s approval and preserve its edits. A running model call may finish before the worker stops. Continuing requires a new approval.</p>'+'<button class="primary" id="stopConfirmed">Revoke and stop</button>');$('stopConfirmed').onclick=()=>buildAction('stop',run);return}
 if($('dialog').open){if(op==='refresh')return;close()}
 const waiting=op==='plan'||op==='start';
 const n=waiting?showWait(op):ctx.modalSeq;
 buildTask=op;buildError='';lastRead=Date.now();loops();
 let d;
 try{
 d=await api('build',{project:notes,op,...(op==='start'&&linearApproval?{linearApproval}:{}),...(['pause','stop'].includes(op)?{run:token||a.runs.build.job?.run}:op==='plan'&&token?{handoff:token}:token?{token}:{})});
 if(d.error)buildError=explanation(d.error)||'Worker held the request. Refresh to check its status.';
 }catch{buildError=messages.offline}
 if(waiting){
  buildTask='';
  const visible=n===ctx.modalSeq&&waitVisible();
  if(buildError||!d){
   if(visible){
    const returnToPicker=op==='plan'&&token?.slot&&a.runs?.build?.resumable;
    finishWait();
    modal(op==='plan'?'Could not prepare approval':'Check the run status',
     '<p role="alert">'+esc(buildError||messages.offline)+'</p>'+(op==='start'?'<p>Check the worker before submitting again.</p>':'')+
     '<button id="closeWaitError" class="outline">Close</button>'+
     (returnToPicker?'<button id="reviewAgain" class="primary">Back to handoff</button>':''),'launchWait');
    $('closeWaitError').onclick=close;
    if(returnToPicker)$('reviewAgain').onclick=()=>ctx.switchBuilder();
   }
   if(d?.error==='assignment')api('fleet').then(f=>{a.fleet=f}).catch(()=>{});
  }else if(op==='plan'){
   if(visible){finishWait();confirmBuild(d)}
  }else if(visible){
   startup.run=d.run;
   $('modal-title').textContent='Preparing the worker';
   $('launchDetail').textContent='Approval received. Checking the worker on '+pilotHost()+'.';
   $('launchTrail').dataset.step='1';
  }
  if(a.area==='loops'&&a.scope===notes&&!ctx.sim)loops();
  poll();
  return !buildError&&!!d;
 }
 try{
 const data=await api('runs');a.runs=data;
 if(op==='refresh'||op==='reconcile'||op==='pause'&&!data.build?.job||data.notesRoute?.rev>a.fleet?.rev||d?.error==='assignment')a.fleet=await api('fleet');
 }catch{buildError=messages.offline}
 buildTask='';
 if(a.area!=='loops'||a.scope!==notes||ctx.sim)return;
 loops();poll();
 if(buildError||n!==ctx.modalSeq||!d)return false;
 if(op==='diff')diffView(d);
 if(op==='checkpoint')toast('Checkpoint saved. Review the run to resume.');
 return true;
}
return {buildPanel,buildAction,correctRoute,explanation,repairAction,syncLaunch};
}
