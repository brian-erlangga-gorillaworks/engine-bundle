// Render the actual Verification controller with the live feature and old
// rehearsal records present in the same API response.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const load=name=>fs.readFileSync(path.join(__dirname,'../../board/runners',name),'utf8');
const desk=load('desk.js');
const controller=desk.slice(desk.indexOf('function evidenceMap()'),desk.indexOf('async function verify()'));
const page={innerHTML:'',querySelector:()=>null};
const build={info:{head:'starter',starter:'starter',phase:'not-started',limit:'continuous',used:36,
 checked:Date.now()/1000,ledger:[],history:[],engine:'engine',revisions:[]},
 tracker:{state:'planned',channel:'linear-progress',tasks:['MAR-1094'],parents:[],events:[]},
 proof:{},events:[],job:null};
const a={scope:'notes',runs:{enabled:true,records:[{app:true,status:'passed'}],reserved:{},build},
 data:{review:{qa:{head:'other-project'},trust:'proven'}},
 fleet:{machines:[{host:'minisforum2',profile:1,model:'gpt-6.2-sol',effort:'high',scope:'project/notes'}]}};
const source=load('desk-build.js')+'\n'+controller;
const render=new Function('a','page',source+`
 const notes='notes',esc=String,ic=()=>'',when=String,$=id=>id==='page'?page:null;
 const sim=null,checkingPilot=false,document={},direction=()=>'',top=(name,tools)=>name+tools;
 let proofSelection={scope:null,key:''};
 function agentOrbit(){return ()=>'AGENT_VIEW'}
 function usagePanel(){return ''}
 function agentLimitsButton(){return 'Agent limits'}
 function pilotStatus(){return 'DIAGNOSTICS'}
 function watchEvidence(){}
 function humanHold(){return null}
 function cycleStop(){return false}
 function roundChart(){return 'CURRENT_ROUNDS'}
 function appEvidence(){return 'CURRENT_REVISIONS'}
 function verificationPanel(data){if(data.trust||data.report)throw Error('Unrelated QA report');return 'CURRENT_PROOF'}
 function requestAnimationFrame(){}
 const {buildPanel,repairAction}=notesControls({a,notes,esc,ic,when,$});
 return ()=>{loops();return page.innerHTML};
`)(a,page);
const runs=a.runs;
a.runs=null;
assert.match(render(),/Waiting for worker status/);
a.runs=runs;
const empty=render();
assert.match(empty,/Start .ship/);
assert.match(empty,/DIAGNOSTICS/);
assert.doesNotMatch(empty,/Practice|Rehearsal|Run history|CURRENT_|AGENT_VIEW|36 sessions|Linear progress|other-project/);
build.uncertain=true;
assert.match(render(),/Confirm the run outcome/);
build.removable=true;
assert.match(render(),/Manage assignment/);
build.removable=false;
build.uncertain=false;
build.tracker={...build.tracker,state:'recorded',run:'r',events:[{writes:['MAR-1094'],stage:'unit-build',head:'starter',seq:1}]};
build.detached=true;
a.fleet.machines=[];
assert.match(render(),/No active build/);
assert.doesNotMatch(render(),/CURRENT_|AGENT_VIEW|Linear progress|Start .ship|Run history/);
build.uncertain=true;
assert.match(render(),/Confirm the run outcome/);
build.detached=false;
build.uncertain=false;
assert.match(render(),/In Progress/);
build.info={...build.info,phase:'review',head:'fresh',revisions:[{head:'fresh'}]};
const active=render();
for(const part of ['AGENT_VIEW','CURRENT_ROUNDS','CURRENT_PROOF','CURRENT_REVISIONS','Run history'])assert.ok(active.includes(part));
assert.doesNotMatch(active,/Rehearsal|minisforum4|other-project|Old mock checks/);
console.log('Fresh workspace, waiting, uncertainty, new ticket and review evidence passed');

build.job={run:'r',state:'finishing'};
build.closeout={run:'r',head:'ef99be508',state:'qa-ready',at:1780000000};
build.info.active='r';
build.info.activity={agents:[{ticket:'MAR-1094',role:'builder'}]};
const pending=render();
assert.match(pending,/QA-ready result saved/);
assert.match(pending,/ef99be50/);
assert.ok(pending.indexOf('QA-ready result saved')<pending.indexOf('Linear progress'));
assert.match(pending,/CURRENT_REVISIONS/);
assert.doesNotMatch(pending,/AGENT_VIEW|CURRENT_PROOF|Building|data-build="(plan|start|pause|reconcile)"|Ready for human QA/);
build.job=null;
build.notice='uncertain';
build.uncertain=true;
const lost=render();
assert.match(lost,/Machine release is unconfirmed/);
assert.match(lost,/data-build="reconcile"[^>]*>Confirm release/);
assert.doesNotMatch(lost,/Worker occupied|lost contact|Resume .ship|Start .ship|AGENT_VIEW/);
build.closeout.state='held';
assert.match(render(),/Build on hold · Result saved/);
assert.doesNotMatch(render(),/QA-ready result saved/);
build.closeout.run='old';
build.job={run:'different',state:'running'};
build.uncertain=false;
assert.doesNotMatch(render(),/Result saved/i);
console.log('Saved receipts, pending release, stale agents and manual confirmation passed');
