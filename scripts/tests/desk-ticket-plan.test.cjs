// The read-only review must load without API access or the live dashboard.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const directory=path.join(__dirname,'../../board/runners');
const page=fs.readFileSync(path.join(directory,'index.html'),'utf8');
let onLeave,reads=0,reloads=0;
const context=vm.createContext({
  document:{querySelector:()=>null},location:{hash:'#ticket-plan',reload(){reloads++}},
  window:{addEventListener(type,callback){assert.equal(type,'hashchange');onLeave=callback}},
  fetch(){reads++;throw Error('Unexpected network request')}
});
for(const [,asset] of page.matchAll(/<script defer src="\/([\w.-]+)"><\/script>/g)){
  vm.runInContext(fs.readFileSync(path.join(directory,asset),'utf8'),context);
}
assert.match(context.document.title,/Ticket proposal/);
assert.equal(reads,0);
assert.equal(reloads,0);
context.location.hash='';
onLeave();
assert.equal(reloads,1);
console.log('Direct proposal route skips live dashboard startup and polling');
const source=fs.readFileSync(path.join(directory,'desk.js'),'utf8');
const elements={proposalNotice:{},proposalName:{}};
const a={area:'work',scope:'other'};
const update=new Function('$','a','location',`
 const notes='abc',mars='m',planProject='abc',planTitle={textContent:'Sample'};
 ${source.slice(source.indexOf('let openingBuild='),source.indexOf('function shell()'))}
 return showPlanLink;
`)(id=>elements[id],a,{hash:'#notes-build'});
for(const [scope,area,expected] of [['other','work',false],['abc','work',true],['abc','loops',true],
 ['abc','fleet',false],['team','loops',true],['other','loops',false]]){
 Object.assign(a,{scope,area});
 update();
 assert.equal(elements.proposalNotice.hidden,!expected);
}
console.log('Project routing, disconnected deep link and unrelated project exclusion passed');
