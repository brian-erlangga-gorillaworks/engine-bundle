"""Owner-operated Notes control plane. Browser actions never supply worker code, paths or grants."""
from contextlib import closing, nullcontext
import hashlib
import json
import re
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
import time
import uuid

import desk_dispatch
import desk_fleet
import desk_progress
import desk_pause_review
import desk_continuation
import desk_limits
from desk_metrics import Metrics
import desk_notes_health
import desk_stage_notes as stage
from desk_tracker import NOTES

HOST=stage.HOST
SCOPE='project/'+NOTES
TARGET=dict(model='gpt-6.2-sol',effort='high')
REMOTE=Path(__file__).with_name('desk_ship_remote.py')


class Blocked(Exception):
    pass


def require(ok,reason):
    if not ok:
        raise Blocked(reason)


def valid_checks(rows):
    if stage.PLAN:
        return [x['name'] for x in rows if not x['name'].startswith('prevent.')]==stage.PLAN['jobs']
    return len(rows)==7


def worker_request(op,host,values):
    desk_notes_health.verify_local()
    settings=[host,stage.ROOT,stage.ENGINE,stage.START,stage.BASE,stage.FINGERPRINT,NOTES]
    return stage.runtime_source()+REMOTE.read_text(encoding='utf8')+'\nprint(json.dumps(request(%r,%r,%r)))\n'%(settings,op,values)


class StatusReader:
    # Reuse a read-only connection for the lifetime of one run. The remote
    # receives one fixed status program, then accepts only a one-byte pulse.
    def __init__(self,host):
        self.host=host
        self.stream=None

    def close(self):
        pipe,self.stream=self.stream,None
        if pipe:pipe.close()

    def read(self):
        import shutil
        from desk_windows_job import ArcStream
        code=None
        if self.stream is None:
            require(self.host in desk_fleet.HOSTS,'assignment')
            code=worker_request('status',self.host,{}).encode()
            wrapper=("import sys,subprocess;f=sys.stdin.buffer;src=f.read("+str(len(code))+");"
                     "assert len(src)=="+str(len(code))+";"
                     "loop=iter(lambda:f.read(1),bytes());"
                     "all(p==bytes([49]) and subprocess.run([sys.executable,*sys.argv[1:]],input=src,timeout=35).returncode==0 for p in loop)")
            command=[shutil.which('az'),'ssh','arc','-g','GW-Arc-RG','-n',self.host,'--','-T','-o','BatchMode=yes',
                     'python3','-I','-B','-u','-c',"'"+wrapper+"'",'-I','-B','-']
            env={k:v for k,v in os.environ.items() if not k.upper().startswith(
                 ('LINEAR_','OPENAI_','ANTHROPIC_','AZURE_OPENAI_','CLAUDE_','CODEX_','GH_','GITHUB_'))}
            self.stream=ArcStream(command,env)
        pipe=self.stream
        timer=threading.Timer(50,pipe.kill)
        timer.start()
        try:
            if code:pipe.stdin.write(code.decode())
            pipe.stdin.write('1')
            pipe.stdin.flush()
            raw=pipe.stdout.readline(24*1024*1024)
            require(raw.endswith('\n'),'offline')
            answer=json.loads(raw)
            require(isinstance(answer,dict) and 'error' not in answer,'offline')
            return answer
        except Exception:
            self.close()
            raise
        finally:
            timer.cancel()


def exchange(op,*,host=HOST,**values):
    code=worker_request(op,host,values)
    timeout={'status':50,'test':475,'preview':55,'plan':60,'profile-confirm':65}.get(op,180)
    try:
        try:
            reply=stage.arc(code,host=host,timeout=timeout,file_stdio=True)
        except subprocess.TimeoutExpired:
            if op!='plan':raise
            reply=stage.arc(code,host=host,timeout=timeout,file_stdio=True)
    except stage.RelayUnavailable as exc:
        raise Blocked('arc-relay') from exc
    if not reply:
        raise Blocked('uncertain')
    answer=json.loads(reply)
    if answer.get('error'):
        raise Blocked(answer['error'])
    return answer


def adapter(slot='primary',*,host=HOST):
    """Use the pinned operator protocol. Neither model CLI nor shell is exposed as HTTP."""
    desk_notes_health.verify_local()
    path=str(stage.EXPORT/'runner')
    if path not in sys.path:
        sys.path.insert(0,path)
    import gwstack_arc
    require(Path(gwstack_arc.__file__).resolve().parent==Path(path).resolve() and
            gwstack_arc.worker.desk.engine_digest()==stage.FINGERPRINT,'engine')
    from types import SimpleNamespace
    # The pinned transport's first inspection is a single stdin script too.
    # Do not use Windows communicate() here: az.cmd may leave a pipe writer alive.
    inspected=threading.Event()
    def query(packet,timeout):
        # Only the immutable, no-grant inspection can be retried. The worker stream never is.
        header='host,folder,slot,expected,grant='+repr((host,stage.ROOT,slot,stage.FINGERPRINT,None))
        if packet!=header+'\n'+gwstack_arc.REMOTE:
            return stage.arc(packet,host=host,timeout=timeout,file_stdio=True)
        try:
            channel=getattr(client,'ready_channel',None)
            if channel is not None:
                require(packet.encode('utf8')==client.inspection_bytes,'changed')
                try:
                    return desk_continuation.inspect_channel(channel,packet,min(timeout,55))
                except (OSError,ValueError) as exc:
                    raise Blocked('inspection-timeout') from exc
            for attempt in range(2):
                try:
                    return stage.arc(packet,host=host,timeout=min(timeout,55),file_stdio=True)
                except (subprocess.TimeoutExpired,stage.RelayUnavailable) as exc:
                    if attempt:
                        raise Blocked('inspection-timeout') from exc
        finally:
            inspected.set()
    bound=SimpleNamespace(HOST=host,ROOT=stage.ROOT,arc=query)
    client=gwstack_arc.Notes(bound,slot)
    client.inspection_bytes=('host,folder,slot,expected,grant='+repr((host,stage.ROOT,slot,stage.FINGERPRINT,None))+'\n'+gwstack_arc.REMOTE).encode('utf8')
    client.inspected=inspected
    client.supports_ready_channel=os.name=="nt"
    return client


def accepts_sessions(limit,used):
    return type(used) is int and used>=0 and (limit=='continuous' or
            (type(limit) is int and limit>0 and used<=limit))


def matches(m,target=TARGET,*,host=HOST):
    return bool(m and m['host']==host and m['scope']==SCOPE and m['profile']==1 and
                isinstance(m.get('slot','primary'),str) and re.fullmatch('primary|[a-f0-9]{32}',m.get('slot','primary')) and all(m.get(k)==v for k,v in target.items()))


def stopped_at_starter(info,run,reason='paused',integrated_head=None):
    if integrated_head is not None:
        if (not re.fullmatch('[a-f0-9]{40}',integrated_head) or integrated_head==stage.START
                or info.get('active') is not None or info.get('reason')!='unknown'
                or not any(t.get('integrated')==integrated_head and t.get('verdict')=='clean'
                           for t in info.get('ticketReviews',[]))):
            return False
        reason='unknown'
    history=info.get('history') or []
    return bool(stage.FEATURE and run and info.get('engine')==stage.ENGINE
                and info.get('starter')==stage.START and info.get('head')==(integrated_head or stage.START)
                and info.get('phase')=='stopped' and info.get('reason')==reason
                and info.get('paused') is True and info.get('dirty')==0
                and info.get('active') in (None,run) and not info.get('activity',{}).get('agents')
                and history and history[0].get('run')==run and history[0].get('state')=='started')


class Lease:
    """Give the pinned dispatcher the exact lease already acquired before worker activation."""
    def __init__(self,file,record):
        self.file=file
        self.record=record

    def acquire(self,host,job,approved,completed,*,isolated=False):
        require(not isolated and host==self.record.get('host',HOST) and job.key==self.record['key'] and job in approved
                and desk_dispatch.decide(job,approved,completed)=='agent-ready','changed')
        with closing(sqlite3.connect(self.file)) as db:
            row=db.execute('SELECT token FROM claims WHERE ticket=? AND machine=? AND repo=? AND revision=?',
                           (job.key,host,job.repo,job.revision)).fetchone()
        require(row and row[0]==self.record['token'],'busy')
        return row[0]

    def release(self,ticket,token):
        # Actual release follows remote pause acknowledgement and receipt storage.
        return ticket==self.record['key'] and token==self.record['token']


class Builds:
    host=HOST
    def __init__(self,registry,runs,remote=exchange,transport=adapter):
        self.registry,self.runs,self.remote,self.transport=registry,runs,remote,transport
        self.file=runs.file
        self.metrics=Metrics()
        self.lock=threading.RLock()
        self.refresh_lock=threading.Lock()
        self.observation={}
        self.offers={}
        self.live=None
        self.running=False
        with closing(sqlite3.connect(self.file)) as db,db:
            db.execute('CREATE TABLE IF NOT EXISTS build_state(name TEXT PRIMARY KEY,data TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS build_events(id INTEGER PRIMARY KEY,at INTEGER,kind TEXT,detail TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS build_outcomes(engine TEXT, run TEXT, at INTEGER, outcome TEXT, reason TEXT, PRIMARY KEY(engine,run))')
        # A host can be materialized inside a read transaction. Never attempt a
        # second connection's write here. view() derives uncertainty from the lease.

    @classmethod
    def state_key(cls,name):
        if cls.host!=stage.HOST and name in ('snapshot','proof','verified','notice','notes-guidance'):
            return f'{cls.host}/{stage.ROOT}/{stage.ENGINE}/{name}' 
        # Old consoles can still refresh. Isolate evidence, share the worker lease and control.
        if stage.FEATURE and name in ('snapshot','proof','verified','notice','notes-guidance'):
            return f'{stage.ROOT}/{stage.ENGINE}/{name}'
        return f'{stage.ENGINE}/{name}' if name in ('snapshot','proof','verified','notice') else name

    def get(self,name,default=None):
        name=self.state_key(name)
        with closing(sqlite3.connect(self.file)) as db:
            row=db.execute('SELECT data FROM build_state WHERE name=?',(name,)).fetchone()
        return json.loads(row[0]) if row else default

    def put(self,name,data):
        name=self.state_key(name)
        with closing(sqlite3.connect(self.file)) as db,db:
            db.execute('INSERT OR REPLACE INTO build_state VALUES(?,?)',(name,json.dumps(data)))

    def event(self,kind,detail):
        if stage.PLAN:
            detail=dict(detail,starter=stage.START,host=self.host,engine=stage.ENGINE)
        with closing(sqlite3.connect(self.file)) as db,db:
            db.execute('INSERT INTO build_events(at,kind,detail) VALUES(?,?,?)',(int(time.time()),kind,json.dumps(detail)))

    def outcomes(self,history):
        with closing(sqlite3.connect(self.file)) as db,db:
            for row in history:
                if row.get('state') not in ('held','qa-ready'):
                    continue
                reason=row.get('reason','unknown')
                if row['state']=='qa-ready':
                    outcome='qa-ready'
                elif reason in ('axe-core','playwright','playwright-core','chromium','sandbox','node','ui-verifier'):
                    outcome='environment'
                elif reason in ('checks','review'):
                    outcome='implementation'
                else:
                    outcome='other'
                db.execute('''INSERT INTO build_outcomes VALUES(?,?,?,?,?)
                    ON CONFLICT(engine,run) DO UPDATE SET outcome=excluded.outcome,reason=excluded.reason
                    WHERE build_outcomes.reason='unknown' AND excluded.reason!='unknown' ''',
                    (stage.ENGINE,row['run'],row.get('at',0),outcome,reason))

    @classmethod
    def result_state(cls,db):
        # One consistent read for the dashboard and the approval transaction.
        keys={cls.state_key(k):k for k in ('snapshot','verified','lease','proof','control','notes-guidance','notice')}
        state={keys[k]:json.loads(v) for k,v in db.execute(
            'SELECT name,data FROM build_state WHERE name IN ('+','.join('?' for _ in keys)+')',tuple(keys))}
        info=state.get('snapshot',{})
        lease=state.get('lease')
        if info.get('engine')!=stage.ENGINE or (stage.FEATURE and info.get('starter')!=stage.START):
            info={}
        info['verified']=False
        if (info.get('history') and not lease and not info.get('dirty') and not info.get('active')
                and info.get('phase')=='ready' and info.get('paused')):
            last=info['history'][0]
            if (last['state']=='qa-ready' and type(last.get('run')) is str and last['head']==info['head']
                    and re.fullmatch('[0-9a-f]{64}',last.get('proof') or '')):
                record=state.get('verified',{})
                info['verified']=record.get('engine')==stage.ENGINE and all(
                    k in last and record.get(k)==last[k] for k in ('run','head','proof','state','sessions'))
        state['snapshot']=info
        if info['verified']:
            identity=dict(project=NOTES,engine=stage.ENGINE,run=last['run'],head=last['head'],proof=last['proof'])
            name='human-qa/'+desk_progress.digest(identity)
            state['identity']=identity
            state['qa_key']=name
            row=db.execute('SELECT data FROM build_state WHERE name=?',(name,)).fetchone()
            if row:
                decision=json.loads(row[0])
                if all(decision.get(k)==v for k,v in identity.items()):
                    state['qa']=decision
        return state

    def approve_qa(self,data,reviewer):
        require(type(reviewer) is str and reviewer and reviewer.isprintable() and data.get("project")==NOTES,"reviewer")
        require(set(data)=={'project','op','run','head','proof','confirmation'},'invalid')
        phrase=data['confirmation']
        require(type(phrase) is str and phrase.isascii() and phrase.strip().lower()=='i approve','confirmation')
        with self.lock, closing(sqlite3.connect(self.file)) as db,db:
            db.execute('BEGIN IMMEDIATE')
            require(not self.running and not self.live and not db.execute(
                'SELECT 1 FROM claims WHERE machine=?',(self.host,)).fetchone(),'busy')
            state=self.result_state(db)
            identity=state.get('identity')
            require(identity and all(data[k]==identity[k] for k in ('project','run','head','proof')),'changed')
            act=state['snapshot'].get('activity',{})
            require(not state.get('notice') or state['notice']=='offline','uncertain')
            require(act.get('checks')!='failed' and not act.get('reviewHeld') and
                    not (act.get('findingsCurrent') and act.get('findings')),'changed')
            if 'qa' in state:
                return state['qa']
            decision=dict(identity,at=int(time.time()),source='windows-owner',reviewer=reviewer,approved=True)
            raw=json.dumps(decision)
            db.execute('INSERT INTO build_state VALUES(?,?)',(state['qa_key'],raw))
            db.execute('INSERT INTO build_events(at,kind,detail) VALUES(?,?,?)',
                       (decision['at'],'human-qa',json.dumps(dict(decision,starter=stage.START,host=self.host))))
            return decision

    def view(self,connection=None,*,include_identity=False):
        with (nullcontext(connection) if connection is not None else closing(sqlite3.connect(self.file))) as db:
            if connection is None:db.execute('BEGIN')
            state=self.result_state(db)
            info=state['snapshot']
            proof=state.get('proof',{})
            lease=state.get('lease')
            run=(self.live or lease or (info.get('history') or [{}])[0]).get('run')
            detached={}
            if stage.FEATURE and run and not lease and not self.live and info.get('phase')=='stopped':
                row=db.execute('SELECT data FROM build_state WHERE name=?',('detached-'+str(run),)).fetchone()
                if row: detached=json.loads(row[0])
            if not stage.FEATURE:
                outcomes=dict(db.execute('SELECT outcome,COUNT(*) FROM (SELECT outcome,ROW_NUMBER() OVER (PARTITION BY run ORDER BY at DESC,rowid DESC) n FROM build_outcomes) WHERE n=1 GROUP BY outcome'))
            reasons=dict(db.execute('SELECT run,reason FROM build_outcomes WHERE engine=?',(stage.ENGINE,)))
            events=[dict(at=t,kind=k,detail=json.loads(d)) for t,k,d in db.execute(
                'SELECT at,kind,detail FROM build_events ORDER BY id DESC LIMIT 20')]
            if stage.PLAN and run and info.get('reason')=='paused' and not lease and not self.live:
                # The most recent 20 global events can omit the pause evidence.
                # Read this run in insertion order, including same-second actions.
                actions=[dict(at=t,kind=k,detail=json.loads(d),sequence=seq) for seq,t,k,d in db.execute(
                    "SELECT id,at,kind,detail FROM build_events WHERE kind IN ('start','pause','stop','receipt') "
                    "AND json_extract(detail,'$.run')=? ORDER BY id DESC",(run,))]
                events=actions+[e for e in events if e['detail'].get('run')!=run or
                                e['kind'] not in ('start','pause','stop','receipt')]
            if stage.FEATURE:
                events=[ev for ev in events if ev['detail'].get('host',stage.HOST)==self.host and ev['detail'].get('engine')==stage.ENGINE and (not stage.PLAN or ev['detail'].get('starter')==stage.START)]
                outcomes=dict(db.execute('SELECT outcome,COUNT(*) FROM build_outcomes WHERE engine=? GROUP BY outcome',(stage.ENGINE,)))
            try:
                assignment=next((m for m in json.loads(db.execute('SELECT data FROM config WHERE id=1').fetchone()[0])
                                 if m.get('host')==self.host),None)
            except (TypeError,ValueError,sqlite3.Error):
                assignment=None
        if stage.PLAN:
            # The same engine can process multiple unrelated starters.
            from collections import Counter
            outcomes=dict(Counter('qa-ready' if row.get('state')=='qa-ready' else 'other'
                                  for row in info.get('history',[]) if row.get('state') in ('held','qa-ready')))
        for row in info.get('history',[]):
            reason=reasons.get(row['run'],'unknown')
            if reason!='unknown':
                row['reason']=reason
            else:
                row.setdefault('reason','unknown')
        tracker=desk_progress.view(Path(self.file).parent,run,host=self.host) if stage.FEATURE else None
        stopped=not self.live and stopped_at_starter(info,run)
        archived=bool(not self.live and (stopped or stopped_at_starter(info,run,"strict-review")) and not lease and not info.get('active') and detached.get('engine')==stage.ENGINE
                      and detached.get('digest')==info.get('digest') and detached.get('run')==run)
        removable=bool(stopped and lease and lease.get('engine')==stage.ENGINE and state.get('control')=='pause')
        # Only record_receipt writes these events after matching the approved grant.
        # Never infer a saved result from a worker snapshot or a previous run.
        closeout=None
        job=self.live
        if lease and lease.get('engine')==stage.ENGINE and (not job or
                (job.get('state')=='finishing' and job.get('run')==lease['run'])):
            for ev in events:
                d=ev['detail']
                if (ev['kind']=='receipt' and d.get('run')==lease['run'] and
                        d.get('engine')==stage.ENGINE and d.get('state') in ('held','qa-ready')):
                    closeout=dict(run=d['run'],state=d['state'],head=d.get('head'),at=ev['at'])
                    break
        # checkpointValid: the pause evidence checks out. resumable: Resume would actually be accepted now.
        # resumeBlock names why a valid checkpoint cannot resume, and checkpointError marks closed evidence
        # that will never pass by waiting, so the dashboard offers reconciliation instead of polling.
        checkpoint=False
        block=error=None
        if stage.PLAN and info.get('reason')=='paused' and not lease and not job and tracker:
            try:
                desk_pause_review.review(dict(info=info,host=self.host,tracker=tracker,events=events),
                                         Path(self.file).parent)
                checkpoint=True
            except Exception:
                if tracker.get('state')=='closed' and tracker.get('run')==(info.get('history') or [{}])[0].get('run'):
                    error='reconcile'
        if checkpoint:
            if state.get('notice'):
                block='offline-notice'
            else:
                if not assignment or assignment.get('scope')!='project/'+NOTES:
                    block='assignment'
                elif assignment.get('slot','primary')!=info.get('slot','primary'):
                    block='handoff-required'
        resumable=checkpoint and not block
        return dict(resumable=resumable,checkpointValid=checkpoint,resumeBlock=block,checkpointError=error,**({"_identity":state.get("identity")} if include_identity else {}),closeout=closeout,observation=self.observation if job and self.observation.get("run")==job.get("run") else {},detached=archived,removable=removable,tracker=tracker,handoffVersion=1,qa=state.get('qa'),guidance=state.get('notes-guidance',{'revision':0,'text':''}),info=info,outcomes=outcomes,proof=proof if proof.get('digest')==info.get('digest') else {},
                    notice=state.get('notice'),job=job,uncertain=bool(lease and not job),
                    operation=self.running,events=events,control=state.get('control') if lease else None)

    def refresh(self):
        with self.refresh_lock:
            return self._refresh()

    def _refresh(self,reader=None):
        try:
            with self.metrics.measure('worker-status'):
                result=reader.read() if reader else self.remote('status')
            require(result.get('engine')==stage.ENGINE and result['starter']==stage.START,'engine')
            self.outcomes(result.get('history',[]))
            self.put('snapshot',result)
            if self.get('notice')=='offline' or self.get('notice') in ('arc-relay','connection-before-start') and not self.get('lease'):
                self.put('notice',None)
            return result
        except Exception as exc:
            if isinstance(exc,Blocked) and str(exc)=='arc-relay':
                self.put('notice','arc-relay')
            elif not self.get('lease') or self.live:
                self.put('notice','offline')
            raise

    def assignment(self,rev=None):
        fleet=self.registry.read()
        row=next((m for m in fleet['machines'] if m['host']==self.host),None)
        require(matches(row,desk_limits.assigned_model(self) if stage.PLAN else TARGET,host=self.host),'assignment')
        require(rev is None or fleet['rev']==rev,'changed')
        return fleet['rev']

    def offer(self,op,body):
        with self.lock:
            now=time.time()
            token=uuid.uuid4().hex
            self.offers={token:(op,now+300,body)}
            return token

    def consume(self,op,token):
        with self.lock:
            proposal=self.offers.pop(token,None)
            require(proposal and proposal[0]==op and time.time()<proposal[1],'expired')
            return proposal[2]

    def action(self,data,*,reviewer=None):
        require(self.runs.enabled and data.get('project')==NOTES,'disabled')
        op=data.get('op')
        if op=='approve-qa':
            return self.approve_qa(data,reviewer)
        if op in ('guidance','feedback'):
            # Bind guidance to the machine and assignment revision the owner saw when the dialog opened.
            scope={'run','head','host','rev'} if op=='feedback' else {'host','rev'}
            require(set(data)==({'op','project','revision','text'}|scope) and type(data['revision']) is int
                    and type(data['rev']) is int,'invalid')
            text=data['text']
            require(type(text) is str and len(text)<=1200 and text==text.strip() and
                    all(c.isprintable() or c=='\n' for c in text),'invalid')
            with self.lock, closing(sqlite3.connect(self.file)) as db,db:
                require(not self.running,'busy')
                db.execute('BEGIN IMMEDIATE')
                import desk_notes_route
                route=desk_notes_route.describe(db)
                require(data['host']==self.host and route['rev']==data['rev'] and len(route['targets'])==1
                        and route['targets'][0]['host']==self.host and route['targets'][0]['release'],'changed')
                if op=='feedback':
                    current_build=self.view(db)
                    require(not self.live and not self.running and not current_build.get('uncertain')
                        and current_build['resumable'] and self.host==data['host']
                        and current_build['tracker']['run']==data['run'] and current_build['info']['head']==data['head']
                        and text and not db.execute('SELECT 1 FROM claims WHERE machine=?',(self.host,)).fetchone(),'changed')
                current=self.get('notes-guidance',{'revision':0})
                require(current['revision']==data['revision'],'changed')
                note=dict(revision=current['revision']+1,text=text)
                db.execute('INSERT OR REPLACE INTO build_state VALUES(?,?)',(self.state_key('notes-guidance'),json.dumps(note)))
                self.offers={key:offer for key,offer in self.offers.items() if offer[0]!='start'}
                return note
        keys={'op','project','handoff'} if op=='plan' and 'handoff' in data else {'op','project'} | ({'token'} if op in ('checkpoint','start') else {'run'} if op in ('pause','stop') else set())
        if op=='detach-paused':
            keys.update(('run','rev'))
        if op=='start' and stage.FEATURE:
            keys.add('linearApproval')
        require(set(data)==keys,'invalid')
        if op in ('pause','stop'):
            return self.control(op,data['run'])
        with self.lock:
            require(not self.running,'busy')
            require(op in ('refresh','diff','test','plan','checkpoint','start','reconcile','runtime','detach-paused'),'invalid')
            if op not in ('refresh','reconcile','detach-paused'):
                require(not self.get('lease') and not self.live,'busy')
            self.running=op
        try:
            if op=='refresh':
                self.refresh()
                if not self.live and not self.get('lease') and self.get('notice') in ('inspection-timeout','ticket-check-failed'):
                    self.put('notice',None)
                return self.view()
            if op=='detach-paused':
                return self.detach_paused(data['run'],data['rev'])
            if op=='start':
                proposal=self.consume(op,data['token'])
                if stage.FEATURE:
                    require(data.get('linearApproval')==desk_progress.digest(proposal['progress']),'linear-approval')
                return self.start(proposal)
            if op=='reconcile':
                return self.reconcile()
            job=desk_dispatch.Work('notes-'+op,'pilot/notes-search',stage.START,('.engine',))
            token=self.runs.claims.acquire(self.host,job,{job},set())
            require(token,'busy')
            try:
                try:
                    return self.review(op,data)
                except Blocked as exc:
                    if str(exc).startswith('runtime-'):
                        self.refresh()
                    raise
            finally:
                self.runs.claims.release(job.key,token)
        finally:
            self.running=False

    def review(self,op,data):
        if op=='runtime':
            result=self.remote('runtime')
            self.event('runtime',dict(state=result['code'],attempts=result['attempts'],engine=stage.ENGINE))
            if result['ok'] and str(self.get('notice')).startswith('runtime-'):
                self.put('notice',None)
            self.refresh()
            return result
        info=self.get('snapshot') or self.refresh()
        digest=info['digest']
        if op=='plan':
            rev=self.assignment()
            fleet=self.registry.read()
            require(fleet['rev']==rev,'changed')
            assigned=next(m for m in fleet['machines'] if m['host']==self.host).get('slot','primary')
            current=info.get('slot','primary')
            note=self.get('notes-guidance',{'revision':0,'text':''})
            transfer=data.get('handoff')
            if 'handoff' in data:
                require(isinstance(transfer,dict) and set(transfer)=={'slot','digest','revision','text','from','rev'}
                        and transfer['from']==current and transfer['digest']==digest
                        and transfer['revision']==note['revision'] and transfer['rev']==rev,'changed')
                require(info.get('paused') and not info.get('active') and not info.get('dirty')
                        and info.get('phase')!='ready' and not self.get('notice'),'hold')
                require(info.get('reason')!='provider-limit','provider-limit')
                target=transfer['slot']
                require(target!=current and (target=='primary' or any(a['id']==target and a['host']==self.host
                        and a['profile']==1 for a in fleet['accounts'])),'assignment')
                text=transfer['text']
                require(type(text) is str and 0<len(text)<=1200 and text==text.strip()
                        and all(c.isprintable() or c=='\n' for c in text),'guidance-unsupported')
                require(not note['text'] or text.endswith(note['text']),'changed')
            else:
                require(assigned==current,'handoff-required')
                target=current
                text=note['text']
            pref=desk_limits.notes_pref(self) if stage.PLAN else None
            options={'builders':pref['builders']} if pref else {}
            if pref and 'routing' in pref:
                options['routing']=pref['routing']
            resume=None
            if stage.PLAN and info.get('history') and info.get('phase')=='stopped':
                require(assigned==current,'assignment')
                try:
                    resume=desk_pause_review.review(dict(self.view(),host=self.host,operation=False),Path(self.file).parent)
                except Exception:
                    raise Blocked('linear-reconcile') from None
                options['continuation']=resume
            answer=self.remote('plan',digest=digest,slot=target,**options)
            if pref:
                require(answer.get('builders')==pref['builders'],'changed')
            require(answer.get('runtime',{}).get('ok') is True,'runtime-preflight')
            spec=answer['execution']
            if pref:
                expected=desk_limits.routing.route_targets(pref.get('routing',desk_limits.routing.BALANCED))
                require(spec.get('targets')==expected,'changed')
            cycles=answer.get('cycleLimit')
            if 'cycleLimit' in info or cycles is not None:
                require(cycles==info.get('cycleLimit') and
                        ((cycles=='continuous' and spec['session_limit']=='continuous')
                         or (type(cycles) is int and cycles>0)),'changed')
            require(spec['engine']==stage.FINGERPRINT and spec['host']==self.host and spec['project']==NOTES
                    and spec['slot']==target and spec['repository']=='pilot/notes-search'
                    and spec['targets']['ship']==(expected['ship'] if pref else TARGET) and spec['head']==info['head']
                    and spec['base']==stage.BASE and spec['branch']=='codex/notes-search'
                    and ((spec['session_limit']==answer['available']=='continuous') or
                         (type(spec['session_limit']) is int and accepts_sessions(spec['session_limit'],answer['available'])
                          and answer['available']>=3)),'changed')
            require(not text or answer.get('guidanceVersion')==1,'guidance-unsupported')
            preview=None
            if stage.FEATURE:
                require(stage.ROOT==stage.FEATURE_ROOT and stage.START==stage.FEATURE_START and
                        info.get('starter')==stage.START,
                        'linear-reconcile')
                try:
                    if resume:
                        self.transport(target)
                        preview=desk_continuation.preview(resume)
                    else:
                        preview=desk_progress.preview(self.transport,target)
                except Exception:
                    raise Blocked('linear-preview') from None
            offer=self.offer('start',dict(answer,limitsPref=pref,rev=rev,digest=digest,note=note,guidance=text,assigned=assigned,progress=preview,continuation=resume))
            label='Primary' if target=='primary' else next(a['label'] for a in fleet['accounts'] if a['id']==target)
            return dict(token=offer,resuming=bool(resume),releaseTickets=sorted(resume['comments']) if resume else [],remaining=list(desk_continuation.remaining(preview,resume)['tasks']) if resume else [],channel='linear-progress' if preview else 'local',
                        tracker=desk_progress.public(preview) if preview else None,ownerGuidance=text,slot=target,account=label,handoff=bool(transfer),head=spec['head'],branch=spec['branch'],targets=spec['targets'],
                        available=answer['available'],cycleLimit=cycles,builders=answer.get('builders'),scope=spec['scope'],engine=stage.ENGINE,runtime=answer['runtime'])
        if op=='test':
            result=self.remote('test',digest=digest)
            require(result['digest']==digest and valid_checks(result['checks']),'changed')
            self.put('proof',dict(result,at=int(time.time())))
            self.event('test',dict(head=info['head'],passed=sum(x['ok'] for x in result['checks']),total=len(result['checks']),
                                   ui=result.get('ui',{}).get('ok') is True,engine=stage.ENGINE))
            self.refresh()
            return result
        proof=self.get('proof',{})
        tested=bool(proof.get('digest')==digest and valid_checks(proof.get('checks',[])) and proof.get('ui',{}).get('ok') is True
                    and all(c['ok'] for c in proof['checks']))
        if op=='diff':
            answer=self.remote('diff',digest=digest)
            require(answer['digest']==digest,'changed')
            policy=answer['policy']
            human='human-size-review' if policy['manual'] else 'reviewed-checkpoint'
            token=self.offer('checkpoint',(digest,human)) if tested and not policy['blocked'] else None
            return dict(answer,token=token)
        require(op=='checkpoint' and tested,'changed')
        pinned,human=self.consume(op,data['token'])
        require(pinned==digest,'changed')
        answer=self.remote('checkpoint',digest=digest,confirm=human)
        self.event('checkpoint',answer)
        self.refresh()
        return answer

    def start(self,plan):
        if stage.PLAN:
            require(plan.get('limitsPref')==desk_limits.notes_pref(self),'changed')
        self.assignment(plan['rev'])
        note=plan['note']
        require(note==self.get('notes-guidance',{'revision':0,'text':''}),'changed')
        spec=plan['execution']
        run=uuid.uuid4().hex
        grant=dict(active=True,run=run,execution=spec,expires=int(time.time())+(86400 if spec['session_limit']=='continuous' else 14400),
                   approval='Desk owner confirmation '+run)
        if stage.FEATURE:
            progress=desk_progress.validate_plan(plan['progress'])
            require(stage.ROOT==stage.FEATURE_ROOT and stage.START==stage.FEATURE_START,'linear-approval')
            if plan.get('continuation'):
                saved=desk_pause_review.review(dict(self.view(),host=self.host,operation=False),Path(self.file).parent)
                require(saved==plan['continuation'] and saved['head']==spec['head'],'changed')
                self.transport(spec['slot'])
                require(desk_continuation.preview(saved)==progress,'changed')
                grant.update(continuation=saved,reviewed_plan=progress)
                progress=desk_continuation.remaining(progress,saved)
            grant['linear_progress']=dict(approved=True,approval=grant['approval'],plan=progress)
        else:
            require(plan.get('progress') is None,'linear-approval')
        if plan['guidance']:
            require(plan.get('guidanceVersion')==1,'guidance-unsupported')
            grant['owner_guidance']=plan['guidance']
        work=desk_dispatch.Work('feature-'+run,spec['repository'],spec['head'],('.engine',))
        token=self.runs.claims.acquire(self.host,work,{work},set())
        require(token,'busy')
        lease=dict(dispatch="preparing",host=self.host,key=work.key,token=token,run=run,engine=stage.ENGINE,head=spec['head'],slot=spec['slot'],assigned=plan['assigned'],target=spec['targets']['ship'])
        try:
            self.assignment(plan['rev'])
            folder=Path(self.file).parent/'approved-runs'/run
            folder.mkdir(parents=True,exist_ok=False,mode=0o700)
            with (folder/'approved.json').open('x',encoding='utf8') as f:
                json.dump(grant,f)
            self.put('control',None)
            self.put('notice',None)
            self.put('lease',lease)
            self.live=dict(run=run,state='preparing',at=int(time.time()),slot=spec['slot'],source=plan['assigned'])
            self.event('start',dict(run=run,head=spec['head'],engine=stage.ENGINE))
            self.worker=threading.Thread(target=self.execute,args=(lease,plan,grant),daemon=True)
            self.worker.start()
        except Exception:
            self.live=None
            if self.approval(run).is_file():
                self.revoke(run)
            self.put('lease',None)
            self.runs.claims.release(work.key,token)
            raise
        return dict(run=run)

    def approval(self,run):
        return Path(self.file).parent/'approved-runs'/run/'approved.json'

    def revoke(self,run):
        file=self.approval(run)
        data=json.loads(file.read_text())
        if data['active']:
            tmp=file.with_suffix('.tmp')
            tmp.write_text(json.dumps(dict(data,active=False)))
            os.replace(tmp,file)

    def observe_status(self,run,started,error=None):
        # Diagnostic metadata only. Do not return message text, paths, prompts or stderr.
        prior=self.observation
        misses=prior.get('misses',0) if prior.get('run')==run else 0
        duration=round(time.monotonic()-started,2)
        category=('timeout' if isinstance(error,subprocess.TimeoutExpired) else
                  'decode' if isinstance(error,json.JSONDecodeError) else
                  'local-store' if isinstance(error,sqlite3.Error) else
                  'validation' if isinstance(error,Blocked) else 'read' if error else 'received')
        self.observation=dict(run=run,elapsed=duration,status=category,misses=misses+1 if error else 0,
                              at=int(time.time()))

    def watch(self,done,reader=None):
        # Overlap the first observation with dispatch. Don't make an already
        # slow Arc connection wait out a full monitoring interval at startup.
        while not done.is_set():
            delay=14
            run=(self.live or {}).get('run')
            started=time.monotonic()
            try:
                if reader is None:
                    info=self.refresh()
                else:
                    with self.refresh_lock:
                        if done.is_set():break
                        info=self._refresh(reader)
                self.observe_status(run,started)
                job=self.live
                if (job and job.get('state')=='running' and info.get('active')==job['run']
                        and not any(item['run']==job['run'] for item in info.get('history',[]))):
                    delay=3
            except Exception as exc:
                self.observe_status(run,started,exc)
                # Long reads already consumed the normal delay. Only retry observation.
                if (isinstance(exc,subprocess.TimeoutExpired) and time.monotonic()-started>=14
                        and run and (self.live or {}).get('run')==run):
                    delay=3
                if reader:delay=min(60,10*max(1,self.observation.get('misses',1)))
            if done.wait(delay):
                break

    def record_receipt(self,grant,response):
        key=hashlib.sha256(json.dumps(grant,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        require(response['run']==grant['run'] and response['grant']==key and
                response['state'] in ('qa-ready','held') and
                accepts_sessions(grant['execution']['session_limit'],response['sessions']),'uncertain')
        if response['state']=='qa-ready':
            require(response['sessions']>=2 and re.fullmatch('[0-9a-f]{40}',response['head']) and
                    re.fullmatch('[0-9a-f]{64}',response['proof']),'uncertain')
        # A matching reconcile can repeat the same receipt after a lost finish ACK.
        # Keep one event per grant and refuse contradictory terminal evidence.
        record=dict(response,engine=stage.ENGINE)
        with closing(sqlite3.connect(self.file)) as db,db:
            db.execute('BEGIN IMMEDIATE')
            existing=db.execute("SELECT detail FROM build_events WHERE kind='receipt' AND json_extract(detail,'$.run')=?",
                                (grant['run'],)).fetchall()
            if existing:
                require(all(all(json.loads(d).get(k)==v for k,v in record.items()) for d, in existing),'uncertain')
            else:
                if stage.PLAN:
                    record.update(starter=stage.START,host=self.host)
                db.execute('INSERT INTO build_events(at,kind,detail) VALUES(?,?,?)',
                           (int(time.time()),'receipt',json.dumps(record)))
            if response['state']=='qa-ready':
                db.execute('INSERT OR REPLACE INTO build_state VALUES(?,?)',
                           (self.state_key('verified'),json.dumps(dict(response,engine=stage.ENGINE))))

    def close_grant(self,op,grant):
        with self.metrics.measure(op):
            return self._confirm_grant(op,grant)

    def _confirm_grant(self,op,grant):
        # A receipt proves the result, not revocation. Keep the claim on any ambiguous reply.
        run=grant['run']
        key=desk_progress.digest(grant)
        try:
            options={}
            if op=='reconcile' and grant.get('continuation'):
                options['checkpoint']=grant['continuation']
            reply=self.remote(op,run=run,grant=key,**options)
        except Blocked as exc:
            raise Blocked('uncertain') from exc
        require(isinstance(reply,dict) and reply.get('control')=='finish' and
                reply.get('run')==run and reply.get('grant')==key and
                reply.get('paused') is True and reply.get('revoked') is True,'uncertain')
        return reply

    def execute(self,lease,plan,grant):
        run=lease['run']
        done=threading.Event()
        reached=False
        safe=False
        channel=None
        final_info=None
        restored=None
        try:
            slot=grant['execution']['slot']
            transport=self.transport() if slot=='primary' else self.transport(slot)
            self.assignment(plan['rev'])
            if 'linear_progress' in grant and getattr(transport,'supports_ready_channel',False) is True:
                def connecting(attempt):
                    self.live=dict(self.live,connecting=attempt)
                try:
                    channel=desk_continuation.prepare_channel(transport,on_attempt=connecting)
                except (TimeoutError,OSError,ValueError) as exc:
                    raise Blocked('connection-before-start') from exc
                transport.ready_channel=channel
                def on_phase(step):
                    self.live=dict(self.live,step=step,stepAt=int(time.time()))
                transport.on_phase=on_phase
                self.live=dict(self.live,connecting=0,step='activate',stepAt=int(time.time()))
                self.assignment(plan['rev'])
                require(self.get('lease')==lease and desk_progress.read_local(self.approval(run))==grant
                        and channel.poll() is None and grant['expires']>time.time(),'changed')
            reached=True
            options={'builders':plan['limitsPref']['builders']} if stage.PLAN else {}
            if stage.PLAN and 'routing' in plan['limitsPref']:
                options['routing']=plan['limitsPref']['routing']
            if 'continuation' in grant:
                options['continuation']=grant['continuation']
            result=self.remote('activate',digest=plan['digest'],intent=plan['intent'],grant=grant,slot=slot,**options)
            require(result.get('activated')==run,'changed')
            if result.get('runtime',{}).get('ok') is not True:
                self.close_grant('finish',grant)
                raise Blocked('runtime-preflight')
            if grant.get('owner_guidance') and plan['note']['text']:
                with closing(sqlite3.connect(self.file)) as db,db:
                    db.execute('BEGIN IMMEDIATE')
                    if self.get('notes-guidance')==plan['note']:
                        db.execute('UPDATE build_state SET data=? WHERE name=?',
                            (json.dumps(dict(revision=plan['note']['revision']+1,text='',approved=run)), self.state_key('notes-guidance')))
            # Commit the dispatch boundary BEFORE any path can send work.
            # A crash after this point always requires remote reconciliation.
            self.put('lease',dict(lease,dispatch='possible'))
            self.registry.set_active(lease,True)
            if slot!=plan['assigned']:
                self.event('handoff',dict(run=run,head=lease['head'],slot=slot))
            self.live=dict(self.live,state='running',activatedAt=int(time.time()))
            def monitor():
                # Avoid a second concurrent Arc login during the pre-dispatch probe.
                inspected=getattr(transport,'inspected',None)
                if isinstance(inspected,threading.Event):
                    while not done.is_set() and not inspected.wait(.5):
                        pass
                    if done.wait(3):
                        return
                if channel is None:
                    self.watch(done)
                else:
                    reader=StatusReader(self.host)
                    try:self.watch(done,reader)
                    finally:reader.close()
            threading.Thread(target=monitor,daemon=True).start()
            options=dict(resource_group='GW-Arc-RG',journal=str(self.approval(run).parent.resolve())) if 'linear_progress' in grant else {}
            def read_grant():
                return json.loads(self.approval(run).read_text())
            if channel is not None or 'continuation' in grant:
                try:
                    response=desk_continuation.dispatch(transport,self.registry,desk_dispatch,Lease(self.file,lease),
                                                        read_grant,options['journal'])
                except Exception as failure:
                    # Only pre-send failures can enter automatic, locked cancellation.
                    # Once pickup starts we never replay or infer a missing receipt.
                    step=self.live.get('step')
                    if channel is not None and step in ('inspection','tickets'):
                        raise Blocked('inspection-timeout' if step=='inspection' else 'ticket-check-failed') from failure
                    raise
            else:
                response=transport.dispatch(self.registry,desk_dispatch,Lease(self.file,lease),read_grant,**options)
            require(response['run']==run and response['state'] in ('qa-ready','held'),'uncertain')
            # Serialize a racing pause acknowledgement before recording the receipt.
            with self.lock:
                self.live=dict(self.live,state='finishing')
                self.record_receipt(grant,response)
            end=self.close_grant('finish',grant)
            safe=True
            snapshot=end.get('snapshot')
            if (isinstance(snapshot,dict) and snapshot.get('engine')==stage.ENGINE
                    and snapshot.get('starter')==stage.START and snapshot.get('slot')==slot
                    and snapshot.get('paused') is True and snapshot.get('active') is None
                    and snapshot.get('history') and snapshot['history'][0].get('run')==run
                    and snapshot['history'][0].get('state')==response['state']):
                final_info=snapshot
        except Blocked as e:
            safe=not reached or self.live['state']=='preparing' and str(e) not in ('uncertain','offline','arc-relay')
            if str(e) in ('inspection-timeout','ticket-check-failed') and reached:
                done.set()
                self.live=dict(self.live,step='cancelling',stepAt=int(time.time()))
                # No retry. Only the locked remote can prove a delayed pickup is fenced.
                try:
                    response=self.close_grant('reconcile',grant)
                    safe=response.get('receipt')=={'state':'never-started'}
                    if safe:
                        restored=self.restore_slot(lease,grant,response)
                        if restored and plan['note']['text']:
                            with self.lock:
                                now=self.get('notes-guidance',{})
                                if now.get('approved')==run and not now.get('text'):
                                    self.put('notes-guidance',dict(revision=now['revision']+1,text=plan['note']['text']))
                        self.event('reconciled',dict(run=run,state='never-started'))
                except Exception:
                    safe=False
            self.put('notice',str(e) if safe or str(e)=='arc-relay' else 'uncertain')
        except Exception:
            safe=not reached
            self.put('notice','uncertain' if reached else 'preflight')
        finally:
            done.set()
            if channel is not None:
                try:channel.close()
                except OSError:safe=False
            if final_info:
                try:
                    with self.refresh_lock:
                        self.outcomes(final_info['history'])
                        self.put('snapshot',final_info)
                        self.put('notice',None)
                except Exception:
                    final_info=None
            with self.lock:
                try:
                    self.revoke(run)
                    self.registry.set_active(lease,False,**({'restored':restored} if restored else {}))
                    if safe:
                        self.release(lease)
                finally:
                    self.live=None
            # No remote mutation took place on a failed connection. Preserve the
            # diagnostic until a subsequent successful worker status check.
            if not final_info and (reached or self.get('notice')!='connection-before-start'):
                try:
                    self.refresh()
                except Exception:
                    pass

    def release(self,lease):
        require(self.runs.claims.release(lease['key'],lease['token']),'uncertain')
        self.put('lease',None)

    def control(self,op,run):
        with self.lock:
            lease=self.get('lease')
            require(lease and self.live and self.live['state']=='running','busy')
            require(run==lease['run'],'changed')
            require(self.get('control')!='stop','busy')
            if op=='pause' and self.get('control')=='pause':
                return dict(control='pause')
            if op=='stop':
                self.revoke(lease['run'])
            result=self.remote(op,run=lease['run'])
            require(result.get('control')==op,'uncertain')
            self.put('control',op)
            self.event(op,dict(run=lease['run']))
            return result

    def detach_paused(self,run,rev,*,risk_hold=False,integrated_head=None):
        """Remove just the stopped assignment. Preserve the uncertain run and tracker journal."""
        with self.lock:
            lease=self.get('lease')
            # Operator only. The dashboard action cannot opt into an autonomous hold.
            expected = 'strict-review' if risk_hold else 'paused'
            if integrated_head is not None:
                require(not risk_hold and isinstance(integrated_head,str) and bool(integrated_head),'changed')
            control = None if risk_hold or integrated_head else 'pause'
            require(stage.FEATURE and not self.live and lease and type(rev) is int and
                    type(run) is str and re.fullmatch('[a-f0-9]{32}',run) and lease['run']==run
                    and lease['key']=='feature-'+run and lease['engine']==stage.ENGINE
                    and lease['head']==stage.START and self.get('control')==control,'changed')
            self.assignment(rev)
            grant=desk_progress.read_local(self.approval(run))
            require(grant.get('active') is False and grant.get('run')==run
                    and grant['execution']['host']==self.host and grant['execution']['project']==NOTES
                    and grant['execution']['engine']==stage.FINGERPRINT
                    and grant['execution']['head']==stage.START,'uncertain')
            key=desk_progress.digest(dict(grant,active=True))
            info=self.refresh()
            require(stopped_at_starter(info,run,expected,integrated_head),'busy')
            reply=self.remote('detach-paused',run=run,head=stage.START,grant=key,digest=info['digest'],risk_hold=risk_hold,integrated_head=integrated_head)
            require(reply==dict(run=run,grant=key,head=integrated_head or stage.START,revoked=True,receipt='missing'),'uncertain')
            after=self.refresh()
            require(stopped_at_starter(after,run,expected,integrated_head) and after['active'] is None
                    and after['digest']==info['digest'],'uncertain')
            with closing(sqlite3.connect(self.file)) as db,db:
                db.execute('BEGIN IMMEDIATE')
                require(self.get('lease')==lease and self.get('control')==control and
                        desk_progress.read_local(self.approval(run))==grant,'changed')
                cfg=db.execute('SELECT data FROM config WHERE id=1 AND rev=?',(rev,)).fetchone()
                require(cfg,'changed')
                machines=json.loads(cfg[0])
                rows=[m for m in machines if m['host']==self.host]
                require(len(rows)==1 and matches(rows[0],desk_limits.assigned_model(self) if stage.PLAN else TARGET,host=self.host) and rows[0]['paused'] is True
                        and rows[0].get('slot','primary')==lease.get('slot','primary'),'assignment')
                require(not db.execute('SELECT 1 FROM manual WHERE host=? AND until>?',(self.host,time.time())).fetchone(),'busy')
                require(db.execute('DELETE FROM claims WHERE ticket=? AND machine=? AND token=? AND revision=? AND repo=?',
                          (lease['key'],self.host,lease['token'],stage.START,'pilot/notes-search')).rowcount==1,'changed')
                db.execute('UPDATE config SET rev=rev+1,data=? WHERE id=1',
                           (json.dumps([m for m in machines if m['host']!=self.host]),))
                record=dict(run=run,engine=stage.ENGINE,head=stage.START,digest=after['digest'],
                            at=int(time.time()),receipt='missing',tracker='unresolved')
                if integrated_head:
                    record['retiredHead']=integrated_head
                for name,value in [('detached-'+run,record),('lease',None),('control',None),('notice',None)]:
                    db.execute('INSERT OR REPLACE INTO build_state VALUES(?,?)',(self.state_key(name),json.dumps(value)))
                db.execute('INSERT INTO build_events(at,kind,detail) VALUES(?,?,?)',
                           (record['at'],'assignment-removed',json.dumps(record)))
            self.offers.clear()
            return dict(removed=True,run=run)

    def restore_slot(self,lease,grant,reply):
        if grant.get('continuation'):
            require(reply.get('restored')==lease['assigned'],'uncertain')
            return lease['assigned']
        return None

    def reconcile(self):
        with self.lock:
            lease=self.get('lease')
            require(not self.live and lease and lease['engine']==stage.ENGINE,'busy')
            run=lease['run']
            info=self.refresh()
            require(info['active'] in (None,run),'uncertain')
            grant=dict(desk_progress.read_local(self.approval(run)),active=True)
            require(grant.get('run')==run,'uncertain')
            reply=self.close_grant('reconcile',grant)
            receipt=reply.get('receipt')
            require(isinstance(receipt,dict) and receipt.get('state') in ('never-started','held','qa-ready'),'uncertain')
            if receipt['state']!='never-started':
                self.record_receipt(grant,receipt)
            restored=self.restore_slot(lease,grant,reply) if receipt['state']=='never-started' else None
            self.revoke(run)
            self.registry.set_active(lease,False,**({'restored':restored} if restored else {}))
            self.release(lease)
            self.event('reconciled',dict(run=run,state=receipt['state']))
            self.put('notice',None)
            return self.refresh()


def for_machine(registry,runs,host):
    from functools import partial
    from desk_fleet import HOSTS
    if host not in HOSTS:
        raise ValueError('Unknown Notes host')
    class BoundBuilds(Builds):
        pass
    BoundBuilds.host=host
    return BoundBuilds(registry,runs,partial(exchange,host=host),partial(adapter,host=host))
