"""Project-scoped runner preferences. No launch, pause change or new grant on save."""
from contextlib import closing
from pathlib import Path
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile

if __name__ == '__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parent))
from desk_tracker import NOTES, PDF
import desk_routing as routing
from desk_process import BACKGROUND_FLAGS

HOME=Path.home()/'.gwstack-runner'
ENGINE='4139f20b0bb97dd870a5fff55722573e8df23df1'
def notes_key(host):
    from desk_fleet import HOSTS
    if host not in HOSTS:
        raise ValueError('invalid')
    return 'agent-width/'+NOTES+'/'+host


def release_key():
    from desk_stage_notes import HOST
    return notes_key(HOST)


if __name__!='__main__':
    NOTES_KEY=release_key()


def check(ok, reason='invalid'):
    if not ok:
        raise ValueError(reason)


def width(value, ceiling):
    check(value=='auto' or type(value) is int and value>0 and (ceiling=='auto' or value<=ceiling))
    return value


def notes_pref(build):
    return build.get(notes_key(getattr(build,'host',release_key())),dict(builders='auto',revision=0))


def assigned_model(build):
    return routing.route_targets(notes_pref(build).get('routing',routing.BALANCED))['ship']


def notes_settings(build, change=None):
    import desk_stage_notes as stage
    check(stage.PLAN and stage.PLAN['project']==NOTES,'unavailable')
    cap=len(stage.PLAN['checks'])
    with build.lock, closing(sqlite3.connect(build.file)) as db, db:
        if change is not None:
            db.execute('BEGIN IMMEDIATE')
        import desk_notes_route
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='config'").fetchone():
            route=desk_notes_route.describe(db)
            check(not desk_notes_route.has_other_target(route) or not any(t['profile'] for t in route['targets']),'unavailable')
        pref=notes_pref(build)
        busy=bool(build.running or build.live or build.get('lease') or
                  db.execute('SELECT 1 FROM claims WHERE machine=?',(build.host,)).fetchone())
        if change is not None:
            check(not busy,'busy')
            check(set(change)-{'routing'}=={'project','revision','builders'} and change['project']==NOTES)
            check(type(change['revision']) is int and change['revision']==pref['revision'],'changed')
            value=width(change['builders'],cap)
            selected=change.get('routing',pref.get('routing',routing.BALANCED))
            target=routing.route_targets(selected)['ship']
            if 'routing' in change:
                machines=json.loads(db.execute('SELECT data FROM config WHERE id=1').fetchone()[0])
                row=next((m for m in machines if m['host']==build.host),None)
                if row and row['scope']=='project/'+NOTES and row['profile']==1:
                    import time
                    check(row['paused'] and not db.execute('SELECT 1 FROM manual WHERE host=? AND until>?',
                          (build.host,time.time())).fetchone(),'busy')
                    row.update(target)
                    db.execute('UPDATE config SET data=?,rev=rev+1 WHERE id=1',(json.dumps(machines),))
            pref=dict(pref,builders=value,revision=pref['revision']+1)
            if 'routing' in change:
                pref['routing']=selected
            db.execute('INSERT OR REPLACE INTO build_state(name,data) VALUES(?,?)',(notes_key(build.host),json.dumps(pref)))
            build.offers={k:v for k,v in build.offers.items() if v[0]!='start'}
        return dict(pref,project=NOTES,ceiling=cap,busy=busy,routing=pref.get('routing',routing.BALANCED))


def safe_bytes(p):
    check(p.resolve()==p and p.is_file() and p.stat().st_nlink==1 and p.stat().st_size<1024*1024,'unavailable')
    return p.read_bytes()


def update_yaml(raw, changes):
    # Edit only direct numeric Codex preferences, preserving comments and unrelated bytes.
    text=raw.decode('utf-8')
    block=re.compile(r'(?m)^codex:[ \t]*(?:#[^\n]*)?\r?\n(?:(?:[ \t#][^\n]*)?\r?\n)*')
    groups=list(block.finditer(text))
    check(len(groups)==1,'unavailable')
    section=groups[0].group()
    for key,value in changes.items():
        pattern=r'(?m)^(  '+key+r':[ \t]+)(?:auto|continuous|[0-9]+)(?=[ \t]*(?:#[^\n]*)?\r?$)'
        section,count=re.subn(pattern,lambda m:m[1]+str(value),section)
        check(count==1,'unavailable')
    return (text[:groups[0].start()]+section+text[groups[0].end():]).encode('utf8')


def pdf_settings(engine, folder, change=None):
    path=folder/'example-import.yaml'
    state=folder/'example-import'
    original=safe_bytes(path)
    cfg=engine.load_config(str(path))
    repo=Path(cfg['repo'])
    check(cfg['provider']=='codex' and cfg['delivery']['linear_project_id']==PDF and
          Path(cfg['state_dir'])==state and state.resolve()==state and repo.is_absolute() and
          cfg['loop']['verification']=='feature','unavailable')
    config=repo/'.engine/config.yaml'
    policy=safe_bytes(config)
    maximum=engine.gwstack.load_config(str(repo)).get('swarm',{}).get('max_agents',6)
    check(maximum=='auto' or type(maximum) is int and maximum>0,'unavailable')
    revision=hashlib.sha256(original+b'\0'+policy).hexdigest()
    opts=cfg['codex']
    values=dict(builders=opts['parallel_builders'],run=opts['run_sessions'],daily=opts['daily_sessions'])
    check(all(engine.codex.valid_session_limit(values[k]) for k in ('run','daily')),'unavailable')
    check(values['builders']=='auto' or type(values['builders']) is int and values['builders']>0,'unavailable')
    paused=engine.paused(cfg)
    def occupied():
        return any(agent.get('state') not in ('done','stopped','cancelled','failed')
                   for agent in engine.gwstack.load_status(str(repo)).get('agents',[]))
    busy=not paused or occupied()
    check(safe_bytes(path)==original and safe_bytes(config)==policy,'changed')
    if change is None:
        used=engine.spent_today(cfg)
        route=routing.current_route(engine,cfg)
        controls=None
        if route:
            try:
                for target in routing.resolved(engine,cfg).values():
                    engine.codex.subscription.authorize(cfg,'codex',target)
                controls=True
            except Exception:
                controls=False
        tickets=opts.get('ticket_checks')
        return dict(values,project=PDF,ceiling=maximum,revision=revision,used=used,busy=busy,
                    tickets=len(tickets) if isinstance(tickets,dict) else None,
                    reviews=2 if cfg['delivery'].get('publish_tickets') is True else 1,
                    routing=route,controls=controls)
    check(set(change)-{'routing'}=={'project','revision','builders','run','daily'} and change['project']==PDF)
    check(revision==change['revision'],'changed')
    builders=width(change['builders'],maximum)
    run,daily=change['run'],change['daily']
    # Existing continuous values may be preserved. Do not remove a finite session policy here.
    check(all((type(change[k]) is int and change[k]>0) or values[k]==change[k]=='continuous'
              for k in ('run','daily')))
    check(daily=='continuous' or run=='continuous' or run<=daily,'budget')
    check('initial_sessions' not in opts or type(run) is int and run>=opts['initial_sessions'],'budget')
    check(not busy,'busy')
    changes=dict(parallel_builders=builders,run_sessions=run,daily_sessions=daily)
    updated=update_yaml(original,changes)
    if 'routing' in change:
        updated=routing.routed_yaml(updated,change['routing'])
        changes.update(routing.route_options(change['routing'],linked=False))
    with engine.project_lock(cfg):
        check(engine.paused(cfg) and not occupied(),'busy')
        with tempfile.NamedTemporaryFile(dir=folder,delete=False,suffix='.yaml') as out:
            temp=Path(out.name)
            out.write(updated)
        try:
            candidate=engine.load_config(str(temp))
            check(candidate==dict(cfg,codex=dict(opts,**changes)),'invalid')
            if 'routing' in change:
                check(routing.current_route(engine,candidate)==change['routing'],'routing')
                for target in routing.resolved(engine,candidate).values():
                    try:
                        engine.codex.subscription.authorize(candidate,'codex',target)
                    except Exception:
                        raise ValueError('controls') from None
            check(safe_bytes(path)==original and safe_bytes(config)==policy,'changed')
            os.replace(temp,path)
        finally:
            temp.unlink(missing_ok=True)
    return pdf_settings(engine,folder)


def settings(build, project, change=None):
    if project==NOTES:
        return notes_settings(build,change)
    check(project==PDF,'unavailable')
    # The local PDF runner has its own pinned Python modules. Keep them out of the Arc adapter.
    try:
        proc=subprocess.run([sys.executable,'-I','-B',str(Path(__file__).resolve())],
                            input=json.dumps(change).encode(),capture_output=True,timeout=12,
                            creationflags=BACKGROUND_FLAGS,check=True)
        return json.loads(proc.stdout)
    except (OSError,subprocess.SubprocessError,ValueError):
        return dict(error='unavailable' if change is None else 'unknown')


if __name__=='__main__':
    try:
        sys.path.insert(0,str(HOME/'engines'/ENGINE/'runner'))
        import gwstack_runner
        result=pdf_settings(gwstack_runner,HOME,json.load(sys.stdin))
    except BlockingIOError:
        result=dict(error='busy')
    except Exception as exc:
        reason=str(exc)
        result=dict(error=reason if reason in ('invalid','busy','changed','budget','controls','routing') else 'unavailable')
    print(json.dumps(result))
