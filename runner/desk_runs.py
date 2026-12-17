"""On-demand execution of one fixed verification capability. No arbitrary commands."""
from contextlib import closing, nullcontext
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import threading
import time
import uuid

from desk_process import BACKGROUND_FLAGS

from desk_dispatch import Claims, Work
import desk_tracker as tracker
from desk_fleet import HOSTS
from desk_candidate import REV as APP_REV

HOST = 'examplebox4'
ISSUE = 'e83b9cee-2db5-522d-829c-d3263bd8dfc3'
PIN = 'f6f8dbe3a2a45f66ff8847334fdfcfc422943039'
BUILD = hashlib.sha256(Path(__file__).with_name('desk_worker.py').read_bytes().replace(b'\r\n',b'\n')).hexdigest()
CHECK = Work('notes-baseline:DEMO-2074','notes',PIN,('test/notes.test.mjs','.engine/mocks'))
STEPS = [
    ('linear','Check Linear handoff','Match DEMO-2074 to the Notes project'),
    ('register','Connect worker','Confirm the host and verifier version over Azure Arc'),
    ('handoff','Check the baseline','Match the pinned commit and six planned tickets'),
    ('unit','Test the existing Notes API','Create a note and verify the saved title'),
    ('mock','Test the approved mock','Check search, deletion and retries at 390 and 1440 px'),
    ('final','Confirm the checkout','Check that tracked files and the revision stayed unchanged')]


APP_BUILD = hashlib.sha256(Path(__file__).with_name('desk_candidate.py').read_bytes().replace(b'\r\n',b'\n')).hexdigest()
APP_CHECK = Work('notes-app:DEMO-2074','notes',APP_REV,('server.mjs','verify/search.cjs'))
APP_STEPS = [
    STEPS[0], STEPS[1],
    ('unit','Does title search work?', 'Check the real API, duplicate saves and exact deletion.'),
    ('search','Can I find a note?', 'Search for milk, type again and clear the results. The latest search must win.'),
    ('mutations','Will I lose my filter?', 'Add a hidden note, cancel a deletion and delete just one of two identical titles.'),
    ('recovery','What if the network fails?', 'Retry a search, a save and a deletion. Check for lost input or duplicates.'),
    ('layout','Can I use a phone or keyboard?', 'Try shortcuts and long titles at phone and desktop widths.')]


def check_ticket():
    issue = tracker.query('''query($id:String!){issue(id:$id){id identifier team{id} project{id}
        archivedAt state{type}}}''',id=ISSUE)['issue']
    return (issue['id']==ISSUE and issue['identifier']=='DEMO-2074' and
            issue['team']['id']==tracker.MARS and issue['project']['id']==tracker.NOTES and
            not issue['archivedAt'] and issue['state']['type']=='unstarted')


def arc_events(run, build=BUILD):
    run = str(uuid.UUID(run))
    remote = f'cd ~/engine-shadow.iD96T6um && . ./env.sh && python3 -B runner-desk/verify-{build}.py {run}'
    args = [shutil.which('az'),'ssh','arc','-g','Example-Arc-RG','-n',HOST,'--','-T','-o','BatchMode=yes',remote]
    env = {k:v for k,v in os.environ.items() if k not in ('LINEAR_API_KEY','OPENAI_API_KEY','ANTHROPIC_API_KEY')}
    with subprocess.Popen(args, creationflags=BACKGROUND_FLAGS, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True, errors='replace') as child:
        watchdog = threading.Timer(180,child.kill)
        watchdog.start()
        try:
            for line in child.stdout:
                if line.startswith('{'):
                    yield json.loads(line)
            if child.wait()!=0:
                raise RuntimeError('Worker ended without confirmation')
        finally:
            watchdog.cancel()


class Runs:
    def __init__(self, file, enabled=False):
        self.file = file
        self.enabled = enabled
        self.claims = Claims(file)
        self.lock = threading.Lock()
        with closing(sqlite3.connect(file)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS checks(id TEXT PRIMARY KEY, created REAL, data TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS manual(host TEXT PRIMARY KEY, until REAL)')

    def save(self, record):
        with closing(sqlite3.connect(self.file)) as db, db:
            db.execute('INSERT INTO checks VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data',
                       (record['id'], record['start'], json.dumps(record)))

    def reserve(self, host, start):
        if host not in HOSTS or type(start) is not bool:
            raise ValueError('Unknown machine')
        with self.lock, closing(sqlite3.connect(self.file)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if start:
                if db.execute('SELECT 1 FROM claims WHERE machine=?',(host,)).fetchone():
                    raise RuntimeError('Machine busy')
                if db.execute('SELECT 1 FROM manual WHERE host=? AND until>?',(host,time.time())).fetchone():
                    raise RuntimeError('Already reserved')
                db.execute('INSERT OR REPLACE INTO manual VALUES(?,?)',(host,time.time()+3600))
            else:
                db.execute('DELETE FROM manual WHERE host=?',(host,))
        return self.inspect()

    def inspect(self,connection=None):
        with (nullcontext(connection) if connection is not None else closing(sqlite3.connect(self.file))) as db:
            rows = [json.loads(r[0]) for r in db.execute('SELECT data FROM checks ORDER BY created DESC LIMIT 20')]
            busy = db.execute('SELECT 1 FROM claims WHERE machine=? OR repo=?',(HOST,CHECK.repo)).fetchone()
            claims = db.execute("SELECT machine,ticket FROM claims").fetchall()
            occupied = [h for h,_ in claims]
            signing_in = [h for h,ticket in claims if ticket == 'login-'+h]
            reserved = dict(db.execute('SELECT host,until FROM manual WHERE until>?',(time.time(),)))
        return dict(enabled=self.enabled, occupied=occupied, signingIn=signing_in, busy=bool(busy), reserved=reserved, records=rows, host=HOST,
                    project=tracker.NOTES, ticket='DEMO-2074', revision=PIN[:7], steps=STEPS, appSteps=APP_STEPS, appRevision=APP_REV[:10])

    def submit(self, run, app=False):
        job = APP_CHECK if app else CHECK
        run = str(uuid.UUID(run))
        if not self.enabled:
            raise ValueError('Verification disabled')
        with self.lock:
            with closing(sqlite3.connect(self.file)) as db:
                if db.execute('SELECT 1 FROM checks WHERE id=?',(run,)).fetchone():
                    return self.inspect()
                if db.execute('SELECT 1 FROM manual WHERE host=? AND until>?',(HOST,time.time())).fetchone():
                    raise RuntimeError('Reserved for SSH')
            token = self.claims.acquire(HOST,job,{job},set())
            if not token:
                raise RuntimeError('Already in progress')
            now = time.time()
            record = dict(id=run,start=now, status='running', times={},stage='linear', app=app, revision=job.revision[:10] if app else PIN[:7])
            try:
                self.save(record)
                threading.Thread(target=self.execute, args=(record,token),daemon=True).start()
            except Exception:
                self.claims.release(job.key,token)
                raise
        return self.inspect()

    def execute(self, record, token):
        app = record['app']
        job, steps, build = (APP_CHECK, APP_STEPS, APP_BUILD) if app else (CHECK, STEPS, BUILD)
        started = record['start']
        try:
            if not check_ticket():
                raise ValueError('Ticket mismatch')
            now = time.time()
            record['times']['linear'] = round(now-started,3)
            record['stage'] = 'register'
            self.save(record)
            expected = iter([(k,s) for k,_,_ in steps[1:]
                             for s in (['passed'] if k=='register' else ['running','passed'])])
            events = arc_events(record['id'],build) if app else arc_events(record['id'])
            for e in events:
                k,s = e['stage'],e['status']
                if (e['run']!=record['id'] or e['build']!=build or e['revision']!=job.revision
                        or e['host']!=HOST or next(expected,None)!=(k,s)):
                    raise ValueError('Unexpected receipt')
                if k=='register':
                    record['registered'] = time.time()
                    record['times'][k] = round(record['registered']-now,3)
                elif s=='running':
                    started = e['at']
                    record['stage'] = k
                else:
                    record['times'][k] = round(max(0,e['at']-started),3)
                self.save(record)
            if next(expected,None) is not None:
                raise ValueError('Incomplete receipt')
            record['status']='passed'
        except Exception:
            record['status']='failed'
        finally:
            record['end']=time.time()
            self.save(record)
            self.claims.release(job.key, token)
