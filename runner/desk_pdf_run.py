"""PDF Timesheet Import full run on minisforum4: start, pause and status from North Star.

The run lives in ~/pdf-run on the worker: engine, FBO checkout on feature/mar-581, runner.yaml and run.sh.
The owner approved on 2026-12-18 that this run merges ticket work into feature/mar-581 and updates Linear.
It never pushes to main or sprint (runner.yaml protected_branches and the runner's Bash guard).
Only fixed scripts below travel over Arc. No text from the browser reaches the worker.
"""
import json
import threading
import time

import desk_stage_notes

HOST = 'minisforum4'
PROJECT = '61338758-fba1-4b8b-a7a1-ccdb324de6a1'
BRIEF = ('Run the full PDF Timesheet Import plan. Owner answers already given: merge finished ticket work into '
         'feature/mar-581 per the sprint flow and strict-path PRs, update Linear statuses, never touch main or sprint. '
         'Work the eligible tickets first, then the queued ones in waves the machine can carry. Where a decision would '
         'ask the owner, take your recommended answer and record it in the report.')

STATUS = r'''
import json,os,subprocess,time
h=os.path.expanduser('~/pdf-run')
def read(p):
    try:return json.load(open(p))
    except Exception:return None
procs=subprocess.run(['pgrep','-af','gwstack_runner.py'],capture_output=True,text=True).stdout.splitlines()
procs=[p for p in procs if 'pgrep' not in p and 'python' in p]
logs=sorted((os.path.join(h,'logs',f) for f in os.listdir(os.path.join(h,'logs'))),key=os.path.getmtime) if os.path.isdir(os.path.join(h,'logs')) else []
tail=''
if logs:
    with open(logs[-1],'rb') as f:
        f.seek(0,2);f.seek(max(0,f.tell()-1500));tail=f.read().decode('utf8','replace')
head=subprocess.run(['git','-C',h+'/FBO','log','-1','--format=%H %s'],capture_output=True,text=True).stdout.strip()
print(json.dumps(dict(running=bool(procs),log=os.path.basename(logs[-1]) if logs else '',tail=tail[-1200:],
    ship=read(h+'/state/ship.json'),paused=os.path.exists(h+'/state/paused'),head=head,checked=time.time())))
'''

START = r'''
import os,subprocess,json,time
h=os.path.expanduser('~/pdf-run')
running=subprocess.run(['pgrep','-f','gwstack_runner.py spell ship'],capture_output=True,text=True).stdout.strip()
if running:
    print(json.dumps(dict(started=False,reason='already running')));raise SystemExit
try:os.remove(h+'/state/paused')
except FileNotFoundError:pass
name='ship-'+time.strftime('%Y%m%d-%H%M%S')
subprocess.Popen(['setsid','nohup',h+'/run.sh',name,'spell','ship',BRIEF],cwd=h,stdin=subprocess.DEVNULL,
                 stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
print(json.dumps(dict(started=True,log=name)))
'''

PAUSE = r'''
import os,json
p=os.path.expanduser('~/pdf-run/state');os.makedirs(p,exist_ok=True)
open(p+'/paused','w').close()
print(json.dumps(dict(paused=True)))
'''


class Run:
    def __init__(self, arc=desk_stage_notes.arc):
        self.arc = arc
        self.lock = threading.Lock()
        self.cache = None

    def _call(self, code):
        return json.loads(self.arc(code, timeout=120, file_stdio=True, host=HOST))

    def view(self, fresh=False):
        with self.lock:
            if fresh or not self.cache or time.time() - self.cache['at'] > 20:
                try:
                    data = self._call(STATUS)
                    self.cache = dict(at=time.time(), data=data)
                except Exception:
                    return dict(host=HOST, state='unknown', reason='Could not reach minisforum4. Check the Arc connection.')
            data = self.cache['data']
        ship = data.get('ship') or {}
        if data.get('running'):
            state, reason = 'running', 'Full run working on ' + HOST + ': ' + str(ship.get('state') or 'starting') + '.'
        elif data.get('paused'):
            state, reason = 'paused', 'Run paused. Start resumes it.'
        else:
            state, reason = 'idle', ('Last run: ' + str(ship.get('state')) + '. ' + str(ship.get('reason') or '')).strip() if ship else 'Ready to start.'
        return dict(host=HOST, state=state, reason=reason, ship=ship, head=data.get('head', ''), log=data.get('log', ''),
                    tail=data.get('tail', ''), checked=data.get('checked'))

    def start(self):
        reply = self._call('BRIEF=' + repr(BRIEF) + '\n' + START)
        self.cache = None
        return dict(self.view(fresh=True), started=reply.get('started'))

    def pause(self):
        self._call(PAUSE)
        self.cache = None
        return self.view(fresh=True)
