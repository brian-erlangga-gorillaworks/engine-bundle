"""Notes pilot. The browser supplies a registered host and a registry revision only."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, nullcontext
from http.client import HTTPConnection
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import threading
import time
import uuid
import zlib

from desk_process import BACKGROUND_FLAGS

from desk_candidate import REV, snapshot
from desk_dispatch import Work
from desk_fleet import HOSTS
from desk_tracker import NOTES

ROOT=Path('C:/Projects/notes-search-pilot')
REFERENCE=Path('C:/Users/BrianErlangga/.codex/worktrees/notes-supervised/notes-search-pilot')
FILES=['docs/prd/notes-search.md','.engine/plan.md','.engine/golden/golden.yaml',
       '.engine/mocks/notes-search/v1/index.html','.engine/mocks/notes-search/v1/DESIGN.md',
       '.engine/mocks/notes-search/v1/README.md','package.json','server.mjs',
       'test/notes.test.mjs','verify/search.cjs']
APPROVED='123b4e96c08904cad103a707775bc28de1d32073c788c7ebd040926ceef0c345'
JOB=Work('notes-transfer','notes',APPROVED,tuple(FILES))


def reference():
    raw=snapshot(REFERENCE)
    if hashlib.sha256(raw).hexdigest()!=REV:
        raise ValueError('Unexpected reference build')
    return json.loads(raw)


def bundle():
    context={name:(ROOT/name).read_text(encoding='utf8') for name in FILES}
    ref=reference()
    context['notes_search.mjs']=ref['notes_search.mjs']
    queue=json.loads((ROOT/'.engine/queue.json').read_text(encoding='utf8'))
    tickets=[{k:i[k] for k in ('id','title','state','blocked_by','touches')} for i in queue]
    packet=dict(context=context,tickets=tickets,reference={name:ref[name] for name in ('server.mjs','test/notes.test.mjs')})
    return json.dumps(packet,sort_keys=True).encode('ascii')


def send(host,run,blob):
    if host not in HOSTS or hashlib.sha256(blob).hexdigest()!=APPROVED:
        raise ValueError('Unapproved delivery')
    packed=base64.b64encode(zlib.compress(blob)).decode('ascii')
    code=Path(__file__).with_name('desk_receive.py').read_text(encoding='utf8')
    code+='\nreceive(%r,%r,%r,%r)\n'%(host,run,APPROVED,packed)
    env={k:v for k,v in os.environ.items() if k not in ('LINEAR_API_KEY','OPENAI_API_KEY','ANTHROPIC_API_KEY','CODEX_API_KEY','ANTHROPIC_AUTH_TOKEN')}
    cmd=[shutil.which('az'),'ssh','arc','-g','GW-Arc-RG','-n',host,'--','-T','-o','BatchMode=yes','python3 -I -B -']
    out=subprocess.run(cmd,creationflags=BACKGROUND_FLAGS, input=code.encode('utf8'),env=env,capture_output=True,timeout=105,check=True)
    data=json.loads(out.stdout)
    if (data.get('host')!=host or data.get('digest')!=APPROVED or data.get('run')!=run or
        data.get('before')!=2 or data.get('after')!=0 or data.get('first')!='MAR-1094' or
        data.get('tickets')!=[i['id'] for i in json.loads(blob)['tickets']] or
        not 0<=data['ready']<=data['red']<=data['total'] or
        set(data['accounts'])!={'codex','claude'} or
        any(v not in ('plan','unavailable','signed-out','unverified') for v in data['accounts'].values())):
        raise ValueError('Incomplete receipt')
    return {k:data[k] for k in ('accounts','ready','red','total','tickets','first','before','after')}


class Delivery:
    def __init__(self,registry,runs):
        self.registry=registry
        self.runs=runs
        with closing(sqlite3.connect(runs.file)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS deliveries(id TEXT PRIMARY KEY, created REAL, data TEXT)')

    def history(self,connection=None):
        with (nullcontext(connection) if connection is not None else closing(sqlite3.connect(self.runs.file))) as db:
            return [json.loads(r[0]) for r in db.execute('SELECT data FROM deliveries ORDER BY created DESC LIMIT 12')]

    def launch(self,packet):
        if not self.runs.enabled or set(packet)!={'host','rev','run'} or type(packet['rev']) is not int:
            raise ValueError()
        host=packet['host']
        run=str(uuid.UUID(packet['run']))
        if host not in HOSTS:
            raise ValueError()
        started=time.monotonic()
        def assigned():
            fleet=self.registry.read()
            return fleet['rev']==packet['rev'] and any(m['host']==host and m['scope']=='project/'+NOTES for m in fleet['machines'])
        if not assigned():
            raise RuntimeError('Assign Notes first')
        token=self.runs.claims.acquire(host,JOB,{JOB},set())
        if not token:
            raise RuntimeError('Already in use')
        row=dict(id=run,host=host,start=time.time(),digest=APPROVED[:12],status='running')
        def save(new=False):
            with closing(sqlite3.connect(self.runs.file)) as db, db:
                if new:
                    if not db.execute('INSERT OR IGNORE INTO deliveries VALUES(?,?,?)',(run,row['start'],json.dumps(row))).rowcount:
                        raise RuntimeError('Already received')
                else:
                    db.execute('UPDATE deliveries SET data=? WHERE id=?',(json.dumps(row),run))
        try:
            if not assigned():
                raise RuntimeError('Assignment changed')
            save(True)
            try:
                row['stage']='files'
                packet_bytes=bundle()
                if hashlib.sha256(packet_bytes).hexdigest()!=APPROVED:
                    raise ValueError('Changed files')
                row['stage']='transfer'
                row['pack']=round(time.monotonic()-started,3)
                save()
                receipt=send(host,run,packet_bytes)
                row.update(receipt,status='passed',stage='complete')
            except (OSError,subprocess.SubprocessError,ValueError,KeyError,TypeError):
                row['status']='failed'
            row['seconds']=round(time.monotonic()-started,3)
            save()
            return row
        finally:
            self.runs.claims.release(JOB.key,token)


def probe(label,port,path,codes):
    # The Angular server and login service can listen exclusively on IPv6 loopback.
    conn=HTTPConnection('localhost',port,timeout=5)
    try:
        conn.request('GET',path,headers={'Host':f'localhost:{port}'})
        res=conn.getresponse()
        return dict(name=label,ok=res.status in codes,port=port)
    except Exception:
        return dict(name=label,ok=False,port=port)
    finally:
        conn.close()


def pdf_check():
    checks=[('Web app',4200,'/',[200]),('Phoenix API',52474,'/',[200,302,401,403]),
            ('PDF service',5080,'/health',[200]),('Reader',8000,'/health',[204]),
              ('Sign-in service reachable',7066,'/',[200,302,401,403,404]),
              ('PDF route through web app',4200,'/pdf-timesheets/v1/batches',[401]),
              ('Phoenix PDF route',52474,'/api/pdf-timesheet-import/link',[405])]
    with ThreadPoolExecutor(5) as pool:
        return list(pool.map(lambda args:probe(*args),checks))

class Preview:
    """Run the reviewed in-memory Notes version only, bound to loopback."""
    def __init__(self):
        self.lock=threading.Lock()
        self.child=None

    @staticmethod
    def state():
        # Windows can take longer than the HTTP timeout to report connection
        # refusal. Confirm a free port locally before probing an existing service.
        try:
            with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as probe:
                if hasattr(socket,'SO_EXCLUSIVEADDRUSE'):
                    probe.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
                probe.bind(('127.0.0.1',8796))
            return 'stopped'
        except OSError:
            pass
        conn=HTTPConnection('127.0.0.1',8796,timeout=1)
        try:
            conn.request('GET','/')
            res=conn.getresponse()
            return 'ready' if res.status==200 and b'aria-label="Search titles"' in res.read(100000) else 'occupied'
        except ConnectionRefusedError:
            return 'stopped'
        except Exception:
            return 'occupied'
        finally:
            conn.close()

    def start(self):
        with self.lock:
            state=self.state()
            if state!='stopped':
                return dict(state=state)
            if self.child and self.child.poll() is None:
                return dict(state='starting')
            source=reference()['server.mjs']
            # Evaluate only the source whose hash was checked above. No project startup scripts.
            source=source[:source.index('if (import.meta.url === pathToFileURL')]
            source+="""
for(const title of ['Buy milk','Call Sam','MILK again','Write report']){
  notes.push({title,id:100000+notes.length});
}
server.listen(8796,'127.0.0.1');
"""
            env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','PATH','TEMP','TMP','WINDIR')}
            self.child=subprocess.Popen([shutil.which('node'),'--input-type=module','-'],creationflags=BACKGROUND_FLAGS, env=env,
                        stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            self.child.stdin.write(source.encode('utf8'))
            self.child.stdin.close()
            for _ in range(25):
                if self.child.poll() is not None:
                    return dict(state='failed')
                if self.state()=='ready':
                    return dict(state='ready')
                time.sleep(.08)
            return dict(state='starting')

def account_status(host,profile,slot):
    tool={1:'codex',2:'claude'}[profile]
    code=Path(__file__).with_name('desk_receive.py').read_text(encoding='utf8')
    code+="""
root=Path.home()/'.local/share/runner-desk/notes-tools'
print(json.dumps(dict(host=socket.gethostname(),state=status(root,%r,%r))))
"""%(tool,slot)
    env={k:v for k,v in os.environ.items() if k not in ('LINEAR_API_KEY','OPENAI_API_KEY','CODEX_API_KEY','ANTHROPIC_API_KEY','ANTHROPIC_AUTH_TOKEN')}
    cmd=[shutil.which('az'),'ssh','arc','-g','GW-Arc-RG','-n',host,'--','-T','-o','BatchMode=yes','python3 -I -B -']
    try:
        output=subprocess.run(cmd,creationflags=BACKGROUND_FLAGS, input=code.encode('utf8'),capture_output=True,timeout=60,check=True,env=env)
        result=json.loads(output.stdout)
        if result['host']==host and result['state'] in ('plan','signed-out','unavailable','unverified'):
            return {'state':result['state']}
    except (KeyError,TypeError,ValueError,subprocess.SubprocessError,OSError):
        pass
    raise RuntimeError('Could not confirm sign-in')

def login_command(host,profile,slot,install=False):
    """Build a native, user-operated terminal command from registered identifiers only."""
    if host not in HOSTS or profile not in (1,2) or (slot!='primary' and uuid.UUID(slot).hex!=slot):
        raise ValueError()
    tool='codex' if profile==1 else 'claude'
    folder=tool+'-'+('home' if slot=='primary' else slot)
    package='@openai/codex@0.178.0'
    auth='CODEX_HOME=$PWD/'+folder+' ./node_modules/.bin/codex login --device-auth' if profile==1 else (
        'CLAUDE_CONFIG_DIR=$PWD/'+folder+' ./node_modules/.bin/claude auth login --claudeai')
    parts=['set -e','hostname | grep -x '+host,'umask 077',
           'mkdir -p ~/.local/share/runner-desk/notes-tools','cd ~/.local/share/runner-desk/notes-tools']
    if profile==2:
        installer=Path(__file__).with_name('desk_claude_install.py').read_bytes()
        parts.append('echo '+base64.b64encode(installer).decode('ascii')+' | base64 -d | python3 -I -B -'+('' if install else ' --check'))
    elif install:
        parts.append('npm install --no-audit --no-fund --save-exact '+package)
    parts += ['test ! -L '+folder,'mkdir -p '+folder,'env -i HOME=$HOME PATH=/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8 TERM=xterm-256color '+auth]
    remote='; '.join(parts)
    # No credentials, free-form text, user labels, callbacks or output pipes.
    return ["powershell.exe","-NoProfile","-WindowStyle","Normal","-Command",
            "az ssh arc -g GW-Arc-RG -n "+host+" -- -tt '"+remote+"'; if ($LASTEXITCODE -ne 0) { Write-Host 'Sign-in stopped. Retry from North Star.'; Start-Sleep -Seconds 8 }"]


def login_terminal(cmd,env):
    # A hidden Desk server must not propagate its startup visibility to the interactive CLI.
    startup=subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow=1  # SW_SHOWNORMAL
    return subprocess.Popen(cmd,env=env,creationflags=subprocess.CREATE_NEW_CONSOLE,
                            startupinfo=startup,close_fds=True)


def sign_in(desk,host,profile,slot,install):
    if type(install) is not bool:
        raise ValueError()
    cmd=login_command(host,profile,slot,install)
    job=Work('login-'+host,'profile-'+host,'native',('account',))
    token=desk.runs.claims.acquire(host,job,{job},set())
    if not token:
        raise RuntimeError('Occupied')
    def release():
        desk.runs.claims.release(job.key,token)
    try:
        env={k:v for k,v in os.environ.items() if not k.upper().startswith(('ANTHROPIC_','OPENAI_','LINEAR_','CODEX_','GH_','GITHUB_'))}
        child=login_terminal(cmd,env)
    except Exception:
        release()
        raise RuntimeError('Terminal unavailable')
    def finish():
        try:
            child.wait()
        finally:
            release()
    threading.Thread(target=finish,daemon=True).start()
    return {'opened':True}
