"""Explicit, revision-bound scope review. Never grants a build, review grade or merge."""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import re
import secrets
import sqlite3
import subprocess
import threading
import time

# Operator configuration only. Request packets never supply repository, owner, branch or URLs.
PROJECT = '61338758-fba1-4b8b-a7a1-ccdb324de6a1'
REPO = 'Gorilla-Works/FBO'
TARGET = 'feature/mar-581'
REPO_ID = 1237985941
OWNER = 327104849
REVIEWS = {
    3679: (5898103869, 'codex/pdf-import-lint-cleanup', 'Angular lint cleanup'),
    3680: (5898188269, 'codex/mar-1124-cleanup-scope', 'Shared-file exceptions'),
}
GH = r'C:\Program Files\GitHub CLI\gh.exe'
WINDOW = 15 * 60
EMPTY = '0' * 64

class Hold(Exception):
    pass

def require(ok, reason='invalid'):
    if not ok:
        raise Hold(reason)

def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True)

def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()

def github(route):
    result = subprocess.run([GH,'api','--hostname','github.com','--method','GET',route],
        stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=22,
        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    return json.loads(result.stdout)

def stamp():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')

def identity(get):
    row = get('user')
    require(row['id']==OWNER and row['type']=='User','identity')
    return dict(login=row['login'], id=OWNER)

def revision(number, pr):
    node, branch, _ = REVIEWS[number]
    base, head = pr['base'], pr['head']
    require(pr['id']==node and pr['number']==number and pr['state']=='open' and not pr['merged']
            and base['ref']==TARGET and head['ref']==branch,'changed')
    for side in (base,head):
        require(side['repo']['id']==REPO_ID and side['repo']['full_name']==REPO
                and re.fullmatch(r'[a-f0-9]{40}',side['sha']),'changed')
    require(0 < pr['changed_files'] <= 200,'incomplete')
    return dict(project=PROJECT,repo=REPO,repo_id=REPO_ID,number=number,pr_id=node,
                branch=branch,base_ref=TARGET,head=head['sha'],base=base['sha'],draft=pr['draft'],
                title=pr['title'],count=pr['changed_files'],added=pr['additions'],deleted=pr['deletions'])

def review(get, number):
    actor = identity(get)
    url = f'repos/{REPO}/pulls/{number}'
    first = revision(number,get(url))
    patches, files = {}, []
    for page in range(1,(first['count']+99)//100+1):
        for row in get(f'{url}/files?per_page=100&page={page}'):
            name, patch = row['filename'], row.get('patch')
            require(row['status'] in ('added','modified','removed') and name not in patches
                    and re.fullmatch(r'[A-Za-z0-9._ +@()/\-]+',name) and '..' not in name.split('/')
                    and re.fullmatch(r'[a-f0-9]{40}',row['sha'])
                    and isinstance(patch,str) and patch.startswith('@@ ')
                    and not re.search('[\u202a-\u202e\u2066-\u2069]',patch),'incomplete')
            add = sum(line.startswith('+') for line in patch.split('\n'))
            delete = sum(line.startswith('-') for line in patch.split('\n'))
            require(add==row['additions'] and delete==row['deletions'] and add+delete==row['changes']
                    and add+delete>0,'incomplete')
            patches[name]=patch
            files.append(dict(path=name,kind=row['status'],sha=row['sha'],added=add,deleted=delete,
                              patch_hash=hashlib.sha256(patch.encode()).hexdigest()))
    require(len(files)==first['count'] and sum(f['added'] for f in files)==first['added']
            and sum(f['deleted'] for f in files)==first['deleted']
            and sum(len(x.encode()) for x in patches.values())<=1_500_000,'incomplete')
    require(revision(number,get(url))==first and identity(get)==actor,'changed')
    first.update(files=sorted(files,key=lambda f:f['path']))
    return first,patches,actor

def challenge(action, number, head):
    return f'{action} {number} {head[:8]}'

def signals(get,manifest):
    """Advisory only. These are head checks, never the integration or delivery gate."""
    url=f'repos/{REPO}'
    head=manifest['head']
    out=dict(checks='unavailable',reviews='unavailable',at=stamp())
    try:
        data=get(f'{url}/commits/{head}/check-runs?per_page=100&filter=latest')
        rows=data['check_runs']
        if data['total_count']==len(rows) and rows and all(c['head_sha']==head for c in rows):
            failed=[c for c in rows if c['conclusion'] in ('failure','timed_out','action_required','startup_failure')]
            out['checks']=('guard' if any(c['name']=='guard' and c['app']['slug']=='github-actions' for c in failed)
                           else 'failed' if failed else 'pending' if any(c['status']!='completed' for c in rows)
                           else 'incomplete' if any(c['conclusion'] not in ('success','skipped','neutral') for c in rows)
                           else 'passed' if any(c['conclusion']=='success' for c in rows) else 'unavailable')
        data=get(f"{url}/pulls/{manifest['number']}/reviews?per_page=100")
        if len(data)<100:
            votes={}
            for row in data:
                if row['commit_id']==head and row['user']['type']=='User' and row['user']['id']!=OWNER and row['state'] in ('APPROVED','CHANGES_REQUESTED','DISMISSED'):
                    votes[row['user']['id']]=row['state']
            out['reviews']='changes' if 'CHANGES_REQUESTED' in votes.values() else 'recorded' if 'APPROVED' in votes.values() else 'none'
    except (OSError,subprocess.SubprocessError,ValueError,KeyError,TypeError):
        pass
    return out

class Ledger:
    """Serialized, append-only decisions. A broken chain disables all new approvals."""
    def __init__(self, name):
        self.name = Path(name)

    def connect(self):
        db=sqlite3.connect(self.name,timeout=4)
        db.execute('CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, entry TEXT NOT NULL, seal TEXT UNIQUE NOT NULL)')
        for op in ('DELETE','UPDATE'):
            db.execute(f"CREATE TRIGGER IF NOT EXISTS prevent_{op} BEFORE {op} ON events BEGIN SELECT RAISE(ABORT,'append only'); END")
        return db

    def read(self, db):
        result=[]
        prev=EMPTY
        for seq,raw,seal in db.execute('SELECT seq,entry,seal FROM events ORDER BY seq'):
            entry=json.loads(raw)
            require(seq==len(result)+1 and entry['seq']==seq and entry['previous']==prev and digest(entry)==seal,'audit')
            prev=seal
            result.append(dict(entry,seal=seal))
        return result

    def events(self,number):
        with closing(self.connect()) as db:
            return [r for r in self.read(db) if r['number']==number]

    def append(self, number, prior, decision, actor, windows, manifest, reason):
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            rows=self.read(db)
            last=next((r for r in reversed(rows) if r['number']==number),None)
            require((last['seal'] if last else EMPTY)==prior,'conflict')
            require(decision in ('approve','decline','revoke'))
            if decision=='revoke':
                require(last and last['decision']=='approve' and last['windows']==windows and
                        last['manifest']==manifest and actor==last['actor'],'conflict')
            event=dict(seq=len(rows)+1,previous=rows[-1]['seal'] if rows else EMPTY,
                number=number,when=stamp(),windows=windows,actor=actor,manifest=manifest,
                scope=digest(manifest),decision=decision,reason=reason,prior=prior)
            seal=digest(event)
            db.execute('INSERT INTO events VALUES (?,?,?)',(event['seq'],encode(event),seal))
            return dict(event,seal=seal)

def summary(row):
    m=row['manifest']
    return dict(when=row['when'],actor=row['actor']['login'],decision=row['decision'],reason=row['reason'],
                seal=row['seal'],scope=row['scope'],head=m['head'],base=m['base'],count=m['count'])

class OwnerReview:
    def __init__(self, path, get=github):
        self.ledger=Ledger(path)
        self.get=get
        self.lock=threading.Lock()
        self.pending={}
        self.limit=threading.BoundedSemaphore(2)

    def _offer(self,number,windows,manifest,actor,prior):
        token=secrets.token_hex(24)
        now=time.monotonic()
        with self.lock:
            self.pending={k:v for k,v in self.pending.items() if v[0]>now}
            require(len(self.pending)<64,'busy')
            self.pending[token]=(now+WINDOW,windows,number,digest(manifest),actor,prior)
        return token

    def _act(self,p,windows):
        require(isinstance(p,dict) and windows and p.get('project')==PROJECT)
        number=p.get('number')
        require(type(number) is int and number in REVIEWS)
        keys={'op','project','number'}
        op=p['op']
        if op in ('history','inspect'):
            require(set(p)==keys)
            if op=='inspect':
                manifest,patches,actor=review(self.get,number)
            rows=self.ledger.events(number)
            last=rows[-1] if rows else None
            answer=dict(history=[summary(r) for r in reversed(rows)])
            if op=='history':
                return answer
            prior=last['seal'] if last else EMPTY
            token=self._offer(number,windows,manifest,actor,prior)
            state='pending' if not last else 'stale' if last['scope']!=digest(manifest) else last['decision']
            return dict(answer,manifest=manifest,patches=patches,actor=actor['login'],scope=digest(manifest),
                        token=token,state=state,signals=signals(self.get,manifest))
        require(op in ('approve','decline','revoke') and set(p)==keys|{'proof','phrase','reason'})
        reason=p['reason']
        require(isinstance(reason,str) and 0<len(reason.strip())<=400 and reason.isprintable(),'reason')
        require(type(p['proof']) is str and type(p['phrase']) is str)
        if op=='revoke':
            rows=self.ledger.events(number)
            require(rows and rows[-1]['seal']==p['proof'] and rows[-1]['decision']=='approve','conflict')
            last=rows[-1]
            manifest,actor,prior=last['manifest'],last['actor'],last['seal']
        else:
            with self.lock:
                token=self.pending.pop(p['proof'],None)
            require(token and token[0]>time.monotonic() and token[1:3]==(windows,number),'expired')
            manifest,_,actor=review(self.get,number)
            require(token[3]==digest(manifest) and token[4]==actor,'changed')
            require(token[0]>time.monotonic(),'expired')
            prior=token[5]
        require(p['phrase']==challenge(op,number,manifest['head']),'phrase')
        row=self.ledger.append(number,prior,op,actor,windows,manifest,reason.strip())
        return dict(saved=summary(row))

    def action(self,packet,windows):
        if not self.limit.acquire(blocking=False):
            return dict(error='busy')
        try:
            return self._act(packet,windows)
        except Hold as exc:
            return dict(error=str(exc))
        except (sqlite3.Error,json.JSONDecodeError):
            return dict(error='audit')
        except (KeyError,TypeError,ValueError,AttributeError,OSError,subprocess.SubprocessError):
            return dict(error='unavailable')
        finally:
            self.limit.release()

