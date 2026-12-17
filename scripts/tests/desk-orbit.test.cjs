// Offline renderer checks. No network, timer loop or worker.
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const source=fs.readFileSync(path.join(__dirname,'../../board/runners/desk-orbit.js'),'utf8');
const nodes={};
let click;
const press=dataset=>click({target:{closest:()=>({dataset})}});
const root={dataset:{},querySelector(s){return nodes[s]??={}},querySelectorAll(){return []}};
const live=new Function('document','matchMedia','requestAnimationFrame','cancelAnimationFrame',source+';return agentOrbit')(
 {addEventListener(event,cb){if(event==='click')click=cb},getElementById(){return root}},()=>({matches:true}),fn=>{if(fn.name==='attach')fn()},()=>{});
const panel=live({esc:String,ic:String,modelTitles:{},when:String});
const info={checked:Date.now()/1000,active:'current',activity:{cycle:1,agents:[{role:'repair',model:'Sol',effort:'high'}],repair:true},ledger:[],head:'12345678'};
const data={info,job:{run:'current'}};
function render(){panel(data);return nodes['.orbitInfo'].innerHTML}
assert.match(render(),/Builder repairing/);
assert.match(render(),/CYCLE 2/);
info.checked-=120;
assert.doesNotMatch(render(),/Builder repairing|Sol/);
info.checked+=120;
info.activity.agents=[];
info.activity.checks='running';
assert.match(render(),/Running checks/);
info.activity.checks='failed';
assert.match(render(),/Failed/);
info.active=null;
data.job=null;
info.ledger=[{spell:'sweep',head:info.head,hostPassed:true,launched:true}];
info.activity.checks='reported';
assert.match(render(),/Reported/);
assert.doesNotMatch(render(),/Passed/);
info.verified=true;
info.phase='ready';info.paused=true;
info.history=[{state:'qa-ready',head:info.head,run:'complete',proof:'f'.repeat(64)}];
info.activity.checks='passed';
assert.match(render(),/Ready for human QA/);
assert.doesNotMatch(render(),/Reported/);
data.uncertain=true;
assert.doesNotMatch(render(),/Ready for human QA/);
// A resumed run starts a new engine counter but shares the feature's history.
data.uncertain=false;
data.job={run:'resumed'};
info.active='resumed';
info.verified=false;info.paused=false;info.phase='ship';info.history=[];
const old='d00569f2',next='127745a3';
const session=(head,spell,extra={})=>({head,spell,launched:true,outcome:'done',...extra});
info.head=next;
info.ledger=[session(old,'ship'),session(old,'sweep',{bugs:7,clean:false,hostPassed:true}),session(next,'ship')];
const act=info.activity={cycle:1,agents:[{role:'sweep'}],checks:'passed',findingsHead:old,findingsCurrent:false,
 findings:[{id:'B01',title:'Earlier issue',severity:'blocking'}]};
let html=render();
assert.match(html,/Rechecking fixes/);
assert.match(html,/CYCLE 2/);
assert.match(html,/Repair<\/b><span>Under test/);
assert.match(html,/Builder<\/b><span>Changes needed/);
assert.match(html,/Earlier revision · d00569f2/);
assert.ok(html.indexOf('Under test')<html.indexOf('7 findings'));
assert.doesNotMatch(html,/Completed|Verified|B01/);
press({orbitStep:'2'});
assert.match(render(),/Previous revision.*B01/);
press({orbit:'replay'});
press({orbitStep:'0'});
html=render();
assert.match(html,/Builder · Submitted/);
assert.doesNotMatch(html,/7 findings|Changes needed|Under test|B01|data-clock/);
press({orbitStep:'2'});
assert.match(render(),/Changes needed/);
press({orbit:'run'});
info.ledger.push(session(next,'sweep',{bugs:0,clean:true}));
act.agents=[{role:'review'}];
assert.match(render(),/Repair<\/b><span>In review/);
info.ledger.push(session(next,'review',{verdict:'changes'}));
act.agents=[{role:'repair'}];
assert.match(render(),/Repair<\/b><span>Changes needed/);
assert.match(render(),/Changes requested/);
info.ledger.pop();
info.ledger.push(session(next,'review',{verdict:'clean'}));
act.agents=[];
assert.match(render(),/Repair<\/b><span>Reviewed/);
assert.doesNotMatch(render(),/Verified|Ready for human QA/);
data.job=null;
info.active=null;
info.verified=true;
info.phase='ready';info.paused=true;
info.history=[{state:'qa-ready',head:info.head,run:'complete',proof:'f'.repeat(64)}];
assert.match(render(),/Repair<\/b><span>Verified/);
assert.match(render(),/Builder<\/b><span>Changes needed/);
info.verified=false;info.paused=false;info.phase='ship';info.history=[];
info.ledger=[session(next,'ship')];
act.checks='failed';
assert.match(render(),/Checks failed/);
info.ledger.push(session(next,'sweep',{outcome:'blocked'}));
act.checks='passed';
assert.match(render(),/On hold/);
assert.doesNotMatch(render(),/Completed|Verified/);
console.log('Activity state assertions passed');

// Separate illustrations, current-revision evidence and stored QA snapshots.
const {proofHistory,verificationEvidence,verificationPanel}=new Function(source+';return {proofHistory,verificationEvidence,verificationPanel}')();
const sample={job:{run:'n'},info:{head:'new',active:'n',checked:Date.now()/1000,
 activity:{checks:'passed',agents:[{role:'sweep'}],findingsHead:'prior',findings:[{title:'stale'}]},
 ledger:[session('prior','sweep',{bugs:1}),session('new','ship')],
 revisions:[{head:'prior',changes:[],app:'a',reported:true,findings:[{title:'Repeated title'}]},
 {head:'new',changes:[{file:'test/notes.test.mjs',removed:3}],protectedChanges:['verify/search.cjs'],app:'a',reported:true,findings:[{title:'Repeated title'}]}]}};
{
 const test=structuredClone(sample);
 const ticket='DEMO-2074';
 test.info.activity.agents=[{role:'review',ticket}];
 test.info.ledger.push(session('new','review',{ticket,verdict:'clean',outcome:'done'}));
 assert.equal(verificationEvidence(test).gates[2].state,'wait');
 assert.match(verificationEvidence(test).title,/DEMO-2074/);
 test.info.activity.agents=[];
 assert.equal(verificationEvidence(test).gates[2].state,'wait');
 test.info.ledger.push(session('new','review',{verdict:'clean',outcome:'done'}));
 assert.equal(verificationEvidence(test).gates[2].state,'pass');
}
let evidence=verificationEvidence(sample);
assert.equal(evidence.gates[0].state,'pass');
assert.equal(evidence.gates[1].state,'active');
assert.equal(evidence.gates[2].state,'wait');
assert.equal(evidence.findings.length,0);
const warnings=proofHistory(sample).reasons.join(' ');
for(const label of ['same app code','repeat 1','Acceptance files','Test lines'])assert.ok(warnings.includes(label));
sample.info.checked-=90;
assert.match(verificationEvidence(sample).title,/Confirm runner/);
assert.match(proofHistory(sample).reasons.join(),/stale/);
assert.equal(verificationEvidence(null).example,true);
const report={M001:{state:'done'},M002:{state:'done'},G4:{state:'done'},continuous_import_verified:false};
assert.equal(verificationEvidence(null,report).gates[2].state,'warn');
assert.equal(verificationEvidence(null,report).saved,true);
const demo=verificationPanel({report,selected:'trust',esc:String,ic:String});
assert.doesNotMatch(demo,/Steer build|Live ·/);
assert.match(demo,/How trust grows/);
console.log('Verification proof assertions passed');

// A new head resets results, and a red suite does not identify a failing rule.
const current={job:{run:'x'},info:{head:'abc12345',checked:Date.now()/1000,active:'x',activity:{checks:'failed',agents:[{role:'sweep'}]},
 revisions:[{head:'abc12345',attempt:4,protectedChanges:[],changes:[]}],ledger:[],
 prevention:{head:'abc12345',first:true,items:[{cause:'lost-write',observed:1,layer:'test',added:true,missing:0,cases:1}]}}};
const view=selected=>verificationPanel({build:current,selected,esc:String,ic:String});
assert.match(view('trust'),/1\/4 · Checks failed/);
assert.match(view('trust'),/Revision 4 · Investigating failure/);
assert.match(view('prevent'),/Regression protection/);
assert.match(view('prevent'),/1 check · 1 new/);
const savedCoverage=verificationPanel({report:{...report,M001:{...report.M001,controls_passed:18,interruptions_passed:3}},selected:'prevent',esc:String,ic:String});
assert.match(savedCoverage,/No regression checks listed/);
assert.match(savedCoverage,/18 control checks and 3 interruption tests passed/);
assert.doesNotMatch(savedCoverage,/Prevent repeats|No rule history|Example|note titles|ruleLedger/);
const coverage=items=>verificationPanel({build:{...current,info:{...current.info,prevention:{head:'abc12345',items}}},selected:'prevent',esc:String,ic:String});
assert.match(coverage([]),/No checks recorded/);
const known=coverage([{cause:'collapsed-query-whitespace',layer:'test',added:true,missing:0,cases:1},{cause:'other-cause',missing:1,observed:1}]);
assert.match(known,/1 check · 1 missing/);
assert.match(known,/New · Test/);
assert.ok(known.indexOf('other cause')<known.indexOf('The no-results message drops spaces'));
assert.match(known,/1 case needs a check/);
assert.doesNotMatch(known,/Passed · Test/);
assert.match(view('prevent'),/lost write/);
assert.match(view('prevent'),/Individual rule results are unavailable/);
current.info.activity={checks:'passed',agents:[{role:'review'}]};
current.info.ledger.push(session('abc12345','sweep',{clean:true,bugs:0}));
assert.match(view('trust'),/3\/4 · Reviewing/);
current.info.activity.agents=[];
current.info.ledger.push(session('abc12345','review',{verdict:'clean'}));
assert.match(view('trust'),/4\/4 · Receipt pending/);
current.info.checked-=80;
assert.match(view('trust'),/4\/4 · Last snapshot/);
current.info.head='newer';
current.info.activity={checks:'pending'};
assert.doesNotMatch(view('prevent'),/lost write|1 new/);
assert.match(view('prevent'),/No data for this revision/);
assert.match(view('trust'),/0\/4/);
console.log('Live trust and correction assertions passed');

current.job=null;
Object.assign(current.info,{head:'abc12345',active:null,checked:Date.now()/1000,phase:'stopped',builds:3,reason:'cycle-limit',ledger:[],activity:{checks:'failed'}});
assert.match(view('builder'),/Stopped at the build cycle limit/);
assert.match(view('builder'),/after 3 build cycles/);
assert.match(view('builder'),/Revision 4 · Cycle limit reached/);
assert.match(view('trust'),/1\/4 · Checks failed/);

current.info.paused=true;
Object.assign(current.info.activity,{findingsCurrent:true,findingsHead:current.info.head,findings:[
 {title:'Scroll',id:'P01',severity:'polish'},{title:'Delete',id:'B02',severity:'blocking'}]});
const repair=()=>verificationPanel({build:current,esc:String,ic:String,selected:'',repairAction:()=>'Review repair'});
assert.match(repair(),/What needs repair.*B02.*P01.*Review repair/);
assert.doesNotMatch(view('closed'),/What needs repair/);
current.info.activity.findingsHead='other';
assert.doesNotMatch(repair(),/Review repair/);

current.info.cycleLimit='continuous';
current.info.activity.findingsHead=current.info.head;
assert.match(repair(),/Ready to resume repairs/);
assert.match(repair(),/previous run stopped after 3 build cycles/);
assert.doesNotMatch(repair(),/Stopped at the build cycle limit/);
current.info.reason='stalled';
assert.match(repair(),/Repair needs investigation/);
current.info.activity.failedCheck={label:'prevent.deadline',actual:1,expected:0};
assert.match(view('0'),/prevent.deadline.*expected exit 0, received 1/);
console.log('Continuous repair policy assertions passed');

{
 const render=new Function(source+';return appEvidence')();
 const prev={head:'abcdef01',png:'opaque',captured:120,width:1440,height:900,
  alternate:{png:'mobile',captured:119,width:390,height:844}};
 const saved={head:'12345678',changes:[{file:'server.mjs',added:7,removed:3}],committed:135};
 const renderProof=info=>render({info},String,String);
 const html=renderProof({head:saved.head,revisions:[saved],earlierPreview:prev});
 assert.match(html,/Previous capture · abcdef01/);
 assert.match(html,/No screenshot yet for 12345678/);
 assert.match(html,/1440 × 900/);
 assert.match(html,/390 × 844/);
 assert.match(html,/Local commits only/);
 assert.match(html,/\+7 \/ −3 app lines/);
 assert.doesNotMatch(html,/data-shot="12345678"/);
 const fresh=renderProof({head:saved.head,revisions:[{...prev,...saved}]});
 assert.match(fresh,/Latest capture · 12345678/);
 assert.doesNotMatch(fresh,/No screenshot yet/);
 assert.match(renderProof({head:saved.head,revisions:[]}),/Waiting for the first screenshot/);
 console.log('Current and previous screenshot attribution passed');
}

{
 const hold=new Function(source+';return humanHold')();
 assert.match(hold({phase:'stopped',reason:'search-focus'})[1],/Search titles or move to Retry/);
 assert.equal(hold({phase:'stopped',reason:'unknown'}),null);
 assert.equal(hold({phase:'ship',reason:'search-focus'}),null);
}

// Regression for a settled build whose final review carries a verdict but no outcome.
{
 const controller=fs.readFileSync(path.join(__dirname,'../../board/runners/desk-build.js'),'utf8');
 const {verificationPanel,notesControls,agentSnapshot}=new Function(source+'\n'+controller+';return {verificationPanel,notesControls,agentSnapshot}')();
 const head='ef99be50'+'a'.repeat(32);
 const receipt={run:'3cfbc78b',state:'qa-ready',head,proof:'e'.repeat(64)};
 const b={job:null,info:{head,checked:Date.now()/1000-86400,engine:'test',phase:'ready',paused:true,
  verified:true,history:[receipt],activity:{checks:'passed',agents:[]},revisions:[{head,attempt:9,protectedChanges:[]}],
  ledger:[session(head,'ship'),session(head,'sweep',{clean:true,bugs:0}),session(head,'review',{verdict:'clean',outcome:null})]},
  events:[],proof:{},tracker:{run:receipt.run}};
 const draw=(build=b,selected='')=>verificationPanel({build,selected,esc:String,ic:()=>'',canSteer:true});
 const html=draw();
 for(const label of ['Build complete','Revision 9','4/4','View proof','Human QA','Ready','Clean'])assert.ok(html.includes(label),label);
 assert.doesNotMatch(html,/Last snapshot|Confirm runner status|Steer build|proofReturn|Recorded|Waiting|proofStage warn/);
 assert.match(draw(b,'result'),new RegExp(receipt.proof));
 const signed={...b,qa:{...receipt,engine:'test',approved:true,at:1234},tracker:{...b.tracker,branch:'codex/notes-search'}};
 const accepted=draw(signed);
 for(const label of ['Human QA approved','Merge feature branch manually','codex/notes-search','Target branch not configured'])assert.ok(accepted.includes(label),label);
 assert.doesNotMatch(accepted,/id="approveQA"|data-build="merge"|sprint\/dev/);
 assert.doesNotMatch(draw({...signed,qa:{...signed.qa,head:'other'}}),/qaMerge|Human QA approved/);
 assert.doesNotMatch(html,/qaMerge/);
 assert.match(draw(b,'3'),/Human acceptance is still pending/);
 assert.equal(agentSnapshot(b,2).rows.at(-1).status,'Recorded');
 assert.match(draw({...b,notice:'offline'}),/Build complete/);
 for(const change of [{verified:false},{phase:'stopped'},{dirty:1},{active:'next'},{paused:false},
  {head:'other'},{activity:{checks:'failed'}},{activity:{reviewHeld:true}},{history:[]},{history:[{...receipt,state:'held'}]}])
  assert.doesNotMatch(draw({...b,info:{...b.info,...change}}),/Build complete/);
 for(const change of [{uncertain:true},{job:{run:'next'}},{closeout:receipt},{notice:'uncertain'},{tracker:{run:'other'}}])
  assert.doesNotMatch(draw({...b,...change}),/Build complete/);
 const ctx={a:{runs:{enabled:true,build:b,reserved:{}},fleet:{machines:[]}},ic:()=>'',when:String,esc:String,$:()=>null};
 const panel=new Function('fake',source+'\n'+controller+';agentOrbit=fake;return notesControls')(()=>()=> '')(ctx).buildPanel();
 assert.match(panel,/Ready for human QA/);
 assert.doesNotMatch(panel,/Last known status|Refresh to confirm|Confirm completion|Resume .ship/);
 console.log('Verified completion persists across stale telemetry and requires a matching receipt');
}
