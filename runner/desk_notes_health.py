"""Pilot health and explicit operator confirmation. Neither a successful check nor a tracker label launches a model."""
from pathlib import Path
import json
import re
import time

from desk_stage_notes import runtime_source, HOST, ENGINE, START, BASE, ROOT, EXPORT, FINGERPRINT, arc
import subprocess
import sys

from desk_process import BACKGROUND_FLAGS

PROBE = r"""
from pathlib import Path
import json,os,re,socket,subprocess,sys
if socket.gethostname()!=host:
    raise ValueError()
root=Path.home()/'.local/share/runner-desk'
p=root/folder
pilot=p/'pilot'
repo=pilot/'notes'
tools=root/'notes-tools'
cli=tools/'node_modules/.bin/codex'
env=dict(HOME=str(Path.home()),PATH='/usr/bin:/bin',LANG='C.UTF-8',CODEX_HOME=str(tools/'codex-home'),
         NODE_PATH=str(p/'runtime/node_modules'),PLAYWRIGHT_BROWSERS_PATH=str(p/'browsers'))
os.environ.clear()
os.environ.update(env)
def call(*args):
    return subprocess.run(args,cwd=repo,env=env,capture_output=True,text=True,timeout=24,stdin=subprocess.DEVNULL)
versions=json.loads((pilot/'versions.json').read_text())
if (versions['engine'],versions['starter'],versions['base'])!=(engine,start,base):
    raise ValueError()
sys.path[:0]=[str(pilot/'engine/runner'),str(pilot/'engine/scripts')]
import gwstack_worker as worker
runner=worker.r
if worker.desk.engine_digest()!=fingerprint:
    raise ValueError('Worker engine changed')
cfg=runner.load_config(str(pilot/'runner.yaml'))
slot=cfg['desk']['slot']
if not re.fullmatch('primary|[a-f0-9]{32}',slot):
    raise ValueError()
env['CODEX_HOME']=str(tools/('codex-home' if slot=='primary' else 'codex-'+slot))
os.environ.update(env)
if (Path(cfg['repo'])!=repo or cfg['provider']!='codex' or Path(cfg['codex']['cli'])!=cli
        or cfg['desk']!={'project':'f6aed821-5919-5e27-a6b3-1da9eaaffbcd','repository':'pilot/notes-search','slot':slot}):
    raise ValueError()
state=pilot/'state/ship.json'
head=call('git','rev-parse','HEAD').stdout.strip()
progress=json.loads(state.read_text()) if state.exists() else {}
def passes(fn):
    try:
        fn()
        return True
    except Exception:
        return False
"""
RESULT = r"""
login=passes(lambda:runner.codex.require_chatgpt(str(cli),str(repo),env))
controls=all(passes(lambda:runner.codex.subscription.authorize(cfg,'codex',runner.codex.target(cfg,phase)))
             for phase in ('ship','sweep','review'))
expires=0
if controls:
    import datetime as dt
    verified=json.loads(runner.codex.subscription.location('codex').read_text(encoding='utf-8-sig'))['verified_at']
    expires=int(dt.datetime.fromisoformat(verified.replace('Z','+00:00')).timestamp())+86400
runtime=check_runtime(runner,cfg,p/'runtime/node_modules')
sandbox='failed'
try:
    runner.codex.probe_sandbox(cfg,head)
    if runtime['ok']:
        sandbox='passed'
except runner.ship.Stop as exc:
    if 'loopback' in str(exc):
        sandbox='loopback'
except (OSError,subprocess.SubprocessError):
    pass
result=dict(host=host,head=head,engine=engine,starter=start,paused=runner.paused(cfg),
            login=login,controls=controls,controlsUntil=expires,sandbox=sandbox,runtime=runtime,
            contract=passes(lambda:verification_inputs(runner,cfg)),
            branch=call('git','branch','--show-current').stdout.strip()=='codex/notes-search',
            phase=progress.get('state','not-started'),sameHead=bool(progress) and progress.get('head')==head,
            updated=int(state.stat().st_mtime) if state.exists() else 0,
            **{k:int(progress.get(k,0)) for k in ('builds','sweeps','reviews','sessions')})
print(json.dumps(result))
"""


# Injected only by the owner-confirmed path, never included in status requests.
CONFIRM = r"""
import datetime as dt, tempfile
def record_confirmation():
    policy = runner.codex.subscription
    if (slot!='primary' or head!=expected_head or not runner.paused(cfg)
            or Path(cfg['state_dir'])!=pilot/'state' or repo.resolve()!=repo
            or call('git','rev-parse','HEAD').stdout.strip()!=expected_head):
        raise ValueError()
    grant=pilot/'approved.json'
    if grant.is_symlink() or (grant.exists() and json.loads(grant.read_text()).get('active') is not False):
        raise ValueError()
    profile=tools/'codex-home'
    if (not profile.is_dir() or profile.resolve()!=profile or policy.profile('codex')!=profile):
        raise ValueError()
    runner.codex.require_chatgpt(str(cli),str(repo),env)
    models={'gpt-6.2-sol':['high'],'gpt-6.3-astra':['high']}
    for phase in ('ship','review','sweep'):
        target=runner.codex.target(cfg,phase)
        if target['effort'] not in models.get(target['model'],[]):
            raise ValueError()
    path=policy.location('codex')
    if path!=Path.home()/'.gwstack-runner/subscriptions/codex.json':
        raise ValueError()
    for parent in (path.parent.parent,path.parent):
        parent.mkdir(mode=0o700,exist_ok=True)
        if parent.resolve()!=parent or parent.stat().st_uid!=os.getuid() or parent.stat().st_mode & 0o022:
            raise ValueError()
    if path.is_symlink():
        raise ValueError()
    now=dt.datetime.now(dt.timezone.utc)
    if path.exists():
        if not path.is_file() or path.stat().st_uid!=os.getuid():
            raise ValueError()
        previous=json.loads(path.read_text(encoding='utf-8-sig'))
        stamp=dt.datetime.fromisoformat(previous['verified_at'].replace('Z','+00:00'))
        if (previous['host']!=host or previous['profile']!=str(profile) or previous['provider']!='codex'
                or (now-stamp).total_seconds()<86400):
            raise ValueError()
    data=dict(provider='codex',host=host,profile=str(profile),models=models,
              verified_at=now.isoformat(),dedicated_login=True,included_only=True,
              credit_spending_disabled=True,paid_overage_disabled=True,stop_at_limit=True)
    with tempfile.NamedTemporaryFile('w',dir=path.parent,delete=False) as out:
        json.dump(data,out)
    try:
        os.replace(out.name,path)
    finally:
        Path(out.name).unlink(missing_ok=True)
    for phase in ('ship','review','sweep'):
        policy.authorize(cfg,'codex',runner.codex.target(cfg,phase))
with runner.project_lock(cfg):
    record_confirmation()
"""

def confirm(host,head):
    if not re.fullmatch('[a-f0-9]{40}',head):
        raise ValueError()
    return _query(host, 'expected_head='+repr(head)+'\n'+CONFIRM)


def verify_local():
    actual=subprocess.check_output([sys.executable,'-B','runner/gwstack_desk.py'],creationflags=BACKGROUND_FLAGS, cwd=EXPORT,text=True,timeout=15)
    if actual.strip()!=FINGERPRINT:
        raise ValueError('Local engine changed')


def read(host=HOST):
    return _query(host, '')


def _query(host, action):
    verify_local()
    packet=f'host,folder,start,base,engine={host!r},{ROOT!r},{START!r},{BASE!r},{ENGINE!r}\n'
    data=json.loads(arc(runtime_source()+packet+'fingerprint='+repr(FINGERPRINT)+'\n'+PROBE+action+RESULT,timeout=145,host=host,file_stdio=True))
    if (data['host']!=host or data['engine']!=ENGINE or data['starter']!=START or
        not re.fullmatch('[a-f0-9]{40}',data['head']) or data['sandbox'] not in ('passed','failed','loopback')):
        raise ValueError()
    if data['phase'] not in ('ship','sweep','review','verifying','recovering','ready','not-started','stopped'):
        data['phase']='unknown'
    for k in ('controlsUntil','updated','builds','sweeps','reviews','sessions'):
        if type(data[k])!=int or data[k]<0:
            raise ValueError()
    for k in ('login','controls','contract','paused','branch','sameHead'):
        if type(data[k])!=bool:
            raise ValueError()
    data['checked']=int(time.time())
    return data


if __name__=='__main__':
    print(json.dumps(read(),indent=2))
