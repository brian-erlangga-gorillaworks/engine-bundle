const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const source=fs.readFileSync(path.join(__dirname,'../../board/runners/desk-orbit.js'),'utf8');
const render=new Function(source+';return roundChart')();
const build={spell:'ship',launched:true,ticket:'P1',outcome:'done'};
const review={spell:'review',launched:true,ticket:'P1',head:'04cb7d41',verdict:'clean',risk:'risky',roundFindings:[]};
const ledger=[build,{...build,ticket:'P2',outcome:'blocked',sizeHold:{lines:705,limit:600}},review];
const map={P1:['DEMO-2074'],P2:['DEMO-2075']};
const html=render({ledger},String,map);
assert.match(html,/DEMO-2074.*Review 1.*No findings.*Risk review required/);
assert.match(html,/DEMO-2075.*705 lines.*600/);
assert.match(html,/1 independent review .*No feature sweeps yet/);
assert.doesNotMatch(html,/roundBars|>R1<|roundKey/);
assert.match(html,/data-round="0"/);
assert.doesNotMatch(render({ledger:[review,review]},String),/roundBars/);
assert.match(render({ledger:[review,{...review,verdict:'changes',roundFindings:[{level:'red'}]}]},String),/roundBars/);
assert.match(render({ledger:[{...review,timedOut:true,roundFindings:null}]},String),/Timed out.*No confirmed count/);
assert.match(render({ledger:[{spell:'sweep',launched:true,clean:true,outcome:'done',bugs:0}]},String),/Sweep 1.*No findings/);
const passed={...review,risk:'low'};
const single=render({ledger:[build,passed]},String,map);
assert.match(single,/✓.*Review 1 passed · No findings/);
assert.doesNotMatch(single,/roundBars|roundKey|>R1<|04cb7d41/);
assert.equal((single.match(/Review 1 passed/g)||[]).length,1);
assert.match(new Function(source+';return roundDetails')()({ledger:[passed]},0,String),/04cb7d41/);
assert.doesNotMatch(html,/clearRound|Review 1 passed/);
for(const change of [{risk:'unknown'},{roundFindings:null},{timedOut:true},{verdict:'changes'},{roundFindings:[{level:'blue'}]}]){
 assert.doesNotMatch(render({ledger:[{...passed,...change}]},String),/clearRound|Review 1 passed/);
}
assert.doesNotMatch(render({ledger:[{...passed,timedOut:true},{...passed,verdict:'changes',roundFindings:[{level:'red'}]}]},String),/roundBars/);
module.exports=html;
