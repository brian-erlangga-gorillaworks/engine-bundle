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
h=os.path.expanduser('~/pdf-run');lead=h+'/FBO-lead';st=h+'/state-lead'
def read(p):
    try:return json.load(open(p))
    except Exception:return None
procs=subprocess.run(['pgrep','-af','gwstack_runner.py spell ship'],capture_output=True,text=True).stdout.splitlines()
procs=[p for p in procs if 'pgrep' not in p and 'python' in p and 'ship once' not in p]
ld=os.path.join(h,'logs')
logs=sorted((os.path.join(ld,f) for f in os.listdir(ld) if f.startswith('ship-')),key=os.path.getmtime) if os.path.isdir(ld) else []
tail=''
if logs:
    with open(logs[-1],'rb') as f:
        f.seek(0,2);f.seek(max(0,f.tell()-1500));tail=f.read().decode('utf8','replace')
head=subprocess.run(['git','-C',lead,'log','-1','--format=%H %s'],capture_output=True,text=True).stdout.strip()
status=read(lead+'/.engine/status.json') or {}
agents=[dict(id=a.get('id'),role=a.get('role'),department=a.get('department'),ticket=a.get('ticket'),state=a.get('state'),note=(a.get('note') or '')[:160],updated=a.get('updated_at'))
        for a in status.get('agents') or [] if a.get('state') not in ('done','cancelled','canceled','failed','ended')]
trees=sorted(os.listdir(h+'/FBO-gw')) if os.path.isdir(h+'/FBO-gw') else []
merged=subprocess.run(['git','-C',lead,'log','--oneline','8acd538f37..origin/feature/mar-581','--grep=MAR-'],capture_output=True,text=True).stdout.strip().splitlines()
# Agent activity snapshot in the shape North Star's orbit renderer reads (desk-orbit.js).
ids={}
try:
    for line in open(lead+'/.engine/plan.md',encoding='utf8'):
        c=[x.strip() for x in line.strip().strip('|').split('|')]
        if line.startswith('|') and len(c)>=7 and c[6].startswith('MAR-'):ids[c[0]]=c[6]
except OSError:pass
start=logs[-1][-20:-4] if logs else ''
mine=[a for a in status.get('agents') or [] if (a.get('started_at') or '')>=(status.get('run',{}).get('resumed_at') or '2026-12-18T04:48')]
def mar(t):return ids.get(t,t if str(t).startswith('MAR-') else None)
run_id='pdf-'+(os.path.basename(logs[-1])[5:-4] if logs else 'run')
live=[a for a in mine if a.get('state') not in ('done','cancelled','canceled','failed','ended') and mar(a.get('ticket'))]
def reviewer(a):return bool(_re.search(r'review',str(a.get('id','')))) or str(a.get('note','')).lower().startswith('fresh qa review')
# The steward keeps waiting PRs green and current (skills/ship 5); it is not an independent review.
import re as _re
ledger=[dict(launched=True,spell='ship',ticket=mar(a.get('ticket')),run=run_id,
             at=a.get('started_at'),model=a.get('model',''),outcome=('done' if a.get('state')=='done' else 'failed' if a.get('state') in ('failed','blocked') else None),
             verdict=None,head=None) for a in mine if mar(a.get('ticket')) and not reviewer(a) and 'steward' not in str(a.get('id',''))]
# PRs this run opened into feature/mar-581: real review verdicts, CI results and merges.
import re as _re
prs=[]
try:
    out=subprocess.run(['gh','pr','list','-R','Gorilla-Works/FBO','--base','feature/mar-581','--state','all','--limit','60',
        '--search','created:>=2026-12-18','--json','number,title,headRefName,headRefOid,isDraft,state,createdAt,mergedAt,reviews,statusCheckRollup,comments'],
        capture_output=True,text=True,timeout=40).stdout
    prs=json.loads(out or '[]')
except Exception:pass
since=(status.get('run',{}).get('started_at') or '2026-12-18T04:48:00Z')
prs=[pr for pr in prs if (pr.get('createdAt') or '')>=since]
reviews=[];checks_all=[]
for pr in prs:
    m=_re.search(r'MAR-\d+',pr.get('title',''),_re.I) or _re.search(r'mar-(\d+)',pr.get('headRefName',''),_re.I)
    t=('MAR-'+_re.sub(r'\D','',m.group(0))) if m else None
    if not t:continue
    ledger.append(dict(launched=True,spell='ship',ticket=t,run=run_id,at=pr.get('createdAt'),head=pr.get('headRefOid'),
                       outcome='progress' if pr.get('isDraft') else 'done',verdict=None,model='claude-opus-5-5',pr=pr.get('number')))
    for rv in pr.get('reviews') or []:
        v={'APPROVED':'clean','CHANGES_REQUESTED':'changes'}.get(rv.get('state'))
        if v:ledger.append(dict(launched=True,spell='review',ticket=t,run=run_id,at=rv.get('submittedAt'),head=pr.get('headRefOid'),
                                outcome='done',verdict=v,model='claude-opus-5-5',pr=pr.get('number')))
    roll=pr.get('statusCheckRollup') or []
    states=[(c.get('conclusion') or c.get('state') or '').upper() for c in roll]
    ci='failed' if any(x in ('FAILURE','ERROR','CANCELLED','TIMED_OUT') for x in states) else 'passed' if states and all(x in ('SUCCESS','NEUTRAL','SKIPPED') for x in states) else 'running' if states else 'unknown'
    checks_all.append(ci)
    if pr.get('state')=='MERGED':
        reviews.append(dict(ticket=t,run=run_id,head=pr.get('headRefOid'),integrated=pr.get('mergedAt'),verdict='clean',pr=pr.get('number')))
prticket={}
for pr in prs:
    m=_re.search(r'MAR-\d+',pr.get('title',''),_re.I) or _re.search(r'mar-(\d+)',pr.get('headRefName',''),_re.I)
    if m:prticket[str(pr.get('number'))]='MAR-'+_re.sub(r'\D','',m.group(0))
bybranch={pr.get('headRefName'):prticket[str(pr.get('number'))] for pr in prs if str(pr.get('number')) in prticket}
def counts_from(text):
    low=text.lower()
    nb=sum(int(x) for x in _re.findall(r'(\d+)\s+blocking',low));nf=sum(int(x) for x in _re.findall(r'(\d+)\s+(?:follow-?ups?|non-blocking|nits?|polish)',low))
    return nb,nf
def items(nb,nf,title,evidence):
    return [dict(level='red',title=title if i==0 else 'Blocking finding',evidence=evidence) for i in range(nb)]+[dict(level='blue',title='Follow-up',evidence=evidence) for _ in range(nf)]
# Verdict comments on the run's PRs (QA reviews and the owner-PC real-file checks).
for pr in prs:
    t=prticket.get(str(pr.get('number')))
    if not t:continue
    for c in pr.get('comments') or []:
        b=c.get('body') or ''
        v=_re.search(r'\*\*Verdict:\s*(PASS|FAIL|INCONCLUSIVE)\b\.?\*\*\s*(.*)',b)
        if not v:continue
        kind=v.group(1);why=_re.sub(r'\s+',' ',v.group(2)).strip()
        why=(why.split('However,',1)[-1].strip() or why)[:220]
        source='Real-file check' if b.startswith('Real-file check') else 'QA review'
        nb,nf=counts_from(b)
        if kind=='FAIL':nb=max(nb,1)
        ledger.append(dict(launched=True,spell='review',ticket=t,run=run_id,at=c.get('createdAt'),head=pr.get('headRefOid'),model=source,
            outcome='done' if kind!='INCONCLUSIVE' else None,verdict={'PASS':'clean','FAIL':'changes'}.get(kind),
            roundFindings=items(nb,nf,why or source+' failed',source) if kind!='INCONCLUSIVE' else None,pr=pr.get('number')))
# QA round comments on the run's PRs: "QA round N at <sha>: clean|not clean", findings marked blocking or follow-up.
qa_tickets=set()
for pr in prs:
    t=prticket.get(str(pr.get('number')))
    if not t:continue
    for c in pr.get('comments') or []:
        b=c.get('body') or ''
        m=_re.match(r'\s*QA round (\d+) at ([0-9a-f]{7,40}):\s*(not clean|clean)',b)
        if not m:continue
        qa_tickets.add(t)
        red=[x.strip() for x in _re.findall(r'(?im)^\s*(?:[-*]\s*)?(?:\*\*)?blocking(?: finding)?(?:\*\*)?:\s*(.+)$',b)]
        blue=[x.strip() for x in _re.findall(r'(?im)^\s*(?:[-*]\s*)?(?:\*\*)?(?:non-blocking )?follow-?up(?:\*\*)?:\s*(.+)$',b)]
        clean=m.group(3)=='clean'
        if not clean and not red:red=['Not clean (see the QA comment)']
        ledger.append(dict(launched=True,spell='review',ticket=t,run=run_id,at=c.get('createdAt'),head=m.group(2),model='QA review',
            outcome='done',verdict='clean' if clean else 'changes',pr=pr.get('number'),
            roundFindings=[dict(level='red',title=x[:200],evidence='QA round '+m.group(1)) for x in red]+
                          [dict(level='blue',title=x[:200],evidence='QA round '+m.group(1)+', non-blocking follow-up') for x in blue]))
# Independent reviewer agents: one round per ticket they name.
for a in mine:
    if not reviewer(a):continue
    note=str(a.get('note') or '')
    named=[prticket.get(n) for n in _re.findall(r'#(\d{3,5})',note)]+[mar(x) for x in _re.findall(r'\b([A-Z]{1,2}\d{1,4}|MAR-?\d+)\b',note)]+[mar(a.get('ticket'))]
    seen=[]
    for t in named:
        if t and t.startswith('MAR-') and t not in seen:seen.append(t)
    done=a.get('state')=='done'
    low=note.lower();nb,nf=counts_from(note)
    clean=done and not nb and bool(_re.search(r'no findings|\bclean\b|all green',low))
    for t in seen:
        if done and t in qa_tickets:continue  # its QA round comment on the PR is the record
        ledger.append(dict(launched=True,spell='review',ticket=t,run=run_id,at=a.get('started_at'),head=None,model=a.get('model',''),live=a.get('state')=='working',
            outcome='done' if done else None,verdict=('clean' if clean else 'changes' if done and nb else None),
            roundFindings=(items(nb,nf,note[:200],'Reviewer note') if done and (clean or nb) else None)))
# The engine's own records: the gate's verification rounds, its review queue, and builders at work in
# their worktrees. The lead runs builders in-process and the gate never writes status.json, so read these.
import glob as _glob
def _ticket(branch,number=None):
    # Run branches are named by plan id (gw/m008, gw/n0), Linear id (mar-1104) or PR alias (gw/pr-3692).
    b=str(branch or '')
    m=_re.search(r'mar-?(\d+)',b,_re.I)
    if m:return 'MAR-'+m.group(1)
    n=(_re.search(r'pr-(\d+)',b) or [None,None])[1] or (str(number) if number else None)
    if n and prticket.get(n):return prticket[n]
    if b in bybranch:return bybranch[b]
    k=b.rsplit('/',1)[-1].upper()
    return ids.get(k) or ids.get(k.replace('-','')) or (b or None)
def _ts(sec):return time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime(sec))
gates=[g for g in [st+'/pr-gate']+_glob.glob(h+'/state-*/pr-gate') if os.path.isdir(g)]
gates=list(dict.fromkeys(gates))
for g in gates:
    for f in _glob.glob(g+'/rounds-*.json'):
        saved=read(f) or {}
        t=_ticket(saved.get('branch'),saved.get('number'))
        if not t:continue
        for r in saved.get('rounds') or []:
            v=r.get('verdict')
            reds=list(r.get('red') or [])+list(r.get('yellow') or [])
            ledger.append(dict(launched=True,spell='review',ticket=t,run=run_id,at=r.get('reviewed_at'),head=r.get('head'),
                model='Gate · '+str(r.get('stage') or ''),outcome='done' if v in ('clean','changes') else None,
                verdict=('clean' if v=='clean' and not reds else 'changes' if v in ('clean','changes') else None),pr=saved.get('number'),
                roundFindings=[dict(level='red',title=str(x)[:200],evidence='Gate round') for x in reds]+
                              [dict(level='blue',title=str(x)[:200],evidence='Gate round, follow-up') for x in r.get('blue') or []]))
gate_live=[]
try:
    common=subprocess.run(['git','-C',lead,'rev-parse','--path-format=absolute','--git-common-dir'],capture_output=True,text=True).stdout.strip()
    for f in _glob.glob(common+'/gwstack-requests/*'):
        if not f.endswith(('.json','.reviewing')):continue
        req=read(f) or {}
        t=_ticket(req.get('branch'),req.get('number'))
        if t:
            reviewing=f.endswith('.reviewing')
            ledger.append(dict(launched=True,spell='review',ticket=t,run=run_id,at=_ts(os.path.getmtime(f)),head=req.get('head'),
                model='Gate',outcome=None,verdict=None,live=reviewing))
            if reviewing:gate_live.append(t)
except Exception:pass
builders_live=[]
now=time.time()
for wt in _glob.glob(h+'/FBO-gw/*'):
    try:
        br=subprocess.run(['git','-C',wt,'rev-parse','--abbrev-ref','HEAD'],capture_output=True,text=True,timeout=10).stdout.strip()
        t=_ticket(br,(_re.search(r'pr-(\d+)',br) or [None,None])[1])
        if not t:continue
        last=int(subprocess.run(['git','-C',wt,'log','-1','--format=%ct'],capture_output=True,text=True,timeout=10).stdout.strip() or 0)
        dirty=subprocess.run(['git','-C',wt,'status','--porcelain','-uno'],capture_output=True,text=True,timeout=20).stdout.split('\n')
        for line in dirty:
            if len(line)>3:
                try:last=max(last,int(os.path.getmtime(os.path.join(wt,line[3:].split(' -> ')[-1]))))
                except OSError:pass
        if now-last<900:
            builders_live.append(t)
            ledger.append(dict(launched=True,spell='ship',ticket=t,run=run_id,at=_ts(last),head=None,model='Builder · '+br,outcome=None,verdict=None,live=True))
    except Exception:continue
ledger.sort(key=lambda x:x.get('at') or '')
tickets=sorted({x['ticket'] for x in ledger})
orbit=dict(job=dict(run=run_id,state='running' if procs else 'stopped'),
  tracker=dict(run=run_id,assignments={t:[t] for t in tickets},tasks=tickets,needs={}),
  info=dict(checked=time.time(),active=run_id if procs else None,paused=os.path.exists(st+'/paused'),head=head.split(' ')[0],
    phase='ship',history=[dict(run=run_id)],ledger=ledger,ticketRounds=[],ticketReviews=reviews,engine='',prs=len(prs),
    activity=dict(agents=[dict(role='review' if reviewer(a) else 'builder',ticket=mar(a.get('ticket')),model=a.get('model',''),effort='high') for a in live if mar(a.get('ticket')) not in builders_live]+[dict(role='builder',ticket=t,model='claude-sonnet-5-5',effort='high') for t in dict.fromkeys(builders_live)]+[dict(role='review',ticket=t,model='claude-opus-5',effort='high') for t in gate_live],
                  cycle=len(ledger),checks=('failed' if 'failed' in checks_all else 'running' if 'running' in checks_all else 'passed' if checks_all else 'unknown'),findings=[],findingsCurrent=False)))
followups=[f.get('text','')[:200] for f in (status.get('followups') or [])][-6:]
print(json.dumps(dict(running=bool(procs),log=os.path.basename(logs[-1]) if logs else '',tail=tail[-1200:],
    ship=read(st+'/ship.json'),paused=os.path.exists(st+'/paused'),head=head,checked=time.time(),
    agents=agents,slots=trees,merged=len(merged),orbit=orbit,followups=followups,run=status.get('run',{}).get('state'),updated=status.get('updated_at'))))
'''

START = r'''
import os,subprocess,json,time
h=os.path.expanduser('~/pdf-run')
running=[p for p in subprocess.run(['pgrep','-af','gwstack_runner.py spell ship'],capture_output=True,text=True).stdout.splitlines() if 'pgrep' not in p and 'ship once' not in p]
if running:
    print(json.dumps(dict(started=False,reason='already running')));raise SystemExit
try:os.remove(h+'/state-lead/paused')
except FileNotFoundError:pass
name='ship-'+time.strftime('%Y%m%d-%H%M%S')
brief=open(h+'/state-lead/brief.txt').read() if os.path.exists(h+'/state-lead/brief.txt') else BRIEF
subprocess.Popen(['setsid','nohup',h+'/run.sh',name,'spell','ship',brief],cwd=h,stdin=subprocess.DEVNULL,env=dict(os.environ,RUNNER_CONFIG='runner-lead.yaml'),
                 stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
print(json.dumps(dict(started=True,log=name)))
'''

PAUSE = r'''
import os,json
p=os.path.expanduser('~/pdf-run/state-lead');os.makedirs(p,exist_ok=True)
open(p+'/paused','w').close()
print(json.dumps(dict(paused=True)))
'''



# Run limits on minisforum4: per-department parallel and swarm.max_agents in the lead checkout
# (local, skip-worktree). The lead reads them on its next queue call. Values arrive as validated ints.
LIMITS = r"""
import json,os,re,shutil,time
L=os.path.expanduser('~/pdf-run/FBO-lead');E=L+'/.engine'
d=open(E+'/departments.yaml').read();c=open(E+'/config.yaml').read()
want=WANT
if want:
    stamp=time.strftime('%Y%m%d-%H%M%S')
    shutil.copy(E+'/departments.yaml',os.path.expanduser('~/pdf-run/departments.yaml.bak-'+stamp))
    shutil.copy(E+'/config.yaml',os.path.expanduser('~/pdf-run/config.yaml.bak-'+stamp))
    for name,n in want['departments'].items():
        d=re.sub(r'(name:\s*'+re.escape(name)+r'\b[\s\S]*?parallel:\s*)\d+',lambda m:m.group(1)+str(n),d,count=1)
    c=re.sub(r'(max_agents:\s*)\d+',lambda m:m.group(1)+str(want['max_agents']),c,count=1)
    open(E+'/departments.yaml','w').write(d);open(E+'/config.yaml','w').write(c)
cap=8
try:
    cap=int(re.search(r'^MAX_PARALLEL\s*=\s*(\d+)',open(os.path.expanduser('~/pdf-run/engine/scripts/gwstack.py')).read(),re.M).group(1))
except Exception:pass
deps={n:int(v) for n,v in re.findall(r'name:\s*(\w+)[\s\S]*?parallel:\s*(\d+)',d)}
m=re.search(r'max_agents:\s*(\d+)',c)
print(json.dumps(dict(departments=deps,max_agents=int(m.group(1)) if m else None,department_cap=cap,agent_cap=12)))
"""
DEPARTMENTS = ('reader', 'service', 'web', 'qa')
# Each refresh is one `az ssh arc` call, and each asks Windows' sign-in broker for a token. Every 20 s made
# the broker hit Azure's request-loop limit (AADSTS50196) and pop up a Microsoft sign-in, so refresh slower.
REFRESH_SECONDS = 120


def limits_code(want=None):
    if want is not None:
        deps = want.get('departments')
        if set(want) != {'departments', 'max_agents'} or not isinstance(deps, dict) or set(deps) - set(DEPARTMENTS):
            raise ValueError('limits')
        for v in [*deps.values(), want['max_agents']]:
            if type(v) is not int:
                raise ValueError('limits')
        if not all(1 <= v <= 8 for v in deps.values()) or not 1 <= want['max_agents'] <= 12:
            raise ValueError('limits')
        want = dict(departments={k: int(v) for k, v in deps.items()}, max_agents=int(want['max_agents']))
    return LIMITS.replace('WANT', json.dumps(want) if want else 'None')


CACHE = __import__('pathlib').Path.home() / '.gwstack-runner' / 'desk' / 'pdf-run-cache.json'


class Run:
    def __init__(self, arc=desk_stage_notes.arc):
        self.arc = arc
        self.lock = threading.Lock()
        self.cache = None
        # Last good snapshot survives dashboard restarts, so the page never starts blank.
        try:
            self.cache = json.loads(CACHE.read_text(encoding='utf8'))
        except Exception:
            pass
        threading.Thread(target=self.view, kwargs=dict(fresh=True), daemon=True).start()

    def _call(self, code):
        return json.loads(self.arc(code, timeout=120, file_stdio=True, host=HOST))

    def view(self, fresh=False):
        with self.lock:
            if fresh or not self.cache or time.time() - self.cache['at'] > REFRESH_SECONDS:
                try:
                    data = self._call(STATUS)
                    self.cache = dict(at=time.time(), data=data)
                    try:
                        CACHE.parent.mkdir(parents=True, exist_ok=True)
                        CACHE.write_text(json.dumps(self.cache), encoding='utf8')
                    except Exception:
                        pass
                except Exception:
                    try:
                        import traceback
                        CACHE.with_name('pdf-run-error.txt').write_text(time.ctime() + '\n' + traceback.format_exc(), encoding='utf8')
                    except Exception:
                        pass
                    return dict(host=HOST, state='unknown', reason='Could not reach minisforum4. Check the Arc connection.')
            data = self.cache['data']
        return self._shape(data)

    def _shape(self, data):
        ship = data.get('ship') or {}
        if data.get('running'):
            state, reason = 'running', 'Full run working on ' + HOST + ' · ' + str(len(data.get('agents') or [])) + ' agents active · ' + str(data.get('merged', 0)) + ' ticket commits on feature/mar-581 since the start.'
        elif data.get('paused'):
            state, reason = 'paused', 'Run paused. Start resumes it.'
        else:
            state, reason = 'idle', ('Last run: ' + str(ship.get('state')) + '. ' + str(ship.get('reason') or '')).strip() if ship else 'Ready to start.'
        return dict(host=HOST, state=state, reason=reason, ship=ship, head=data.get('head', ''), log=data.get('log', ''),
                    tail=data.get('tail', ''), checked=data.get('checked'), agents=data.get('agents') or [],
                    slots=data.get('slots') or [], merged=data.get('merged', 0), updated=data.get('updated'),
                    orbit=data.get('orbit'), followups=data.get('followups') or [])

    def peek(self):
        # Never blocks a page load on SSH: returns the last view and refreshes in the background.
        if not self.cache or time.time() - self.cache['at'] > REFRESH_SECONDS:
            threading.Thread(target=self.view, daemon=True).start()
        return self._shape(self.cache['data']) if self.cache else None

    def start(self):
        reply = self._call('BRIEF=' + repr(BRIEF) + '\n' + START)
        self.cache = None
        return dict(self.view(fresh=True), started=reply.get('started'))

    def limits(self, want=None):
        return dict(host=HOST, **self._call(limits_code(want)))

    def pause(self):
        self._call(PAUSE)
        self.cache = None
        return self.view(fresh=True)
