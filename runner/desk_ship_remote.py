"""Fixed Notes operations sent to the selected pilot over authenticated Arc stdin."""
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time


def require(ok, code):
    if not ok:
        raise Hold(code)


class Hold(Exception):
    pass


def read(file, default=None):
    if not file.exists():
        return default
    require(not file.is_symlink(), 'unsafe')
    return json.loads(file.read_text(encoding='utf8'))


ALLOWED = {'server.mjs','test/notes.test.mjs','verify/mutations.cjs'}
BRANCH = 'codex/notes-search'
NOTES_IDS=('DEMO-2074','DEMO-2075','DEMO-2077','DEMO-2078','DEMO-2080','DEMO-2081')


def git(*args, at=None):
    return subprocess.run(['git',*args],cwd=at or repo,env=os.environ,
                          capture_output=True,check=True,timeout=25).stdout


def snapshot():
    """Only the reviewed Notes product surface may enter a manual checkpoint."""
    head=git('rev-parse','HEAD').decode().strip()
    files=set((git('diff','--no-renames','--name-only','-z','HEAD','--',*runner.ship.PRODUCT)+
               git('ls-files','-z','--others','--exclude-standard','--',*runner.ship.PRODUCT)).decode().split('\0'))-{''}
    key=hashlib.sha256(head.encode())
    changes={}
    safe=(files<=ALLOWED and not git('diff','--cached','--name-only') and
          git('branch','--show-current').decode().strip()==BRANCH and not git('remote'))
    for name in sorted(files & ALLOWED):
        f=repo/name
        if f.resolve()!=f or not f.is_file() or f.stat().st_size>160000:
            safe=False
            continue
        buf=f.read_bytes()
        key.update(json.dumps([name,hashlib.sha256(buf).hexdigest(),f.stat().st_mode]).encode())
        changes[name]=buf
    return head,changes,key.hexdigest(),safe,len(files)


def patch(changes):
    out=[]
    for name,buf in changes.items():
        before=git('show','HEAD:'+name) if git('ls-files','--',name) else b''
        delta=''.join(difflib.unified_diff(before.decode().splitlines(True),buf.decode().splitlines(True),
                                           fromfile='a/'+name,tofile='b/'+name))
        require(delta and len(delta)<220000,'unsafe')
        out.append(dict(name=name,diff=delta))
    return out


def size_hold(report):
    match=re.fullmatch(r'Requires the strict review path\. (\d{1,9}) changed lines, over max_auto_lines (\d{1,9})',
                       str(report.get('summary','')))
    if match and report.get('outcome')=='blocked':
        return dict(lines=int(match[1]),limit=int(match[2]))


def failure_reason(reason):
    # Return only known categories. Worker prose may contain private project details.
    text=reason.lower()
    if any(k in text for k in ('rate limit','usage limit','quota exceeded','out of credits')):
        return 'provider-limit'
    unit = r'[a-z0-9_-]{1,48}: (?:[a-z0-9_-]{1,48} needs separate risk review before integration\.|requires the strict review path\. \d+ changed lines, over max_auto_lines \d+)'
    if re.fullmatch(r'held work\. '+unit+r'(?: '+unit+r')*', text.strip()):
        return 'strict-review'
    if re.search(r'\b[a-z0-9_-]{1,48} review held\.',text):
        if 'chromium' in text and ('launch failed' in text or 'could not launch' in text or 'failed to launch' in text):
            return 'review-browser'
        return 'review-held'
    if 'build cycle limit reached' in text:
        return 'cycle-limit'
    if 'sweep limit reached' in text or 'review round limit reached' in text:
        return 'round-limit'
    if 'failed replacement search' in text and 'search titles' in text and 'retry' in text:
        return 'search-focus'
    if text.startswith(('confirm whether','decide whether','owner decision','clarify whether')):
        return 'owner-decision'
    if 'conflicting requirements' in text:
        return 'requirements'
    if any(s in text for s in ('parked','survived the stronger repair','no progress','without a new commit',
                               'stronger repair incomplete','new commit fixing the findings')):
        return 'stalled'
    if 'historical control' in text or 'prevention checks missing' in text:
        return 'prevention-check'
    if 'approval' in text and ('changed' in text or 'expired' in text):
        return 'approval'
    if 'repair paused' in text and 'sessions' in text:
        return 'repair-budget'
    if 'axe-core' in text and any(x in text for x in ('missing','not installed','cannot','could not','available','not found','module_not_found','unable','load')):
        return 'axe-core'
    if 'playwright' in text and any(x in text for x in ('not installed','module_not_found','missing','cannot find module')):
        return 'playwright'
    if 'browser did not start' in text or 'executable doesn' in text:
        return 'chromium'
    for word,code in [('sandbox','sandbox'),('paused','paused'),('budget','limit'),('session cap','limit'),
                      ('timeout','timeout'),('timed out','timeout'),('approval','approval'),
                      ('independent review','review'),('verification failed','checks'),('test failed','checks'),
                      ('uncommitted','dirty')]:
        if word in text:
            return code
    return 'unknown'


def runtime_check():
    # Project lock and Desk's physical machine claim must be held by the caller.
    require(runner.paused(cfg) and not read(pilot/'approved.json',{}).get('active'),'busy')
    require(not any(read(f).get('state')=='started' for f in state.glob('feature-*.json')),'uncertain')
    result=check_runtime(runner,cfg,pilot.parent/'runtime/node_modules',repair=True)
    record=pilot.parent/'runtime-check.json'
    previous=read(record,{})
    if result['repaired']:
        result['lastRepair']=dict(packages=result['repaired'],at=result['checked'])
    elif 'lastRepair' in previous:
        result['lastRepair']=previous['lastRepair']
    runner.atomic_json(record,result)
    return result


def require_runtime():
    result=runtime_check()
    require(result['ok'],'runtime-'+result['code'])
    return result


def cycle_policy(config):
    cycles=config['loop']['max_cycles']
    if cycles=='continuous':
        require(config['provider']=='codex' and config['codex'].get('focused_repairs') is True and
                config['codex']['run_sessions']==config['codex']['daily_sessions']=='continuous'
                and not config['loop'].get('progress_repairs'),'config')
    else:
        require(type(cycles) is int and cycles>0,'config')
    return cycles


def failed_label(progress,head):
    failure=progress.get('failed_check')
    if (not isinstance(failure,dict) or failure.get('head')!=head or failure.get('branch')!=BRANCH
            or type(failure.get('label')) is not str or not re.fullmatch(r'[A-Za-z0-9_.-]{1,220}',failure['label'])):
        return None
    return {k:failure[k] for k in ('label','expected','actual') if k=='label' or type(failure.get(k)) is int}


def activity(progress,approved,head,sessions):
    """Allowlist phase and finding data. Never stream prompts, shell output or credentials."""
    def agents():
        if not approved.get('active') or progress.get('state') in ('stopped','ready'):
            return []
        return [dict(role=x['role'],**({'ticket':ticket_id(x)} if ticket_id(x) else {}),model=str(x.get('model',''))[:50],effort=str(x.get('effort',''))[:12])
                for x in progress.get('active_agents',[]) if isinstance(x,dict)
                and x.get('role') in ('builder','repair','sweep','review')][:16]
    hold=read(state/'sweep-hold.json',{})
    ids=hold.get('findings',{})
    current=hold.get('head')==head and hold.get('branch')==BRANCH
    findings=[dict(id=k,title=str(row.get('title',''))[:190],severity=row.get('severity'))
              for k,row in ids.items() if re.fullmatch('[0-9a-zA-Z_-]{1,48}',k) and isinstance(row,dict)
              and row.get('severity') in ('blocking','polish','minor','major','critical')][:80]
    checks=progress.get('checks','unknown')
    if progress.get('checked_head')!=head:
        checks='unknown'
    if checks=='unknown' and current and sessions and sessions[-1].get('hostPassed'):
        checks='reported'
    # A pause prevents new work but the current CLI can take minutes to exit.
    # Keep outstanding steps separate from live-work and pickup indicators.
    reported=agents()
    pausing=bool(reported) and runner.paused(cfg)
    return dict(agents=[] if pausing else reported,
                finishing=[{k:v for k,v in row.items() if k in ('ticket','role')} for row in reported] if pausing else [],
                cycle=progress.get('cycle',progress.get('builds',0)),
                repair=bool(progress.get('repair')),escalated=bool(progress.get('escalated')),
                checks=checks,failedCheck=failed_label(progress,head),findings=findings,
                findingsCurrent=current,findingsHead=hold.get('head'),
                reviewHeld=read(state/'review-hold.json',{}).get('head')==head)



def sweep_images(folder, budget, pair=False):
    """Read bounded PNGs only under an already matched Notes sweep. Skip unfinished writes."""
    import base64
    import zlib
    root=folder/'evidence'
    if root.resolve()!=root or not root.is_dir():
        return {}
    candidates=[]
    remaining=2400
    for base,dirs,names in os.walk(root,followlinks=False):
        path=Path(base)
        remaining-=len(dirs)+len(names)
        if remaining<0:
            break
        if len(path.relative_to(root).parts)>=5:
            dirs.clear()
        for name in names:
            if not name.lower().endswith('.png'):
                continue
            f=path/name
            try:
                if f.resolve()!=f or not f.is_file():
                    continue
                stat=f.stat()
                if stat.st_nlink==1 and 45<=stat.st_size<=min(budget,512000):
                    candidates.append((stat.st_mtime_ns,f,stat.st_size))
            except OSError:
                continue
    result={}
    for stamp,f,size in sorted(candidates,reverse=True)[:128]:
        if size>budget:
            continue
        try:
            with f.open('rb') as stream:
                header=stream.read(33)
                if not header.startswith(b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR'):
                    continue
                width,height=[int.from_bytes(header[i:i+4],'big') for i in (16,20)]
                if not (120<=width<=4096 and 100<=height<=8192 and width*height<=9000000):
                    continue
                if result and (result['width']<700)==(width<700):
                    continue
                raw=header+stream.read(size-32)
            if (len(raw)!=size or f.stat().st_mtime_ns!=stamp or
                    not raw.endswith(b'\x00\x00\x00\x00IEND\xaeB\x60\x82') or
                    zlib.crc32(header[12:29])!=int.from_bytes(header[29:33],'big')):
                continue
            item=dict(png=base64.b64encode(raw).decode('ascii'),captured=stamp/1e9,
                      imageHash=hashlib.sha256(raw).hexdigest(),width=width,height=height)
            budget-=size
            if result:
                result['alternate']=item
                break
            result=dict(item,captures=len(candidates),lastCapture=item['captured'])
            if not pair:
                break
        except (OSError,ValueError):
            continue
    return result


def earlier_preview(head,sessions,rows):
    """Keep a real ancestor visible after its diff rolls out of the history window."""
    if any(r.get('png') for r in rows):
        return None
    known={r['head'] for r in rows}
    for step in reversed(sessions):
        rev=step.get('head')
        key=step.get('capture')
        if (not step.get('launched') or step.get('spell')!='sweep' or rev in known or
                not re.fullmatch('[0-9a-f]{40}',rev or '') or
                not re.fullmatch(r'\d{4}-\d\d-\d\d-[a-f0-9]{10}',key or '')):
            continue
        folder=repo/'.engine'/'sweep'/key
        meta=folder/'triage.json'
        try:
            if (meta.resolve()!=meta or not meta.is_file() or meta.stat().st_nlink!=1 or
                    meta.stat().st_size>256000 or read(meta).get('head')!=rev):
                continue
            git('merge-base','--is-ancestor',starter,rev)
            git('merge-base','--is-ancestor',rev,head)
            image=sweep_images(folder,640000,True)
            if image:
                return dict(image,head=rev)
        except (OSError,ValueError,AttributeError,subprocess.SubprocessError):
            continue
    return None


def revision_evidence(head,sessions):
    """Read only bounded Notes artifacts. A screenshot is an observation, never a passing verdict."""
    folders=[]
    def regular(path,limit):
        return (path.resolve()==path and path.is_file() and path.stat().st_nlink==1
                and 0<path.stat().st_size<=limit)
    def valid(value):
        return type(value) is str and re.fullmatch('[0-9a-f]{40}',value)
    root=repo/'.engine'/'sweep'
    if not valid(head) or not valid(starter) or head==starter:
        return []
    # Actual first-parent commits, including checkpoints between agent reports.
    git('merge-base','--is-ancestor',starter,head)
    trail=git('rev-list','--first-parent','--max-count=101',starter+'..'+head).decode().splitlines()
    if not trail or trail[0]!=head or not all(valid(rev) for rev in trail):
        return []
    total=int(git('rev-list','--first-parent','--count',starter+'..'+head)) if len(trail)>100 else len(trail)
    revisions=trail[:100][::-1]
    result=[]
    for n,rev in enumerate(revisions):
        previous=revisions[n-1] if n else trail[100] if len(trail)>100 else starter
        if not valid(previous):
            continue
        try:
            git('merge-base','--is-ancestor',previous,rev)
            git('merge-base','--is-ancestor',rev,head)
            changes=[]
            for line in git('diff','--no-ext-diff','--no-textconv','--no-renames','--numstat',previous,rev,'--',*sorted(ALLOWED)).decode().splitlines():
                plus,minus,name=line.split('\t')
                if name in ALLOWED and plus.isdigit() and minus.isdigit():
                    entry=dict(file=name,added=int(plus),removed=int(minus))
                    changes.append(entry)
                    # Only show text patches of the fixed synthetic Notes sources.
                    if n<len(revisions)-24:
                        continue
                    edit=git('diff','--no-ext-diff','--no-textconv','--no-renames','--unified=1',
                             previous,rev,'--',name)
                    if b'GIT binary patch' not in edit and b'Binary files' not in edit:
                        entry.update(patch=edit[:10000].decode('utf-8','replace'),partial=len(edit)>10000)
            app=git('rev-parse',rev+':server.mjs').decode().strip()
            committed=int(git('show','-s','--format=%ct',rev).strip())
            row=dict(head=rev,base=previous,app=app,changes=changes,attempt=total-len(revisions)+n+1,commitCount=total,committed=committed)
            protected=('docs/prd/notes-search.md','.engine/golden/golden.yaml','.engine/verify/baseline.cjs','verify/search.cjs')
            changed=git('diff','--name-only','--no-renames',starter,rev,'--',*protected).decode().splitlines()
            row['protectedChanges']=[name for name in protected if name in changed]
            result.append(row)
            sweep=next((s for s in reversed(sessions) if s.get('spell')=='sweep' and s.get('head')==rev and s.get('launched')),None)
            row['sweepState']='unavailable' if sweep else 'none'
            key=sweep.get('capture') if sweep else None
            def matches(folder):
                meta=folder/'triage.json'
                return (re.fullmatch(r'\d{4}-\d\d-\d\d-[a-f0-9]{10}',folder.name)
                        and regular(meta,256000) and read(meta).get('head')==rev)
            if key and re.fullmatch(r'\d{4}-\d\d-\d\d-[a-f0-9]{10}',key) and matches(root/key):
                folder=root/key
                row['reported']=sweep.get('outcome','done')=='done'
                row['sweepState']='incomplete' if not row['reported'] else 'unavailable'
            elif rev==head and not sweep and root.resolve()==root:
                possible=[p for p in root.glob('20??-??-??-*') if matches(p)]
                if len(possible)!=1:
                    continue
                folder=possible[0]
                row['sweepState']='incomplete'
            else:
                continue
            folders.append((row,folder))
            row['hasEvidenceFolder']=True
            items=folder/'bugs.json'
            if regular(items,512000):
                bugs=read(items)
                if type(bugs) is list and len(bugs)<=80:
                    findings=[dict(title=x['title'][:190],severity=x['severity']) for x in bugs
                              if isinstance(x,dict) and type(x.get('title')) is str and
                              x.get('severity') in ('blocking','polish','minor','major','critical')]
                    if len(findings)==len(bugs):
                        if row.get('reported') and type(sweep.get('bugs')) is int and len(bugs)==sweep['bugs']:
                            row.update(findings=findings,sweepState='final')
                        elif findings:
                            row['observations']=findings
        except (OSError,ValueError,TypeError,AttributeError,subprocess.SubprocessError):
            continue
    budget=420000
    newest=True
    for row,folder in reversed(folders):
        try:
            if budget<5000:break
            images=sweep_images(folder,budget,newest)
            if images:
                row.update(images)
                newest=False
                for frame in (images,images.get('alternate',{})):
                    budget-=len(frame.get('png',''))*3//4
        except (OSError,ValueError):
            continue
    return result


def prevention_evidence(head, revisions):
    """Report only committed rules and validated cause counts. Never execute a project check here."""
    try:
        history=repo/'.engine/sweep/.corrections'
        rules=repo/'tests/gwstack'
        config=repo/'.engine/config.yaml'
        def safe(path):
            return path.resolve()==path and path.is_file() and path.stat().st_nlink==1 and path.stat().st_size<=65536
        if any(folder.resolve()!=folder for folder in (history,rules)) or not safe(config):
            return None
        entries=list(history.glob('*.json'))
        folders=list(rules.iterdir()) if rules.exists() else []
        if len(entries)>1000 or len(folders)>200 or not all(safe(p) for p in entries):
            return None
        for folder in folders:
            if folder.name.startswith(('.', '__')) or not folder.is_dir():
                continue
            if not all(safe(folder/name) for name in ('check.py','rule.json')):
                return None
        def clean():
            return not git('diff','--no-ext-diff','--name-only',head,'--','tests/gwstack','.engine/config.yaml')
        if not clean():
            return None
        seen,controls=runner.correct.inventory(repo)
        first=runner.correct.first_failure(repo)
        pending=runner.correct.pending(seen,controls,first=first)
        def tracked(rev):
            paths=set(git('ls-tree','-r','--name-only',rev,'--','tests/gwstack').decode().splitlines())
            return {name for name in controls if all('tests/gwstack/'+name+'/'+f in paths for f in ('rule.json','check.py'))}
        if tracked(head)!=set(controls) or not clean():
            return None
        current=next((r for r in revisions if r['head']==head),None)
        prior=tracked(current['base']) if current else None
        items=[]
        for name in sorted(set(seen)|set(controls)):
            rule=controls.get(name,{})
            items.append(dict(cause=name,layer=rule.get('layer'),cases=len(rule.get('cases',[])),
                              observed=len(seen.get(name,{})),missing=len(pending.get(name,[])),
                              added=prior is not None and name in controls and name not in prior))
        return dict(head=head,first=first,items=items)
    except Exception:
        # A partial checkout during repair must not take the rest of the status feed down.
        return None


def ticket_id(step):
    key = step.get("ticket")
    return key if isinstance(key, str) and re.fullmatch("[A-Za-z0-9_-]{1,48}", key) else None


def round_evidence(step):
    """Keep per-attempt findings separate from the four-revision screenshot cache."""
    report=step.get('report') or {}
    suggestions=[]
    head=report.get('head')
    if not isinstance(head,str) or not re.fullmatch('[a-f0-9]{40}',head):
        return {}
    if step.get('spell')=='review':
        items=report.get('findings')
    elif step.get('spell')=='sweep':
        key=step.get('sweep_run')
        if not isinstance(key,str) or not re.fullmatch(r'\d{4}-\d\d-\d\d-[a-f0-9]{10}',key):
            return {}
        folder=repo/'.engine'/'sweep'/key
        def bounded(name):
            p=folder/name
            if p.resolve()!=p or not p.is_file() or p.stat().st_nlink!=1:
                return None
            with p.open('rb') as f:
                raw=f.read(256001)
            return json.loads(raw.decode('utf-8-sig')) if len(raw)<=256000 else None
        try:
            meta=bounded('triage.json')
            if not isinstance(meta,dict) or meta.get('head')!=head:
                return {}
            if isinstance(meta.get('items'),list):
                suggestions=[dict(level='blue',title=' '.join(x['title'].split())[:190])
                             for x in meta['items'][:24] if isinstance(x,dict) and x.get('category')=='suggestion'
                             and isinstance(x.get('title'),str) and x['title'].strip()]
            items=bounded('bugs.json')
        except (ValueError,OSError,RecursionError):
            return {}
        count=report.get('open_bugs')
        if count is not None and (type(count)!=int or not isinstance(items,list) or count!=len(items)):
            return {}
    else:
        return {}
    if not isinstance(items,list) or len(items)>100:
        return {}
    result=[]
    for item in items:
        if not isinstance(item,dict) or not isinstance(item.get('title'),str) or not item['title'].strip():
            return {}
        level=item.get('priority',item.get('severity'))
        if level not in ('blocking','polish','red','yellow','blue'):
            return {}
        row=dict(title=' '.join(item['title'].split())[:190],level=level)
        if step.get('spell')=='review' and isinstance(item.get('evidence'),str):
            row['evidence']=' '.join(item['evidence'].split())[:400]
        for field in ('invariant','trigger'):
            if isinstance(item.get(field),str) and re.fullmatch('[a-z][a-z0-9-]{0,63}',item[field]):
                row[field]=item[field]
        result.append(row)
    return dict(roundFindings=result+suggestions)


def reported_rounds(progress,head):
    """Live reports are separate from integrated receipts. Never infer passed checks here."""
    rows=progress.get('ticket_rounds')
    if progress.get('branch')!=BRANCH or progress.get('head')!=head or not isinstance(rows,list):
        return []
    out=[]
    for row in rows[-100:]:
        if not isinstance(row,dict) or row.get('ticket') not in NOTES_IDS or row.get('verdict') not in ('clean','changes','held'):
            continue
        counts=row.get('counts')
        if (not all(isinstance(row.get(k),str) and re.fullmatch('[a-f0-9]{40}',row[k]) for k in ('base','head'))
                or not isinstance(counts,dict) or set(counts)!={'red','yellow','blue'}
                or any(type(n) is not int or n<0 for n in counts.values())):
            continue
        out.append({k:row[k] for k in ('ticket','head','base','verdict','counts')})
    return out


def ticket_receipts(root,head):
    """Only show reviewed commits that have actually landed in this branch."""
    records=[]
    folder=root/'units'
    if folder.resolve()!=folder or not folder.is_dir():
        return records
    for path in sorted(folder.glob('*.json'))[:80]:
        try:
            if (not re.fullmatch('[a-f0-9]{40}',path.stem) or path.resolve()!=path
                    or path.stat().st_nlink!=1 or path.stat().st_size>512000):
                continue
            unit=read(path)
            key=unit.get('ticket')
            landed=unit.get('integrated','')
            if (key not in NOTES_IDS or unit.get('branch')!=BRANCH or unit.get('head')!=path.stem
                    or unit.get('status')!='integrated' or unit.get('repo')!=str(repo.resolve())
                    or unit.get('ref')!='refs/gwstack/reviewed/'+path.stem
                    or not re.fullmatch('[a-f0-9]{40}',landed)
                    or git('rev-parse',unit['ref']).decode().strip()!=path.stem):
                continue
            git('merge-base','--is-ancestor',landed,head)
            rounds=unit['rounds']
            if not rounds or rounds[-1]['head']!=path.stem or rounds[-1]['verdict']!='clean':
                continue
            for row in rounds[-50:]:
                checks=row['checks']
                grades=[f['priority'] for f in row['findings']]
                if (not re.fullmatch('[a-f0-9]{40}',row['head']) or row['verdict'] not in ('clean','changes')
                        or not checks or not (set(checks)==set(PLAN['checks'][key]) if globals().get('PLAN') else all(re.fullmatch(r'test|e2e|checks[.][1-5]',c) for c in checks))
                        or not all(g in ('red','yellow','blue') for g in grades)):
                    continue
                records.append(dict(ticket=key,head=row['head'],integrated=landed if row['head']==path.stem else None,
                                    verdict=row['verdict'],checks=checks,grades={g:grades.count(g) for g in ('red','yellow','blue')}))
        except (ValueError,TypeError,AttributeError,KeyError,OSError,subprocess.SubprocessError):
            continue
    return records


def summary():
    progress=read(state/'ship.json',{})
    head,changes,digest,safe,count=snapshot()
    approved=read(pilot/'approved.json',{})
    history=[]
    for file in sorted(state.glob('feature-*.json'),key=lambda p:p.stat().st_mtime,reverse=True)[:25]:
        row=read(file)
        history.append({**{k:row.get(k) for k in ('run','state','head','proof','sessions')},
                        'at':int(file.stat().st_mtime)})
    sessions=[]
    builder_note=''
    log=state/'runs.jsonl'
    if log.exists():
        lines=log.read_text().splitlines()
        ranges=session_slot_ranges()
        if not ranges and len(history)==1 and approved.get('run')==history[0]['run'] and approved.get('execution',{}).get('head')==starter:
            ranges=[(0,approved['execution']['slot'])]
        for index,line in enumerate(lines[-100:],max(0,len(lines)-100)):
            x=json.loads(line)
            report=x.get('report') or {}
            if (x.get('launched') and x.get('spell')=='ship' and report.get('head')==head
                    and report.get('branch')==BRANCH and type(report.get('summary')) is str):
                # Only the published synthetic Notes report, never conversation history or raw logs.
                note=' '.join(report['summary'].split())
                builder_note='' if re.search(r'(?i)https?://|[/\\]home[/\\]|@|api.?key|password|secret|bearer |sk-|[a-z0-9_-]{48}',note) else note[:900]
            origin=next((slot for start,slot in reversed(ranges) if index>=start),None)
            sessions.append({'slot':origin,**{k:x.get(k) for k in ('at','seconds','launched','spell','tokens_in','tokens_out')},
                             'capture':x.get('sweep_run') if re.fullmatch(r'\d{4}-\d\d-\d\d-[a-f0-9]{10}',str(x.get('sweep_run'))) else None,
                             'outcome':report.get('outcome'),'verdict':report.get('verdict'),
                             'risk':report.get('risk') if report.get('risk') in ('low','risky','unknown') else None,
                             'sizeHold':size_hold(report),
                             'ticket':ticket_id(x),'repairReview':x.get('repair_review') is True,'timedOut':x.get('subtype')=='timeout',**round_evidence(x),
                             'head':report.get('head'),'bugs':report.get('open_bugs'),
                             'escalated':bool(x.get('escalated')),'clean':report.get('sweep_clean'),
                             'model':str((x.get('requested') or {}).get('model',''))[:50] if isinstance(x.get('requested'),dict) else '',
                             'effort':str((x.get('requested') or {}).get('effort',''))[:12] if isinstance(x.get('requested'),dict) else '',
                             'hostPassed':'host passed all' in str(report.get('summary','')).lower()})
    reason=str(progress.get('reason',''))
    category=failure_reason(reason)
    if history and history[0]['state']=='held' and history[0]['run']==approved.get('run'):
        history[0]['reason']=category
    runtime=read(pilot.parent/'runtime-check.json',{})
    # A read-only refresh must never keep showing a green check after package removal.
    try:
        missing=runtime_missing(pilot.parent/'runtime/node_modules')
        if missing and (runtime.get('ok') or not runtime):
            runtime=dict(ok=False,checked=int(time.time()),code=missing[0])
    except (ValueError,OSError):
        runtime=dict(ok=False,checked=int(time.time()),code='version')
    try:
        evidence=revision_evidence(head,sessions)
    except (OSError,ValueError,subprocess.SubprocessError):
        evidence=[]
    if evidence and evidence[-1]['head']==head and progress.get('state')=='sweep' and approved.get('active') and not runner.paused(cfg):
        if not evidence[-1].get('reported'):
            evidence[-1]['sweepState']='running'
    previous_limit=read(pilot/'versions.json',{}).get('transition',{}).get('previousCycleLimit')
    return dict(ticketRounds=reported_rounds(progress,head) if cfg['codex'].get('ticket_checks') else [],
                ticketReviews=ticket_receipts(state,head) if cfg['codex'].get('ticket_checks') else [],
                slot=cfg['desk']['slot'],builderNote=builder_note,revisions=evidence,earlierPreview=earlier_preview(head,sessions,evidence),prevention=prevention_evidence(head,evidence),
                lastCycleLimit=progress.get('cycle_limit',previous_limit) if progress.get('state')=='stopped' else None,
                guidanceVersion=getattr(worker,'OWNER_GUIDANCE_VERSION',0),
                head=head,engine=engine_id,starter=starter,files=sorted(changes),dirty=count,eligible=safe,
                digest=digest,phase=progress.get('state','not-started'),updated=progress.get('updated_at'),
                reason=category,runtime=runtime,activity=activity(progress,approved,head,sessions),
                builds=progress.get('builds',0),cycleLimit=cycle_policy(cfg),sweeps=progress.get('sweeps',0),
                reviews=progress.get('reviews',0),paused=runner.paused(cfg),history=history,
                active=approved.get('run') if approved.get('active') else None,ledger=sessions,
                used=int(runner.spent_today(cfg)),limit=cfg['codex']['daily_sessions'],
                cap=cfg['codex']['run_sessions'],checked=int(time.time()))


def candidate_ui(copy,prefix):
    # This tests the candidate itself, separately from the runtime fixture and the seven jobs.
    script=r"""
    const {execFile}=require('node:child_process');
    import('./server.mjs').then(({server})=>{
      server.listen(0,'127.0.0.1',()=>{
        execFile(process.execPath,[process.argv[1],'http://127.0.0.1:'+server.address().port,
                 '--widths','390,1440'],{timeout:45000},(err,out)=>{
          server.close();
          console.log(out.trim());
          process.exitCode=err?Number(err.code)||3:0;
        });
      });
    });
    """
    try:
        tool=Path(cfg['engine'])/'templates/engine/verify/ui-check.mjs'
        result=subprocess.run([*prefix,'node','-e',script,str(tool)],cwd=copy,env=runner.proof.environment(),
                              timeout=55,stdin=subprocess.DEVNULL,capture_output=True,text=True)
        rows=[json.loads(line) for line in result.stdout.splitlines() if line.startswith('{')]
        final=rows[-1]
        if (result.returncode in (0,1) and final['targets']==1 and final['widths']==[390,1440]
                and [r['width'] for r in rows[:-1]]==[390,1440]):
            rules=sorted({item['rule'] for row in rows[:-1] for item in row['red']
                          if re.fullmatch('[0-9a-zA-Z_-]{1,72}',item['rule'])})
            return dict(ok=result.returncode==0 and final['ok'] is True and final['red']==0,
                        red=int(final['red']),amber=int(final['amber']),rules=rules[:10])
    except (KeyError,ValueError,TypeError,IndexError,OSError,subprocess.SubprocessError):
        pass
    return dict(ok=False,error='ui-verifier')


def run_checks(head,changes):
    # Execute the reviewed contract in an isolated copy, never the live worker index.
    with tempfile.TemporaryDirectory(dir=pilot.parent) as tmp:
        copy=Path(tmp)/'candidate'
        git('clone','--quiet','--no-local','--single-branch','--branch',BRANCH,str(repo),str(copy))
        require(git('rev-parse','HEAD',at=copy).decode().strip()==head,'changed')
        git('remote','remove','origin',at=copy)
        for name,buf in changes.items():
            require((copy/name).resolve()==copy/name,'unsafe')
            (copy/name).write_bytes(buf)
        local=dict(cfg,repo=str(copy))
        jobs,_,_=runner.proof.plan(str(copy))
        require(matches_jobs(jobs),'contract')
        prefix=runner.codex.verification_prefix(local)
        results=[]
        for label,argv,expected in jobs:
            started=time.monotonic()
            ok=False
            try:
                code,_=runner.proof._job(argv,str(copy),runner.proof.environment(),55,label,prefix)
                ok=code==expected
            except (runner.ship.Stop,subprocess.SubprocessError,OSError):
                pass
            results.append(dict(name=label,ok=ok,seconds=round(time.monotonic()-started,2)))
        return results,candidate_ui(copy,prefix)


def review_policy(changes):
    review=runner.codex.gwstack_review
    rules=review.review_config(str(repo))
    numstat=git('diff','--numstat','--no-renames','HEAD','--',*changes).decode()
    project_config=runner.gwstack.load_config(str(repo))
    lines=runner.gwstack.counted_lines(numstat,project_config)[0]
    for path,buf in changes.items():
        if not git('ls-files','--',path) and runner.gwstack.counts_for_size(path,project_config):
            lines+=len(buf.splitlines())
    limit=int(rules.get('max_auto_lines',600))
    reasons=review.risk_reasons(list(changes),lines,rules,eval_watch=review.eval_watch_globs(str(repo)))
    # Only the size gate allows an explicit human checkpoint. No path or eval exceptions.
    size=f'{lines} changed lines, over max_auto_lines {limit}'
    return dict(lines=lines,limit=limit,manual=lines>limit,blocked=any(r!=size for r in reasons))


def exercise(op,packet):
    head,changes,digest,safe,count=snapshot()
    require(safe and count and count==len(changes),'unsafe')
    require(runner.paused(cfg) and not read(pilot/'approved.json',{}).get('active'),'busy')
    require(packet.get('digest')==digest,'changed')
    if op=='diff':
        return dict(files=patch(changes),digest=digest,policy=review_policy(changes))
    if op=='test':
        require_runtime()
        checks,ui=run_checks(head,changes)
        require(snapshot()==(head,changes,digest,safe,count),'changed')
        return dict(checks=checks,digest=digest,ui=ui)
    require(op=='checkpoint','invalid')
    # This is a developer-approved local recovery commit, never a synthetic builder result.
    policy=review_policy(changes)
    require(not policy['blocked'],'strict')
    require(packet.get('confirm')==('human-size-review' if policy['manual'] else 'reviewed-checkpoint'),'approval')
    # Build the tree with a temporary index. Compare-and-swap HEAD only after verifying the bytes.
    with tempfile.TemporaryDirectory(dir=state) as temp:
        def index(*args):
            return subprocess.run(['git',*args],cwd=repo,env=dict(os.environ,GIT_INDEX_FILE=temp+'/index'),
                                  capture_output=True,check=True,timeout=20).stdout.decode().strip()
        index('read-tree',head)
        index('add','--',*changes)
        for name,buf in changes.items():
            require(index('rev-parse',':'+name)==git('hash-object','--no-filters',name).decode().strip()
                    and (repo/name).read_bytes()==buf,'changed')
        tree=index('write-tree')
        require(snapshot()==(head,changes,digest,safe,count),'changed')
        new=index('commit-tree',tree,'-p',head,'-m','Notes recovery checkpoint after developer review')
        git('update-ref','refs/heads/'+BRANCH,new,head)
        git('restore','--staged','--source='+new,'--',*changes)
        runner.ship.pin(cfg,BRANCH,new)
        return dict(checkpoint=new,previous=head,policy=policy)


def profile_directory():
    # The replaceable checkout is not the owner of a machine profile.
    # Retain the legacy directory when present and never guess between two.
    machine=pilot.parent/'profile-controls'
    legacy=pilot/'profile-controls'
    require(machine.resolve()==machine and legacy.resolve()==legacy,'controls')
    require(not (machine.exists() and legacy.exists()),'controls')
    return legacy if legacy.exists() else machine


def account_home(slot):
    require(type(slot) is str and re.fullmatch('primary|[0-9a-f]{32}',slot),'assignment')
    path=pilot.parent.parent/'notes-tools'/('codex-home' if slot=='primary' else 'codex-'+slot)
    require(path.resolve()==path,'config')
    return path


# Shared by the local controls and the isolated Arc request. Only supported CLI targets.
ROUTE_MODELS={'sol':'gpt-6.2-sol','astra':'gpt-6.3-astra'}
BALANCED={'builder':'sol','review':'astra','sweep':'astra'}


def route_targets(route,*,linked=True):
    if (type(route) is not dict or route.keys()!=BALANCED.keys()
            or not all(type(v) is str and v in ROUTE_MODELS for v in route.values())
            or linked and route['sweep']!=route['review']):
        raise ValueError('routing')
    result={phase:dict(model=ROUTE_MODELS[route[key]],effort='high')
            for phase,key in [('ship','builder'),('review','review'),('sweep','sweep')]}
    if route['builder']=='sol':
        result['repair']=dict(model=ROUTE_MODELS['astra'],effort='high')
    return result


def route_options(route,*,linked=True):
    targets=route_targets(route,linked=linked)
    values={'escalate':'repair' in targets}
    for phase,prefix in [('ship',''),('review','reviewer_'),('sweep','sweep_'),('repair','escalation_')]:
        if linked and phase=='sweep':
            continue
        for key,value in targets.get(phase,targets['ship']).items():
            values[prefix+key]=value
    return values


def with_routing(current,packet):
    if 'routing' not in packet:
        return current
    require(bool(globals().get('PLAN')),'config')
    try:
        options=route_options(packet['routing'])
    except ValueError:
        raise Hold('config') from None
    updated=dict(current,codex=dict(current['codex'],**options))
    return current if current==updated else updated


def valid_builder_limit(value,plan):
    return value=='auto' or type(value) is int and 1<=value<=len(plan['checks'])


def with_builder_limit(current,packet):
    if not globals().get('PLAN'):
        require('builders' not in packet,'config')
        return current
    limit=packet['builders'] if 'builders' in packet else current['codex']['parallel_builders']
    require(valid_builder_limit(limit,PLAN),'config')
    if current['codex']['parallel_builders']==limit:
        return current
    return dict(current,codex=dict(current['codex'],parallel_builders=limit))


def transfer_config(source,slot,old,progress):
    # Compute a new grant in memory. Never change the running account or move login state.
    if slot==source['desk']['slot']:
        return source
    require(old and old.get('active') is False and progress.get('state')=='stopped','hold')
    require(failure_reason(str(progress.get('reason','')))!='provider-limit','provider-limit')
    home=account_home(slot)
    require(home.is_dir(),'login')
    os.environ['CODEX_HOME']=str(home)
    return dict(source,desk=dict(source['desk'],slot=slot))


def setup(settings):
    global pilot,state,repo,cfg,runner,worker,engine_id,starter,cli,project,ALLOWED
    host,folder,engine_id,starter,base,fingerprint,project=settings
    require(socket.gethostname()==host,'host')
    root=Path.home()/'.local/share/runner-desk'
    stage=root/folder
    pilot=stage/'pilot'
    repo=pilot/'notes'
    state=pilot/'state'
    tools=root/'notes-tools'
    cli=tools/'node_modules/.bin/codex'
    os.umask(0o077)
    os.environ.clear()
    os.environ.update(HOME=str(Path.home()),PATH='/usr/local/bin:/usr/bin:/bin',LANG='C.UTF-8',
        CODEX_HOME=str(tools/'codex-home'),NODE_PATH=str(stage/'runtime/node_modules'),
        PLAYWRIGHT_BROWSERS_PATH=str(stage/'browsers'))
    versions=read(pilot/'versions.json')
    require((versions['engine'],versions['starter'],versions['base'])==(engine_id,starter,base),'engine')
    sys.path.insert(0,str(pilot/'engine/runner'))
    import gwstack_worker as worker
    runner=worker.r
    require(worker.desk.engine_digest()==fingerprint,'engine')
    cfg=runner.load_config(str(pilot/'runner.yaml'))
    if globals().get('PLAN'):
        global NOTES_IDS
        NOTES_IDS=tuple(PLAN['tasks'])
        require(starter==PLAN['starter'] and project==PLAN['project'] and engine_id==PLAN['engine']
                and folder==cfg['loop']['campaign'] and cfg['loop']['verification']=='feature'
                and valid_builder_limit(cfg['codex']['parallel_builders'],PLAN) and cfg['verification_lanes']['workers']=='auto'
                and cfg['codex']['ticket_checks']==PLAN['checks'] and cfg['verification_lanes']['jobs']==PLAN['jobs']
                and not cfg['delivery']['enabled'] and not cfg['delivery']['autonomous'],'config')
        ALLOWED=set(PLAN['files'])
    elif folder=='notes-feature-v2-auto':
        require(starter=='e34b3ca5aa5d02c57ba9e6c6f3d9e46fdc58925e' and cfg['loop']['campaign']=='notes-v2'
                and cfg['loop']['verification']=='feature' and cfg['codex']['parallel_builders']=='auto' and cfg['verification_lanes']['workers']=='auto'
                and set(cfg['codex']['ticket_checks'])==set(NOTES_IDS)
                and not cfg['delivery']['enabled'] and not cfg['delivery']['autonomous'],'config')
        ALLOWED={'server.mjs','test/notes.test.mjs','test/search-smoke.test.cjs','test/mutations.test.cjs','test/recovery.test.cjs'}
    slot=cfg['desk']['slot']
    os.environ['CODEX_HOME']=str(account_home(slot))
    require(Path(cfg['repo'])==repo and Path(cfg['engine'])==pilot/'engine' and
            Path(cfg['state_dir'])==state and Path(cfg['codex']['cli'])==cli and
            cfg['provider']=='codex' and cfg['desk']==dict(repository='pilot/notes-search',project=project,slot=slot),
            'config')


def control(op,packet):
    # Pause is cooperative. Stop also revokes the specific approval before a further phase.
    import fcntl
    with (state/'desk-control.lock').open('a+b') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        path=pilot/'approved.json'
        grant=read(path,{})
        require(grant.get('run')==packet['run'],'changed')
        if op=='finish':
            # A stop may already have revoked this exact grant. Check before any write.
            require(type(grant.get('active')) is bool and
                    worker.digest(dict(grant,active=True))==packet.get('grant'),'changed')
        paused=state/'paused'
        paused.touch(mode=0o600)
        if op!='pause' and grant.get('active'):
            runner.atomic_json(path,dict(grant,active=False))
        if op=='finish':
            saved=read(path,{})
            require(saved.get('active') is False and worker.digest(dict(saved,active=True))==packet['grant']
                    and paused.is_file() and not paused.is_symlink(),'uncertain')
            return dict(control=op,run=grant['run'],grant=packet['grant'],paused=True,revoked=True)
    return dict(control=op)


def checkpoint_fence(packet,prior):
    """Idempotently fence a request lost before activation or after rollback."""
    run,key,ck=packet['run'],packet['grant'],packet['checkpoint']
    require(re.fullmatch('[a-f0-9]{64}',key) and prior and prior['run']==ck['run']!=run
            and prior['active'] is False and prior['execution']['project']==project
            and cfg['desk']['slot']==prior['execution']['slot'] and runner.paused(cfg),'uncertain')
    head,_,_,safe,count=snapshot()
    require(safe and not count and head==ck['head'] and not (state/('feature-'+run+'.json')).exists()
            and not (state/('stop-'+run+'.json')).exists(),'uncertain')
    check_continuation(prior,read(state/'ship.json'),head,ck)
    folder=state/'desk-history'/run
    require(folder.resolve()==folder,'unsafe')
    record=dict(run=run,grant=key,state='never-started',checkpoint=ck['grant'])
    marker=folder/'cancelled.json'
    if folder.exists():
        require(read(marker)==record,'uncertain')
    else:
        folder.mkdir(mode=0o700,parents=True,exist_ok=False)
        runner.atomic_json(marker,record)
    require(read(marker)==record and read(pilot/'approved.json')==prior,'uncertain')
    return dict(control='finish',run=run,grant=key,paused=True,revoked=True,
                receipt=dict(state='never-started'),restored=prior['execution']['slot'])


def restore_checkpoint(packet,grant):
    """Rewind only an unconsumed profile change. Never reactivate an approval."""
    run,key,ck=packet['run'],packet['grant'],packet['checkpoint']
    folder=state/'desk-history'/run
    require(folder.resolve()==folder and grant['run']==run and grant['continuation']==ck
            and worker.digest(dict(grant,active=True))==key and runner.paused(cfg)
            and not (state/('feature-'+run+'.json')).exists()
            and not (state/('stop-'+run+'.json')).exists(),'uncertain')
    prior=read(folder/'previous.json')
    current=read(pilot/'approved.json')
    progress=read(state/'ship.json')
    head,_,_,safe,count=snapshot()
    require(current==dict(grant,active=False) and prior['active'] is False
            and prior['run']==ck['run'] and prior['run']!=run and safe and not count
            and grant['execution']['head']==head==ck['head']
            and progress==read(folder/'progress.json'),'uncertain')
    check_continuation(prior,progress,head,ck)
    origin=read(folder/'session-origin.json')
    ledger=state/'runs.jsonl'
    size=len(ledger.read_text().splitlines()) if ledger.exists() else 0
    require(origin==dict(run=run,slot=cfg['desk']['slot'],offset=size),'uncertain')
    before=prior['execution']['slot']
    desired=dict(cfg,desk=dict(cfg['desk'],slot=before))
    # No engine, routing, scope, policy, or other config change is reversible here.
    require(prior['execution']['config']==worker.digest(desired)
            and grant['execution']['config']==worker.digest(cfg),'changed')
    path=repo/'.engine/status.json'
    status=read(folder/'status.json')
    now=read(path)
    require(now==dict(status,run=dict(status['run'],state='running',stop_reason='')),'changed')
    changes=[]
    if before!=cfg['desk']['slot']:
        config=pilot/'runner.yaml'
        require(config.resolve()==config and config.stat().st_nlink==1 and runner.load_config(str(config))==cfg,'changed')
        installed=runner.gwstack.read_yaml(str(config))
        changes.append((config,installed,dict(installed,desk=desired['desk'])))
        # Select only the pre-existing dedicated subscription policy for the original profile.
        # No credentials are copied or modified.
        directory=profile_directory()
        active=runner.codex.subscription.location('codex')
        require(directory.resolve()==directory and active.resolve()==active and active.stat().st_nlink==1
                and active.stat().st_uid==directory.stat().st_uid==os.getuid()
                and not directory.stat().st_mode&0o077,'controls')
        chosen=read(active)
        account_home(before)
        cached=read(directory/(before+'.json'))
        for item,slot in [(chosen,cfg['desk']['slot']),(cached,before)]:
            require(item and item['profile']==str(account_home(slot)) and item['host']==socket.gethostname()
                    and item['provider']=='codex','controls')
        require(chosen==read(directory/(cfg['desk']['slot']+'.json')),'controls')
        changes.append((active,chosen,cached))
    changes.append((path,now,status))
    changes.append((pilot/'approved.json',current,prior))
    record=dict(run=run,grant=key,state='never-started',checkpoint=ck['grant'])
    runner.atomic_json(folder/'cancelled.json',record)
    written=[]
    try:
        for file,was,to in changes:
            runner.atomic_json(file,to)
            written.append((file,was))
            require(read(file)==to,'uncertain')
        require(runner.load_config(str(pilot/'runner.yaml'))==desired and runner.paused(cfg),'changed')
    except Exception:
        for file,was in reversed(written):
            runner.atomic_json(file,was)
        raise
    return before


def fence_unreceived(packet,prior):
    """No approval was installed. Reserve its unique archive name against delayed activation."""
    run=packet['run']
    key=packet['grant']
    require(re.fullmatch('[0-9a-f]{32}',run) and re.fullmatch('[0-9a-f]{64}',key),'uncertain')
    require(globals().get('PLAN') and (state/'paused').is_file() and not (state/'paused').is_symlink()
            and not (state/'ship.json').exists() and not any(state.glob('feature-*.json')),'uncertain')
    require(not prior or (prior.get('active') is False and prior.get('run')!=run
            and prior.get('execution',{}).get('host')==socket.gethostname()
            and prior['execution'].get('head')==starter and prior['execution'].get('project')==project),'uncertain')
    head,_,_,safe,count=snapshot()
    require(head==starter and safe and not count and git('branch','--show-current').decode().strip()==BRANCH,'changed')
    directory=state/'desk-history'/run
    require(directory.resolve()==directory,'unsafe')
    cancelled=directory/'cancelled.json'
    marker={'run':run,'grant':key,'state':'never-started'}
    if directory.exists():
        require(read(cancelled)==marker and set(directory.iterdir())=={cancelled},'uncertain')
    else:
        # activate always takes this same project lock and requires mkdir(exist_ok=False).
        directory.mkdir(mode=0o700,parents=True,exist_ok=False)
        runner.atomic_json(cancelled,marker)
    require(read(cancelled)==marker and read(pilot/'approved.json',{})==prior,'uncertain')
    return dict(control='finish',run=run,grant=key,paused=True,revoked=True,
                receipt={'state':'never-started'},fenced=True)


def operator(op,packet):
    global cfg
    if op=='detach-paused':
        # request() holds the same exclusive project lock as the worker. A
        # stale started marker must never be turned into a completed receipt.
        run=packet['run']
        require(re.fullmatch('[0-9a-f]{32}',run) and starter==packet['head'],'changed')
        path=pilot/'approved.json'
        grant=read(path,{})
        marker=read(state/('feature-'+run+'.json'),{})
        require(not any(f.name!='feature-'+run+'.json' and read(f).get('state')=='started'
                        for f in state.glob('feature-*.json')),'uncertain')
        progress=read(state/'ship.json',{})
        spec=grant.get('execution',{})
        require(grant.get('run')==run and type(grant.get('active')) is bool
                and spec.get('head')==starter and spec.get('project')==project
                and worker.digest(dict(grant,active=True))==packet['grant']
                and marker==dict(run=run,grant=packet['grant'],state='started'),'uncertain')
        risk = packet.get('risk_hold') is True
        retired = packet.get('integrated_head')
        require(not risk or grant['active'] is False,'uncertain')
        if retired is not None:
            stop=read(state/('stop-'+run+'.json'),{})
            require(not risk and grant['active'] is False and re.fullmatch('[0-9a-f]{40}',retired)
                    and retired!=starter and stop.get('run')==run and stop.get('grant')==packet['grant']
                    and stop.get('state')=='stopped' and stop.get('tracker')=='unconfirmed'
                    and progress.get('reason')=='Cannot validate run state (ValueError).'
                    and any(t.get('integrated')==retired and t.get('verdict')=='clean'
                            for t in ticket_receipts(state,retired)),'uncertain')
            git('merge-base','--is-ancestor',starter,retired)
        require((state/'paused').is_file() and progress.get('state')=='stopped'
                and (retired is not None or failure_reason(str(progress.get('reason','')))==('strict-review' if risk else 'paused'))
                and progress.get('head')==starter and progress.get('active_agents')==[],'busy')
        head,changes,digest,safe,count=snapshot()
        require(head==(retired or starter) and safe and not count and digest==packet['digest'],'changed')
        control('finish',packet)
        require(read(path)==dict(grant,active=False) and (state/'paused').is_file(),'uncertain')
        return dict(run=run,grant=packet['grant'],head=head,revoked=True,receipt='missing')
    if op=='reconcile':
        run=packet['run']
        require(re.fullmatch('[0-9a-f]{32}',run),'invalid')
        grant=read(pilot/'approved.json',{})
        if grant.get('run')!=run:
            if globals().get('PLAN') and packet.get('checkpoint'):
                return checkpoint_fence(packet,grant)
            return fence_unreceived(packet,grant)
        marker=read(state/('feature-'+run+'.json'))
        # Under the project lock, revocation also fences a delayed worker before its first step.
        ack=control('finish',packet)
        if marker is None:
            if globals().get('PLAN') and packet.get('checkpoint'):
                return dict(ack,receipt=dict(state='never-started'),restored=restore_checkpoint(packet,grant))
            return dict(ack,receipt=dict(state='never-started'))
        require(marker['run']==run and marker['state'] in ('held','qa-ready'),'uncertain')
        return dict(ack,receipt=marker)
    if op=='finish':
        ack=control(op,packet)
        # Already fenced under the project lock. Include the current snapshot
        # so the browser never has to wait for another SSH login on pause.
        if globals().get('PLAN'):
            try:
                ack['snapshot']=summary()
            except Exception:
                pass  # The operator falls back to a separate fresh status call.
        return ack
    require(op in ('plan','activate'),'invalid')
    old=read(pilot/'approved.json',{})
    require(not old.get('active'),'busy')
    require(not any(read(f).get('state')=='started' for f in state.glob('feature-*.json')),'uncertain')
    head,changes,digest,safe,count=snapshot()
    require(safe and not count,'dirty')
    require(packet.get('digest')==digest,'changed')
    require(runner.paused(cfg),'hold')
    status=repo/'.engine/status.json'
    original=read(status)
    require(original['run']['state'] in ('running','paused'),'hold')
    require(not original.get('agents') and not cfg['linear'].get('team'),'hold')
    require(not read(state/'ship.json',{}).get('state')=='ready','complete')
    spec=worker.describe(cfg)
    require(spec['branch']==BRANCH and spec['head']==head,'config')
    mode=spec['session_limit']
    require((type(mode) is int and mode>0 and mode==cfg['codex']['run_sessions']) or
            (mode=='continuous' and cfg['codex']['daily_sessions']==cfg['codex']['run_sessions']==mode
             and 'initial_sessions' not in cfg['codex']),'config')
    git('merge-base','--is-ancestor',starter,head)
    if globals().get('PLAN'):
        require(spec['targets']['ship'] in [dict(model=m,effort='high') for m in ROUTE_MODELS.values()],'config')
    else:
        require(spec['targets']['ship']=={'model':'gpt-6.2-sol','effort':'high'},'config')
    if old:
        previous=old['execution']
        if previous['engine']!=spec['engine']:
            # The old inactive grant is preserved for evidence. An upgrade never renews it.
            transition=read(pilot/'versions.json').get('transition',{})
            require(old['active'] is False and transition.get('grant')==worker.digest(old)
                    and transition.get('head')==head and transition.get('engine')==spec['engine']
                    and transition.get('config')==spec['config'],'changed')
            previous=dict(previous,engine=transition['engine'],config=transition['config'])
        require(all(spec[k]==previous[k] for k in
                    ('base','config','scope','engine','profile','targets','project','repository','slot')),'changed')
    source=cfg
    progress=read(state/'ship.json',{})
    resume=packet.get('continuation')
    if resume:
        pending_tasks=check_continuation(old,progress,head,resume)
    cfg=transfer_config(source,packet.get('slot',source['desk']['slot']),old,progress)
    switching=source is not cfg
    if switching:
        updated=worker.describe(cfg)
        require(all(updated[k]==v for k,v in spec.items() if k not in ('config','profile','slot'))
                and updated['profile']!=spec['profile'] and updated['slot']==cfg['desk']['slot'],'changed')
        spec=updated
    planned=with_routing(with_builder_limit(cfg,packet),packet)
    if planned is not cfg:
        updated=worker.describe(planned)
        expected=route_targets(packet['routing']) if 'routing' in packet else spec['targets']
        require(updated['config']!=spec['config'] and updated==dict(spec,config=updated['config'],targets=expected),'changed')
        cfg,spec=planned,updated
    if 'routing' in packet:
        require(spec['targets']==route_targets(packet['routing']),'config')
    config_change=source is not cfg
    require(matches_jobs(verification_inputs(runner,cfg)),'contract')
    # The pinned Codex check_config already starts the CLI for login status
    # and probes the sandbox. Repeat login only to classify a failed preflight.
    require((repo/'.git').exists(),'config')
    errors=runner.check_config(cfg)
    if errors:
        try:
            runner.codex.require_chatgpt(str(cli),str(repo),runner.codex.environment(cfg,'check'))
        except Exception:
            raise Hold('login')
    try:
        for target in spec['targets'].values():
            runner.codex.subscription.authorize(cfg,'codex',target)
    except Exception:
        raise Hold('controls')
    require(not errors,'preflight')
    remaining=min(runner.budget_left(cfg),runner.allowance(cfg,'run'))
    require(remaining>=3,'budget')
    available='continuous' if mode=='continuous' else remaining
    pending=read(state/'sweep-hold.json')
    if pending and pending.get('head')==head:
        require(runner.findings.instruction(pending,str(repo),BRANCH,head),'changed')
    runtime=require_runtime()
    intent=worker.digest([spec,original,old,available,read(state/'ship.json',{})])
    if op=='plan':
        return dict(execution=spec,intent=intent,available=available,cycleLimit=cycle_policy(cfg),builders=cfg['codex']['parallel_builders'],
                    runtime=runtime,guidanceVersion=getattr(worker,'OWNER_GUIDANCE_VERSION',0))
    grant=packet['grant']
    require(not switching or bool(grant.get('owner_guidance')),'guidance-unsupported')
    require('owner_guidance' not in grant or getattr(worker,'OWNER_GUIDANCE_VERSION',0)==1,'guidance-unsupported')
    fresh=bool(globals().get('PLAN')) or pilot.parent.name=='notes-feature-v2-auto'
    require(fresh==('linear_progress' in grant),'linear-approval')
    if globals().get('PLAN'):
        policy=grant['linear_progress']
        require(policy.get('approved') is True and policy.get('approval')==grant['approval']
                and (spec['head']==PLAN['starter'] or resume),'linear-approval')
        require(grant.get('continuation')==resume,'linear-approval')
        if resume:
            full=grant['reviewed_plan']
            verify_graph(PLAN,full)
            require(policy['plan']==dict(full,tasks=pending_tasks),'linear-approval')
        else:
            verify_graph(PLAN,policy['plan'])
    elif fresh:
        policy=grant['linear_progress']
        require(policy.get('approved') is True and policy.get('approval')==grant['approval']
                and policy['plan']['tasks']=={k:[k] for k in NOTES_IDS}
                and policy['plan']['project']==project and policy['plan']['team']=='DEMO'
                and policy['plan']['parents']==['DEMO-2073','DEMO-2076','DEMO-2079'],'linear-approval')
    worker.validate(grant,time.time())
    require(grant['execution']==spec and intent==packet['intent'],'changed')
    require(not (state/('feature-'+grant['run']+'.json')).exists(),'uncertain')
    # Preserve the previous decision and held status. Only this reviewed run can be activated.
    archive=state/'desk-history'/grant['run']
    archive.mkdir(parents=True,exist_ok=False)
    runner.atomic_json(archive/'status.json',original)
    if globals().get('PLAN'):
        ledger=state/'runs.jsonl'
        offset=len(ledger.read_text().splitlines()) if ledger.exists() else 0
        if old and resume and not session_slot_ranges():
            require(old['execution']['head']==starter and len(list(state.glob('feature-*.json')))==1,'changed')
            prior_dir=state/'desk-history'/old['run']
            require(prior_dir.is_dir() and prior_dir.resolve()==prior_dir,'changed')
            runner.atomic_json(prior_dir/'session-origin.json',dict(run=old['run'],slot=old['execution']['slot'],offset=0))
        runner.atomic_json(archive/'session-origin.json',dict(run=grant['run'],slot=spec['slot'],offset=offset))
    runner.atomic_json(archive/'previous.json',old)
    runner.atomic_json(archive/'progress.json',read(state/'ship.json',{}))
    config=pilot/'runner.yaml'
    if config_change:
        require(config.resolve()==config and config.stat().st_nlink==1 and runner.load_config(str(config))==source,'changed')
        saved=runner.gwstack.read_yaml(str(config))
        runner.atomic_json(archive/'prior-config.json',saved)
    sentinel=state/'paused'
    sentinel.touch(mode=0o600)
    try:
        if config_change:
            edited=dict(saved,desk=cfg['desk'])
            if source['codex']['parallel_builders']!=cfg['codex']['parallel_builders']:
                edited['codex']=dict(saved['codex'],parallel_builders=cfg['codex']['parallel_builders'])
            if 'routing' in packet:
                edited['codex']=dict(edited.get('codex',{}),**route_options(packet['routing']))
            runner.atomic_json(config,edited)
            require(runner.load_config(str(config))==cfg,'config')
        run=dict(original['run'],state='running',stop_reason='')
        runner.atomic_json(status,dict(original,run=run))
        runner.codex.preflight(cfg,'ship')
        require(not runner.capacity_problem(cfg,min(remaining,cfg['codex'].get('initial_sessions',remaining))),'budget')
        require(worker.describe(cfg)==spec,'changed')
        runner.atomic_json(pilot/'approved.json',grant)
        sentinel.unlink()
    except Exception:
        sentinel.touch(mode=0o600)
        runner.atomic_json(status,original)
        if config_change:
            runner.atomic_json(config,saved)
            runner.atomic_json(pilot/'approved.json',old)
        else:
            runner.atomic_json(pilot/'approved.json',dict(grant,active=False))
        raise
    return dict(activated=grant['run'],runtime=runtime)


def preview_files(packet):
    """Read two fixed blobs from the exact integrated commit. Never export a working tree."""
    import base64
    head=packet['head']
    require(PLAN and re.fullmatch('[0-9a-f]{40}',head) and git('rev-parse','HEAD').decode().strip()==head,'changed')
    require(git('branch','--show-current').decode().strip()==BRANCH,'changed')
    git('merge-base','--is-ancestor',starter,head)
    files={}
    for name in ('server.mjs','notes.html'):
        entry=git('ls-tree',head,'--',name)
        if name=='notes.html' and not entry:
            continue
        require(entry.startswith(b'100644 blob ') and int(git('cat-file','-s',head+':'+name))<=524288,'unsafe')
        files[name]=base64.b64encode(git('show',head+':'+name)).decode('ascii')
    return dict(head=head,files=files)


def session_slot_ranges():
    # Start offsets are captured under the project lock, before any model can launch.
    rows=[]
    for path in (state/'desk-history').glob('*/session-origin.json'):
        try:
            row=read(path)
            if (row['run']==path.parent.name and type(row['offset']) is int and row['offset']>=0
                    and re.fullmatch('primary|[a-f0-9]{32}',row['slot'])):
                # A never-started attempt must not steal usage from the next
                # session at the same ledger offset. Never sort ties by label.
                if not (state/('feature-'+row['run']+'.json')).is_file():
                    continue
                rows.append((row['offset'],path.stat().st_mtime_ns,row['slot']))
        except Exception:
            pass
    return [(offset,slot) for offset,_,slot in sorted(rows)]


def profile_confirmation(packet):
    import datetime as dt
    slot=packet['slot']
    require(packet['head']==snapshot()[0] and runner.paused(cfg) and
            read(pilot/'approved.json',{}).get('active') is not True,'changed')
    home=account_home(slot)
    require(home.is_dir() and home.stat().st_uid==os.getuid(),'login')
    os.environ['CODEX_HOME']=str(home)
    runner.codex.require_chatgpt(str(cli),str(repo),runner.codex.environment(cfg,'check'))
    require(packet.get('includedOnly') is True and packet.get('stopAtLimit') is True
            and packet.get('dedicated') is True,'controls')
    now=dt.datetime.now(dt.timezone.utc)
    policy=dict(provider='codex',host=socket.gethostname(),profile=str(home),
                models={'gpt-6.2-sol':['high'],'gpt-6.3-astra':['high']},verified_at=now.isoformat(),
                dedicated_login=True,included_only=True,credit_spending_disabled=True,
                paid_overage_disabled=True,stop_at_limit=True)
    directory=profile_directory()
    directory.mkdir(mode=0o700,exist_ok=True)
    require(directory.resolve()==directory and directory.stat().st_uid==os.getuid()
            and not directory.stat().st_mode&0o077,'controls')
    runner.atomic_json(directory/(slot+'.json'),policy)
    return dict(confirmed=True,slot=slot,until=int(now.timestamp())+86400)


def with_profile(op,packet):
    # Only a successful activation may leave a different billing policy selected.
    target=packet.get('slot',cfg['desk']['slot'])
    source=cfg['desk']['slot']
    account_home(target)
    active=runner.codex.subscription.location('codex')
    directory=profile_directory()
    require(active.resolve()==active and active.is_file() and active.stat().st_uid==os.getuid()
            and active.stat().st_nlink==1 and directory.resolve()==directory,'controls')
    prior=read(active)
    require(prior['host']==socket.gethostname() and prior['provider']=='codex' and
            prior['profile']==str(account_home(source)),'controls')
    if not directory.exists():
        return operator(op,packet)
    require(directory.stat().st_uid==os.getuid() and not directory.stat().st_mode&0o077,'controls')
    cache=directory/(source+'.json')
    if not cache.exists() or read(cache)['verified_at']<prior['verified_at']:
        runner.atomic_json(cache,prior)
    destination=read(directory/(target+'.json'))
    require(destination and destination['profile']==str(account_home(target)) and
            destination['host']==socket.gethostname() and destination['provider']=='codex','controls')
    if prior==destination:
        return operator(op,packet)
    require(runner.paused(cfg) and read(pilot/'approved.json',{}).get('active') is not True,'busy')
    keep=False
    try:
        runner.atomic_json(active,destination)
        answer=operator(op,packet)
        keep=op=='activate' and answer.get('activated')==packet['grant']['run']
        return answer
    finally:
        if not keep and read(active)==destination:
            runner.atomic_json(active,prior)


def check_continuation(old,progress,head,continuation):
    require(globals().get('PLAN') and old and old['active'] is False and
            old['run']==continuation['run'] and continuation['host']==socket.gethostname()
            and head==continuation['head'] and progress['state']=='stopped'
            and failure_reason(str(progress.get('reason','')))=='paused','changed')
    marker=read(state/('feature-'+old['run']+'.json'))
    require(marker['state']=='held' and marker['grant']==worker.digest(dict(old,active=True))
            and marker['grant']==continuation['grant'],'uncertain')
    require((state/'paused').is_file() and not progress.get('active_agents'),'busy')
    receipts={x['ticket']:x['integrated'] for x in ticket_receipts(state,head) if x['verdict']=='clean' and x.get('integrated')}
    tickets={r['id']:r['state'] for r in runner.gwstack.plan_tickets(
        (repo/'.engine/plan.md').read_text(encoding='utf-8-sig'),strict=True)}
    require(set(tickets)==set(PLAN['tasks']) and receipts==continuation['integrated']
            and set(receipts)=={k for k,v in tickets.items() if v=='done'}
            and all(v in ('todo','ready','done') for v in tickets.values()),'contract')
    pending={k:v for k,v in PLAN['tasks'].items() if k not in receipts}
    require(pending and set(continuation['held'])<=pending.keys(),'contract')
    return pending

def request(settings,op,packet):
    try:
        setup(settings)
        if op=='status':
            return summary()
        if op=='preview':
            return preview_files(packet)
        if op in ('pause','stop'):
            return control(op,packet)
        # Previously loaded Desk processes may still inspect or stop the retired pilot.
        if op not in ('finish','reconcile'):
            require(callable(getattr(runner.gwstack,'counts_for_size',None)),'engine')
        with runner.project_lock(cfg):
            if op=='runtime':
                return runtime_check()
            if op in ('test','diff','checkpoint'):
                return exercise(op,packet)
            if op=='profile-confirm':
                return profile_confirmation(packet)
            if op in ('plan','activate') and globals().get('PLAN'):
                return with_profile(op,packet)
            return operator(op,packet)
    except Hold as exc:
        return dict(error=str(exc))
    except BlockingIOError:
        return dict(error='busy')
    except Exception:
        return dict(error='inspect')
