// Delayed plan and startup use the real controller with a simulated local API.
// No browser, network, account access or model launch.
const fs=require('node:fs'),assert=require('node:assert/strict');
const source=fs.readFileSync(require('node:path').join(__dirname,'../../board/runners/desk-build.js'),'utf8');
const {notesControls,launchProgress,launchClock}=new Function('agentOrbit',source+';return {notesControls,launchProgress,launchClock}')(()=>()=>{});
assert.equal(launchClock(1000,71000),'1:10');
const old={active:'old',history:[],phase:'ship',activity:{agents:[{role:'builder'}]},checked:Date.now()/1000};
const b={info:old,job:{state:'preparing',run:'new'}};
assert.equal(launchProgress(b,'new').step,1);
b.job.state='running';
assert.equal(launchProgress(b,'new').step,2);
b.info={...old,active:'new',checked:Date.now()/1000-100};
assert.match(launchProgress(b,'new').title,/Waiting for the machine to report progress/);
b.info.checked=Date.now()/1000;
assert.equal(launchProgress(b,'new'),null);
b.info.activity={agents:[]};
b.info.phase='stopped';
assert.equal(launchProgress(b,'new').step,2);
b.info.activity.checks='running';
assert.equal(launchProgress(b,'new'),null);
b.control='stop';
assert.equal(launchProgress(b,'new'),null);
function fake(){
 const els={},calls=[],packets=[];
 const $=id=>els[id]??={dataset:{}};
 const dialog=$('dialog');
 dialog.classList={contains:c=>dialog.kind===c};
 let finish;
 const ctx={a:{scope:'notes',area:'loops',runs:{build:{info:{history:[{}]},job:null}}},notes:'notes',modelTitles:{},
  esc:String,ic:String,modalSeq:0,$,toast(){},loops(){},poll(){},
  api(path,data){assert.equal(path,'build');packets.push(data);calls.push(data.op);return new Promise(resolve=>{finish=resolve})},
  modal(title,html,kind){$('modal-title').textContent=title;Object.assign(dialog,{html,open:true,kind});return ++ctx.modalSeq},
  close(){dialog.open=false;ctx.modalSeq++}};
 const app=notesControls(ctx);
 return {app,ctx,dialog,$,calls,packets,reply:d=>finish(d)};
}
const plan={targets:{},head:'abcdef12',branch:'test',engine:'test',available:'continuous',cycleLimit:'continuous',token:'example'};
(async()=>{
 {
  const {app,ctx,calls,dialog}=fake();
  const build=ctx.a.runs.build;
  build.info.history=[{state:'held',run:'demo'}];
  build.tracker={state:'closed',channel:'linear-progress',run:'demo',events:[{stage:'held',tasks:['DEMO-2']}]};
  assert.match(app.repairAction(build),/Run history/);
  await app.buildAction('plan');
  await app.buildAction('start','stale');
  assert.deepEqual(calls,[]);
  assert.match(dialog.html,/DEMO-2/);
  assert.match(dialog.html,/Refresh Build & tests to check the last worker report/);
 }
 const {app,ctx,dialog,$,calls,reply}=fake();
 const request=app.buildAction('plan');
 assert.equal(dialog.kind,'launchWait');
 assert.match(dialog.html,/Connecting through Azure Arc/);
 await app.buildAction('plan');
 assert.deepEqual(calls,['plan']);
 reply(plan);
 await request;
 assert.equal(dialog.kind,'shipApproval');
 assert.match(dialog.html,/Approve &amp; resume/);
 const approval=$('confirmShip').onclick();
 assert.equal(dialog.kind,'launchWait');
 assert.equal($('modal-title').textContent,'Sending approval');
 reply({run:'new'});
 await approval;
 assert.equal($('modal-title').textContent,'Preparing the worker');
 const change=(job,info=old)=>{
  ctx.a.runs.build={job,info};
  app.syncLaunch(ctx.a.runs.build);
 };
 change({state:'running',run:'new'});
 assert.match($('modal-title').textContent,/first agent/);
 assert.equal(dialog.open,true);
 change({state:'running',run:'new'},{...old,active:'new'});
 assert.equal(dialog.open,false);
 assert.deepEqual(calls,['plan','start']);
 const hidden=fake();
 const slow=hidden.app.buildAction('plan');
 hidden.$('dismissLaunch').onclick();
 hidden.reply(plan);await slow;
 assert.equal(hidden.dialog.open,false);
 const failed=fake();
 const offline=failed.app.buildAction('plan');
 failed.reply({error:'offline'});await offline;
 assert.match(failed.dialog.html,/role="alert"/);
 assert.doesNotMatch(failed.dialog.html,/launchSpin/);
 assert.equal(failed.$('modal-title').textContent,'Could not prepare approval');
 console.log('Launch state, delayed confirmation, stale report, dismissal, duplicate and failure assertions passed');
})().catch(err=>{console.error(err);process.exit(1)});

{
 const body=require('node:fs').readFileSync(require('node:path').join(__dirname,'../../board/runners/desk-build.js'),'utf8');
 const {handoffDraft,handoffBlock}=new Function(body+';return {handoffDraft,handoffBlock}')();
 const info={head:'abc',activity:{findingsHead:'different',findingsCurrent:true,findings:[{id:'wrong-id'}]},builderNote:'Original report',phase:'stopped',paused:true,checked:Date.now()/1000};
 const prompt=handoffDraft(info);
 assert.match(prompt,/Original report/);
 assert.match(prompt,/plan.md/);
 assert.doesNotMatch(prompt,/wrong-id/);
 assert.equal(handoffBlock({info,handoffVersion:1}),'');
 assert.match(handoffBlock({info,job:{}}),/stop/);
 assert.match(handoffBlock({info:{...info,dirty:1}}),/unfinished/);
 assert.match(handoffBlock({info:{...info,reason:'provider-limit'}}),/reset/);
}

(async()=>{
 const {app,ctx,dialog,$,reply,packets}=fake();
 const tracker={channel:'linear-progress',tasks:['MAR-1094','MAR-1095','MAR-1097','MAR-1098','MAR-1100','MAR-1101'],parents:['MAR-1093','MAR-1096','MAR-1099'],digest:'a'.repeat(64)};
 ctx.a.runs.build.tracker=tracker;
 let req=app.buildAction('plan');
 reply(plan);await req;
 assert.match(dialog.html,/Refresh to check/);
 req=app.buildAction('plan');
 reply({...plan,channel:tracker.channel,tracker});await req;
 for(const tag of [...tracker.tasks,...tracker.parents,'agent-ready','agent-blocked','reason comment','Done','In Review'])assert.ok(dialog.html.includes(tag),tag);
 assert.doesNotMatch(dialog.html,/or Linear updates/);
 const approval=$('confirmShip').onclick();
 assert.equal(packets.at(-1).linearApproval,tracker.digest);
 reply({error:'changed'});await approval;
 const render=new Function(source+';return notesTracker')();
 const body={tracker:{...tracker,events:[{seq:1,stage:'unit-build',head:'b'.repeat(40),writes:[],tasks:[tracker.tasks[0]]}],state:'pending'},info:{}};
 assert.doesNotMatch(render(body,String),/In Progress/);
 body.tracker.events[0].writes=[tracker.tasks[0]];
 assert.match(render(body,String),/In Progress/);
 const ticket=tracker.tasks[0],grades={red:0,yellow:0,blue:1},head='9'.repeat(40);
 body.info.ticketRounds=[{ticket,head,counts:grades,verdict:'clean'}];
 assert.match(render(body,String),/Integration unconfirmed/);
 assert.doesNotMatch(render(body,String),/passed/);
 body.info.ticketReviews=[{ticket,head,grades,checks:['test'],verdict:'clean',integrated:'f'.repeat(40)}];
 assert.match(render(body,String),/test passed/);
 assert.doesNotMatch(render(body,String),/Integration unconfirmed/);
 assert.equal(render({},String),'');
 console.log('Exact channel approval and confirmed ticket state assertions passed');
})().catch(err=>{console.error(err);process.exitCode=1});
