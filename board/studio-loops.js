"use strict";

// The demo handoff never participates in imported or served snapshots.
const exampleLoop = {
  id:'example', issue:'DEMO-101', status:'builder-fixing', round:2,
  sha:'ad7132f', reds:1, ambers:0, nextStep:'Builder applies review fixes.',
  seats:[{id:'Mira',role:'Builder'}, {id:'Lin',role:'Verifier'}]
};

const loopStages = new Map([
  ['builder-fixing','Awaiting builder fix'], ['verifying','Verifying'],
  ['verification-observed','Verification observed'], ['paused','Paused'],
  ['waiting','Waiting'], ['unknown','Stage unknown']
]);

function renderLoops() {
  const illustrative=mode==='demo';
  const disconnected=document.body.classList.contains('disconnected');
  const connected=mode==='live' && data.pc && Array.isArray(data.loops) && !disconnected && !data.paused;
  const rows=get('loopRows');
  const prior=rows.contains(document.activeElement)?document.activeElement.dataset.key:null;
  const loops=illustrative?[exampleLoop]:(data.loops || []).filter(item=>item && typeof item==='object');
  const observed=item=>connected && item.active===true && item.provenance?.active==='native-pc';
  const count=loops.filter(observed).length;
  const status=get('loopStatus');
  let label=count+' active verification loop'+(count===1?'':'s');
  if (illustrative) label='Illustrative handoff';
  else if (data.paused) label='Production paused';
  else if (!connected) label='Live status unavailable';
  else if (!count) label='No active verification loops';
  if (status.textContent!==label) status.textContent=label;
  status.className=count?'working':data.paused?'review':'';

  rows.replaceChildren();
  loops.sort((a,b)=>Number(observed(b))-Number(observed(a)));
  loops.forEach((item,index)=>{
    const text=value=>typeof value==='string'?value.trim():'';
    const issue=text(item.issue);
    const ticket=issue && data.items.find(i=>i.id===issue);
    const li=el('li',null,'loop');
    const summary=el('div'), stage=el('div'), seats=el('div'), findings=el('div');
    const key=text(item.id) || issue || String(index);
    function entry(target,worker,label,style) {
      const node=el(target?'button':'span',label,style);
      if (target) {
        node.dataset.key=key+'-'+style+'-'+keyFor(target);
        node.onclick=()=>inspect(target,worker);
      }
      return node;
    }
    summary.append(entry(ticket,false,issue || 'Ticket unlinked','loop-issue ticket'));
    if (ticket && usefulIssue(ticket)) summary.append(el('small',ticket.title));
    const live=observed(item);
    if (live) stage.append(el('strong','Active · Local Codex turn','observed'));
    const recorded=item.provenance?.status==='saved-state' || (!item.active && !item.provenance?.status);
    if (recorded || illustrative) {
      const title=loopStages.get(item.status) || 'Stage unknown';
      stage.append(el('strong',(illustrative?'Example':'Recorded')+' · '+title,item.status==='builder-fixing'?'review':''));
    } else if (!live) stage.append(el('strong',data.paused?'Paused':'Last observation'));
    const next=text(item.nextStep);
    if (next && !(data.paused && item.status!=='paused')) stage.append(entry(ticket,false,'Next · '+next,'loop-next'));

    for(const seat of Array.isArray(item.seats)?item.seats:[]) {
      if (!seat || !text(seat.id) || (data.paused && seat.source!=='saved-state')) continue;
      const worker=data.workers.find(w=>keyFor(w)===seat.id);
      const role=text(seat.role) || 'Worker';
      const name=worker?.name || (seat.source==='saved-state'?'Recorded assignment':'Worker unavailable');
      const activeSeat=connected && seat.active===true && seat.source==='native-pc' && worker && active(worker);
      const person=entry(worker,true,role+' · '+name+(activeSeat?' · active':''),'loop-seat');
      if (activeSeat) person.classList.add('observed');
      seats.append(person);
    }
    if (!seats.childElementCount) seats.append(el('small','No linked workers'));

    const valid=n=>Number.isSafeInteger(n) && n>=0;
    if (valid(item.round)) findings.append(el('strong','Round '+item.round));
    const sha=text(item.sha);
    if (sha) {
      const revision=el('code','Reviewed '+sha.slice(0,12));
      revision.title=sha;
      findings.append(revision);
    }
    const counts=el('span');
    for (const [value,color] of [[item.reds,'red'],[item.ambers,'amber']]) {
      if (!valid(value)) continue;
      if (counts.childElementCount) counts.append(' · ');
      counts.append(el('small',value+' '+color,value?color:''));
    }
    if (counts.childElementCount) findings.append(counts);
    if (!findings.childElementCount) findings.append(el('small','Review details unavailable'));
    li.append(summary,stage,seats,findings);
    rows.append(li);
  });
  if (prior) {
    const button=[...rows.querySelectorAll('button')].find(node=>node.dataset.key===prior);
    (button || get('all')).focus({preventScroll:true});
  }
}
