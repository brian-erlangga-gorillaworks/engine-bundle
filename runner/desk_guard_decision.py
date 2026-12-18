"""Publish only a fresh Windows owner's recorded decision for the exact exception PR."""
from contextlib import closing
import json
import sqlite3
import subprocess
import time
import desk_owner as owner

# The scope-guard policy files that must already be on the PR base before publishing the decision.
POLICY = {'scripts/pdf-scope-guard.py':'6e3ac3bc77ddd3ddddc04b94d126a35392a9a4e0',
          'workflows/pdf-scope-guard.yml':'a63a386b4a4e9195cc10930d1b5de46184902314'}


def policy_installed(get, base):
    return all(get(f'repos/{owner.REPO}/contents/.github/{name}?ref={base}').get('sha') == sha
               for name,sha in POLICY.items())

NUMBER=3680
ROOT=f'repos/{owner.REPO}'
PATHS={'.engine/pdf-shared-allowlist.txt','.github/scripts/pdf-scope-guard.test.py',
       '.engine/runs/pdf-timesheet-import/shared-changes/MAR-1124.md'}


def post(body):
    p=subprocess.run([owner.GH,'api','--hostname','github.com','--method','POST',
                      f'{ROOT}/issues/{NUMBER}/comments','--input','-'],
                     input=json.dumps({'body':body}).encode(),capture_output=True,
                     timeout=25,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    return json.loads(p.stdout)


def publish(service,packet,windows,send=post):
    """A distinct confirm step. Never retry an ambiguous external write."""
    writing=False
    try:
        owner.require(windows and set(packet)=={'op','project','number','token','seal','phrase'}
                      and packet['op']=='publish-guard' and packet['project']==owner.PROJECT
                      and packet['number']==NUMBER and type(packet['number']) is int
                      and isinstance(packet['token'],str))
        with service.lock:
            token=service.pending.pop(packet['token'],None)
        owner.require(token and token[0]>time.monotonic() and token[1:3]==(windows,NUMBER)
                      and token[5]==packet['seal'],'expired')
        manifest,_,actor=owner.review(service.get,NUMBER)
        owner.require(token[3]==owner.digest(manifest) and token[4]==actor
                      and {f['path'] for f in manifest['files']}==PATHS,'changed')
        base,head=manifest['base'],manifest['head']
        owner.require(policy_installed(service.get,base),'policy')
        branch=service.get(f'{ROOT}/branches/feature%2Fmar-581')
        owner.require(branch['name']==owner.TARGET and branch['commit']['sha']==base,'changed')
        pr=owner.revision(NUMBER,service.get(f'{ROOT}/pulls/{NUMBER}'))
        owner.require(pr['base']==base and pr['head']==head and owner.identity(service.get)==actor,'changed')
        with closing(service.ledger.connect()) as db:
            db.execute('CREATE TABLE IF NOT EXISTS published(seal TEXT PRIMARY KEY, created TEXT, comment INTEGER)')
            db.execute('BEGIN IMMEDIATE')
            rows=service.ledger.read(db)
            last=next((row for row in reversed(rows) if row['number']==NUMBER),None)
            owner.require(last and last['seal']==token[5] and last['windows']==windows and
                          last['actor']==actor and last['decision'] in ('approve','revoke'),'conflict')
            prior=last['manifest']
            if last['decision']=='revoke':
                # The original decision remains valid through a title edit or Draft to Ready.
                prior=dict(prior,title=manifest['title'],draft=manifest['draft'])
            owner.require(prior==manifest,'changed')
            verb=last['decision']
            owner.require(packet['phrase']==f'post {verb} {NUMBER} {head[:8]}','phrase')
            body=(f'/approve-pdf-guard {owner.TARGET} #{NUMBER} {head} {base}' if verb=='approve'
                  else '/revoke-pdf-guard')
            owner.require(token[0]>time.monotonic(),'expired')
            try:
                db.execute('INSERT INTO published VALUES (?,?,NULL)',(last['seal'],owner.stamp()))
            except sqlite3.IntegrityError:
                return dict(error='duplicate')
            db.commit()
            # Hold the same ledger write fence while rechecking and sending the one permitted comment.
            db.execute('BEGIN IMMEDIATE')
            current=next(row for row in reversed(service.ledger.read(db)) if row['number']==NUMBER)
            owner.require(current['seal']==last['seal'],'conflict')
            writing=True
            comment=send(body)
            if (comment['user']['id']!=owner.OWNER or comment['user']['type']!='User'
                    or comment.get('performed_via_github_app') or comment['body']!=body
                    or type(comment['id']) is not int or comment['id']<=0):
                return dict(error='uncertain')
            db.execute('UPDATE published SET comment=? WHERE seal=?',(comment['id'],last['seal']))
            db.commit()
        return dict(comment=str(comment['id']),decision=verb)
    except owner.Hold as exc:
        return dict(error='uncertain' if writing else str(exc))
    except Exception:
        return dict(error='uncertain' if writing else 'unavailable')

