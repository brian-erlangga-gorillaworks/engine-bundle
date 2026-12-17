"""PDF setup actions. Operates on one reviewed pair of revisions, never starts a model."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zipfile

PDF = '5ff656b1-09d0-5228-9a14-821a177454d9'
HOST = 'examplebox2'
FEATURE = '2d58cdad494e9acb16b9cb0926a7ab788f3bac57'
TEST = '020a94d9d1abd981167885860942b82bed13b9f7'
SPRINT = '79e0d2014bf292595adcc3eae772d018cf5fd067'
BRANCH = 'feature/example-import'
DATA = Path.home()/'.gwstack-runner'
QUEUE = DATA/'handoffs/example-import/rolling-queue'
SOURCE = QUEUE/'isolated/ExampleApp'
OWNER = Path.home()/'.codex/worktrees/pdf-ui/ExampleApp'
OUTPUT = DATA/'desk/preparation'/PDF/HOST/TEST
ENGINE = DATA/'engines/14a9b78110f5cbb842979a4d0008da279501b41e'
CONFIG = DATA/'example-import.yaml'
REVIEWED = {
    'g4_score':'7938e12d0256c775b0bcd2417d7c6a0aae8fd8559b4a11693af72bd601cc1050',
    'g4_stages':'5fcae635a61964752caef183e2d89020251f4459d3fd696e2a8ac4f7d260d6c9',
    'm002_isolated':'6fa3db3822dee98a35189cdde797f5e9000f0d4aa4329f2a0dfbbf44ab739660',
    'real_pdf_golden':'27348cf9949dc92c5cca02bd1cc0214e23f98e70b264c1cd804cfb9aa1a35a5f'
}
SERVICE = 'ExampleApp.Services/ExampleApp.Services.PdfTimesheet/'
CONTRACTS = 'ExampleApp.Services/pdf-reading-pipeline/contracts/'
WEB = 'Example.Web/Phoenix/appNext/'
SOURCE_FILES = {WEB+'src/app/pdf-timesheet/'+k for k in (
    'testing/builders.ts','api/mock.generated.ts','api/contract.generated.ts')}
SOURCE_FILES |= {SERVICE+'Contracts/tests/hand-entry.json',SERVICE+'Contracts/tests/answers.json','.engine/verify/pdf_component.py','.engine/verify/pdf_inbox.cjs',
                CONTRACTS+'Result.v1.json', CONTRACTS+'Request.v1.json'}
FLAGS = getattr(subprocess,'CREATE_NO_WINDOW',0)


class Block(Exception):
    pass


def need(condition, reason='The reviewed files changed. Refresh the assignment and check the revision.'):
    if not condition:
        raise Block(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    need(path.resolve()==path and path.is_file())
    return path.read_bytes()


def git(root, *args):
    return subprocess.check_output(['git','--no-optional-locks','-C',str(root),*args],
                                   stderr=subprocess.DEVNULL, timeout=60, creationflags=FLAGS)


def verify_owner():
    need(sha(read(CONFIG))=='8ad446b18054c254ff5f08fbbab9d6e74e25c9b07be8d2e5479eda5ce1903864')
    need(sha(read(ENGINE/'runner/gwstack_runner.py'))=='af361d1c582cf9052658db86c08ac6b95c199340fbb82e77fc3cdf1f4e692c73')
    sys.path.insert(0,str(ENGINE/'runner'))
    import gwstack_worker as worker
    need(worker.desk.engine_digest()=='a41fe43ee4a1319ac67a57e021808dada27156a1553e9c6d833cb46318f2cab6')
    r=worker.r
    cfg=r.load_config(str(CONFIG))
    need(Path(cfg['repo'])==OWNER==OWNER.resolve() and Path(cfg['state_dir'])==DATA/'example-import'
         and cfg['delivery']['enabled'] is False and cfg['delivery']['linear_project_id']==PDF)
    r.ship.pin(cfg,BRANCH,FEATURE)
    info=r.pause_info(cfg)
    need(info.get('head')==FEATURE and info.get('branch')==BRANCH and not info.get('marker')
         and not info.get('hold') and not info['delivery_enabled'], 'Resolve the separate owner hold on the original checkout.')
    return worker,cfg,info


def local_checks(worker,cfg):
    r=worker.r
    for name,digest in REVIEWED.items():
        need(sha(read(OWNER/'.engine/verify'/(name+'.py')))==digest)
    with r.project_lock(cfg):
        r.ship.pin(cfg,BRANCH,FEATURE)
        from contextlib import redirect_stdout
        with redirect_stdout(io.StringIO()):
            r.check_acceptance(cfg)
            scope=worker.scope(OWNER)
        driver="import sys,runpy;sys.path.append('.engine/verify');runpy.run_path('.engine/verify/g4_score.py',run_name='__main__')"
        proc=subprocess.run([sys.executable,'-I','-B','-c',driver],cwd=OWNER,env=r.proof.environment(),
                            capture_output=True, timeout=240, creationflags=FLAGS)
        need(proc.returncode in (0,1),'Private evidence is missing or stale. Refresh the original capture on this PC.')
        report=json.loads(proc.stdout)
        rows=report['cases']
        need(report['checkout'].startswith(FEATURE+'+') and len(rows)==len({i['id'] for i in rows})==25)
        r.ship.pin(cfg,BRANCH,FEATURE)
        need(scope==worker.scope(OWNER))
        # These are evidence replay results only. They cannot approve product QA.
        return dict(scope=scope, handled=sum(bool(i['smoke']) for i in rows),
                    reopened=report['release']['verified_reopens'], eligible=bool(proc.returncode==0 and
                    report['eligible'] is True and report['reviewed']['verified'] is True and
                    report['release']['verified_reopens']==25))


def allowed(path):
    if not re.fullmatch(r'[\w./-]+',path) or any(p in ('','.','..','.git') for p in path.split('/')):
        return False
    if path in SOURCE_FILES:
        return True
    if path.startswith((SERVICE,CONTRACTS)):
        return path.endswith(('.cs','.csproj','.slnx')) and not path.startswith(SERVICE+'Contracts/tests/')
    return path.startswith(WEB+'src/app/pdf-timesheet/models/') and path.endswith('.ts')


def prepare_source():
    need(SOURCE.resolve()==SOURCE and git(SOURCE,'rev-parse','HEAD').decode().strip()==TEST)
    need(git(SOURCE,'rev-list','--parents','-1',TEST).decode().split()==[TEST,FEATURE,SPRINT])
    # Read only the reviewed blobs. Never zip a working directory, .git, real samples,
    # developer configuration, release secrets, cached reports or unrelated app code.
    entries=git(SOURCE,'ls-tree','-r','-z',TEST,'--',SERVICE,CONTRACTS,WEB+'src/app/pdf-timesheet/models',
                WEB+'package-lock.json',*sorted(SOURCE_FILES)).split(b'\0')
    blobs={}
    for row in filter(None,entries):
        header,name=row.decode().split('\t',1)
        if allowed(name) or name==WEB+'package-lock.json':
            mode,kind,oid=header.split()
            need(kind=='blob' and mode in ('100644','100755') and name not in blobs)
            blobs[name]=oid
    need(SOURCE_FILES<=blobs.keys() and len(blobs)>200)
    keys=sorted(blobs)
    packed=subprocess.run(['git','-C',str(SOURCE),'cat-file','--batch'],
                          input=''.join(blobs[k]+'\n' for k in keys).encode(),capture_output=True,
                          creationflags=FLAGS,timeout=90,check=True)
    raw=io.BytesIO(packed.stdout)
    content={}
    for name in keys:
        oid,kind,size=raw.readline().decode().split()
        need(kind=='blob' and oid==blobs[name] and 0<int(size)<10_000_000)
        body=raw.read(int(size))
        need(len(body)==int(size) and raw.read(1)==b'\n' and b'\0' not in body)
        if name==WEB+'package-lock.json':
            # Include the two test versions only, excluding repository URLs and unrelated dependencies.
            packages=json.loads(body)['packages']
            subset={k:{'version':packages[k]['version']} for k in ('node_modules/typescript','node_modules/jasmine-core')}
            need(all(re.fullmatch(r'\d+\.\d+\.\d+',p['version']) for p in subset.values()))
            content['runtime.json']=json.dumps(dict(node=subset,dotnet='10.0'),sort_keys=True).encode()
        else:
            content[name]=body
    content[WEB+'package-lock.json']=json.dumps({'packages':subset},sort_keys=True).encode()
    content[SERVICE+'ExampleApp.Services.PdfTimesheet/appsettings.json']=json.dumps(
        {'AllowedHosts':'localhost;127.0.0.1;[::1]','PdfImport':{'Enabled':False,
         'Limits':dict(MaxFilesPerRequest=50,MaxRequestBytes=208666624,MaxFileBytes=20971520),
         'Retention':{name:90 for name in ('OriginalPdfDays','PageImagesDays','ReadResultsDays','SheetsDays',
                                         'TraceRecordsDays','OffboardDays')}}}).encode()
    tools=DATA/'example-import-tools/v16/node_modules'
    for name,identity in [('jasmine-core','f438b3ab1de60e28a907d776a7697f08b990370cab2c76634765d523b088783e'),
                          ('typescript','1836ffe1a73ad5b53373fa8a40669cb45ccf2d236c16f8b8289ac8a2a8b697e4')]:
        check=hashlib.sha256()
        for path in sorted((tools/name).rglob('*'),key=lambda p:p.as_posix()):
            if path.is_file():
                key=path.relative_to(tools).as_posix()
                body=read(path)
                check.update(key.encode()+b'\0'+hashlib.sha256(body).digest())
                if name=='jasmine-core' or path.name in ('typescript.js','package.json','LICENSE.txt','ThirdPartyNoticeText.txt'):
                    content[WEB+'node_modules/'+key]=body
        need(check.hexdigest()==identity,'Check the approved compiler and test runtime on this PC.')
    output=io.BytesIO()
    with zipfile.ZipFile(output,'w') as z:
        for name,body in sorted(content.items()):
            z.writestr(zipfile.ZipInfo(name),body,zipfile.ZIP_DEFLATED)
    return output.getvalue(), sorted(content)


def store_file(path, data):
    need(path.parent.resolve()==path.parent)
    path.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as temp:
        temp.write(data)
    os.replace(temp.name,path)


def local_action(op, signature):
    worker,cfg,info=verify_owner()
    if op=='release':
        token=info.get('resume_token')
        need(signature and token and sha(token.encode())==signature,
             'The pause changed. Inspect it again before clearing it.')
        worker.r.resume_scope(cfg,token)
        need(not worker.r.paused(cfg),'The owner pause is still active.')
        return dict(released=True)
    if op=='inspect':
        token=info.get('resume_token')
        return dict(paused=info['paused'], fingerprint=sha(token.encode()) if token else '')
    if op=='verify':
        return local_checks(worker,cfg)
    if op=='prepare':
        blob,names=prepare_source()
        store_file(OUTPUT/'source.zip',blob)
        return dict(count=len(names),size=len(blob),digest=sha(blob),paths=names)
    raise Block('Unknown preparation step.')


def call_local(op, signature=''):
    from desk_stage_notes import _file_query
    cmd=[sys.executable,'-I','-B',str(Path(__file__).resolve()),op]
    env={k:v for k,v in os.environ.items() if not k.upper().startswith(
        ('OPENAI_', 'CODEX_', 'ANTHROPIC_', 'LINEAR_', 'GH_', 'GITHUB_', 'GIT_', 'PDFIMPORT_', 'ExampleApp_'))}
    result=_file_query(cmd,signature,env,300)
    need(not result.returncode and len(result.stdout)<150000)
    item=json.loads(result.stdout)
    if item.get('error'):
        raise Block(item['error'])
    return item


def receive(home, host, project, checksum, raw):
    """Only create an inert, immutable input directory. Never execute received files."""
    import hashlib, io, json, os, shutil, socket, tempfile, zipfile
    from pathlib import Path
    if socket.gethostname()!=host or hashlib.sha256(raw).hexdigest()!=checksum:
        raise ValueError()
    parent=home/'.local/share/runner-desk/source-candidates'/project
    if parent.resolve()!=parent:
        raise ValueError()
    parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    destination=parent/checksum
    manifest={}
    with tempfile.TemporaryDirectory(dir=parent) as temp:
        root=Path(temp)/'candidate'
        root.mkdir(mode=0o700)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            for entry in archive.infolist():
                path=root/entry.filename
                if path.resolve()!=path or not path.is_relative_to(root) or entry.is_dir():
                    raise ValueError()
                path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
                body=archive.read(entry)
                with path.open('xb') as stream:
                    stream.write(body)
                manifest[entry.filename]=hashlib.sha256(body).hexdigest()
        if os.path.lexists(destination):
            if destination.resolve()!=destination or not destination.is_dir():
                return {'state':'exists'}
            existing={}
            for f in destination.rglob('*'):
                if f.is_symlink():
                    return {'state':'exists'}
                if f.is_file():
                    existing[f.relative_to(destination).as_posix()]=hashlib.sha256(f.read_bytes()).hexdigest()
            if existing!=manifest:
                return {'state':'exists'}
        else:
            root.rename(destination)
    return dict(state='copied',digest=checksum,count=len(manifest),node=bool(shutil.which('node')),
                dotnet=bool(shutil.which('dotnet')))



PORTABLE=DATA/'engines/ca6346279a3686ce494611272ed4900c41a88673'
PORTABLE_DIGEST='421ea026f1496458ee3af0e1312799e5496cdeaa2e55ccf63f81838660686123'
REPOSITORY='example/app'


def helper(name, *args):
    from desk_stage_notes import _file_query
    cmd=[sys.executable,'-I','-B',str(Path(__file__).with_name('desk_project_'+name+'.py')),
         '--project',PDF,'--host',HOST,'--revision',TEST,'--owner',FEATURE,*map(str,args)]
    env={k:v for k,v in os.environ.items() if not k.upper().startswith(
        ('OPENAI_', 'CODEX_', 'ANTHROPIC_', 'LINEAR_', 'GH_', 'GITHUB_', 'GIT_', 'PDFIMPORT_', 'ExampleApp_'))}
    reply=_file_query(cmd,'',env,1200 if name=='install' else 300)
    if len(reply.stdout)>1000000:
        raise ValueError()
    result=json.loads(reply.stdout)
    if reply.returncode==1 and result.get('state')=='held':
        raise Block(result.get('reason') or 'Package needs a fresh check.')
    if reply.returncode!=0 or result.get('state')!='prepared':
        raise RuntimeError()
    return result


def plan(source):
    from desk_project_remote import fingerprint
    need(fingerprint(PORTABLE)==PORTABLE_DIGEST,'The portable engine changed. Recheck its release.')
    p=helper('plan','--config',CONFIG,'--checkout',SOURCE,'--source',OUTPUT/'source.zip','--engine',PORTABLE)
    data=read(OUTPUT/'worker.zip')
    need(p['source']==source['digest']==sha(read(OUTPUT/'source.zip')) and p['digest']==sha(data))
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names=sorted(z.namelist())
        need(names and all(not k.startswith('/') and '..' not in k.split('/') and
                           not k.lower().endswith('.pdf') and '/golden/files/real/' not in k for k in names))
    return dict(source,worker=p['digest'],count=source['count']+len(names),
                size=source['size']+len(data),paths=source['paths']+['worker/'+k for k in names],
                tickets=p['tickets'],contract=p['contract'],ownership=p['ownership'])


def validate_plan(item):
    need(item.get('worker') and sha(read(OUTPUT/'source.zip'))==item['digest']
         and sha(read(OUTPUT/'worker.zip'))==item['worker'],'Prepare the current source and plan again.')


def setup_transfer(item):
    need(Path(__file__).with_name('desk_project_install.py').is_file(),'Installer not available. Refresh the worker package.')
    raw=verify_inputs(item)
    worker_bytes=read(OUTPUT/'worker.zip')
    need(sha(worker_bytes)==item['worker'])
    for archive,checksum in ((raw,item['digest']),(worker_bytes,item['worker'])):
        copy=send_source(checksum,archive)
    reply=helper('install','--source',item['digest'],'--digest',item['worker'])
    if reply.get('digest')!=item['worker'] or not isinstance(reply.get('draft'),dict):
        raise RuntimeError()
    return dict(copy,draft=reply['draft'],revision=reply['revision'],worker=item['worker'],digest=item['digest'])

def verify_inputs(item):
    validate_plan(item)
    need(call_local('inspect')==dict(paused=False,fingerprint=''),'Clear the project pause before setup.')
    raw,paths=prepare_source()
    need(sha(raw)==item['digest'])
    fresh=plan(dict(digest=sha(raw),count=len(paths),size=len(raw),paths=paths))
    need(all(fresh[k]==item[k] for k in ('worker','contract','ownership','tickets')),
         'The package changed. Review the current plan before sending.')
    validate_plan(item)
    need(not call_local('inspect')['paused'],'Project paused again.')
    return raw


def registration(approved_digest=None):
    """Expose the prepared installation to the existing stage consent, never activate a grant."""
    from desk_project import digest
    sent=OUTPUT/'send.json'
    if not sent.is_file():
        return None
    receipt=json.loads(read(sent))
    package=json.loads(read(OUTPUT/'prepare.json'))
    metadata=receipt['draft']
    record=metadata['release']
    need(receipt['worker']==package['worker'] and receipt['digest']==package['digest']
         and receipt['revision']==record['head'] and metadata['approved'] is False
         and record['project']==PDF and record['host']==HOST and record['slot']=='primary'
         and record['repository']==REPOSITORY and record['engine']==PORTABLE_DIGEST
         and record['ownership']==package['ownership'] and record['branch']=='codex/portable-'+TEST[:12])
    approved=dict(metadata,approved=True)
    key=digest(approved)
    path=DATA/'desk/packages'/PDF/HOST/'package.json'
    previous=read(path)
    original=json.loads(previous)
    need(original=={'holds':['private_qa','paused','source']} or original==approved,
         'The operator changed the package. Review the new release before continuing.')
    if approved_digest:
        need(key==approved_digest)
        verify_inputs(package)
        need(read(path)==previous)
        if original!=approved:
            store_file(OUTPUT/'before-registration.json',previous)
            store_file(path,json.dumps(approved).encode())
    return dict(state='available',digest=key,revision=record['head'],branch=record['branch'],
                repository=record['repository'],bytes=metadata['bytes'])


def send_source(digest,raw):
    import base64,inspect
    from desk_stage_notes import _file_query
    need(sha(raw)==digest)
    cmd=[shutil.which('az'),'ssh','arc','-g','Example-Arc-RG','-n',HOST,'--','-T','-o','BatchMode=yes','python3 -I -B -']
    script='import base64,json\nfrom pathlib import Path\n'+inspect.getsource(receive)
    script+='\nprint(json.dumps(receive(Path.home(),'+repr(HOST)+','+repr(PDF)+','+repr(digest)+',base64.b64decode('+repr(base64.b64encode(raw))+'))))\n'
    env={k:v for k,v in os.environ.items() if not k.upper().startswith(
        ('OPENAI_', 'CODEX_', 'ANTHROPIC_', 'LINEAR_', 'GH_', 'GITHUB_'))}
    reply=_file_query(cmd,script,env,480)
    if reply.returncode or len(reply.stdout)>1024:
        raise RuntimeError()
    result=json.loads(reply.stdout)
    if result.get('state')=='exists':
        raise Block('A copy already exists. Have the operator inspect it before another transfer.')
    if result.get('state')!='copied' or result.get('digest')!=digest:
        raise RuntimeError()
    return dict(digest=digest,node=result['node'] is True,dotnet=result['dotnet'] is True)


class Actions:
    """One local owner, one reviewed feature and one saved machine."""
    def __init__(self, local=call_local, transfer=setup_transfer, folder=OUTPUT, compile_plan=plan):
        self.local,self.transfer,self.folder=local,transfer,folder
        self.compile_plan=compile_plan
        self.lock=threading.RLock()
        self.busy=self.error=''
        self.phase=''
        self.offer=None
        self.uncertain=False
        self.results={}
        for op in ('verify','prepare','send'):
            path=folder/(op+'.json')
            try:
                saved=json.loads(read(path))
                if saved['feature']==FEATURE and saved['candidate']==TEST:
                    self.results[op]=saved
            except (OSError,ValueError,KeyError,Block):
                pass

    def save(self,op,value):
        data=dict(value,feature=FEATURE,candidate=TEST,at=int(time.time()))
        store_file(self.folder/(op+'.json'),json.dumps(data).encode())
        self.results[op]=data

    def snapshot(self):
        visible={k:{n:v for n,v in row.items() if n not in ('draft','scope','ownership','contract')} for k,row in self.results.items()}
        return dict(project=PDF,host=HOST,branch=BRANCH,revision=FEATURE,candidate=TEST,
                    busy=self.busy,phase=self.phase,warning=self.error,uncertain=self.uncertain,**visible)

    def check(self, builds, rev):
        row=builds.assignment(PDF,HOST,rev)
        need(row['paused'] and not builds.claimed(HOST) and
             builds.view(PDF)['state'] in ('unconfigured','held') and
             not (builds.root/PDF/(HOST+'.json')).exists(),
             'Setup is no longer available for this assignment. Refresh the worker.')

    def action(self, builds, packet):
        from desk_project import Hold
        import desk_dispatch
        op=packet.get('op')
        keys={'op','project','host'}
        if op in ('send','release'):
            keys.update(('confirmation','offer'))
        if (packet.get('project')!=PDF or packet.get('host')!=HOST or set(packet)!=keys or
                op not in ('status','verify','prepare','send','release','preflight')):
            raise ValueError()
        with self.lock:
            if self.busy or self.uncertain:
                return self.snapshot()
            try:
                rev,_=builds.machines(PDF)
                self.check(builds,rev)
                if op=='status':
                    # No network operations on status. Do not offer release on stale evidence.
                    state=self.local('inspect')
                    self.check(builds,rev)
                    if not self.offer or self.offer[:2]!=(rev,state) or time.monotonic()>=self.offer[2]:
                        self.offer=(rev,state,time.monotonic()+300,secrets.token_hex(24),
                                    self.results.get('prepare',{}).get('worker'))
                    return dict(self.snapshot(), paused=state['paused'],
                                canRelease=bool(state.get('fingerprint')),offer=self.offer[3])
                signature=''
                if op in ('send','release'):
                    offer=self.offer
                    self.offer=None
                    need(offer and offer[0]==rev and time.monotonic()<offer[2] and packet['offer']==offer[3],
                         'Confirmation expired. Refresh and review again.')
                    if op=='release':
                        signature=offer[1].get('fingerprint')
                        need(signature and packet['confirmation']=='resume '+FEATURE[:8],
                             'Confirm the exact project pause to continue.')
                    else:
                        signature=offer[4]
                        need(signature and packet['confirmation']=='send '+signature[:8] and
                             signature==self.results.get('prepare',{}).get('worker') and not offer[1]['paused'] and not self.results.get('send'),
                             'Review the current source package first.')
                if op in ('prepare','preflight'):
                    need('send' not in self.results,'Review the copy already on the worker.')
                self.offer=None
                job=desk_dispatch.Work(('setup-' if op=='send' else 'prepare-')+uuid.uuid4().hex,REPOSITORY,TEST,('.engine',))
                token=builds.runs.claims.acquire(HOST,job,{job},set())
                need(token,'Machine or repository occupied. Wait for the reservation to end.')
                self.busy=op
                self.phase=op
                self.error=''
                try:
                    threading.Thread(target=self.work,args=(builds,rev,job,token,op,signature),daemon=True).start()
                except Exception:
                    self.busy=''
                    builds.runs.claims.release(job.key,token)
                    raise
                return self.snapshot()
            except (Block,Hold) as exc:
                return dict(self.snapshot(),warning=str(exc))
            except Exception:
                return dict(self.snapshot(),warning='Cannot verify the current checkout. Refresh worker setup.')

    def work(self,builds,rev,job,token,op,signature):
        uncertain=False
        problem=''
        try:
            need(builds.assignment(PDF,HOST,rev)['paused'])
            # Never re-use a prior success after a failed refresh.
            for key in (('verify','prepare') if op=='preflight' else (op,)):
                if key in ('verify','prepare'):
                    with self.lock:
                        self.results.pop(key,None)
                        receipt=self.folder/(key+'.json')
                        if receipt.is_file():
                            need(receipt.resolve()==receipt)
                            os.replace(receipt,receipt.with_suffix('.previous'))
            if op=='preflight':
                # Neither step changes the project. Persist each result independently.
                failures=[]
                for step in ('verify','prepare'):
                    with self.lock:
                        self.phase=step
                        self.results.pop(step,None)
                    try:
                        data=self.local(step)
                        if step=='prepare':
                            data=self.compile_plan(data)
                        with self.lock:
                            self.save(step,data)
                    except Block as exc:
                        failures.append(str(exc))
                    except Exception:
                        failures.append('Local check unavailable.' if step=='verify' else 'Package preparation unavailable.')
                problem=' '.join(failures)
                return
            if op=='send':
                need(not self.local('inspect')['paused'],'Clear the owner pause before transfer.')
                uncertain=True
                result=self.transfer(self.results['prepare'])
            else:
                result=self.local(op,signature)
                if op=='prepare':
                    result=self.compile_plan(result)
            if op!='release':
                with self.lock:
                    self.save(op,result)
            uncertain=False
        except Block as exc:
            problem=str(exc)
            uncertain=False
        except Exception:
            problem='Check the project and refresh before trying again.'
        finally:
            with self.lock:
                try:
                    self.uncertain=uncertain or not builds.runs.claims.release(job.key,token)
                except Exception:
                    self.uncertain=True
                self.error='Outcome unconfirmed. The reservation stays in place for reconciliation.' if self.uncertain else problem
                self.busy=self.phase=''


if __name__=='__main__':
    try:
        print(json.dumps(local_action(sys.argv[1],sys.stdin.read().strip())))
    except Block as exc:
        print(json.dumps(dict(error=str(exc))))
    except Exception:
        print(json.dumps(dict(error="Local verification unavailable. Check the reviewed checkout and the runner lock.")))
