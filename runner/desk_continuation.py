"""Operator-side continuation of reviewed Notes units. No resets or replay of a closed claim."""
from pathlib import Path
import json
import time
import threading
import subprocess
import os
import shutil
import re
import desk_progress as local
import desk_stage_notes as stage

def require(ok):
    if not ok:
        raise ValueError('Recheck the paused Notes plan')

def progress_api():
    import gwstack_progress as p
    require(Path(p.__file__).resolve().parent==(stage.EXPORT/'runner').resolve())
    return p

def remaining(plan,checkpoint):
    tasks={k:v for k,v in plan['tasks'].items() if k not in checkpoint['integrated']}
    require(tasks and set(checkpoint['held'])<=tasks.keys())
    return dict(plan,tasks=tasks)

def preview(checkpoint,query=None):
    p=progress_api()
    query=query or p.r.linear_api
    spec=local.selected()
    tasks=spec['tasks']
    project,team=spec['project'],spec['team']
    owners={key:g for g,keys in tasks.items() for key in keys}
    parents=sorted(set(spec['rollup'].values()))
    # Each pass is fresh. Overlap independent reads only, never mutations,
    # event acknowledgements, or the before/after checks for any write.
    from concurrent.futures import ThreadPoolExecutor
    keys=[*owners,*parents]
    with ThreadPoolExecutor(max_workers=3,thread_name_prefix='notes-read') as pool:
        issues={k:pool.submit(p.read_issue,query,project,team,k) for k in keys}
        label=pool.submit(query,p.LABEL,{'team':team})
        rows={k:v.result() for k,v in issues.items()}
        tags=p.nodes(label.result()['issueLabels'])
    require(len(tags)==1 and tags[0]['name']=='agent-blocked')
    blocked=tags[0]['id']
    deps={}
    paused=set(checkpoint['held'])
    done=set(checkpoint['integrated'])
    require(paused and not paused&done and paused|done<=tasks.keys())
    require(set(checkpoint['comments'])=={k for k,g in owners.items() if g in paused})
    for key,row in rows.items():
        group=owners.get(key)
        labels=p.labels(row)
        p.target(row,p.ACTIVE)
        p.target(row,p.REVIEW)
        name=row['state']['name']
        if group in paused:
            require(name==p.ACTIVE and labels.get('agent-blocked')==blocked and 'agent-ready' not in labels)
            ref=checkpoint['comments'][key]
            comment=query('query PauseReceipt($id:String!){comment(id:$id){id body issue{id}}}',{'id':ref})['comment']
            require(comment['id']==ref and comment['issue']['id']==row['id'] and
                    comment['body'].startswith('Headless run `'+checkpoint['run']+'` stopped at `'+checkpoint['head']+'`.'))
            labels.pop('agent-blocked')
        elif group in done:
            require(name==p.REVIEW and 'agent-ready' not in labels)
        elif group:
            require(name=='Todo' and row['state']['type']=='unstarted')
        else:
            require(name in ('Todo',p.ACTIVE,p.REVIEW) and 'agent-ready' not in labels)
        require(not p.held(set(labels)))
        p.check_blockers(row,owners if group else ())
        if group:
            require(not p.nodes(row['children']) and (row['parent'] or {}).get('identifier')==spec['rollup'].get(key))
            edges=sorted({rel['issue']['identifier'] for rel in p.nodes(row['inverseRelations'])
                          if rel['type']=='blocks' and rel['issue']['identifier'] in owners and owners[rel['issue']['identifier']]!=group})
            if edges: deps[key]=edges
        else:
            require({c['identifier'] for c in p.nodes(row['children'])}=={k for k,v in spec['rollup'].items() if v==key})
    plan=dict(project=project,team=team,tasks=tasks,parents=parents,rollup=spec['rollup'],
              blocked=blocked,versions={k:[v['id'],v['updatedAt']] for k,v in rows.items()})
    if deps: plan['dependencies']=deps
    return local.validate_plan(plan)

def tracker(grant,current,journal,query=None):
    p=progress_api()
    query=query or p.r.linear_api
    ck=grant['continuation']
    full=grant['reviewed_plan']
    policy=grant['linear_progress']
    p.worker.validate(grant,time.time())
    require(grant['execution']['head']==ck['head'] and grant['execution']['host']==ck['host']
            and grant['execution']['project']==full['project'] and policy['approved'] is True
            and policy['approval']==grant['approval'] and policy['plan']==remaining(full,ck))
    current()
    require(preview(ck,query)==full)
    current()
    done={k for unit in ck['integrated'] for k in full['tasks'][unit]}
    class Continuation(p.Tracker):
        def __init__(self):
            self.grant,self.current,self.query=grant,current,query
            self.project,self.team=full['project'],full['team']
            self.plan=dict(policy['plan'],dependencies={k:[d for d in deps if d not in done]
                                for k,deps in full.get('dependencies',{}).items()})
            self.versions=dict(full['versions'])
            self.groups={k:batch for batch in full['tasks'].values() for k in batch}
            self.path=Path(journal)/('linear-'+grant['run']+'.json')
            with self.path.open('x',encoding='utf-8') as out:out.write('{}')
            self.seq,self.events,self.active,self.finished=0,[],set(),set()
            self.closed=False
            self.head=self.start=ck['head']
            self.released=False
        def read(self,key):
            row=p.read_issue(query,self.project,self.team,key)
            require(self.versions[key]==[row['id'],row['updatedAt']] and not p.held(set(p.labels(row))))
            p.check_blockers(row,list(self.groups.get(key,()))+full.get('dependencies',{}).get(key,[]))
            children=p.nodes(row['children'])
            if key in self.groups:
                require(not children and (row['parent'] or {}).get('identifier')==full['rollup'].get(key))
            else:
                require({c['identifier'] for c in children}=={k for k,v in full['rollup'].items() if v==key})
            if key in done: require(row['state']['name']==p.REVIEW)
            return row
        def release_pause(self):
            for key in sorted(ck['comments']):
                row=p.read_issue(query,self.project,self.team,key)
                require([row['id'],row['updatedAt']]==self.versions[key] and
                        p.labels(row).get('agent-blocked')==full['blocked'] and row['state']['name']==p.ACTIVE)
                self.current()
                self.save(pending=key,pending_stage='resume-confirmed-pause')
                result=query(p.UPDATE,dict(id=row['id'],input=dict(removedLabelIds=[full['blocked']])))['issueUpdate']
                require(result['success'] is True and result['issue']['id']==row['id']
                        and result['issue']['identifier']==key)
                self.versions[key]=[row['id'],result['issue']['updatedAt']]
                after=p.read_issue(query,self.project,self.team,key)
                require([after['id'],after['updatedAt']]==self.versions[key]
                        and set(p.labels(after))==set(p.labels(row))-{'agent-blocked'}
                        and after['state']==row['state'])
            self.released=True
            self.save()
        def apply(self,event):
            if not self.released:
                require(event['grant']==p.digest(grant) and event['seq']==1 and event['head']==self.head
                        and event['stage'] in ('unit-build','build') and not event.get('reason')
                        and event['tasks'] and set(event['tasks'])<=set(ck['held']))
                self.release_pause()
            return super().apply(event)
    return Continuation()


def prepare_channel(client,timeout=42,on_attempt=None):
    # The remote interpreter waits for one line. A failed connection cannot
    # start a worker because no grant digest is sent during this handshake.
    from desk_windows_job import ArcStream
    require(re.fullmatch('[A-Za-z0-9_-]+',client.folder))
    path='.local/share/runner-desk/'+client.folder+'/pilot/engine/runner/gwstack_stream.py'
    import hashlib
    expected=hashlib.sha256((stage.EXPORT/'runner/gwstack_stream.py').read_bytes()).hexdigest()
    # The operator pins the exact no-grant inspection sent on the same
    # connection. It runs in a separate interpreter only after activation.
    probe=getattr(client,'inspection_bytes',None)
    step=''
    if probe:
        step=("import subprocess;data=sys.stdin.buffer.read("+str(len(probe))+");"
              "assert hashlib.sha256(data).hexdigest()==sys.argv[2];"
              "subprocess.run([sys.executable,*sys.argv[3:]],input=data,check=True,timeout=50);")
    script=("'import sys,runpy,hashlib,pathlib;print(hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest(),flush=True);"
            +step+"runpy.run_path(sys.argv[1],run_name=__name__)'")
    cmd=[shutil.which('az'),'ssh','arc','-g','Example-Arc-RG','-n',client.host,'--','-T','-o','BatchMode=yes','python3','-I','-B','-u','-c',script,path]
    if probe:cmd.extend([hashlib.sha256(probe).hexdigest(),'-I','-B','-'])
    env={k:v for k,v in os.environ.items() if not k.upper().startswith(
        ('LINEAR_','OPENAI_','ANTHROPIC_','AZURE_OPENAI_','CLAUDE_','CODEX_','GH_','GITHUB_'))}
    for attempt in (1,2):
        if on_attempt:on_attempt(attempt)
        proc=ArcStream(cmd,env)
        keep=False
        timer=threading.Timer(timeout,proc.kill)
        timer.start()
        try:
            line=proc.stdout.readline(128).strip()
            timer.cancel()
            timer.join()
            if line and line!=expected:raise ValueError('Worker stream mismatch')
            if line and proc.poll() is None:
                keep=True
                return proc
        finally:
            timer.cancel()
            if not keep:proc.close()
    raise TimeoutError('Unconfirmed connection before assignment')


def inspect_channel(proc,packet,timeout):
    timer=threading.Timer(timeout,proc.kill)
    timer.start()
    try:
        proc.stdin.write(packet)
        proc.stdin.flush()
        raw=proc.stdout.readline(65536)
        if not raw.endswith('\n') or proc.poll() is not None:
            raise TimeoutError('Worker inspection did not complete')
        return raw
    finally:
        timer.cancel()
        timer.join()


def exchange_once(proc,stream,timeout,hello,tracker):
    timer=threading.Timer(timeout,proc.kill)
    timer.start()
    try:
        require(proc.poll() is None)
        result=stream.exchange(proc,hello,tracker)
        require(proc.wait(timeout=60)==0)
        return result
    finally:
        timer.cancel()
        if proc.poll() is None:proc.kill()


def dispatch(client,registry,transport,claims,read,journal):
    import gwstack_stream as stream
    p=progress_api()
    worker=p.worker
    def report(step):
        notify=getattr(client,'on_phase',None)
        if notify:notify(step)
    report('inspection')
    probe=client.inspect()
    require(probe['host']==client.host and probe['state']=='inspection' and probe['paused'] is False
            and all(probe[k] is True for k in ('login','controls','sandbox'))
            and probe['execution']==read()['execution'])
    def send(host,key,grant,current):
        require(host==client.host and grant['execution']['slot']==client.slot and p.digest(grant)==key
                and Path(journal).is_absolute() and re.fullmatch('[A-Za-z0-9_-]+',client.folder))
        report('tickets')
        t=tracker(grant,current,journal) if 'continuation' in grant else p.Tracker(grant,current,journal)
        channel=getattr(client,'ready_channel',None)
        if channel is not None:
            current()
            report('pickup')
            return exchange_once(channel,stream,worker.RECEIPT_TIMEOUT,
                dict(host=host,slot=client.slot,folder=client.folder,grant=key),t)
        path='.local/share/runner-desk/'+client.folder+'/pilot/engine/runner/gwstack_stream.py'
        cmd=[shutil.which('az'),'ssh','arc','-g','Example-Arc-RG','-n',host,'--','-T','-o','BatchMode=yes','python3','-I','-B','-u',path]
        env={k:v for k,v in os.environ.items() if not k.upper().startswith(
            ('LINEAR_','OPENAI_','ANTHROPIC_','AZURE_OPENAI_','CLAUDE_','CODEX_','GH_','GITHUB_'))}
        current()
        with subprocess.Popen(cmd,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),
                              stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8') as proc:
            timer=threading.Timer(worker.RECEIPT_TIMEOUT,proc.kill)
            timer.start()
            try:
                result=stream.exchange(proc,dict(host=host,slot=client.slot,folder=client.folder,grant=key),t)
                require(proc.wait(timeout=60)==0)
                return result
            finally:
                timer.cancel()
                if proc.poll() is None:proc.kill()
    return worker.dispatch(registry,transport,claims,read,send)
