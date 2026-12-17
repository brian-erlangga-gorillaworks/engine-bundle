"""Separate a never-dispatched Notes assignment from the hold on its unreachable machine."""
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

import desk_progress
import desk_stage_notes as stage
from desk_tracker import NOTES


def require(ok):
    if not ok:
        raise ValueError('Recheck the existing run')


def pending(db):
    return {host:ticket[len('offline-notes-'):] for host,ticket in db.execute(
        "SELECT machine,ticket FROM claims WHERE ticket LIKE 'offline-notes-%'")}


def get(db,name):
    row=db.execute('SELECT data FROM build_state WHERE name=?',(name,)).fetchone()
    return json.loads(row[0]) if row else None


def eligibility(db,host):
    lease=get(db,'lease')
    if not lease or lease.get('host')!=host or lease.get('engine')!=stage.ENGINE or lease.get('head')!=stage.START:
        return None
    if lease.get('dispatch')!='preparing' or get(db,'control') or lease.get('slot')!='primary' or lease.get('assigned')!='primary':
        return None
    return lease['run']


def event(db,kind,run,host):
    data=dict(host=host,run=run,engine=stage.ENGINE,starter=stage.START)
    db.execute('INSERT INTO build_events(at,kind,detail) VALUES(?,?,?)',(int(time.time()),kind,json.dumps(data)))


def detach(file,host,run,revision):
    with closing(sqlite3.connect(file)) as db,db:
        db.execute('BEGIN IMMEDIATE')
        lease=get(db,'lease')
        require(lease and lease['host']==host and lease['run']==run and lease['engine']==stage.ENGINE
            and lease['head']==stage.START and lease['key']=='feature-'+run and lease['slot']==lease['assigned']=='primary')
        rev,raw=db.execute('SELECT rev,data FROM config WHERE id=1').fetchone()
        rows=json.loads(raw)
        matches=[m for m in rows if m['host']==host]
        require(len(matches)==1 and matches[0].get('slot','primary')=='primary' and matches[0]['profile']==1 and matches[0]['paused'] and matches[0]['scope']=='project/'+NOTES and revision==rev)
        require(eligibility(db,host)==run)
        require(not get(db,'control') and host not in pending(db))
        folder=Path(file).resolve().parent/'approved-runs'/run
        require({x.name for x in folder.iterdir()}=={'approved.json'})
        grant=desk_progress.read_local(folder/'approved.json')
        spec=grant['execution']
        require(grant['active'] is False and grant['run']==run and spec['host']==host and spec['slot']=='primary'
                and spec['head']==stage.START and spec['engine']==stage.FINGERPRINT and spec['project']==NOTES)
        require(get(db,'offline-notes/'+host) is None)
        db.execute('INSERT INTO build_state(name,data) VALUES(?,?)',('offline-notes/'+host,json.dumps(lease)))
        require(db.execute("UPDATE claims SET ticket=?,repo=? WHERE machine=? AND ticket=? AND token=? AND repo=? AND revision=?",
            ('offline-notes-'+run,'offline-notes/'+host,host,lease['key'],lease['token'],'pilot/notes-search',stage.START)).rowcount==1)
        db.execute("UPDATE build_state SET data='null' WHERE name='lease'")
        rows.remove(matches[0])
        db.execute('UPDATE config SET rev=rev+1,data=? WHERE id=1',(json.dumps(rows),))
        event(db,'offline-before-dispatch',run,host)
    return dict(removed=True,host=host,held=True)


def release(worker,run):
    host=worker.host
    with closing(sqlite3.connect(worker.file)) as db:
        lease=get(db,'offline-notes/'+host)
        require(pending(db).get(host)==run and lease and lease['run']==run and lease['host']==host
                and lease['engine']==stage.ENGINE and lease['head']==stage.START)
    grant=desk_progress.read_local(worker.approval(run))
    require(grant.get('active') is False and grant['run']==run and grant['execution']['host']==host)
    answer=worker.close_grant('reconcile',dict(grant,active=True))
    require(answer.get('receipt')==dict(state='never-started'))
    report=worker.refresh()
    require(report['paused'] and not report['active'] and not report['dirty'] and not report['history']
            and report['head']==stage.START and report['phase']=='not-started')
    with closing(sqlite3.connect(worker.file)) as db,db:
        db.execute('BEGIN IMMEDIATE')
        require(get(db,'offline-notes/'+host)==lease)
        require(db.execute('DELETE FROM claims WHERE machine=? AND ticket=? AND token=? AND repo=?',
                    (host,'offline-notes-'+run,lease['token'],'offline-notes/'+host)).rowcount==1)
        db.execute('DELETE FROM build_state WHERE name=?',('offline-notes/'+host,))
        event(db,'offline-release',run,host)
    return dict(released=True,host=host)
