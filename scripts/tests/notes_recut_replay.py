"""Offline cross-check against a qualified engine export. Uses only fake issue responses."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
import desk_progress as desk
import desk_stage_notes as stage


import asyncio
import os
import subprocess
from unittest.mock import patch
import desk_plan
import desk_ship_remote as remote


def fake(contract,edges,live):
    page=lambda *rows:dict(nodes=list(rows),pageInfo=dict(hasNextPage=False))
    states={name:dict(id=name,name=name,type=kind) for name,kind in (
        ('Todo','unstarted'),('In Progress','started'),('In Review','started'),('Done','completed'))}
    rows={k:dict(identifier=k,id=k,archivedAt=None,updatedAt='v1',team=dict(key='DEMO',states=page(*states.values())),
                 project=dict(id=desk.NOTES),state=states['Todo'],labels=page(),children=page(),parent=None,
                 inverseRelations=page()) for k in list(contract['rollup'])+sorted(set(contract['rollup'].values()))}
    for child,parent in contract["rollup"].items():
        rows[child]['parent']=dict(identifier=parent)
        rows[child]['labels']=page(dict(name='agent-ready',id='ready'))
        rows[parent]['children']['nodes'].append(dict(identifier=child))
        for prior in edges.get(child,[]):
            rows[child]['inverseRelations']['nodes'].append(dict(type='blocks',issue=dict(identifier=prior,state=states['Todo'])))
    comments=[]
    def query(doc,body):
        if doc==live.READ:
            return dict(issue=deepcopy(rows[body['id']]))
        if doc==live.LABEL:
            return dict(issueLabels=page(dict(id='block',name='agent-blocked')))
        changes=body['input']
        if doc==live.COMMENT:
            comments.append(changes)
            return dict(commentCreate=dict(success=True,comment=dict(id=changes['id'])))
        assert doc==live.UPDATE
        row=rows[body['id']]
        row['updatedAt']+='a'
        if 'stateId' in changes:
            assert changes['stateId']!='Done'
            row['state']=states[changes['stateId']]
        if changes.get('removedLabelIds'):
            assert changes['removedLabelIds']==['ready']
            row['labels']=page()
        if changes.get('addedLabelIds'):
            assert changes['addedLabelIds']==['block']
            row['labels']=page(dict(name='agent-blocked',id='block'))
        return dict(issueUpdate=dict(success=True,issue=deepcopy(row)))
    return query,rows


def independent_add_check(path):
    """A separate HTTP client verifies identities rather than trusting the builder's test."""
    code="""
import {server} from './server.mjs';
import {once} from 'node:events';
server.listen(0,'127.0.0.1');
await once(server,'listening');
try {
  const url = 'http://127.0.0.1:'+server.address().port+'/api/notes';
  const ids = [];
  for(const key of ['first','second','second']) {
    const res=await fetch(url,{method:'POST',headers:{'content-type':'application/json','idempotency-key':key},
                              body:JSON.stringify({title:'Same title'})});
    if(res.status!==201)throw Error('wrong response');
    ids.push((await res.json()).id);
  }
  const rows=await (await fetch(url)).json();
  console.log(JSON.stringify([ids,rows.map(n=>n.id)]));
} finally { server.close(); server.closeAllConnections(); }
"""
    ids,saved=json.loads(subprocess.check_output(['node','--input-type=module','-e',code,'independent-check.mjs'],
                                                 cwd=path,timeout=20))
    assert all(i is not None for i in ids) and ids[1]==ids[2]
    return ids[0]!=ids[1] and saved==ids[:2]


async def replay(home,engine,fixtures,*,experiment=False,reject=False):
    sys.path.insert(0,str(engine/'runner'))
    import gwstack_worker as worker
    import gwstack_progress as live
    import gwstack_codex as codex
    r=worker.r
    contract=stage.select_plan(home,stage.PLAN_PIN)
    actual_pin=worker.desk.engine_digest()
    if experiment:
        print("Disposable test only. Using candidate engine",actual_pin,flush=True)
    else:
        assert actual_pin==stage.FEATURE_PIN
    branch,start=contract['branch'],contract['starter']
    def git(repo,*args):
        return subprocess.check_output(['git','-C',str(repo),'-c','core.autocrlf=false',*args],text=True).strip()
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp).resolve()
        repo=root/'notes'
        git(root,'clone','-q','--no-local',str(home/'notes'),'notes')
        git(repo,'remote','remove','origin')
        git(repo,'config','user.name','Offline QA')
        git(repo,'config','user.email','test@localhost')
        git(repo,'config','core.autocrlf','false')
        assert git(repo,'rev-parse','HEAD')==start
        def fixture(n):
            return (fixtures/(n+'.fixture')).read_text(encoding='utf8')
        planfile=repo/'.engine/plan.md'
        def verify_paths():
            rows=r.gwstack.plan_tickets(planfile.read_text(encoding='utf8'),strict=True)
            worker.validate_ticket_drivers(repo,rows)
        if experiment:
            # Demonstrate the broken starter before making any changes to the disposable copy.
            try:
                verify_paths()
            except ValueError as exc:
                assert 'P2 writes frozen check checks.6' in str(exc),exc
                print('Rejected original starter:',exc,flush=True)
            else:
                raise AssertionError('Missing driver collision escaped')
            (repo/'client-checks').mkdir()
            (repo/'client-checks/notes.cjs').write_text(fixture('client.test.cjs').replace('../client/index.html','../notes.html'),encoding='utf8',newline='\n')
            planfile.write_text(planfile.read_text(encoding='utf8').replace('client-checks/notes.cjs, notes.html','notes.html'),encoding='utf8',newline='\n')
            git(repo,'add','--','.engine/plan.md','client-checks/notes.cjs')
            git(repo,'commit','-qm','Offline only: supply independent screen check before approval')
            start=git(repo,'rev-parse','HEAD')
        if hasattr(worker,'validate_ticket_drivers'):
            verify_paths()
        frozen=worker.scope(str(repo))
        def check_scope(checkout):
            if hasattr(worker,'confirm_unit_scope'):
                worker.confirm_unit_scope(checkout,frozen)
            elif worker.scope(checkout)!=frozen:
                raise r.ship.Stop('Ticket changed the approved verification drivers.')
        stat=r.gwstack.load_status(str(repo))
        stat['run'].update(state='running',stop_reason='')
        r.gwstack.save_status(str(repo),stat)
        profile=stage.feature_profile()
        cfg=dict(profile,repo=str(repo),engine=str(engine),provider='codex',state_dir=str(root/'state'),base_branch='main',protected_branches=['main'])
        cfg['_unit_scope']=check_scope
        cfg['codex'].update(daily_sessions='continuous',run_sessions='continuous')
        (root/'state').mkdir()
        jobs,_,fp=r.proof.plan(str(repo))
        assert [j[0] for j in jobs]==contract['jobs']
        picks=r.parallel.select(cfg,100)
        print('First wave', [k for k,_ in picks],flush=True)
        assert sorted(k for k,_ in picks)==contract['expectedFirst']==['P1','P2'],r.ship.gwstack_queue.decide(str(repo),local_plan=True)
        observed=json.loads((home.parent/'observed.json').read_bytes())
        edges={x['id']:x['needs'] for x in observed}
        def preview(query):
            return desk.validate_plan(live.preview(contract['project'],contract['team'],contract['tasks'],query=query))
        try:
            preview(fake(contract,edges,live)[0])
        except ValueError:
            pass
        else:
            raise AssertionError('Old graph accepted')
        edges['DEMO-2075']=[]
        edges['DEMO-2077']=['DEMO-2074','DEMO-2075']
        query,rows=fake(contract,edges,live)
        plan=preview(query)
        grant=dict(active=True,run='b'*32,approval='offline',expires=int(time.time())+900,
                   execution=dict(project=desk.NOTES,head=start,engine=actual_pin,host=stage.HOST,
                                  provider='codex',action='feature-ship',version=1),
                   linear_progress=dict(approved=True,approval='offline',plan=plan))
        folder=root/'approved-runs'/grant['run']
        folder.mkdir(parents=True)
        (folder/'approved.json').write_text(json.dumps(grant))
        tracker=live.Tracker(grant,lambda:None,folder,query=query)
        progress=worker.Progress(cfg,grant,tracker.apply)
        log=[]
        attempts=[]
        evidence='Separate request keys must create distinct IDs even for identical titles'
        def build(w):
            path=Path(w['repo'])
            key=w['_ticket']
            server=path/'server.mjs'
            if key=='P1':
                api=fixture('api.mjs')
                if reject and not attempts:
                    anchor='    const note = { id: nextId++'
                    assert api.count(anchor)==1
                    api=api.replace(anchor,'    if (key && notes.some(n=>n.title===title)) return json(res,201,notes.find(n=>n.title===title));\n'+anchor)
                original_server=git(path,'show',start+':server.mjs')
                assert 'const body =' in original_server
                server.write_text(original_server.split('const body =')[0]+api,encoding='utf8',newline='\n')
                test=path/'test/notes.test.mjs'
                addition=fixture('api.test.mjs').split('import { once }')[1]
                addition=addition.replace('  server.listen(', '  notes.length=0;\n  server.listen(',1)
                if reject and attempts:
                    marker='  await remove(first);'
                    assert marker in addition
                    addition=addition.replace(marker,marker+'\n  const a = await (await create("Twin", "a")).json();\n  const b = await (await create("Twin", "b")).json();\n  assert.notEqual(a.id, b.id);')
                original=git(path,'show',start+':test/notes.test.mjs')
                test.write_text(original+'\nimport { once }'+addition,encoding='utf8',newline='\n')
            elif key=='P2':
                mock=(path/'.engine/mocks/notes-search/v1/index.html').read_text(encoding='utf8')
                (path/'notes.html').write_text(mock.partition('<script>')[0].replace('Notes · Search prototype','Notes')+'<script>\n'+fixture('client.js')+'</script></body></html>',encoding='utf8',newline='\n')
                if contract.get('driver'):
                    assert 'client-checks/notes.cjs' not in w['_allowed_paths']
                    assert (path/'client-checks/notes.cjs').read_text(encoding='utf8')==fixture('client.test.cjs').replace('../client/index.html','../notes.html')
                elif not experiment:
                    (path/'client-checks').mkdir()
                    (path/'client-checks/notes.cjs').write_text(fixture('client.test.cjs').replace('../client/index.html','../notes.html'),encoding='utf8',newline='\n')
            else:
                assert key=='P3' and tracker.finished=={'P1','P2'}
                prefix,tail=server.read_text(encoding='utf8').split('const page = () =>',1)
                server.write_text('import {readFileSync} from "node:fs";\n'+prefix+'const page = () => readFileSync(new URL("./notes.html",import.meta.url));\nconst requests ='+tail.split('const requests =',1)[1],encoding='utf8',newline='\n')
            git(path,'add','--',*[k for k in w['_allowed_paths'] if (path/k).is_file()])
            changes=git(path,'diff','--cached','--name-only').splitlines()
            git(path,'commit','-qm','Offline fixture '+key)
            return dict(ok=True,subtype='success',spell='ship',report=dict(spell='ship',head=git(path,'rev-parse','HEAD'),
                        branch=branch,outcome='done',changed_files=changes))
        async def builder(w,*unused):
            if reject and w['_ticket']=='P1' and attempts:
                assert len(attempts)==1 and evidence in unused[1] and 'P1' not in tracker.finished
            log.append(('start',w['_ticket']))
            return await asyncio.to_thread(build,w)
        async def reviewer(w,b,head,_):
            log.append(('review',w['_ticket']))
            assert set(x['id'] for x in w['_proof']['checks'])==set(contract['checks'][w['_ticket']])
            if reject and w['_ticket']=='P1':
                ok=await asyncio.to_thread(independent_add_check,w['repo'])
                assert ok==bool(attempts) and head not in attempts and 'P1' not in tracker.finished
                attempts.append(head)
                print('Independent HTTP verdict',head[:10],'clean' if ok else 'yellow',flush=True)
                if not ok:
                    return dict(ok=True,subtype='success',spell='review',report=dict(head=head,branch=b,verdict='changes',
                                risk='low',findings=[dict(priority='yellow',title='Duplicate title',evidence=evidence)]))
            return dict(ok=True,subtype='success',spell='review',report=dict(head=head,branch=b,verdict='clean',risk='low',findings=[]))
        async def check(w,b,head,fingerprint,ids):
            print('Real checks',w['_ticket'],ids,flush=True)
            try:
                return await asyncio.to_thread(r.proof.run,w,b,head,fingerprint,subset=ids)
            except r.proof.CheckFailed as exc:
                raise AssertionError('Fixture check failed '+str(exc)) from exc
        async def paid(w,_,job):
            return await job()
        with patch.object(codex,'preflight',lambda *a:None):
            final=await r.parallel.reviewed(cfg,branch,start,picks,builder,reviewer,paid,lambda _:False,[],100,None,
                    check,lambda v: '\n'+v['findings'][0]['evidence'],lambda *args:None,progress=progress,save=r.atomic_json)
        assert len(tracker.finished)==3 and len(log)==(8 if reject else 6) and [s for s,k in log[:2]]==['start','start']
        if reject:
            assert len(attempts)==2 and log.index(('start','P3'))>max(i for i,x in enumerate(log) if x[1]=='P1')
            assert independent_add_check(repo)
        print('Integrated. Verifying combined revision.',flush=True)
        check_scope(str(repo))
        progress.before('sweep',final)
        full=r.proof.run(cfg,branch,final,fp)
        assert [v['id'] for v in full['checks']]==contract['jobs']
        progress.ready(final)
        if experiment:
            # The real release must reject a journal from another starter or engine.
            assert desk.view(root,grant['run'])['state']=='unconfirmed'
            with patch.multiple(stage,START=start,FINGERPRINT=actual_pin):
                result=desk.view(root,grant['run'])
        else:
            result=desk.view(root,grant['run'])
        assert result['state']=='closed' and len(result['events'])==8,result
        assert all(v['state']['name']=='In Review' for v in rows.values())
        with patch.multiple(remote,repo=repo,PLAN=contract,BRANCH=branch,NOTES_IDS=tuple(contract['tasks']),create=True):
            receipts=remote.ticket_receipts(root/'state',final)
        assert len(receipts)==(4 if reject else 3),receipts
        if reject:
            history=[x for x in receipts if x['head'] in attempts]
            assert [x['verdict'] for x in history]==['changes','clean']
            assert not history[0]['integrated'] and history[1]['integrated']
        print('PASS',log,len(receipts),'receipts',len(full['checks']),'checks',len(result['events']),'simulated progress events')
        print('Scripted builder/reviewer, simulated QA transition and Linear. No model, deployment or product approval.')


if __name__=='__main__':
    # Match Linux checkout bytes in every disposable clone without changing global Git settings.
    os.environ.update(GIT_CONFIG_COUNT='1',GIT_CONFIG_KEY_0='core.autocrlf',GIT_CONFIG_VALUE_0='false')
    home=Path(sys.argv[1])
    stage.PLAN_PIN=sys.argv[2]
    stage.PLAN=stage.select_plan(home,stage.PLAN_PIN)
    if stage.PLAN_PIN==stage.RETRY_PLAN:
        stage.FEATURE_ENGINE,stage.FEATURE_PIN=stage.RETRY_ENGINE,stage.RETRY_PIN
    elif stage.PLAN_PIN==stage.SCREEN_PLAN:
        stage.FEATURE_ENGINE,stage.FEATURE_PIN=stage.SCREEN_ENGINE,stage.SCREEN_PIN
    elif stage.PLAN_PIN==stage.RESTART_PLAN:
        stage.FEATURE_ENGINE,stage.FEATURE_PIN=stage.RESTART_ENGINE,stage.RESTART_PIN
    stage.FEATURE_ROOT='notes-plan-'+stage.PLAN_PIN[:16]
    stage.START=stage.PLAN['starter']
    stage.FINGERPRINT=stage.FEATURE_PIN
    if len(sys.argv)==6 and sys.argv[4]=='--offline-prebind':
        asyncio.run(replay(home,Path(sys.argv[5]),Path(sys.argv[3]),experiment=True))
    else:
        asyncio.run(replay(home,stage.EXPORT.parent/stage.FEATURE_ENGINE,Path(sys.argv[3]),
                           reject=sys.argv[4:]==['--reject-duplicate']))
