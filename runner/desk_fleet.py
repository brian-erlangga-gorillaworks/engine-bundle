"""Local registry for a shared dispatcher. No account credentials or agent launchers."""
from contextlib import closing, nullcontext
import json
import re
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import uuid
import time

from desk_process import BACKGROUND_FLAGS

from desk_tracker import MARS, NOTES

HOSTS = ['minisforum4','minisforum1','minisforum2','minisforum3','buildlap1','buildlap2','buildlap3']
PROFILES = ['No model','Codex · ChatGPT','Claude · subscription','Claude · B (legacy)','Codex · B (legacy)']
MODELS = {
    '1': {'gpt-6.2-sol':['low','medium','high'], 'gpt-6.3-astra':['low','medium','high'],
          'gpt-6.1-terra':['low','medium','high']},
    '2': {'claude-sonnet-5-5':['low','medium','high'], 'claude-opus-5-5':['low','medium','high','xhigh'],
          'claude-haiku-5-5':['low','medium']}
}


def arc():
    # Only read the seven authorized hosts. Never take commands or names from requests.
    def az(*args):
        env = {k:v for k,v in os.environ.items() if k not in ('LINEAR_API_KEY','OPENAI_API_KEY','ANTHROPIC_API_KEY')}
        return subprocess.run([shutil.which('az'), *args], creationflags=BACKGROUND_FLAGS, env=env, check=True, timeout=50,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True).stdout.strip()
    subscription = str(uuid.UUID(az('account','show','--query','id','-o','tsv')))
    ids = [f'/subscriptions/{subscription}/resourceGroups/GW-Arc-RG/providers/Microsoft.HybridCompute/machines/{host}' for host in HOSTS]
    rows = json.loads(az('resource','show','--ids',*ids,'--api-version','2024-07-10',
                         '--query','[].{host:name,status:properties.status}','-o','json'))
    return dict(hosts={row['host']:row['status'] for row in rows if row['host'] in HOSTS})


class Registry:
    def __init__(self, path):
        self.path = Path(path)
        share = os.environ.get('RUNNER_DESK_SHARED_DIR')
        self.share = Path(share) if share and Path(share).is_absolute() else None
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        initial = [dict(host=HOSTS[0], scope='project/'+NOTES, profile=0, paused=True),
                   dict(host=HOSTS[1], scope='team/'+MARS, profile=0, paused=True)]
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS config(id INTEGER PRIMARY KEY, rev INTEGER, data TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS profile_checks(identity TEXT PRIMARY KEY, state TEXT, checked INTEGER)')
            db.execute('CREATE TABLE IF NOT EXISTS accounts(id TEXT PRIMARY KEY, host TEXT, profile INTEGER, label TEXT COLLATE NOCASE, UNIQUE(host,profile,label))')
            db.execute('INSERT OR IGNORE INTO config VALUES(1,0,?)',(json.dumps(initial),))

    def read(self,connection=None):
        with (nullcontext(connection) if connection is not None else closing(sqlite3.connect(self.path))) as db:
            import desk_limits
            target=desk_limits.routing.route_targets(desk_limits.routing.BALANCED)['ship']
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='build_state'").fetchone():
                pref=db.execute('SELECT data FROM build_state WHERE name=?',(desk_limits.NOTES_KEY,)).fetchone()
                if pref:
                    target=desk_limits.routing.route_targets(json.loads(pref[0]).get('routing',desk_limits.routing.BALANCED))['ship']
            rev, data = db.execute('SELECT rev,data FROM config WHERE id=1').fetchone()
            accounts=[dict(id=i,host=h,profile=p,label=n) for i,h,p,n in db.execute('SELECT id,host,profile,label FROM accounts ORDER BY label')]
            checks = {k:dict(state=s,start=t) for k,s,t in db.execute('SELECT identity,state,checked FROM profile_checks')}
        shared = {}
        sharing = False
        if self.share:
            try:
                files = list(self.share.glob('desk-profile-*.json'))
                sharing = self.share.is_dir()
                known = {v['id'] for v in accounts}
                for file in files:
                    try:
                        if file.is_symlink() or file.stat().st_size>1024:
                            continue
                        record = json.loads(file.read_text(encoding='utf8'))
                        h,p,s,n,t = (record[k] for k in ('host','profile','slot','label','checked'))
                        if (h not in HOSTS or type(p)!=int or p not in (1,2) or
                                not re.fullmatch(r'primary|[0-9a-f]{32}',s) or
                                not re.fullmatch(r'[\w .-]{1,32}',n) or type(t)!=int or not 0<t<=time.time()+60):
                            continue
                        shared[f'{h}/{p}/{s}'] = t
                        if s!='primary' and s not in known:
                            accounts.append(dict(id=s,host=h,profile=p,label=n))
                            known.add(s)
                    except (OSError,KeyError,TypeError,ValueError):
                        continue
            except OSError:
                pass
        return dict(notesTarget=target,rev=rev,machines=json.loads(data),hosts=HOSTS,profiles=PROFILES,models=MODELS,accounts=accounts,
                    checks=checks,shared=shared,sharing=sharing)

    def record(self,host,profile,slot,state):
        self.validate_slot(host,profile,slot)
        if state not in ('plan','signed-out','unavailable','unverified'):
            raise ValueError()
        now = int(time.time())
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('INSERT OR REPLACE INTO profile_checks VALUES(?,?,?)',(f'{host}/{profile}/{slot}',state,now))
        return dict(state=state,start=now)

    def publish(self,host,profile,slot):
        self.validate_slot(host,profile,slot)
        data = self.read()
        report = data['checks'].get(f'{host}/{profile}/{slot}')
        if not data['sharing'] or not report or report['state']!='plan' or time.time()-report['start']>300:
            raise ValueError()
        label = next((a['label'] for a in data['accounts'] if a['id']==slot),'Primary')
        record = dict(host=host,profile=profile,slot=slot,label=label,checked=report['start'])
        temp = self.share / (uuid.uuid4().hex+'.tmp')
        try:
            temp.write_text(json.dumps(record),encoding='utf8')
            temp.replace(self.share / f'desk-profile-{host}-{profile}-{slot}.json')
        except OSError:
            raise RuntimeError('Shared folder unavailable') from None
        return dict(checked=report['start'])

    def add_account(self,host,profile,label):
        if (host not in HOSTS or type(profile) is not int or profile not in (1,2)
                or not isinstance(label,str) or not re.fullmatch(r'[\w .-]{1,32}',label)
                or not label.strip() or label.strip().casefold()=='primary'):
            raise ValueError('Use a unique short name')
        slot=uuid.uuid4().hex
        with closing(sqlite3.connect(self.path)) as db, db:
            if not db.execute('INSERT OR IGNORE INTO accounts VALUES(?,?,?,?)',(slot,host,profile,label.strip())).rowcount:
                raise ValueError('Name already in use')
        return dict(id=slot,host=host,profile=profile,label=label.strip())

    def validate_slot(self,host,profile,slot):
        if host not in HOSTS or type(profile) is not int or profile not in (1,2):
            raise ValueError('Unknown provider')
        if slot=='primary':
            return
        if not isinstance(slot,str) or not re.fullmatch('[0-9a-f]{32}',slot):
            raise ValueError()
        with closing(sqlite3.connect(self.path)) as db:
            if not db.execute('SELECT 1 FROM accounts WHERE id=? AND host=? AND profile=?',(slot,host,profile)).fetchone():
                if not any(a['host']==host and a['profile']==profile and a['id']==slot for a in self.read()['accounts']):
                    raise ValueError('Missing profile')


    def set_active(self,lease,active,*,restored=None):
        """Only the owner of a confirmed feature claim can change its assignment."""
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            claim=db.execute('SELECT machine FROM claims WHERE ticket=? AND token=? AND revision=? AND repo=?',
                             ('feature-'+lease['run'],lease['token'],lease['head'],'pilot/notes-search')).fetchone()
            from desk_stage_notes import HOST
            host=lease.get('host',HOST)
            if host not in HOSTS or claim!=(host,):
                raise RuntimeError('Claim changed')
            rows=json.loads(db.execute('SELECT data FROM config WHERE id=1').fetchone()[0])
            row=next((m for m in rows if m['host']==claim[0]),None)
            target=lease.get('slot','primary')
            previous=lease.get('assigned','primary')
            allowed={previous} if active else {previous,target}
            if not (row and row['scope']=='project/'+NOTES and row['profile']==1 and
                    row.get('slot','primary') in allowed and re.fullmatch('primary|[0-9a-f]{32}',target) and row.get('model') in ('gpt-6.2-sol','gpt-6.3-astra') and row.get('effort')=='high' and
                    {'model':row['model'],'effort':row['effort']}==lease.get('target',{'model':'gpt-6.2-sol','effort':'high'})):
                raise RuntimeError('Assignment changed')
            if active:
                # The worker has just verified the subscription locally during activation.
                db.execute('INSERT OR REPLACE INTO profile_checks VALUES(?,?,?)',
                           (host+'/1/'+target,'plan',int(time.time())))
                row['slot']=target
            if restored is not None:
                if active or restored!=previous:
                    raise RuntimeError('Wrong checkpoint owner')
                row['slot']=previous
            row['paused']=not active
            db.execute('UPDATE config SET data=?,rev=rev+1 WHERE id=1',(json.dumps(rows),))

    def save(self, revision, machines, allowed):
        if type(revision) is not int or not isinstance(machines,list) or len(machines)>len(HOSTS):
            raise ValueError()
        seen = set()
        for m in machines:
            if (not isinstance(m,dict) or set(m) not in ({'host','scope','profile','paused'},{'host','scope','profile','paused','model','effort'},{'host','scope','profile','paused','model','effort','slot'})
                    or m['host'] not in HOSTS or m['host'] in seen
                    or m['scope'] not in allowed or type(m['paused']) is not bool
                    or type(m['profile']) is not int or m['profile'] not in range(len(PROFILES))):
                raise ValueError()
            if 'model' in m:
                self.validate_slot(m['host'],m['profile'],m.get('slot','primary'))
                choices = MODELS.get(str(m['profile']), {})
                if not isinstance(m['model'],str) or m['effort'] not in choices.get(m['model'],()):
                    raise ValueError('Unsupported preference')
            seen.add(m['host'])
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            old = json.loads(db.execute('SELECT data FROM config WHERE id=1').fetchone()[0])
            before = {m['host']: m for m in old}
            after = {m['host']: m for m in machines}
            changed = {h for h in HOSTS if before.get(h) != after.get(h)}
            # A running assignment is saved unpaused by its owner. Resending it unchanged is not an edit,
            # so other machines stay editable. Any edited modeled row must still be saved paused.
            if any('model' in after[h] and after[h]['paused'] is not True for h in changed if h in after):
                raise ValueError('Unsupported preference')
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if 'manual' in tables and any(h in changed for h, in db.execute('SELECT host FROM manual WHERE until>?',(time.time(),))):
                raise RuntimeError('Reserved for SSH')
            if 'claims' in tables and any(h in changed for h, in db.execute('SELECT machine FROM claims')):
                raise RuntimeError('Machine busy')
            if not db.execute('UPDATE config SET data=?,rev=rev+1 WHERE id=1 AND rev=?',
                              (json.dumps(machines),revision)).rowcount:
                raise RuntimeError('Stale draft')
        return self.read()
