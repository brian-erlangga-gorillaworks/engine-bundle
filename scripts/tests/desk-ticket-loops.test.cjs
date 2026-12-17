const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const js=fs.readFileSync(path.join(__dirname,'../../board/runners/desk-build.js'),'utf8');
const draw=new Function(js+';return ticketLoops')();
const esc=x=>String(x).replaceAll('<','&lt;').replaceAll('>','&gt;');
const now=Date.now()/1000,run='abc',ticket='DEMO-780',other='DEMO-21';
const head='a'.repeat(40),base='b'.repeat(40),fix='d'.repeat(40);
const tracker={tasks:[ticket,other],run},job={run};
const agents=[{ticket,role:'review',model:'R'},{ticket:other,role:'builder',model:'B'}];
const info={active:run,checked:now,history:[{run}],activity:{agents}};
const render=(data={},opts={})=>draw({tracker,job,info:{...info,...data},...opts},esc);
assert.match(render(),/Builders 1 · Reviewers 1/);
assert.match(render(),/No review result yet/);
agents[1].role='review';
assert.match(render(),/Builders 0 · Reviewers 2/);
agents[0].role='builder';agents[1].role='builder';
assert.match(render(),/Builders 2 · Reviewers 0/);
for(const stale of [{checked:now-80},{checked:now+5},{paused:true},{active:'other'},{history:[{run:'old'}]}])
 assert.doesNotMatch(render(stale),/Active now/);
for(const stale of [{notice:true},{detached:true},{uncertain:true},{job:null},{job:{run:'else'}}])
 assert.doesNotMatch(render({},stale),/Active now/);
const change={ticket,head,base,verdict:'changes',counts:{red:1,yellow:1,blue:0}};
const clean={ticket,head:fix,base,verdict:'clean',counts:{red:0,yellow:0,blue:1}};
const ledger=[{spell:'ship',head,outcome:'done'},{spell:'review',...change,roundFindings:[{title:'<bad>',level:'red',evidence:'retry'}]},
 {spell:'ship',head:fix,outcome:'done'},{spell:'review',...clean},{spell:'review',...clean}].map(s=>({...s,launched:true,ticket}));
const ticketRounds=[change,clean,clean];
const ticketReviews=ticketRounds.map((r,n)=>({...r,grades:r.counts,checks:['test'],integrated:n===2?'c'.repeat(40):null}));
const body=render({active:null,ticketRounds,ticketReviews,ledger},{job:null});
const multi={run,tasks:['DEMO-101','DEMO-102','DEMO-103'],assignments:{[ticket]:['DEMO-101','DEMO-102'],[other]:['DEMO-103']}};
const lanes=render({},{tracker:multi});
assert.match(lanes,/DEMO-101 · DEMO-102/);
assert.match(lanes,/Builders 2/);
assert.equal((lanes.match(/class="ticketLane"/g)||[]).length,2);
assert.match(body,/Build 1.*Review 1.*1 red.*1 yellow.*&lt;bad&gt;.*Build 2.*Review 2.*Review 3.*Integrated at/);
assert.equal((body.match(/Passed checks/g)||[]).length,3);
assert.doesNotMatch(body,/Active now|<bad>|Review 4/);
assert.doesNotMatch(render({ticketRounds}),/Integrated|Passed checks/);
assert.doesNotMatch(render({history:[{run},{run:'previous'}],ledger}),/Build 1|retry/);
console.log('Concurrent tickets, independent passes, repairs, receipts and stale data passed');
