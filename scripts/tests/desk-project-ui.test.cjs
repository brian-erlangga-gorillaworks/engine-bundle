const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const source=fs.readFileSync(path.join(__dirname,'../../board/runners/desk.js'),'utf8');
const offer=new Function(source.slice(source.indexOf('function projectExpiry('),source.indexOf('const projectTasks='))+';return projectOffer')();
const view={project:'id',state:'ready',host:'examplebox2',token:'token-from-worker',
 machines:[{host:'examplebox2',model:'Sol',effort:'high'}],checks:[{name:'Worker',ok:true}],
 tickets:['DEMO-2001'],branch:'feature/test',repository:'org/repo',revision:'f'.repeat(40),validUntil:10,expires:100};
assert.equal(offer(view,'id',1000).model,'Sol');
assert.equal(offer(view,'different',1000),null);
assert.equal(offer(view,'id',10000),null);
for(const change of [{machines:[]},{host:'examplebox3'},{state:'preparing'},{state:'checking'},{state:'held'},{state:'uncertain'},
 {revision:'f'},{tickets:[]},{tickets:['free text']},{token:''},{checks:[{ok:false}]},{expires:1},
 {delivery:true},{included_only:false},{validUntil:'bad'}])assert.equal(offer({...view,...change},'id',1000),null);
console.log('Project approval requires a ready scoped, current and complete worker offer');
