"""Install a pinned release on the idle Notes pilot. Never renew a grant or clear a hold."""
from contextlib import closing
from pathlib import Path
import json
import sqlite3
import uuid

import desk_stage_notes as stage
from desk_dispatch import Claims,Work
from desk_tracker import NOTES

OLD='1a948c6e19b84fa8975bf1e83713deb2736a9ca5'
PIN='5596838a3995a8d64b58485e68b32824e8780914d69014d692efbaef942d31f7'
HELD='612b13c022ae41079f38479d8a943a97'
HEAD='d00569f2ea0264383e129750da9e749d444dd463'

VERIFY = r"""
import json,sys
from pathlib import Path
pilot=Path.cwd()
sys.path.insert(0,str(pilot/'engine/runner'))
import gwstack_worker as worker
runner=worker.r
cfg=runner.load_config(str(pilot/'runner.yaml'))
spec=worker.describe(cfg)
hold=json.loads((pilot/'state/sweep-hold.json').read_text())
if (not runner.paused(cfg) or runner.check_config(cfg) or
    spec['session_limit']!='continuous' or cfg['codex']['daily_sessions']!='continuous'
    or not runner.findings.instruction(hold,cfg['repo'],spec['branch'],spec['head'])
    or not hold['findings'] or len(runner.proof.recovery_inputs(cfg['repo'])[0])!=7):
    raise ValueError('Preflight held')
if len(sys.argv)>1 and getattr(worker,'OWNER_GUIDANCE_VERSION',0)!=1:
    raise ValueError('Guidance unsupported')
if sys.argv[1:]==['continuous']:
    if (cfg['loop'].get('max_cycles')!='continuous' or runner.cycle_allowance(cfg)!=float('inf')
            or cfg['loop'].get('progress_repairs')
            or not runner.proof.lane_policy(cfg) or cfg['codex'].get('focused_repairs') is not True):
        raise ValueError('Unexpected repair mode')
    gates=runner.proof.recovery_inputs(cfg['repo'])[0]
    policy=cfg['verification_lanes']
    if (set(policy['jobs'])!={label for label,_,_ in gates}
            or not all((pilot/'notes'/'tests'/'gwstack'/label.removeprefix('prevent.')/'check.py').is_file()
                       for label in policy['priority'])):
        raise ValueError('Verification jobs do not match this repair')
print(json.dumps(spec))
"""

INSTALL = r"""
import io,tarfile,base64,yaml,shutil
with runner.project_lock(cfg):
    old=read(pilot/'approved.json')
    prev=worker.describe(cfg)
    versions=read(pilot/'versions.json')
    head,changes,digest,safe,count=snapshot()
    guard=('scope','base','targets','profile','slot','project','repository','branch','host','provider')
    require(prev['engine']==settings[5],'pin')
    if prev['engine']!=old['execution']['engine']:
        # A second upgrade before another run must still match the original inactive approval.
        transition=versions.get('transition',{})
        require(transition.get('grant')==worker.digest(old) and transition.get('head')==head
                and transition.get('engine')==prev['engine'] and transition.get('config')==prev['config'],'pin')
    else:
        require(prev['config']==old['execution']['config'],'pin')
    require(all(prev[k]==old['execution'][k] for k in guard),'assignment')
    require(versions['engine']==settings[2] and runner.paused(cfg) and (state/'paused').is_file()
            and safe and not count and head==target_head and old['active'] is False and old['run']==target_run
            and read(state/('feature-'+target_run+'.json'))['state']=='held'
            and not any(read(f)['state']=='started' for f in state.glob('feature-*.json')),'busy')
    hold=read(state/'sweep-hold.json')
    require(runner.findings.instruction(hold,str(repo),BRANCH,head),'hold')
    dest=pilot.parent/('release-'+settings[2][:9]+'-'+version[:9])
    require(not dest.exists() and not dest.is_symlink(),'backup')
    raw=base64.b64decode(parts[0][1],validate=True)
    require(hashlib.sha256(raw).hexdigest()==parts[0][0],'archive')
    before=runner.spent_today(cfg)
    with tempfile.TemporaryDirectory(dir=pilot.parent) as tmp:
        temp=Path(tmp)
        with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
            archive.extractall(temp/'engine',filter='data')
        require(worker.desk.engine_digest(temp/'engine')==new_pin,'fingerprint')
        path=pilot/'runner.yaml'
        config=yaml.safe_load(path.read_text())
        opts=config['codex']
        expected=('continuous','continuous') if guided or continuous else (6,6)
        require((opts['daily_sessions'],opts['run_sessions'])==expected and 'initial_sessions' not in opts,'limits')
        opts.update(daily_sessions='continuous',run_sessions='continuous')
        if continuous:
            require(config['loop']['max_cycles']==3 and cfg['codex'].get('focused_repairs') is True,'policy')
            config['loop']['max_cycles']='continuous'
            config['loop'].pop('progress_repairs',None)
            config['verification_lanes']=lanes
        (temp/'runner.yaml').write_text(yaml.safe_dump(config,sort_keys=False))
        dest.mkdir(mode=0o700)
        for name in ('versions.json','approved.json','runner.yaml'):
            shutil.copy2(pilot/name,dest/name)
        (pilot/'engine').rename(dest/'engine')
        try:
            (temp/'engine').rename(pilot/'engine')
            (temp/'runner.yaml').replace(path)
            flags=['continuous'] if continuous else ['guided'] if guided else []
            result=subprocess.run(['python3','-I','-B','-c',probe]+flags,cwd=pilot,capture_output=True,timeout=110)
            require(result.returncode==0,'new worker refused preflight')
            spec=json.loads(result.stdout)
            require(spec['engine']==new_pin and spec['head']==head and all(spec[k]==prev[k] for k in guard),'changed')
            require(snapshot()==(head,changes,digest,safe,count) and before==runner.spent_today(cfg)
                    and old==read(pilot/'approved.json') and runner.paused(cfg)
                    and hold==read(state/'sweep-hold.json'),'changed')
            transition=dict(grant=worker.digest(old),head=head,engine=new_pin,config=spec['config'])
            if continuous:
                transition['previousCycleLimit']=cfg['loop']['max_cycles']
            runner.atomic_json(pilot/'versions.json',dict(versions,engine=version,transition=transition,
                                digests=[parts[0][0],versions['digests'][1]]))
        except BaseException:
            if (pilot/'engine').exists():
                (pilot/'engine').rename(temp/'failed')
            (dest/'engine').rename(pilot/'engine')
            shutil.copy2(dest/'runner.yaml',path)
            shutil.copy2(dest/'versions.json',pilot/'versions.json')
            raise
        print(json.dumps(dict(installed=version,head=head,paused=True,findings=len(hold['findings']),
                              max_cycles=config['loop']['max_cycles'],used=before)))
"""

def upgrade(*,guided=False,continuous=False,head=HEAD,held=HELD):
    db=Path.home()/'.gwstack-runner/desk/pilot.db'
    if not db.is_file() or stage.ENGINE==OLD:
        raise ValueError('Check pilot and new release')
    version,pin=stage.ENGINE,stage.FINGERPRINT
    old,prior=OLD,PIN
    if continuous:
        if guided or version!=stage.GUIDED_ENGINE or stage.CONTINUOUS_MARKER.exists() or not stage.CONTINUOUS_ENGINE:
            raise ValueError('Unexpected installed release')
        old,prior=version,pin
        version,pin=stage.CONTINUOUS_ENGINE,stage.CONTINUOUS_PIN
    elif guided:
        if version!='63b475213052fbaa8287ab0134fccd73b28c23cb' or stage.GUIDED_MARKER.exists():
            raise ValueError('Unexpected installed release')
        old,prior=version,pin
        version,pin=stage.GUIDED_ENGINE,stage.GUIDED_PIN
    settings=[stage.HOST,stage.ROOT,old,stage.START,stage.BASE,prior,NOTES]
    code=stage.runtime_source()+Path(__file__).with_name('desk_ship_remote.py').read_text(encoding='utf8')
    code+='\nsettings=%r\nsetup(settings)\n'%settings
    code+=stage.packet(version,pin)
    code+='lanes='+repr(stage.NOTES_LANES)+'\n'
    code+='target_head,target_run,version,new_pin,probe,guided,continuous='+repr((head,held,version,pin,VERIFY,guided,continuous))+'\n'
    code+="import traceback\ntry:\n"+__import__('textwrap').indent(INSTALL,'    ')
    code+="\nexcept Exception as exc: print(json.dumps(dict(error=type(exc).__name__,line=traceback.extract_tb(exc.__traceback__)[-1].lineno,reason=str(exc)[:100] if isinstance(exc,Hold) else 'check release')))\n"
    claims=Claims(db)
    job=Work('desk-upgrade-'+uuid.uuid4().hex,'pilot/notes-search',head,('.engine',))
    token=claims.acquire(stage.HOST,job,{job},set())
    if not token:
        raise RuntimeError('Pilot busy')
    with closing(sqlite3.connect(db)) as conn:
        if conn.execute("SELECT 1 FROM build_state WHERE name='lease' AND data!='null'").fetchone():
            claims.release(job.key,token)
            raise RuntimeError('Reconcile existing lease')
    result=json.loads(stage.arc(code,timeout=240))
    if (guided or continuous) and result.get('installed')==version and result.get('head')==head and result.get('paused') is True:
        marker=stage.CONTINUOUS_MARKER if continuous else stage.GUIDED_MARKER
        pending=marker.with_suffix('.tmp')
        pending.write_text(version,encoding='ascii')
        pending.replace(marker)
    claims.release(job.key,token)
    if 'error' in result:
        raise RuntimeError(result)
    return result

if __name__=='__main__':
    print(upgrade())
