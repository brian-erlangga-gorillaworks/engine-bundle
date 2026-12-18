"""Operator-side Notes progress. Never pass Linear credentials to the runner or browser."""
import hashlib
import json
from pathlib import Path
import re

import desk_stage_notes as stage
from desk_plan import verify_graph
from desk_tracker import NOTES

def selected():
    return stage.PLAN or stage.LEGACY_PLAN


# Compatibility names for diagnostics of the first pinned release.
MAPPING=selected()['tasks']
TASKS=tuple(k for group in MAPPING.values() for k in group)
ROLLUP=selected()['rollup']
PARENTS=tuple(sorted(set(ROLLUP.values())))
DEPENDENCIES={k:v for k,v in selected()['needs'].items() if v}
STAGES={'unit-build','unit-review','build','review','check','held','qa-ready'}
REASONS={'uncommitted','build','verification','budget','hold'}


def digest(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def validate_plan(plan):
    spec=selected()
    fields={'project','team','tasks','parents','rollup','versions','blocked'}
    if type(plan) is not dict or set(plan)-{'dependencies'}!=fields:
        raise ValueError('Missing tracker fields')
    verify_graph(spec,plan)
    keys={k for group in spec['tasks'].values() for k in group}|set(plan['parents'])
    if not (type(plan['blocked']) is str and plan['blocked'] and type(plan['versions']) is dict
            and set(plan['versions'])==keys
            and all(type(v) is list and len(v)==2 and all(type(x) is str and x for x in v)
                    for v in plan['versions'].values())):
        raise ValueError('Linear scope changed')
    return plan


def preview(adapter,slot):
    adapter(slot)
    import gwstack_progress
    if Path(gwstack_progress.__file__).resolve().parent!=(stage.EXPORT/'runner').resolve():
        raise ValueError('Unexpected tracker module')
    return validate_plan(gwstack_progress.preview(selected()['project'],selected()['team'],selected()['tasks']))


def scope():
    spec=selected()
    return dict(channel='linear-progress',tasks=[k for group in spec['tasks'].values() for k in group],
                parents=sorted(set(spec['rollup'].values())),assignments=spec['tasks'],needs=spec['needs'])


def public(plan):
    validate_plan(plan)
    return dict(**scope(),digest=digest(plan))


def read_local(path):
    if path.resolve()!=path or path.stat().st_nlink!=1 or path.stat().st_size>1000000:
        raise ValueError('Invalid journal')
    return json.loads(path.read_text(encoding='utf8'))


def view(root,run,*,host=stage.HOST):
    result=dict(**scope(),events=[],state='planned')
    if not run or not re.fullmatch('[0-9a-f]{32}',run):
        return result
    result.update(run=run,state='unconfirmed')
    try:
        folder=Path(root).resolve()/'approved-runs'/run
        grant=read_local(folder/'approved.json')
        spec=grant['execution']
        policy=grant['linear_progress']
        full=validate_plan(grant.get('reviewed_plan',policy['plan']))
        resume=grant.get('continuation')
        if resume:
            if (resume['head']!=spec['head'] or resume['host']!=host or policy['plan']!=dict(full,tasks={
                k:v for k,v in full['tasks'].items() if k not in resume['integrated']})):
                return result
        if not (grant['run']==run and policy['approved'] is True and policy['approval']==grant['approval']
                and spec['project']==selected()['project'] and (not stage.PLAN or resume or spec.get('head')==stage.START) and spec['engine']==stage.FINGERPRINT and spec['host']==host):
            return result
        path=folder/('linear-'+run+'.json')
        if not path.exists():
            return dict(result,state='waiting')
        record=read_local(path)
        if record['run']!=run or record['grant']!=digest(dict(grant,active=True)):
            return result
        plan_tasks=policy['plan']['tasks']
        rollup=policy['plan']['rollup']
        events=[]
        for seq,raw in enumerate(record['events'],1):
            batch,kind,head,writes=raw['tasks'],raw['stage'],raw['head'],raw['writes']
            if type(batch) is not list or not set(batch)<=plan_tasks.keys() or len(set(batch))!=len(batch):
                return result
            assigned=batch
            batch=[k for key in assigned for k in plan_tasks[key]]
            reason=raw.get('reason','')
            if (raw['seq']!=seq or kind not in STAGES or not batch
                    or not re.fullmatch('[0-9a-f]{40}',head) or type(writes) is not list
                    or not set(writes)<=set(batch)|{rollup[k] for k in batch if k in rollup}
                    or (reason not in REASONS if kind=='held' else bool(reason))):
                return result
            events.append(dict(seq=seq,stage=kind,tasks=batch,head=head,writes=writes,reason=reason,**({'assignments':assigned} if stage.PLAN else {})))
        state='pending' if record.get('pending') else 'closed' if record.get('terminal') else 'recorded'
        branch=spec.get('branch')
        if isinstance(branch,str) and re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9._/-]{0,199}',branch):
            result['branch']=branch
        return dict(result,state=state,events=events)
    except (ValueError,OSError,AttributeError,KeyError,TypeError,RecursionError):
        return result
