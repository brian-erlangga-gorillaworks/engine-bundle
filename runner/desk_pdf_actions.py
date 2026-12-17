"""Owner-triggered diagnostics and isolated draft repairs. No launch or external writes."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
import difflib
import hashlib
import json
import os
import sys
import subprocess
import threading
import time

if __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parent))

import desk_pdf_setup as setup
import desk_tracker
import desk_delivery_readiness as gate

PIN='7b65335af32feb22a4149c4dacc1732bffe0d9b86bc931cefc709d1e4f28bc72'
PROFILE='8ad446b18054c254ff5f08fbbab9d6e74e25c9b07be8d2e5479eda5ce1903864'
CHECKS=('guard','Timesheet regression result')
APP=15368
ROOT=setup.DATA/'desk'/'repair-drafts'/gate.PDF
BRANCH='feature/example-import'


def gh(endpoint):
    cmd=[r'C:\Program Files\GitHub CLI\gh.exe','api','--hostname','github.com','--method','GET',
         'repos/example/app'+endpoint]
    env={k:v for k,v in os.environ.items() if k.upper() in (
        'SYSTEMROOT','USERPROFILE','LOCALAPPDATA','APPDATA','PATH','TEMP','TMP')}
    result=subprocess.run(cmd,stdin=subprocess.DEVNULL,capture_output=True,timeout=18,env=env,
                          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),check=True)
    return json.loads(result.stdout)


def github():
    # A draft can pass CI without protecting the branch or landing the fix.
    tip=gh('/branches/feature%2Fexample-import')['commit']['sha']
    pr=gh('/pulls/4001')
    if pr['base']['ref']!=BRANCH or pr['base']['repo']['full_name']!='example/app':
        raise ValueError()
    checks=gh('/commits/'+pr['head']['sha']+'/check-runs?per_page=100')
    green=[name for name in CHECKS if any(c['name']==name and c['conclusion']=='success'
        and (c.get('app') or {}).get('id')==APP for c in checks['check_runs'])]
    rules=gh('/rules/branches/feature%2Fexample-import?per_page=100')
    required=set()
    for rule in rules:
        if rule['type']=='required_status_checks' and rule['parameters'].get('strict_required_status_checks_policy') is True:
            required.update(c['context'] for c in rule['parameters']['required_status_checks']
                            if c.get('integration_id')==APP)
    if gh('/branches/feature%2Fexample-import')['commit']['sha']!=tip:
        raise ValueError()
    return dict(head=tip,pr='merged' if pr['merged'] else 'closed' if pr['state']=='closed' else
                'draft' if pr['draft'] else 'open',commit=pr['head']['sha'],green=green,
                required=[n for n in CHECKS if n in required],admin=gh('')['permissions']['admin'])


QUERY="""query PDFReview($filter: IssueFilter!, $after: String) {
  issues(first:80,filter:$filter,after:$after,includeArchived:false) {
    pageInfo { hasNextPage endCursor }
    nodes { id identifier state { type } assignee { id } parent { identifier state { type } } }
  }
}"""


def linear(inv):
    def page(after):
        return desk_tracker.query(QUERY,filter={'project':{'id':{'eq':gate.PDF}}},after=after)['issues']
    rows={r['identifier']:r for r in desk_tracker.pages(page)}
    pending={r['id'] for r in inv['open'] if r['group'] not in ('building','review','parked')}
    closed={'completed','canceled'}
    ids={t['id'] for t in inv['open']}
    current={k for k,r in rows.items() if r['state']['type'] not in closed}
    parents={}
    for ticket in sorted(pending & current):
        parent=rows[ticket]['parent']
        if parent and parent['state']['type'] in closed:
            parents.setdefault(parent['identifier'],[]).append(ticket)
    return dict(matched=len(current&ids),missing=sorted(ids-current),additional=len(current-ids),
                assigned=sorted(t for t in pending & current if rows[t]['assignee']),
                changed=sorted(t for t in pending & current if rows[t]['state']['type']!='unstarted'),
                parents=parents)


def replay():
    result=setup.call_local('verify')
    return {k:result[k] for k in ('handled','reopened','eligible')}


def read_plan():
    inv=gate.report(dict(project=gate.PDF))['inventory']
    raw=Path(__file__).with_name('desk_pdf_repairs.json').read_bytes()
    if hashlib.sha256(raw).hexdigest()!=PIN:
        raise ValueError()
    meta=json.loads(raw)
    if inv['github']!=meta['head'] or inv['owner']!=setup.FEATURE:
        raise ValueError()
    return inv,meta


def ruleset():
    params=dict(strict_required_status_checks_policy=True,required_status_checks=[
        dict(context=c,integration_id=APP) for c in CHECKS])
    return dict(name='PDF Import feature CI',target='branch',enforcement='active',
                conditions=dict(ref_name=dict(include=['refs/heads/'+BRANCH],exclude=[])),
                rules=[dict(type='required_status_checks',parameters=params)],bypass_actors=[])


def validate_mapping(text,meta):
    # Use the pinned engine parser in its own process. It must agree with every
    # binding on the original, reviewed Git revision. Never execute a test here.
    worker,_,_=setup.verify_owner()
    parser=worker.r.gwstack.load_yaml
    cfg=parser(text)
    golden=parser(setup.git(setup.OWNER,'show',setup.FEATURE+':.engine/golden/golden.yaml').decode('utf-8-sig'))
    scope=cfg['codex']['ticket_checks']
    if (cfg['delivery']['enabled'] is not False or scope!=meta['scope'] or
            cfg['codex']['portable_ticket_checks']!=sum(scope.values(),[])):
        raise ValueError()
    for key,checks in scope.items():
        for label in checks:
            if golden['checks'][int(label.split('.')[1])-1].get('accepts_ticket')!=key:
                raise ValueError()


def draft(inv,meta,git,tracker,*,validate=False):
    # Create a review patch only. Never materialize the private operator config.
    raw=setup.CONFIG.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=PROFILE or git['head']!=meta['head']:
        raise ValueError()
    src=raw.decode('utf-8-sig').splitlines(keepends=True)
    patched=src[:]
    idx=next(i for i,v in enumerate(src) if v.strip().startswith('portable_ticket_checks:'))
    old=src[idx]
    checks=[x.strip() for x in old.split('[',1)[1].split(']',1)[0].split(',')]
    extra=['checks.35','checks.12','checks.14']
    if checks+extra!=sum(meta['scope'].values(),[]):
        raise ValueError()
    patched[idx]=old.replace(']',', '+', '.join(extra)+']')
    end=next(i for i,v in enumerate(src) if v.strip()=='M045: [checks.52]')
    patched[end+1:end+1]=[src[end].replace('M045: [checks.52]',k+': ['+', '.join(meta['scope'][k])+']')
                          for k in ('C1','G3')]
    if validate:
        validate_mapping(''.join(patched),meta)
    diff=''.join(difflib.unified_diff(src,patched,'a/example-import.yaml','b/example-import.yaml',n=1))
    if not diff or 'delivery:' in diff:
        raise ValueError()
    todo=[t for t in inv['open'] if t['group'] in ('missing','mock','unmapped') and t['key'] not in meta['scope']]
    if len(todo)!=43:
        raise ValueError()
    work=['# PDF Import verification repairs','', 'Review against '+meta['head']+'. No launch or delivery authority.',
          'Keep private samples on the original PC. Preserve existing tests and manual sprint integration.',
          'Keep the verifier outside builder write access. Reconcile N0 with its owner and run E87 last.',
          '', '## Missing journey tests']
    for path,row in meta['targets'].items():
        work+=['- [ ] '+path+' — '+', '.join(row['cases'])+' ('+', '.join(row['owners'])+')']
    work+=['','## Acceptance checks still needed after patch']
    work+=['- [ ] '+t['id']+' / '+t['key']+' — '+t['title'] for t in todo]
    work+=['','## Review these parents with the issue owner before changing scope']
    work+=[k+' — '+', '.join(v) for k,v in tracker['parents'].items()]
    work+=['','Reconcile missing or closed issues: '+', '.join(tracker['missing']),
           'Verify assignments: '+', '.join(tracker['assigned']),'Review changed states: '+', '.join(tracker['changed'])]
    files={'coverage.patch':diff,'repairs.md':'\n'.join(work)+'\n'}
    if git['green']==list(CHECKS) and git['required']!=list(CHECKS):
        files['feature-ci.json']=json.dumps(ruleset(),indent=2)+'\n'
    return files


def verified_draft(inv,meta,git,tracker):
    from desk_stage_notes import _file_query
    env={k:v for k,v in os.environ.items() if k.upper() in (
        'SYSTEMROOT','USERPROFILE','LOCALAPPDATA','APPDATA','PATH','TEMP','TMP','PROGRAMFILES')}
    response=_file_query([sys.executable,'-I','-B',str(Path(__file__).resolve())],'',env,30)
    if response.returncode or response.stdout.strip()!=b'verified':
        raise ValueError()
    return draft(inv,meta,git,tracker)


def save(files):
    key=hashlib.sha256(json.dumps(files,sort_keys=True).encode()).hexdigest()
    path=ROOT/key
    if path.resolve()!=path:
        raise ValueError()
    path.mkdir(parents=True,exist_ok=True)
    for name,body in files.items():
        target=path/name
        if target.resolve()!=target:
            raise ValueError()
        data=body.encode()
        try:
            with target.open('xb') as out:
                out.write(data)
        except FileExistsError:
            if target.read_bytes()!=data:
                raise ValueError()
    return key


class Repairs:
    def __init__(self):
        self.lock=threading.Lock()
        self.status={}

    def view(self):
        with self.lock:
            return self.status.copy()

    def public(self):
        status=self.view()
        status['names']=list(status.pop('files',{}))
        return status

    def action(self,packet):
        if packet.get('op')=='download':
            name=packet.get('name')
            status=self.view()
            if (type(name) is not str or name not in status.get('files',{}) or
                    packet!={'op':'download','name':name,'project':gate.PDF,'key':status['key']}):
                raise ValueError()
            return dict(text=status['files'][name])
        self.start(packet)
        return self.public()

    def start(self,packet):
        if packet!={'op':'prepare','project':gate.PDF}:
            raise ValueError()
        with self.lock:
            if not self.status.get('busy') and time.monotonic()>=getattr(self,'again',0):
                self.status=dict(busy=True)
                self.again=time.monotonic()+15
                threading.Thread(target=self.run,daemon=True).start()
            return self.status.copy()

    def run(self):
        try:
            inv,meta=read_plan()
            with ThreadPoolExecutor(max_workers=3) as pool:
                work={pool.submit(github):'git',pool.submit(linear,inv):'tracker',pool.submit(replay):'samples'}
                for job in as_completed(work):
                    try:
                        result=job.result()
                    except Exception:
                        result=None
                    with self.lock:
                        self.status[work[job]]=result
            status=self.view()
            if status.get('git') and status.get('tracker'):
                if status['git']['head']!=meta['head']:
                    with self.lock:
                        self.status['stale']=True
                    return
                files=verified_draft(inv,meta,status['git'],status['tracker'])
                key=save(files)
                with self.lock:
                    self.status.update(files=files,key=key)
        except Exception:
            with self.lock:
                self.status['error']='draft'
        finally:
            with self.lock:
                self.status.update(busy=False,checked=datetime.now(timezone.utc).isoformat())


if __name__=='__main__':
    inventory,metadata=read_plan()
    draft(inventory,metadata,dict(head=metadata['head'],green=[]),
          dict(parents={},missing=[],assigned=[],changed=[]),validate=True)
    print('verified')
