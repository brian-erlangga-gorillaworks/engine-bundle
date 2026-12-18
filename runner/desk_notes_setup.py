"""Provision a clean, reviewed Notes starter. No model, delivery, credentials or prior work transfers."""
from contextlib import closing
import json
import sqlite3
import time
import threading

import desk_dispatch
import desk_offline
import desk_fleet
import desk_stage_notes as stage
from desk_tracker import NOTES

BOOTSTRAP=r"""
import base64, hashlib, io, socket, tarfile, fcntl, shutil
if socket.gethostname()!=host: raise ValueError('Wrong worker')
os.umask(0o077)
root=Path.home()/'.local/share/runner-desk'
p=root/folder
if root.resolve()!=root or not (root/'notes-tools/node_modules/.bin/codex').is_file():
    raise ValueError('Codex setup required')
p.mkdir(mode=0o700,exist_ok=True)
if p.resolve()!=p or (p/'pilot').is_symlink():
    raise ValueError('Existing checkout needs verification')
lock=(p/'setup.lock').open('a+b')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
if (p/'pilot').exists():
    print('Existing checkout needs verification')
    raise SystemExit(0)
fresh=True
modules=p/'runtime/node_modules'
if modules.resolve()!=modules: raise ValueError('Invalid runtime')
modules.mkdir(mode=0o700,parents=True,exist_ok=True)
missing=runtime_missing(modules)
if missing: install_missing(modules,missing)
if runtime_missing(modules): raise ValueError('Missing packages')
browsers=p/'browsers'
if browsers.resolve()!=browsers: raise ValueError('Invalid browser folder')
browsers.mkdir(mode=0o700,exist_ok=True)
env=dict(HOME=str(Path.home()),PATH='/usr/local/bin:/usr/bin:/bin',LANG='C.UTF-8',
         PLAYWRIGHT_BROWSERS_PATH=str(browsers))
browser=subprocess.run(['node',str(modules/'playwright/cli.js'),'install','chromium','--only-shell'],
    env=env,check=False,timeout=190,capture_output=True,stdin=subprocess.DEVNULL)
if browser.returncode: raise ValueError('Browser install failed')
subprocess.run(['node','-e',"const pw=require('./runtime/node_modules/playwright');pw.chromium.launch({headless:true}).then(b=>b.close()).catch(()=>process.exit(1))"],
    env=env,cwd=p,timeout=40,check=True,capture_output=True,stdin=subprocess.DEVNULL)
"""

def script(host):
    if host not in desk_fleet.HOSTS or not stage.PLAN or stage.START!=stage.PLAN['starter']:
        raise ValueError('No reviewed starter')
    inputs=dict(host=host,folder=stage.ROOT,start=stage.START,base=stage.BASE,engine=stage.ENGINE,
                lanes=stage.NOTES_LANES,profile=stage.feature_profile(),fingerprint=stage.FINGERPRINT)
    return (stage.runtime_source()+''.join(k+'='+repr(v)+'\n' for k,v in inputs.items())+
            stage.packet()+BOOTSTRAP+stage.CHECKOUT+stage.FINALIZE)


def selected(file,rev,host):
    with closing(sqlite3.connect(file)) as db:
        revision,data=db.execute('SELECT rev,data FROM config WHERE id=1').fetchone()
        rows=[m for m in json.loads(data) if m['scope']=='project/'+NOTES]
        if not (rev==revision and len(rows)==1 and host in desk_fleet.HOSTS and
                rows[0]['host']==host and rows[0]['paused'] and rows[0]['profile']==1 and
                rows[0].get('slot','primary')=='primary' and rows[0].get('model')=='gpt-6.2-sol'
                and rows[0].get('effort') in ('medium','high')):
            raise ValueError('Check machine assignment')
        if db.execute("SELECT 1 FROM build_state WHERE name='lease' AND data!='null'").fetchone():
            raise ValueError('Active lease')
        return rows[0]


def claim(file,rev,host):
    selected(file,rev,host)
    claims=desk_dispatch.Claims(file)
    job=desk_dispatch.Work('setup-notes-'+host,'pilot/notes-search',stage.START,('starter',))
    token=claims.acquire(host,job,{job},set())
    if not token:
        raise ValueError('Machine busy')
    try:
        selected(file,rev,host)
    except Exception:
        claims.release(job.key,token)
        raise
    return claims,job,token

import desk_notes_route as route
import desk_build
import desk_notes_health


class Setups:
    def __init__(self,desk):
        self.desk=desk
        self.file=desk.registry.path
        self.lock=threading.RLock()
        self.workers={stage.HOST:desk.builds}
        self.status={}

    def worker(self,host):
        with self.lock:
            if host not in self.workers:
                self.workers[host]=desk_build.for_machine(self.desk.registry,self.desk.runs,host)
            return self.workers[host]

    def health(self,host):
        report=desk_notes_health.read(host)
        self.worker(host).put('health/'+host+'/'+stage.ROOT+'/'+stage.ENGINE,report)
        return report

    def view(self,db):
        result=route.describe(db)
        result['setup']=self.status.copy()
        result['profileControls']={k:json.loads(v) for k,v in db.execute(
            "SELECT name,data FROM build_state WHERE name LIKE 'profile-controls/%'") if json.loads(v)>time.time()}
        result['offline']=desk_offline.pending(db)
        result['canDetach']=desk_offline.eligibility(db,result['release'])
        host=result['release']
        if len(result['targets'])==1 and result['targets'][0]['host']==host:
            data=db.execute('SELECT data FROM build_state WHERE name=?',('health/'+host+'/'+stage.ROOT+'/'+stage.ENGINE,)).fetchone()
            if data:
                report=json.loads(data[0])
                if report.get('host')==host and report.get('starter')==stage.START:
                    if report.get('controls') and report.get('controlsUntil',0)<=time.time():
                        report['controls']=False
                    result['health']=report
        return result

    def current(self):
        with closing(sqlite3.connect(self.file)) as db:
            return self.worker(route.describe(db)['release'])

    def offline_action(self,packet):
        host,run,rev,op=(packet.get(k) for k in ('host','run','rev','op'))
        if (host not in desk_fleet.HOSTS or type(rev)!=int or not isinstance(run,str)
                or op not in ('remove-offline','check-offline')
                or packet!=dict(project=NOTES,host=host,run=run,rev=rev,op=op)):
            raise ValueError('Invalid recovery')
        worker=self.worker(host)
        with worker.lock:
            if worker.live or worker.running:
                raise ValueError('Active operation')
            if op=='remove-offline':
                result=desk_offline.detach(self.file,host,run,rev)
                worker.offers.clear()
                return result
            worker.running=op
        try:
            return desk_offline.release(worker,run)
        finally:
            with worker.lock:
                worker.running=False

    def confirm_profile(self,packet):
        host,slot,rev,head=(packet[k] for k in ('host','slot','rev','head'))
        if (type(rev)!=int or host not in desk_fleet.HOSTS or type(slot)!=str or
                packet!=dict(op='profile-confirm',host=host,slot=slot,rev=rev,head=head,project=NOTES,
                             dedicated=True,includedOnly=True,stopAtLimit=True) or
                any(packet[k] is not True for k in ('dedicated','includedOnly','stopAtLimit'))):
            raise ValueError()
        worker=self.worker(host)
        with worker.lock:
            if worker.running or worker.live or worker.get('lease'):
                raise ValueError()
            worker.running='profile-confirm'
        job=desk_dispatch.Work('notes-profile-confirm-'+host,'pilot/notes-search',head,('.engine',))
        claims=worker.runs.claims
        token=None
        try:
            token=claims.acquire(host,job,{job},set())
            if not token:raise ValueError()
            fleet=self.desk.registry.read()
            if (fleet['rev']!=rev or worker.assignment(rev)!=rev or
                not any(m['host']==host and m['paused'] for m in fleet['machines']) or
                (slot!='primary' and not any(p['host']==host and p['id']==slot and p['profile']==1 for p in fleet['accounts']))):
                raise ValueError()
            report=worker.remote('profile-confirm',slot=slot,head=head,dedicated=True,includedOnly=True,stopAtLimit=True)
            if report['confirmed'] is not True or report['slot']!=slot:
                raise ValueError()
            worker.put('profile-controls/'+host+'/'+slot,report['until'])
            return report
        finally:
            if token:claims.release(job.key,token)
            worker.running=False

    def confirm_subscription(self, packet):
        host,rev=packet.get('host'),packet.get('rev')
        head,checked=packet.get('head'),packet.get('checked')
        expected=dict(op='confirm-subscription',project=NOTES,host=host,rev=rev,head=head,
                      checked=checked,slot='primary',models=['gpt-6.2-sol','gpt-6.3-astra'],
                      effort='high',dedicated=True,noCredits=True,stopAtLimit=True)
        if (type(rev)!=int or type(checked)!=int or host not in desk_fleet.HOSTS
                or packet!=expected or any(packet[k] is not True for k in ('dedicated','noCredits','stopAtLimit'))):
            raise ValueError()
        claims,job,token=claim(self.file,rev,host)
        try:
            with closing(sqlite3.connect(self.file)) as db:
                route_info=self.view(db)
            row=route_info['targets'][0]
            report=route_info.get('health') or {}
            if (route_info['rev']!=rev or route_info['release']!=host or not row['release']
                    or row['effort']!='high' or row['host']!=host or report.get('host')!=host
                    or report.get('checked')!=checked or not 0<=time.time()-checked<3600
                    or not report.get('login') or not report.get('paused') or report.get('head')!=head
                    or report.get('controls') is not False):
                return dict(error='recheck')
            try:
                report=desk_notes_health.confirm(host,head)
            except Exception:
                return dict(error='unconfirmed')
            if (not report.get('controls') or report.get('head')!=head or report.get('host')!=host
                    or not report.get('login') or not report.get('paused') or report.get('controlsUntil',0)<=time.time()):
                return dict(error='unconfirmed')
            self.worker(host).put('health/'+host+'/'+stage.ROOT+'/'+stage.ENGINE,report)
            return dict(confirmed=True,host=host,until=report['controlsUntil'])
        finally:
            claims.release(job.key,token)

    def move(self,packet):
        # A clean starter can change assignments without transporting a repository.
        # Never substitute it for work already on either host.
        rev,host,dest=packet.get('rev'),packet.get('host'),packet.get('destination')
        if (type(rev)!=int or packet!=dict(project=NOTES,host=host,rev=rev,op='move',
                destination=dest,starter=stage.START) or host==dest or
                dest not in desk_fleet.HOSTS or host not in desk_fleet.HOSTS):
            raise ValueError()
        source=selected(self.file,rev,host)
        with closing(sqlite3.connect(self.file)) as db:
            if not route.installed(db,host):
                raise ValueError()
            bound=route.installed(db,dest)
        claims,job,token=claim(self.file,rev,host)
        other=desk_dispatch.Work('move-notes-'+dest,'notes-destination/'+dest,stage.START,('starter',))
        target=None
        try:
            if any(m['host']==dest for m in self.desk.registry.read()['machines']):
                return dict(error='busy')
            target=claims.acquire(dest,other,{other},set())
            if not target:
                return dict(error='busy')
            for machine in ([host,dest] if bound else [host]):
                state=self.worker(machine).refresh()
                if (not state.get('paused') or state.get('history') or state.get('dirty') or
                        state.get('active') or state.get('head')!=stage.START or
                        state.get('slot')!='primary' or state.get('phase')!='not-started'):
                    return dict(error='checkpoint')
            with closing(sqlite3.connect(self.file)) as db,db:
                db.execute('BEGIN IMMEDIATE')
                version,raw=db.execute('SELECT rev,data FROM config WHERE id=1').fetchone()
                rows=json.loads(raw)
                if version!=rev or source not in rows or any(m['host']==dest for m in rows):
                    raise ValueError()
                for machine,key,value in ((host,job.key,token),(dest,other.key,target)):
                    if not db.execute('SELECT 1 FROM claims WHERE machine=? AND ticket=? AND token=?',
                                      (machine,key,value)).fetchone():
                        raise ValueError()
                rows[rows.index(source)]=dict(source,host=dest,slot='primary',paused=True)
                db.execute('UPDATE config SET data=?,rev=rev+1 WHERE id=1',(json.dumps(rows),))
            return dict(moved=True,host=dest)
        finally:
            if target:
                claims.release(other.key,target)
            claims.release(job.key,token)

    def start(self,packet):
        host=packet.get('host')
        rev=packet.get('rev')
        if (type(rev)!=int or packet!=dict(project=NOTES,host=host,rev=rev,op='prepare',
                starter=stage.START,effort='high') or host not in desk_fleet.HOSTS or not stage.PLAN):
            raise ValueError()
        with self.lock:
            if self.status.get('busy'):
                return dict(error='busy')
            with closing(sqlite3.connect(self.file)) as db:
                if route.installed(db,host):
                    raise ValueError('Existing release')
            claims,job,token=claim(self.file,rev,host)
            self.status=dict(host=host,busy=True,phase='Checking assignment')
            threading.Thread(target=self.execute,args=(host,rev,claims,job,token),daemon=True).start()
            return self.status.copy()

    def execute(self,host,rev,claims,job,token):
        message='Check the project assignment and the saved starter.'
        release=True
        def phase(value):
            self.status=dict(host=host,busy=True,phase=value)
        try:
            # Never substitute a clean tree for paused work in the same campaign.
            with closing(sqlite3.connect(self.file)) as db:
                for other in desk_fleet.HOSTS:
                    if other==host or not route.installed(db,other):
                        continue
                    prior=self.worker(other).get('snapshot',{})
                    if (not prior.get('paused') or prior.get('active') or prior.get('dirty')
                        or prior.get('history') or prior.get('head')!=stage.START):
                        message='Another machine has previous work. Keep it paused until its revision is handed off.'
                        raise ValueError()
            source=script(host)
            selected(self.file,rev,host)
            phase('Installing the starter, engine and browser checks')
            message='Check Arc, Node, npm, Git, Codex and browser availability, then retry setup.'
            try:
                result=stage.arc(source,timeout=360,file_stdio=True,host=host)
            except Exception as exc:
                if not isinstance(exc,RuntimeError):
                    release=False
                raise
            if result not in ('Starter and engine installed. Project and runner paused.',
                              'Existing checkout needs verification'):
                raise ValueError()
            phase('Verifying the paused checkout')
            message='Could not verify a clean, paused starter. Existing files were preserved.'
            worker=self.worker(host)
            info=worker.refresh()
            if (info['head']!=stage.START or info.get('history') or info.get('active')
                or info.get('dirty') or info.get('paused') is not True or info.get('slot')!='primary'):
                raise ValueError()
            selected(self.file,rev,host)
            with closing(sqlite3.connect(self.file)) as db,db:
                db.execute('BEGIN IMMEDIATE')
                if not db.execute('SELECT 1 FROM claims WHERE machine=? AND ticket=? AND token=?',
                                  (host,job.key,token)).fetchone():
                    raise ValueError()
                version,raw=db.execute('SELECT rev,data FROM config WHERE id=1').fetchone()
                rows=json.loads(raw)
                row=next(m for m in rows if m['host']==host)
                if version!=rev or row['scope']!='project/'+NOTES or not row['paused']:
                    raise ValueError()
                row['effort']='high'
                db.execute('UPDATE config SET data=?,rev=rev+1 WHERE id=1',(json.dumps(rows),))
                db.execute('INSERT OR REPLACE INTO build_state(name,data) VALUES(?,?)',
                           (route.key(host),json.dumps(route.binding(host))))
            phase('Checking the sandbox and subscription')
            message='Checkout installed. Recheck the sandbox and subscription.'
            self.health(host)
            message='Notes is set up and paused.'
        except Exception:
            pass
        finally:
            if not release or not claims.release(job.key,token):
                message='Setup outcome unknown. The reservation is held until the worker can be checked.'
            self.status=dict(host=host,busy=False,phase=message)
