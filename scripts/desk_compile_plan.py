"""Compile a scored /ticket proposal and an issue binding in a disposable clone only."""
from pathlib import Path
import hashlib
import json
import shlex
import subprocess
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runner'))
from desk_plan import build_contract, pin, require_plan


def git(repo,*args):
    return subprocess.check_output(['git','-C',str(repo),'-c','core.autocrlf=false',*args],text=True,
                                   creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)).strip()


def compile_plan(engine, source, score, review, observed, target):
    import gwstack_recut as recut
    from gwstack_recut import gwstack, proof
    start = git(source,'rev-parse','HEAD')
    require_plan(start.startswith(review['revision']) and len(review['revision'])>=8
                 and not git(source,'status','--porcelain') and not target.exists(),'Need clean matched source and a new destination')
    cfg=gwstack.load_config(str(source))
    project,team=cfg['linear']['project'],cfg['linear']['team']
    require_plan(review['projectId']==project and all(x['project']==project for x in observed),
                 'Project mismatch')
    inputs=score['inputs']
    snap=recut.inventory(source,inputs['sources'])
    # Prior planner versions omitted the missing-file count in their digest.
    legacy=recut.ticket.digest([recut.fingerprint(source,snap['sources']),snap['frozen_jobs']])
    require_plan(snap['verification_bound'] and inputs['source_digest'] in (legacy,snap['source_digest']),
                 'Re-derive from current approved inputs')
    scored=recut.compare(source,dict(inputs,source_digest=snap['source_digest']))
    for key in ('draft','proposed_profile','recommendation','proposed_checks','first','final_jobs','alternatives'):
        require_plan(scored[key]==score['proposal'][key], 'Reconcile changed proposal '+key)
    chosen=next(x for x in scored['alternatives'] if x['name']==scored['recommendation'])
    by_key={x['id']:x for x in review['tickets']}
    units={x['id']:x for x in chosen['tickets']}
    rows=gwstack.plan_tickets(scored['draft'],strict=True)
    require_plan(set(units)==set(by_key) and len(by_key)==len(review['tickets']),'Assignment mismatch')
    mapping={k:v['issues'] for k,v in by_key.items()}
    ids={k for group in mapping.values() for k in group}
    tracker={r['id']:r for r in observed}
    require_plan(len(tracker)==len(observed) and ids<=tracker.keys(),'Missing or duplicate tracker rows')
    parents={k:tracker[k]['parent'] for k in sorted(ids) if tracker[k]['parent']}
    require_plan(set(tracker)==ids|set(parents.values()),'Review the exact tracker scope')
    notes=[]
    for row in rows:
        k=row['id']
        displayed,unit=by_key[k],units[k]
        require_plan(sorted(displayed['needs'])==sorted(row['blocked_by'])
                     and sorted(displayed['files'])==sorted(unit['writes']),'Reviewed files or graph changed')
        notes.extend(['### '+k+' · '+displayed['title'],'Linear issues '+', '.join(mapping[k]),
                      'Outcome '+unit['outcome'],displayed['proof'],*displayed['criteria'],
                      'Proof '+', '.join(unit['oracles']),'Defect examples '+', '.join(unit['controls']),''])
    repo=target/'notes'
    target.mkdir(parents=True)
    git(target,'clone','-q','--no-local',str(source),str(repo))
    git(repo,'branch','main','origin/main')
    git(repo,'remote','remove','origin')
    require_plan(git(repo,'rev-parse','HEAD')==start,'Starter moved')
    body=scored['draft'].replace('# Proposed work (requires review)','# Candidate work plan',1)
    (repo/'.engine/plan.md').write_text(body+'\n'+'\n'.join(notes)+'\n',encoding='utf8',newline='\n')
    golden=repo/'.engine/golden/golden.yaml'
    aliases={}
    lines=[]
    additions=scored['proposed_checks']
    doc=gwstack.read_yaml(golden)
    original=golden.read_bytes()
    for name,argv in additions.items():
        if name.endswith('.broken'):
            require_plan(name[:-7] in additions,'Missing positive control')
            continue
        case={'check':name,'kind':'command','run':shlex.join(argv)}
        if name+'.broken' in additions:
            case['broken_run']=shlex.join(additions[name+'.broken'])
        doc['checks'].append(case)
        lines.extend(('  - ' if n==0 else '    ')+k+': '+json.dumps(v) for n,(k,v) in enumerate(case.items()))
        alias='checks.'+str(len(doc['checks']))
        aliases[name]=alias
        aliases[name+'.broken']=alias+'.broken'
    if additions:
        golden.write_bytes(original+b'\n'+('\n'.join(lines)+'\n').encode())
        require_plan(gwstack.read_yaml(golden)==doc,'Check list cannot be safely extended')
    old=recut.job_map(source)
    new=recut.job_map(repo)
    require_plan(all(new.get(k)==v for k,v in old.items()) and
                 set(new)=={aliases.get(k,k) for k in scored['final_jobs']},'Frozen checks changed')
    checks={k:[aliases.get(c,c) for c in values] for k,values in scored['proposed_profile']['ticket_checks'].items()}
    contract=build_contract(project,team,rows,mapping,parents,checks,list(new))
    contract.update(source=start, proposal=pin(score), display=pin(review), expectedFirst=sorted(scored['first']),
                    originalGolden=hashlib.sha256(original).hexdigest(), aliases={k:aliases[k] for k in additions})
    git(repo,'add','--','.engine/plan.md','.engine/golden/golden.yaml')
    git(repo,'-c','user.name=Local plan qualification','-c','user.email=plan@localhost','commit','-qm','Prepare reviewed ticket proposal for offline qualification')
    contract.update(starter=git(repo,'rev-parse','HEAD'),base=git(repo,'rev-parse','main'),
                    branch=git(repo,'branch','--show-current'),engine=engine)
    raw=json.dumps(contract,sort_keys=True,indent=2).encode()
    (target/'contract.json').write_bytes(raw)
    print('Candidate',contract['starter'],'release',hashlib.sha256(raw).hexdigest())
    return contract


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ('planner','source','score','review','observed','target'):
        parser.add_argument('--'+k,type=Path,required=True)
    parser.add_argument('--engine',required=True)
    a=parser.parse_args()
    sys.path.insert(0,str(a.planner/'scripts'))
    compile_plan(a.engine,a.source.resolve(),*(json.loads(f.read_bytes()) for f in (a.score,a.review,a.observed)),a.target)
