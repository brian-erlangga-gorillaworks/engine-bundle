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


def check(engine,*,source_only=False):
    sys.path.insert(0,str(engine/'runner'))
    import gwstack_progress as live
    import gwstack_worker as worker
    if source_only:
        print('Local contract exercise only. Does not qualify a release.')
    else:
        assert worker.desk.engine_digest()==stage.FEATURE_PIN
    assert worker.r.gwstack.plan_tickets((stage.FEATURE_HOME/'notes'/'.engine/plan.md').read_text(encoding='utf8'),strict=True)
    assert [row['id'] for row in worker.r.gwstack.plan_tickets(
        (stage.FEATURE_HOME/'notes'/'.engine/plan.md').read_text(encoding='utf8'),strict=True)]==list(desk.TASKS)
    engine_pin=worker.desk.engine_digest()
    page=lambda *rows:dict(nodes=list(rows),pageInfo=dict(hasNextPage=False))
    states={name:dict(id=name,name=name,type=kind) for name,kind in (
        ('Todo','unstarted'),('In Progress','started'),('In Review','started'),('Done','completed'))}
    rows={k:dict(identifier=k,id=k,archivedAt=None,updatedAt='v1',team=dict(key='DEMO',states=page(*states.values())),
                 project=dict(id=desk.NOTES),state=states['Todo'],labels=page(),children=page(),parent=None,
                 inverseRelations=page()) for k in desk.TASKS+desk.PARENTS}
    for child,parent in desk.ROLLUP.items():
        rows[child]['parent']=dict(identifier=parent)
        rows[child]['labels']=page(dict(name='agent-ready',id='ready'))
        rows[parent]['children']['nodes'].append(dict(identifier=child))
        for prior in desk.DEPENDENCIES.get(child,[]):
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
    plan=desk.validate_plan(live.preview(desk.NOTES,'DEMO',desk.MAPPING,query=query))
    starter=deepcopy(rows)
    for hold in (True,False):
        rows=deepcopy(starter)
        run=('a' if hold else 'b')*32
        grant=dict(run=run,active=True,approval='test',expires=int(time.time())+600,
                   execution=dict(project=desk.NOTES,head=stage.FEATURE_START,engine=engine_pin,host=stage.HOST,
                                  provider='codex',action='feature-ship',version=1),
                   linear_progress=dict(approved=True,approval='test',plan=plan))
        assert desk.digest(grant)==worker.digest(grant)
        with tempfile.TemporaryDirectory() as root:
            folder=Path(root)/'approved-runs'/run
            folder.mkdir(parents=True)
            (folder/'approved.json').write_text(json.dumps(grant))
            tracker=live.Tracker(grant,lambda:None,folder,query=query)
            def event(stage_name,keys,head,reason=''):
                msg=dict(seq=tracker.seq+1,stage=stage_name,tasks=list(keys),head=head,reason=reason,grant=desk.digest(grant))
                assert tracker.apply(msg)==desk.digest(msg)
            for n,ticket in enumerate(desk.TASKS):
                event('unit-build',[ticket],tracker.head)
                if hold:
                    event('held',[ticket],tracker.head,'verification')
                    assert len(comments)==1
                    break
                event('unit-review',[ticket],str(n+1)*40)
            if not hold:
                event('check',desk.TASKS,tracker.head)
                event('qa-ready',desk.TASKS,tracker.head)
                assert all(v['state']['name']=='In Review' for v in rows.values())
            from unittest.mock import patch
            with patch.object(stage,'FINGERPRINT',engine_pin):
                display=desk.view(root,run)
            assert display['state']=='closed' and len(display['events'])==(2 if hold else 14),display
            print('Offline tracker',display['events'][-1]['stage'],len(display['events']),'events')


if __name__=='__main__':
    if sys.argv[1:]==['--source-check']:
        check(stage.COORD,source_only=True)
    else:
        check(Path(sys.argv[1]))
