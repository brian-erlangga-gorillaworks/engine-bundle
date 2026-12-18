"""Compile a read-only, scoped work package for a selected project. No network, grants or launches."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import uuid
import zipfile

def need(ok, msg="The approved project, checkout or plan changed. Refresh the proposal."):
    if not ok:
        raise ValueError(msg)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def encoded(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(',',':')).encode()

def git(root,*args):
    return subprocess.check_output(['git','--no-optional-locks','-C',str(root),*args],
        timeout=90,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)).decode().strip()

def serialize(value, level=0):
    # Compatible with both PyYAML and the engine's dependency-free YAML subset.
    def scalar(x):
        need(type(x) in (str,int,bool) and not (isinstance(x,str) and ('\n' in x or '"' in x or '\\' in x)))
        return json.dumps(x,ensure_ascii=False)
    rows=[]
    for k,v in value.items():
        need(re.fullmatch(r'[\w.-]+',k))
        start=' '*level+k+':'
        if isinstance(v,dict) and v:
            rows.extend((start,serialize(v,level+2)))
        elif isinstance(v,list):
            rows.append(start+' ['+', '.join(map(scalar,v))+']')
        else:
            rows.append(start+' '+scalar(v))
    return '\n'.join(rows)

def safe_path(name):
    return (not name.startswith('/') and not re.search(r'[:\\\x00-\x1f]',name) and
            not set(name.split('/')).intersection({'','.','..','.git','.env'}))

def build(args):
    root,code,source=map(lambda p:Path(p).resolve(),(args.checkout,args.engine,args.source))
    need(str(uuid.UUID(args.project))==args.project and re.fullmatch(r'[a-zA-Z0-9-]+',args.host))
    need(all(re.fullmatch('[0-9a-f]{40}',s) for s in (args.owner,args.revision)))
    sys.path.insert(0,str(code/'runner'))
    import gwstack_worker as worker
    import gwstack_context as intent
    r=worker.r
    cfg=r.load_config(args.config)
    primary=Path(cfg['repo']).resolve()
    proj=cfg['delivery']
    need(proj['linear_project_id']==args.project and not proj['enabled'] and not proj['autonomous'])
    need(root!=primary and git(root,'rev-parse','HEAD')==args.revision)
    parents=git(root,'rev-list','--parents','-1',args.revision).split()
    base=git(root,'rev-parse','refs/remotes/origin/'+cfg['base_branch'])
    need(args.owner==args.revision or parents==[args.revision,args.owner,base])
    need(git(root,'merge-base',base,args.revision)==base and not git(root,'remote'))
    need(git(root,'rev-parse','HEAD:.engine')==git(primary,'rev-parse',args.owner+':.engine'))
    with r.project_lock(cfg),r.owners.lock(primary,'ship'):
        r.ship.pin(cfg,proj['feature'],args.owner)
        state=r.pause_info(cfg)
        need(state['project_state']!='stopped' and not state.get('hold'))
        approved=r.proof.prepare_portable(cfg)
        claimed=r.owners.load(primary)
        need(r.owners.load(root)==claimed,'Refresh the experiment ownership snapshot.')
        opts=cfg['codex']
        view=r.parallel.queue.decide(str(primary),local_plan=True,preview=True,
             ticket_checks=opts['ticket_checks'],rolling=True)
        need(view.get('action')=='preview' and view.get('candidates'),'No eligible independent tickets.')
        chosen=[row['id'] for row in view['candidates']]
        original=primary/'.engine'
        plan=(original/'plan.md').read_text(encoding='utf-8-sig')
        rows=r.gwstack.plan_tickets(plan,strict=True,include_tracker=True)
        ids={t['id']:t for t in rows}
        tickets=[ids[key]['tracker_id'] for key in chosen]
        need(all(tickets) and len(set(tickets))==len(chosen))
        ctx=intent.load(primary)
        need(ctx and ctx.get('links'),'Reconcile and approve requirement links before setup.')
        requirements={k:ctx['requirements'][k]['text'] for k,v in ctx['links'].items() if set(v['tickets']).intersection(chosen)}
        need(all(any(k in v['tickets'] for v in ctx['links'].values()) for k in chosen),'A candidate lacks approved requirements.')
        src_sha=sha(source.read_bytes())
        with zipfile.ZipFile(source) as z:
            names=z.namelist()
            need(len(set(names))==len(names) and all(safe_path(n) for n in names))
            need(all(not n.startswith('.engine/') or n.startswith('.engine/verify/') for n in names))
            need(not any(n.lower().endswith(('.pdf','.pfx','.pem','.key','.sqlite','.db')) for n in names))
            contents={n:sha(z.read(n)) for n in names}
        checks=r.gwstack.read_yaml(original/'golden/golden.yaml')['checks']
        jobs=[]
        mapping={}
        for k in chosen:
            mapping[k]=[]
            for label in opts['ticket_checks'][k]:
                case=checks[int(label.split('.')[1])-1]
                need(case['accepts_ticket']==k)
                for cmd in ('run','broken_run'):
                    if cmd not in case:
                        continue
                    for arg in r.proof._command(case[cmd],label):
                        if arg.startswith('-') or Path(arg).is_absolute():
                            continue
                        path=root/arg
                        if path.is_file():
                            need(path.resolve()==path and contents.get(arg)==sha(path.read_bytes()),
                                 'The approved source needs an exact test driver or project file.')
                jobs.append({name:case[name] for name in ('kind','check','accepts_ticket','run','broken_run') if name in case})
                mapping[k].append('checks.'+str(len(jobs)))
        status=r.gwstack.load_status(primary)
        need(all(a['state']=='done' for a in status['agents']) and not status.get('tickets'),'Reconcile active local workers first.')
        project=r.gwstack.load_config(str(primary))
        profile={k:project[k] for k in ('version','mode','flow','swarm','branch','limits','strict_paths') if k in project}
        profile['branch']={'base':'codex/portable-baseline','feature':'codex/portable-'+args.revision[:12]}
        profile['linear']={'project':args.project,'team':proj['linear_team']}
        profile['goal']='Review scoped tickets and return the patch to the original checkout for acceptance.'
        summary=dict(project=args.project,host=args.host,repository=proj['repository'],branch=proj['feature'],
            base_branch=cfg['base_branch'],base=base,owner=args.owner,revision=args.revision,source=src_sha,
            tickets=tickets,chosen=chosen,ownership=worker.digest(claimed),host_contract=approved,
            context=ctx['fingerprint'],requirements=requirements,engine=worker.desk.engine_digest())
        pack={}
        def add(name,data):
            need(name not in pack and safe_path(name))
            pack[name]=data if isinstance(data,bytes) else data.encode()
        plan_rows=[]
        for line in plan.splitlines():
            if line.startswith('## Milestone '):
                plan_rows.append(re.match(r'^## Milestone \d+',line)[0])
            elif re.match(r'^\|\s*id\s*\|',line,re.I):
                plan_rows.append(line)
            elif (match:=r.gwstack.TICKET_ROW.match(line)):
                cells=re.split(r'(?<!\\)\|',line)
                if match[1] not in chosen:
                    cells[2]=' Reserved '
                if len(cells)>6:
                    cells[6]=' '
                plan_rows.append('|'.join(cells))
        reduced='\n'.join(plan_rows)+'\n\n## Approved acceptance criteria\n'+''.join(
            '- '+key+' '+value.replace('\n',' ')+'\n' for key,value in requirements.items())
        need(r.gwstack.plan_tickets(reduced,strict=True,include_tracker=True)==rows)
        add('repo/.engine/plan.md',reduced)
        add('repo/.engine/config.yaml',serialize(profile)+'\n')
        add('repo/.engine/departments.yaml',(original/'departments.yaml').read_bytes())
        add('repo/.engine/portable.json',encoded(summary))
        # No approval or mutable run status is packaged.
        golden='checks:\n'+''.join('  - '+serialize(case,4).lstrip()+'\n' for case in jobs)
        need(r.gwstack.load_yaml(golden)['checks']==jobs)
        add('repo/.engine/golden/golden.yaml',golden)
        add('ownership.json',encoded(dict(version=1,claims=claimed)))
        settings=dict(provider='codex',base_branch=profile['branch']['base'],protected_branches=cfg['protected_branches'],
           desk=dict(slot='primary',project=args.project,repository=proj['repository']),
           delivery=dict(enabled=False,autonomous=False,allow=[]),
           loop=dict(verification='feature',max_cycles=cfg['loop']['max_cycles']),
           codex={k:opts[k] for k in ('parallel_builders','run_sessions','daily_sessions','focused_repairs',
                         'review_repairs','rolling_queue','escalate','timeout_seconds') if k in opts})
        settings['codex'].update(portable_build_only=True, ticket_checks=mapping,
           portable_ticket_checks=[x for v in mapping.values() for x in v])
        with tempfile.TemporaryDirectory() as tmp:
            for name,data in pack.items():
                path=Path(tmp)/name
                path.parent.mkdir(exist_ok=True,parents=True)
                path.write_bytes(data)
            preview=dict(settings,repo=str(Path(tmp)/'repo'))
            settings['codex']['portable_contract']=r.proof._portable_contract(preview)
            need(r.gwstack.load_yaml(serialize(settings))==settings)
            git(Path(tmp)/'repo','init','-q')
            r.check_acceptance(preview)
        add('profile.yaml',serialize(settings)+'\n')
        add('source.json',encoded(contents))
        for pattern in ('runner/gwstack*.py','scripts/gwstack*.py','skills/**/*.md','codex/skills/**/*.md',
                        'codex/skills/**/*.py','evals/checks/*','templates/engine/config.yaml','ENGINE.md'):
            for path in code.glob(pattern):
                if path.is_file():
                    need(path.resolve()==path)
                    add('engine/'+path.relative_to(code).as_posix(),path.read_bytes())
        r.ship.pin(cfg,proj['feature'],args.owner)
        need(state==r.pause_info(cfg) and sha(source.read_bytes())==src_sha)
        dest=source.with_name('worker.zip')
        with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as f:
            with zipfile.ZipFile(f,'w') as z:
                for name,data in sorted(pack.items()):
                    z.writestr(zipfile.ZipInfo(name),data,zipfile.ZIP_DEFLATED)
        os.replace(f.name,dest)
        return dict(state='prepared',paused=state['paused'],source=src_sha,digest=sha(dest.read_bytes()),
           count=len(pack),paths=sorted(pack),bytes=dest.stat().st_size,tickets=tickets,contract=approved,
           ownership=summary['ownership'],workerReady=False,reason='Ticket builds only. Final verification stays on this PC.')


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for key in ('config','checkout','source','revision','owner','host','project','engine'):
        p.add_argument('--'+key,required=True)
    try:
        print(json.dumps(build(p.parse_args())))
    except Exception:
        print(json.dumps(dict(state='held',reason='Recheck the approved plan, source files, engine and ownership.')))
        sys.exit(1)