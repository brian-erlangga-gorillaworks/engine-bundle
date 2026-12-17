"""One-time offline preparation. Only the clean Notes starter and pinned engine go to examplebox2."""
from pathlib import Path
import base64
import desk_plan
import hashlib
import os
import shutil
import subprocess
import tempfile

from desk_process import BACKGROUND_FLAGS

ENGINE = '63b475213052fbaa8287ab0134fccd73b28c23cb'
FINGERPRINT = '620bf2fefeb96af8a855d5ba0e965dbac0188061b4bb23959a40c30ad2a7f9b9'
GUIDED_ENGINE = '4e5fcbbc6a8da00c210ff774dedf4e7176e749e4'
GUIDED_PIN = '9452ab40d4b680abe2e9863edfa3e540dce586318cb034bf922a59be94643862'
GUIDED_MARKER = Path.home()/'.gwstack-runner/desk/notes-guided-release'
if GUIDED_MARKER.is_file() and GUIDED_MARKER.read_text().strip()==GUIDED_ENGINE:
    ENGINE,FINGERPRINT = GUIDED_ENGINE,GUIDED_PIN
CONTINUOUS_MARKER = GUIDED_MARKER.with_name('notes-continuous-release')
CONTINUOUS_ENGINE = '7357716bc22a36d5c4dfa7730993f7bbc3cdd648'
CONTINUOUS_PIN = '0fbbe6ff4882ef6b26a552a3839640d13b02201dd9c5fe18d6de1059c3c953f5'
if CONTINUOUS_MARKER.is_file():
    if not CONTINUOUS_ENGINE or CONTINUOUS_MARKER.read_text().strip()!=CONTINUOUS_ENGINE:
        raise ValueError('Unexpected Notes release')
    ENGINE,FINGERPRINT = CONTINUOUS_ENGINE,CONTINUOUS_PIN
NOTES_LANES={'workers':3,'prevention':True,'jobs':['test','e2e','checks.1','checks.2','checks.3','checks.4','checks.5'],
             'priority':['prevent.write-without-request-deadline']}
START = 'd1aac33bcf013d5abcbe137b767da8ea0385d243'
BASE = '315cb1a0b17ede9cf7fa45e58536f0ef4f7937a9'
HOST = 'examplebox2'
# Retain the workspace path bound into the findings and approval evidence.
ROOT = 'notes-pilot-1a948c6'
NOTES = Path.home()/'.gwstack-runner/evaluations/notes-auth-20261215-1737/fresh-start/notes'
# Only the recording operator selects this release after staging an isolated worker.
FEATURE_ENGINE = 'b42391f6d9dcf2cb0335f7b51de762518b42d650'
FEATURE_PIN = '51ba6441572c0dfb27d315272752e1254fdab55f066ba5014fbfe1bc660f253b'
FEATURE_START = 'e34b3ca5aa5d02c57ba9e6c6f3d9e46fdc58925e'
FEATURE_ROOT = 'notes-feature-v2-auto'
FEATURE_HOME = Path.home()/'.gwstack-runner/evaluations/notes-feature-v2'
FEATURE_MARKER = GUIDED_MARKER.with_name('notes-feature-v2-release')
FEATURE = FEATURE_MARKER.is_file()
# A release is selected only by the recording operator, never by a proposal or a browser.
PLAN_MARKER = GUIDED_MARKER.with_name('notes-plan-release')
PLAN = None
PLAN_PIN = None
PROOF_PLAN = 'f7d42d2b664afaca06866a3134ce327735e25b464f70787189d8ecbd43262a52'
PROOF_START = '1925cc09885977918526b9e5ac8c9057cc1b0279'
PROOF_DRIVER = 'f7bac76e5eebd9b1ce2336d19298788370d1d5baec9a7d3e131ce4ad0dd44bde'
PROOF_GOLDEN = 'd1ed2d675b89ccfedd511adf5cb1a8a1050a758525a253dfa67d76735c8d402c'
RETRY_PLAN = '4b4b85d555340eb88e82cae685ddb034e9cc70d0c9906af835e7504b062d5bf8'
RETRY_ENGINE = 'a1f2c1d6ac3b7069ea38e7ce7b46fd60a37ceca6'
RETRY_PIN = 'c3a2013eef70bca64689a9eb32282317c55ce7eecc679a893c082573f29e4d9c'
RETRY_START = 'cfd10e31261aaf0b48c03f04902cc1632b16273d'
RETRY_HASH = '097ca21fc313437444b83a381ba595e37859911543f64f081da4fe14106c9fe6'
SCREEN_PLAN = '92c6dcf3d8773a0f5dd6029c7270391e009a697646aca088f33ebc088d4bc6cb'
SCREEN_ENGINE = '06c6d3f3d68a6548770bc497cbfc614b5bd69ba3'
SCREEN_PIN = 'd71da24217a3dbe9450725c43863a3c48bec79b77adb3825df4bb871a7dc6acf'
SCREEN_START = '42cd5be5e07c75272f33afdce082101d0e4916c9'
SCREEN_TEST = 'client-checks/notes.cjs'
SCREEN_HASH = 'e8b9dec6fa5734fc35662b1e868fbbe3953dd23ef5c1a5961d3b73d4e5e8307c'
RETIRED_HEAD = '209515671c1318f23f49b42c3a0b5edca57e3f88'
PRIOR_ROOT = FEATURE_ROOT
PRIOR_START = FEATURE_START
PRIOR_ENGINE = FEATURE_ENGINE
RESTART_PLAN = 'de5a96f76d64280a5babc18af7842cfa2aa97c720ebb58a357141fcd73e154ac'
RESTART_ENGINE = '1917b287d46929a5a95917b1d5a1129fac3e5d75'
RESTART_PIN = '7cb92a652f15094b46c3cfcf460f5c673f02c066349d0207cc487b19eda9b90d'
PRIOR_PLAN = 'd858de738bd62255ff539205bcc47ddf3ad013571cf8482cdb1e735bc70f2036'



def select_plan(home, expected):
    contract=desk_plan.release(home/'contract.json',expected)
    if expected==PROOF_PLAN:
        prior=select_plan(LEGACY_HOME.parent/'plan-releases'/RETRY_PLAN,RETRY_PLAN)
        checks={k:v+(['checks.7'] if k in ('P2','P3') else []) for k,v in prior['checks'].items()}
        if contract!=dict(prior,previous=RETRY_PLAN,starter=PROOF_START,jobs=prior['jobs']+['checks.7'],checks=checks):
            raise ValueError('Unexpected browser verification scope')
    elif expected==RETRY_PLAN:
        prior=desk_plan.release(LEGACY_HOME.parent/'plan-releases'/SCREEN_PLAN/'contract.json', SCREEN_PLAN)
        if contract!=dict(prior,engine=RETRY_ENGINE,previous=SCREEN_PLAN,starter=RETRY_START,
                          driver=RETRY_HASH,files=sorted(prior['files']+['client-checks/retries.test.cjs'])):
            raise ValueError('Unexpected retry scope or acceptance change')
    elif expected==SCREEN_PLAN:
        prior=desk_plan.release(LEGACY_HOME.parent/'plan-releases'/RESTART_PLAN/'contract.json', RESTART_PLAN)
        if contract!=dict(prior,engine=SCREEN_ENGINE,previous=RESTART_PLAN,starter=SCREEN_START,
                          driver=SCREEN_HASH,files=[f for f in prior['files'] if f!=SCREEN_TEST]):
            raise ValueError('Unexpected acceptance or scope change')
    elif expected==RESTART_PLAN:
        prior=desk_plan.release(LEGACY_HOME.parent/'plan-releases'/PRIOR_PLAN/'contract.json', PRIOR_PLAN)
        if contract!=dict(prior,engine=RESTART_ENGINE,previous=PRIOR_PLAN):
            raise ValueError('Restart changed approved scope')
    elif 'previous' in contract:
        raise ValueError('Unapproved prior run')
    if (contract['project']!='f6aed821-5919-5e27-a6b3-1da9eaaffbcd' or contract['team']!='DEMO'
            or contract['engine']!={PROOF_PLAN:RETRY_ENGINE,RETRY_PLAN:RETRY_ENGINE,SCREEN_PLAN:SCREEN_ENGINE,RESTART_PLAN:RESTART_ENGINE}.get(expected, FEATURE_ENGINE)
            or contract['base']!=BASE or contract['branch']!='codex/notes-search'
            or contract['source']!=LEGACY_START or len(contract['tasks'])>25
            or sum(map(len,contract['tasks'].values()))>25):
        raise ValueError('Plan outside this machine profile')
    return contract


LEGACY_PLAN=desk_plan.release(Path(__file__).with_name('desk_legacy_plan.json'),'a3c33e0b7e3e8c27a8feb5d0cba7780a8659220697b0a00503bc25ad33eb540f')
FEATURE_TASKS=tuple(LEGACY_PLAN['tasks'])
FEATURE_PARENTS=tuple(sorted(set(LEGACY_PLAN['rollup'].values())))
LEGACY_START=FEATURE_START
LEGACY_HOME=FEATURE_HOME
if PLAN_MARKER.exists():
    import re
    PLAN_PIN=PLAN_MARKER.read_text().strip()
    if PLAN_MARKER.is_symlink() or not re.fullmatch('[a-f0-9]{64}',PLAN_PIN):
        raise ValueError('Invalid plan selection')
    FEATURE_HOME=FEATURE_HOME.parent/'plan-releases'/PLAN_PIN
    PLAN=select_plan(FEATURE_HOME,PLAN_PIN)
    if PLAN_PIN==PROOF_PLAN:
        FEATURE_ENGINE,FEATURE_PIN=RETRY_ENGINE,RETRY_PIN
        PRIOR_ROOT='notes-plan-'+RETRY_PLAN[:16]
        PRIOR_ENGINE,PRIOR_START=RETRY_ENGINE,RETRY_START
    elif PLAN_PIN==RETRY_PLAN:
        FEATURE_ENGINE,FEATURE_PIN=RETRY_ENGINE,RETRY_PIN
        PRIOR_ROOT='notes-plan-'+SCREEN_PLAN[:16]
        PRIOR_ENGINE,PRIOR_START=SCREEN_ENGINE,SCREEN_START
    elif PLAN_PIN==SCREEN_PLAN:
        FEATURE_ENGINE,FEATURE_PIN=SCREEN_ENGINE,SCREEN_PIN
        PRIOR_ROOT='notes-plan-'+RESTART_PLAN[:16]
        PRIOR_ENGINE=RESTART_ENGINE
        PRIOR_START=desk_plan.release(LEGACY_HOME.parent/'plan-releases'/RESTART_PLAN/'contract.json',RESTART_PLAN)['starter']
    elif PLAN_PIN==RESTART_PLAN:
        FEATURE_ENGINE,FEATURE_PIN=RESTART_ENGINE,RESTART_PIN
        PRIOR_ROOT='notes-plan-'+PRIOR_PLAN[:16]
        PRIOR_START=PLAN['starter']
    FEATURE_START=PLAN['starter']
    FEATURE_ROOT='notes-plan-'+PLAN_PIN[:16]
    FEATURE=True

LEGACY_PROFILE_DIGEST='8fcef8e1bf3cdb836b0031b363c08b2b29791957625c04b178cb04d1b27a8a57'


def feature_profile():
    import json
    raw=(LEGACY_HOME/'profile.json').read_bytes()
    if hashlib.sha256(raw).hexdigest()!=LEGACY_PROFILE_DIGEST:
        raise ValueError('Review changed Notes profile')
    data=json.loads(raw)
    if PLAN:
        data['codex']['ticket_checks']=PLAN['checks']
        data['loop']['campaign']=FEATURE_ROOT
    return {k:data[k] for k in ('codex','loop','delivery')}


def selected_feature():
    import re
    if not (re.fullmatch('[0-9a-f]{40}',FEATURE_ENGINE) and re.fullmatch('[0-9a-f]{64}',FEATURE_PIN)):
        raise ValueError('Awaiting qualified Notes engine')
    feature_profile()
    return FEATURE_ENGINE,FEATURE_PIN,FEATURE_START,FEATURE_ROOT,FEATURE_HOME/'notes'


if FEATURE:
    if not PLAN and (FEATURE_MARKER.is_symlink() or FEATURE_MARKER.read_text().strip()!=FEATURE_ENGINE):
        raise ValueError('Unexpected feature release')
    ENGINE,FINGERPRINT,START,ROOT,NOTES=selected_feature()
    NOTES_LANES=dict(NOTES_LANES,workers='auto',priority=[])
    if PLAN: NOTES_LANES['jobs']=PLAN['jobs']
EXPORT = Path.home()/'.gwstack-runner/desk/engines'/ENGINE
COORD = Path.home()/'.codex/worktrees/notes-loopback/engine-bundle'


def runtime_source():
    return (Path(desk_plan.__file__).read_text(encoding='utf8')+'\nPLAN='+repr(PLAN)+'\n'+
            Path(__file__).with_name('desk_runtime.py').read_text(encoding='utf8')+'\n')


def _file_query(cmd, code, env, timeout):
    # On Windows, communicate() can block writing a script to az.cmd before
    # checking its timeout, or draining inherited pipes after the timeout.
    # Use auto-deleted files for status and closeout. Never replay a timed-out request.
    with tempfile.TemporaryFile() as src, tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        src.write(code.encode())
        src.seek(0)
        if os.name == 'nt':
            # Atomically contain the launcher and its descendants before any code runs.
            from desk_windows_job import run_query
            result = run_query(cmd, src, out, err, env, timeout)
        else:
            result = subprocess.run(cmd, creationflags=BACKGROUND_FLAGS, stdin=src, stdout=out,
                                    stderr=err, env=env, timeout=timeout)
        out.seek(0)
        err.seek(0)
        return subprocess.CompletedProcess(cmd, result.returncode, out.read(), err.read())


class RelayUnavailable(RuntimeError):
    pass


def arc(code,timeout=100,*,file_stdio=False,host=HOST):
    from desk_fleet import HOSTS
    if host not in HOSTS:
        raise ValueError('Unknown machine')
    env = {k:v for k,v in os.environ.items() if not k.startswith(('OPENAI_', 'ANTHROPIC_', 'LINEAR_', 'CODEX_'))}
    cmd=[shutil.which('az'),'ssh','arc','-g','Example-Arc-RG','-n',host,'--','-T','-o','BatchMode=yes','python3 -I -B -']
    if file_stdio and os.name == 'nt':
        proc = _file_query(cmd, code, env, timeout)
    else:
        proc = subprocess.run(cmd,creationflags=BACKGROUND_FLAGS, input=code.encode(),capture_output=True,timeout=timeout,env=env)
    # az ssh arc can exit zero even when its relay never opens the SSH connection.
    if not proc.stdout.strip() and b'no listeners connected' in proc.stderr.lower():
        raise RelayUnavailable('Azure Arc relay unavailable')
    if proc.returncode:
        raise RuntimeError('Arc preparation failed. '+proc.stderr.decode('utf8','replace')[-380:])
    return proc.stdout.decode().strip()


def packet(engine_id=ENGINE,fingerprint=FINGERPRINT,*,notes=NOTES,start=START):
    import io,tarfile,sys
    if PLAN:
        if (selected_feature()[2]!=start or select_plan(FEATURE_HOME,PLAN_PIN)!=PLAN
                or notes!=FEATURE_HOME/'notes'):
            raise ValueError('Stale plan')
        paths=subprocess.check_output(['git','diff','--name-only',LEGACY_START,start],creationflags=BACKGROUND_FLAGS,cwd=notes,text=True).splitlines()
        if PLAN_PIN==PROOF_PLAN:
            delta=subprocess.check_output(['git','diff','--name-only',PRIOR_START,start],creationflags=BACKGROUND_FLAGS,cwd=notes,text=True).splitlines()
            check=subprocess.check_output(['git','show',start+':'+SCREEN_TEST],creationflags=BACKGROUND_FLAGS,cwd=notes)
            golden=subprocess.check_output(['git','show',start+':.engine/golden/golden.yaml'],creationflags=BACKGROUND_FLAGS,cwd=notes)
            driver=subprocess.check_output(['git','show',start+':verify/require-client.cjs'],creationflags=BACKGROUND_FLAGS,cwd=notes)
            if hashlib.sha256(driver).hexdigest()!=PROOF_DRIVER or delta!=['.engine/golden/golden.yaml','verify/require-client.cjs'] or hashlib.sha256(check).hexdigest()!=RETRY_HASH or hashlib.sha256(golden).hexdigest()!=PROOF_GOLDEN:
                raise ValueError('Only the reviewed supplemental browser check may change')
            paths.remove(SCREEN_TEST)
            paths.remove("verify/require-client.cjs")
        elif PLAN_PIN in (SCREEN_PLAN, RETRY_PLAN):
            check=subprocess.check_output(['git','show',start+':'+SCREEN_TEST],creationflags=BACKGROUND_FLAGS,cwd=notes)
            diff=subprocess.check_output(['git','diff','--name-only',PRIOR_START,start],creationflags=BACKGROUND_FLAGS,cwd=notes,text=True).splitlines()
            if set(diff)!={'.engine/plan.md',SCREEN_TEST} or hashlib.sha256(check).hexdigest()!=PLAN['driver']:
                raise ValueError('Changed frozen screen check')
            paths.remove(SCREEN_TEST)
        if not set(paths)<=set(['.engine/plan.md','.engine/golden/golden.yaml']):
            raise ValueError('Unexpected starter changes')
        actual=subprocess.check_output(['git','show',start+':.engine/golden/golden.yaml'],creationflags=BACKGROUND_FLAGS,cwd=notes)
        original=subprocess.check_output(['git','show',LEGACY_START+':.engine/golden/golden.yaml'],creationflags=BACKGROUND_FLAGS,cwd=notes)
        if not actual.startswith(original) or hashlib.sha256(original).hexdigest()!=PLAN['originalGolden']:
            raise ValueError('Original acceptance contract changed')
    subprocess.run(['git','diff','--exit-code','--quiet','f6f8dbe3a2a45f66ff8847334fdfcfc422943039',start,
                    '--','server.mjs','test','docs/prd',*([] if PLAN else ['.engine/golden'])],creationflags=BACKGROUND_FLAGS, cwd=notes,check=True)
    for ref,expected in [('main',BASE),('codex/notes-search',start)]:
        actual = subprocess.check_output(['git','rev-parse',ref],creationflags=BACKGROUND_FLAGS, cwd=notes,text=True).strip()
        if actual!=expected:
            raise ValueError('Starter changed')
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp)/'starter.bundle'
        subprocess.run(['git','bundle','create',str(path),'refs/heads/main','refs/heads/codex/notes-search'],
                       creationflags=BACKGROUND_FLAGS, cwd=notes,check=True,capture_output=True)
        starter = path.read_bytes()
    export=EXPORT.parent/engine_id
    engine = subprocess.check_output(['git','archive','--format=tar.gz',engine_id,'runner','scripts','skills',
                                     'templates','ENGINE.md','docs','evals/checks','codex'],creationflags=BACKGROUND_FLAGS, cwd=COORD)
    if not export.exists():
        export.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=export.parent) as d:
            path=Path(d)/'engine'
            with tarfile.open(fileobj=io.BytesIO(engine)) as archive:
                archive.extractall(path,filter='data')
            path.rename(export)
    actual=subprocess.check_output([sys.executable,'-B','runner/gwstack_desk.py'],creationflags=BACKGROUND_FLAGS, cwd=export,text=True).strip()
    if actual!=fingerprint:
        raise ValueError('Engine fingerprint mismatch')
    parts = [engine,starter]
    return 'parts='+repr([(hashlib.sha256(b).hexdigest(),base64.b64encode(b).decode()) for b in parts])+'\n'


def detached_proof():
    """Bind any prior missing receipt to the operator's explicit detach. Never replay its journal."""
    import sqlite3,json,re
    from contextlib import closing
    home=PLAN_MARKER.parent
    with closing(sqlite3.connect((home/'pilot.db').as_uri()+'?mode=ro',uri=True)) as db:
        lease=db.execute("SELECT data FROM build_state WHERE name='lease'").fetchone()
        if lease and json.loads(lease[0]):
            raise ValueError('Worker still assigned')
        result={}
        for key,raw in db.execute("SELECT name,data FROM build_state WHERE name LIKE 'detached-%'"):
            row=json.loads(raw)
            run=row.get('run','')
            if (row.get('head')!=PRIOR_START or row.get('engine')!=PRIOR_ENGINE
                    or not re.fullmatch('[a-f0-9]{32}',run) or key!='detached-'+run or row.get('receipt')!='missing'):
                continue
            if PLAN_PIN==SCREEN_PLAN and row.get('retiredHead')!=RETIRED_HEAD:
                continue
            grant=json.loads((home/'approved-runs'/run/'approved.json').read_bytes())
            if (grant.get('active') is False and grant['run']==run and grant['execution']['host']==HOST
                    and grant['execution']['head']==PRIOR_START and grant['execution']['project']==PLAN['project']):
                result[run]=desk_plan.pin(dict(grant,active=True))
        return result


INSTALL = r"""
import os,io,subprocess,json,base64,socket,hashlib,tarfile,tempfile
from pathlib import Path
if socket.gethostname()!=host:raise ValueError('Wrong machine')
os.umask(0o077)
p=Path.home()/'.local/share/runner-desk'/folder
p.mkdir(mode=0o700,exist_ok=True)
if p.is_symlink() or (p/'pilot').exists():raise ValueError('Pilot already exists')
fresh=bool(PLAN) or folder=='notes-feature-v2-auto'
previous=p.parent/(prior_root if PLAN else 'notes-pilot-1a948c6' if fresh else 'notes-pilot-1daf07e')/'pilot'
if PLAN:
    import fcntl
    prior_lock=(previous/'state/runner.lock').open('a+b')
    fcntl.flock(prior_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
def check_previous():
    if not (previous/'state/paused').is_file() or json.loads((previous/'approved.json').read_text()).get('active') is not False:
        raise ValueError('Prior run still active or unconfirmed')
    if fresh:
        for path in (previous/'state').glob('feature-*.json'):
            marker=json.loads(path.read_text())
            if marker.get('state')=='started':
                if not PLAN:
                    raise ValueError('Unresolved previous receipt')
                # A separately revoked and detached run can coexist with a new paused checkout.
                # Its receipt stays missing. Live progress still requires fresh scope and no holds.
                check_detached(previous,marker,detached,prior_start)
                if retired_head:
                    actual=subprocess.check_output(['git','rev-parse','HEAD'],cwd=previous/'notes',text=True).strip()
                    stop=json.loads((previous/'state'/('stop-'+marker['run']+'.json')).read_text())
                    if (actual!=retired_head or stop.get('state')!='stopped' or stop.get('tracker')!='unconfirmed'
                            or stop.get('grant')!=marker['grant'] or stop.get('run')!=marker['run']):
                        raise ValueError('Previous integrated stop changed')
        return
    if json.loads((previous/'notes/.engine/status.json').read_text())['run']['state']!='paused':
        raise ValueError('Previous product is not paused')
check_previous()
for name in ('runtime','browsers'):
    import shutil
    if not (p/name).exists():
        shutil.copytree(previous.parent/name,p/name,symlinks=True)
modules=p/'runtime/node_modules'
missing=runtime_missing(modules)
if missing:
    install_missing(modules,missing)
if runtime_missing(modules):
    raise ValueError('Verification dependencies unavailable')
"""
CHECKOUT = r"""
with tempfile.TemporaryDirectory(dir=p) as d:
    temp=Path(d)
    target=temp/'pilot'
    target.mkdir()
    archives=[]
    for digest,payload in parts:
        raw=base64.b64decode(payload,validate=True)
        if hashlib.sha256(raw).hexdigest()!=digest:raise ValueError('Corrupt packet')
        archives.append(raw)
    with tarfile.open(fileobj=io.BytesIO(archives[0])) as archive:
        archive.extractall(target/'engine',filter='data')
    actual=subprocess.check_output(['python3','-B','runner/gwstack_desk.py'],cwd=target/'engine',text=True).strip()
    if actual!=fingerprint:raise ValueError('Worker engine fingerprint mismatch')
    (temp/'notes.bundle').write_bytes(archives[1])
    repo=target/'notes'
    def git(*args):
        return subprocess.check_output(['git',*args],cwd=repo,text=True,stderr=subprocess.DEVNULL).strip()
    repo.mkdir()
    git('init','-q','-b','main')
    git('fetch','-q',str(temp/'notes.bundle'),'refs/heads/main:refs/heads/main-starter',
        'refs/heads/codex/notes-search:refs/heads/codex/notes-search')
    git('switch','-q','codex/notes-search')
    git('branch','-m','main-starter','main')
    if git('rev-parse','HEAD')!=start or git('rev-parse','main')!=base or git('status','--porcelain') or git('remote'):
        raise ValueError('Invalid checkout')
    git('config','user.name','Notes pilot')
    git('config','user.email','notes-pilot')
    git('config','commit.gpgsign','false')
    git('config','push.default','nothing')
    tools=p.parent/'notes-tools'
    cfg = {'provider':'codex','repo':str(p/'pilot/notes'),'engine':str(p/'pilot/engine'),
           'base_branch':'main','state_dir':str(p/'pilot/state'),'verification_timeout_seconds':180,
           'codex':{'cli':str(tools/'node_modules/.bin/codex'),'parallel_builders':1,
                    'loopback_read_roots':[str(p/'runtime'),str(p/'browsers'),str(tools/'node_modules')],
                    'run_sessions':'continuous','daily_sessions':'continuous','timeout_seconds':900,'idle_seconds':240,
                    'focused_repairs':True,'recover_timeout':False},
           'desk':{'project':'f6aed821-5919-5e27-a6b3-1da9eaaffbcd','repository':'pilot/notes-search','slot':'primary'},
           'loop':{'max_cycles':'continuous'},'verification_lanes':lanes,
           'delivery':{'enabled':False,'autonomous':False}}
    if fresh:
        for field in ('codex','loop','delivery'):
            cfg[field].update(profile[field])
    import yaml
    (target/'runner.yaml').write_text(yaml.safe_dump(cfg,sort_keys=False))
    (target/'state').mkdir()
    (target/'state/paused').touch()
    if json.loads((repo/'.engine/status.json').read_text())['run']['state']!='paused':
        raise ValueError('Starter is not paused')
"""
LEDGER = r"""
    # Keep the prior daily usage, never inherit approval or product edits.
    check_previous()
    import datetime
    day=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d')
    ledger=previous/'state'/('sessions-'+day+'.json')
    if ledger.exists():
        if ledger.is_symlink():raise ValueError('Invalid prior ledger')
        used=json.loads(ledger.read_text())['sessions']
        if type(used) is not int or used<0:raise ValueError('Invalid prior session count')
        (target/'state'/ledger.name).write_text(json.dumps(dict(sessions=used)))
"""
FINALIZE = r"""
    (target/'versions.json').write_text(json.dumps(dict(engine=engine,starter=start,base=base,
       digests=[a[0] for a in parts])))
    target.rename(p/'pilot')
print('Starter and engine installed. Project and runner paused.')
"""

INSTALL += CHECKOUT + LEDGER + FINALIZE

def installation(fresh=False):
    if fresh:
        engine,pin,start,folder,notes=selected_feature()
    else:
        if ENGINE!=CONTINUOUS_ENGINE:
            raise ValueError('Select the intended release explicitly')
        engine,pin,start,folder,notes=ENGINE,FINGERPRINT,START,ROOT,NOTES
    identifiers = f'host,folder,start,base,engine={HOST!r},{folder!r},{start!r},{BASE!r},{engine!r}\n'
    identifiers += 'lanes='+repr(dict(NOTES_LANES,workers='auto' if fresh else 3,priority=[]))+'\n'
    identifiers += 'profile='+repr(feature_profile() if fresh else {})+'\n'
    identifiers += 'retired_head='+repr(RETIRED_HEAD if PLAN_PIN==SCREEN_PLAN else None)+'\n'
    identifiers += 'prior_root,prior_start='+repr((PRIOR_ROOT,PRIOR_START))+'\n'
    identifiers += 'detached='+repr(detached_proof() if PLAN else {})+'\n'
    return (runtime_source()+identifiers+'fingerprint='+repr(pin)+'\n'+
            packet(engine,pin,notes=notes,start=start)+INSTALL)


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--feature-v2',action='store_true')
    print(arc(installation(parser.parse_args().feature_v2),220))
