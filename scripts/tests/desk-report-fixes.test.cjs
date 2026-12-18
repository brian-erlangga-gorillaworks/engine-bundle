// North Star report regressions in the browser helpers: terminal pause holds and handoff stages.
// Pure functions only. No browser, network or machine access.
const fs=require('node:fs'),assert=require('node:assert/strict');
const source=fs.readFileSync(require('node:path').join(__dirname,'../../board/runners/desk-build.js'),'utf8');
const {pauseSummary,closedTrackerHold,handoffWindow}=new Function('agentOrbit',source+';return {pauseSummary,closedTrackerHold,handoffWindow}')(()=>()=>{});
const now=Date.now()/1000;

// Bug 5: a valid checkpoint blocked by an offline notice or account switch says why instead of polling.
const paused=extra=>({resumable:false,checkpointValid:true,resumeBlock:null,checkpointError:null,host:'minisforum4',
 info:{paused:true,phase:'stopped',reason:'paused',head:'a'.repeat(40),history:[{run:'r1',state:'held'}]},
 tracker:{channel:'linear-progress',run:'r1',state:'closed',events:[{stage:'held',tasks:['MAR-1']}]},...extra});
for(const block of ['offline-notice','handoff-required','assignment']){
 const s=pauseSummary(paused({resumeBlock:block}));
 assert.ok(s.saved&&s.terminal,block);
 assert.doesNotMatch(s.hold,/Waiting for the last ticket update/);
 assert.equal(closedTrackerHold(paused({resumeBlock:block})),s.hold);
}
const broken=pauseSummary(paused({checkpointError:'reconcile'}));
assert.ok(broken.terminal);
assert.match(broken.hold,/reconcile/);
const ok=pauseSummary(paused({resumable:true}));
assert.ok(!ok.terminal&&!ok.hold);
assert.equal(closedTrackerHold(paused({resumable:true})),'');

// Bug 7: older workers report build and review; both count as an open ticket for handoff.
const run=stage=>({job:{state:'running',run:'r2',slot:'primary'},
 info:{active:'r2',paused:false,slot:'primary',phase:'ship',checked:now},
 tracker:{channel:'linear-progress',run:'r2',state:'recorded',events:[{stage,assignments:['P1']}]}});
for(const stage of ['build','unit-build'])assert.equal(handoffWindow(run(stage)),true,stage);
const reviewed=run('build');
reviewed.tracker.events.push({stage:'review',assignments:['P1']});
assert.equal(handoffWindow(reviewed),false);
console.log('desk report fixes ok');
