"""Separate the persisted Notes assignment from the one installed release."""
import json
import desk_tracker
import desk_fleet
import desk_limits
import desk_stage_notes

SCOPE='project/'+desk_tracker.NOTES


def key(host):
    return 'notes-installed/'+desk_stage_notes.ROOT+'/'+host


def installed(db,host):
    if host==desk_stage_notes.HOST:
        return True
    row=db.execute('SELECT data FROM build_state WHERE name=?',(key(host),)).fetchone()
    return bool(row and json.loads(row[0])==binding(host))


def binding(host):
    return dict(host=host,project=desk_tracker.NOTES,engine=desk_stage_notes.FINGERPRINT,
                starter=desk_stage_notes.START,plan=desk_stage_notes.PLAN_PIN)


def describe(db):
    rev,raw=db.execute('SELECT rev,data FROM config WHERE id=1').fetchone()
    release=desk_stage_notes.HOST
    targets=[]
    for m in json.loads(raw):
        if m['scope']!=SCOPE or m['host'] not in desk_fleet.HOSTS:
            continue
        host=m['host']
        pref=db.execute('SELECT data FROM build_state WHERE name=?',(desk_limits.notes_key(host),)).fetchone()
        model=desk_limits.routing.route_targets(json.loads(pref[0]).get('routing',desk_limits.routing.BALANCED)
                                               if pref else desk_limits.routing.BALANCED)['ship']
        targets.append(dict(host=host,profile=m.get('profile'),slot=m.get('slot','primary'),
                            model=m.get('model'),effort=m.get('effort'),target=model,
                            release=installed(db,host)))
    if len(targets)==1 and targets[0]['release']:
        release=targets[0]['host']
    lease=db.execute("SELECT data FROM build_state WHERE name='lease'").fetchone()
    active=json.loads(lease[0]) if lease else None
    if active:
        release=active.get('host',desk_stage_notes.HOST)
    return dict(rev=rev,release=release,targets=targets,starter=desk_stage_notes.START)


def has_other_target(route):
    # Exactly one installed assignment may receive work. With none, a stale tab must not fall back
    # to the default release host.
    return len(route['targets'])!=1 or not route['targets'][0]['release']
