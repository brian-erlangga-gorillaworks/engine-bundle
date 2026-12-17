"""Resolve local model settings and export only numeric usage and approved role labels."""
from pathlib import Path
import json
import math
import re
import tempfile
from desk_ship_remote import BALANCED, ROUTE_MODELS, route_options, route_targets, ticket_id, size_hold


def resolved(engine,cfg):
    target=engine.codex.target
    targets={k:target(cfg,k) for k in ('ship','review','sweep')}
    if cfg['codex'].get('escalate',True):
        targets['repair']=target(dict(cfg,_escalated=True),'ship')
    return targets


def current_route(engine,cfg):
    if not hasattr(engine.codex,'target'):
        return None
    try:
        actual=resolved(engine,cfg)
    except Exception:
        return None
    names={v:k for k,v in ROUTE_MODELS.items()}
    route={k:names.get(actual[p]['model']) for k,p in
           [('builder','ship'),('review','review'),('sweep','sweep')]}
    if all(route.values()) and actual==route_targets(route,linked=False):
        return route
    return None


def routed_yaml(raw,route):
    # No browser-supplied YAML, model IDs, command arguments or file names.
    options=route_options(route,linked=False)
    text=raw.decode('utf8')
    block=re.compile(r'(?m)^codex:[ \t]*(?:#[^\n]*)?\r?\n(?:(?:[ \t#][^\n]*)?\r?\n)*')
    groups=list(block.finditer(text))
    if len(groups)!=1:
        raise ValueError('routing')
    section=groups[0].group()
    newline='\r\n' if '\r\n' in section else '\n'
    for key,value in options.items():
        val='true' if value is True else 'false' if value is False else value
        pattern=r'(?m)^(  '+key+r':[ \t]*)(?:[^#\r\n]*?)([ \t]*(?:#[^\r\n]*)?\r?)$'
        section,count=re.subn(pattern,lambda m:m[1]+val+m[2],section)
        if count>1:
            raise ValueError('routing')
        if not count:
            section+='  '+key+': '+val+newline
    return (text[:groups[0].start()]+section+text[groups[0].end():]).encode('utf8')


def metric(value):
    return value if type(value) in (int,float) and 0<=value<=10**15 and math.isfinite(value) else None


def model_fields(target):
    t=target if isinstance(target,dict) else {}
    return dict(model=t.get('model') if t.get('model') in ROUTE_MODELS.values() else '',
                effort=t.get('effort') if t.get('effort') in ('low','medium','high','xhigh') else '')


def project_step(row,repo):
    if not isinstance(row,dict) or not isinstance(row.get('repo'),str):
        return False
    source=Path(row['repo'])
    if source==repo:
        return True
    # The pinned parallel runner logs ticket jobs from disposable clones.
    if not ticket_id(row) or not source.is_relative_to(tempfile.gettempdir()):
        return False
    parts=source.relative_to(tempfile.gettempdir()).parts
    return (len(parts) in (2,3) and bool(re.fullmatch('gwstack-(unit|batch)-[a-z0-9_]+',parts[0]))
            and (len(parts)==2 or parts[1]=='retry') and parts[-1].isdigit())


def local_usage(root,repo):
    """Read the PDF checkout's own bounded history. Never return issue text or raw logs."""
    state=root/'example-import'
    if state.resolve()!=state:
        raise ValueError('unavailable')
    ledger=[]
    path=state/'runs.jsonl'
    if path.exists():
        if path.resolve()!=path or path.stat().st_nlink!=1:raise ValueError('unavailable')
        with path.open('rb') as stream:
            start=max(0,path.stat().st_size-4*1024*1024)
            stream.seek(start)
            if start:stream.readline(4*1024*1024)
            lines=stream.read(4*1024*1024).splitlines()[-100:]
        for line in lines:
            try:
                row=json.loads(line)
            except (ValueError,UnicodeError):
                continue
            if (not project_step(row,repo)
                    or row.get('launched') is not True or row.get('provider')!='codex'
                    or row.get('spell') not in ('ship','sweep','review','ticket','repair')):
                continue
            report=row.get('report') or {}
            if not isinstance(report,dict) or report.get('branch') not in (None,'feature/example-import'):continue
            ledger.append(dict(spell=row['spell'],ticket=ticket_id(row),launched=True,
                verdict=report.get('verdict') if report.get('verdict') in ('changes','clean') else None,
                outcome=report.get('outcome') if report.get('outcome') in ('done','progress','blocked','failed') else None,
                sizeHold=bool(size_hold(report) or row.get('size_hold')),bugs=metric(report.get('open_bugs')),seconds=metric(row.get('seconds')),
                repairReview=row.get('repair_review') is True,repair=bool(row.get('repair_owner')),
                escalated=row.get('escalated') is True,tokens_in=metric(row.get('tokens_in')),
                tokens_out=metric(row.get('tokens_out')),**model_fields(row.get('requested'))))
    agents=[]
    progress=state/'ship.json'
    stamp=None
    escalated=False
    if progress.exists():
        if progress.resolve()!=progress or progress.stat().st_nlink!=1 or progress.stat().st_size>1048576:
            raise ValueError('unavailable')
        p=json.loads(progress.read_bytes())
        stamp=progress.stat().st_mtime
        if (p.get('branch')=='feature/example-import' and p.get('state') in ('ship','review','sweep')
                and not (state/'paused').exists()):
            status=repo/'.engine/status.json'
            if status.resolve()!=status or status.stat().st_size>4194304:
                raise ValueError('unavailable')
            local=json.loads(status.read_bytes().decode('utf-8-sig'))
            if local.get('run',{}).get('state')=='running' and local['run'].get('branch')==p['branch']:
                escalated=p.get('escalated') is True
                for a in p.get('active_agents',[])[:32]:
                    if isinstance(a,dict) and a.get('role') in ('builder','repair','review','sweep'):
                        agents.append(dict(role=a['role'],ticket=ticket_id(a),**model_fields(a)))
    return dict(ledger=ledger,agents=agents,escalated=escalated,stamp=stamp)
