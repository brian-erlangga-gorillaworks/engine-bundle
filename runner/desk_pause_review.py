"""Read-only review for a paused Notes unit build. Never grants or resumes work."""
from pathlib import Path
import re
import desk_progress as progress
import desk_stage_notes as stage


def require(value):
    if not value:
        raise ValueError("Pause evidence needs reconciliation")


def review(build, root):
    info=build['info']
    host=build['host']
    require(not build.get('job') and not build.get('operation') and not build.get('uncertain')
            and not build.get('detached') and not build.get('notice') and not info['active']
            and info['paused'] and info['phase']=='stopped' and info['reason']=='paused'
            and info['dirty']==0 and not info['activity']['agents'] and info['history'])
    last=info['history'][0]
    run=last['run']
    require(re.fullmatch('[a-f0-9]{32}',run) and last['state']=='held' and last['reason']=='paused')
    folder=Path(root).resolve()/'approved-runs'/run
    grant=progress.read_local(folder/'approved.json')
    spec=grant['execution']
    require(grant['active'] is False and spec['slot']==info['slot'] and spec['host']==host
            and info['starter']==stage.START and info['engine']==stage.ENGINE)
    prior=grant.get('continuation')
    if prior is None:
        require(spec['head']==stage.START)
    else:
        # A second pause starts at the previous held revision. Bind it to
        # the closed journal and the exact grant the worker consumed.
        require(prior['host']==host and prior['head']==spec['head']
                and prior['run']!=run and re.fullmatch('[a-f0-9]{32}',prior['run']))
        parent=folder.parent/prior['run']
        previous=progress.read_local(parent/'approved.json')
        saved=progress.view(root,prior['run'],host=host)
        require(previous['active'] is False and previous['run']==prior['run']
                and progress.digest(dict(previous,active=True))==prior['grant']
                and saved['state']=='closed' and saved['events'])
        end=saved['events'][-1]
        require(end['stage']=='held' and end['reason']=='build' and end['head']==spec['head']
                and set(end['assignments'])==set(prior['held']))
    tracker=progress.view(root,run,host=host)
    require(tracker==build['tracker'] and tracker['state']=='closed' and tracker['events'])
    actions=[e for e in build['events'] if e['detail'].get('run')==run
             and e['detail'].get('host')==host and e['kind'] in ('start','pause','stop','receipt')]
    require([e['kind'] for e in sorted(actions,key=lambda e:e.get('sequence',e['at']))]==['start','pause','receipt'])
    receipt=next(e['detail'] for e in actions if e['kind']=='receipt')
    require(receipt['state']=='held' and receipt['grant']==progress.digest(dict(grant,active=True))
            and receipt['engine']==info['engine'] and receipt['sessions']==last['sessions'])
    record=progress.read_local(folder/('linear-'+run+'.json'))
    head=spec['head']
    active=set()
    integrated=dict(grant.get('continuation',{}).get('integrated',{}))
    for key,landed in integrated.items():
        require(any(t.get('ticket')==key and t.get('integrated')==landed and t.get('verdict')=='clean'
                    and t.get('checks') for t in info['ticketReviews']))
    needs=tracker['needs']
    for event in tracker['events'][:-1]:
        require(event['stage'] in ('unit-build','unit-review','build','review') and len(event['assignments'])==1)
        key=event['assignments'][0]
        if event['stage'] in ('unit-build','build'):
            require(event['head']==head and key not in active and key not in integrated
                    and set(needs[key])<=integrated.keys())
            active.add(key)
        else:
            require(event['stage'] in ('unit-review','review') and key in active and event['head']!=head)
            matches=[t for t in info['ticketReviews'] if t['ticket']==key and
                     t['integrated']==event['head'] and t['verdict']=='clean']
            require(len(matches)==1 and matches[0]['checks'])
            head=integrated[key]=event['head']
            active.remove(key)
    stop=tracker['events'][-1]
    require(stop['stage']=='held' and stop['reason']=='build' and bool(active)
            and set(stop['assignments'])==active and stop['head']==info['head']==head
            and set(stop['tasks'])<=set(stop['writes']))
    comments=record['events'][-1].get('comments',{})
    require(set(comments)==set(stop['tasks']))
    return dict(host=host,run=run,head=head,integrated=integrated,held=sorted(active),
                grant=receipt['grant'],comments=comments,
                dependent=sorted(k for k,v in needs.items() if not set(v)<=integrated.keys()),
                launchable=False)
