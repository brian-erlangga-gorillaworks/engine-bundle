"""Data-only release contract. Proposal input is never execution authority."""
import hashlib
import json
import re
from pathlib import Path, PurePosixPath


def require_plan(ok, message):
    if not ok:
        raise ValueError(message)


def pin(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def check_contract(spec):
    tasks, graph, rollup = spec['tasks'], spec['needs'], spec['rollup']
    team, checks, jobs = spec['team'], spec['checks'], spec['jobs']
    require_plan(spec['version'] == 1 and spec['project'] and re.fullmatch('[A-Z][A-Z0-9]*', team)
                 and type(tasks) is dict and tasks and set(tasks) == set(graph) == set(checks),
                 'Missing release assignments')
    ids = []
    for key, group in tasks.items():
        require_plan(re.fullmatch('[A-Za-z]+-?[0-9]+', key) and type(group) is list and group
                     and type(graph[key]) is list and len(set(graph[key])) == len(graph[key])
                     and set(graph[key]) <= tasks.keys() - {key}, 'Invalid assignment or prerequisite')
        ids.extend(group)
        labels = checks[key]
        require_plan(type(labels) is list and labels and len(set(labels)) == len(labels)
                     and set(labels) <= set(jobs) and any(not c.endswith('.broken') for c in labels),
                     'Unknown or missing ticket check')
    parents = sorted(set(rollup.values()))
    require_plan(len(ids) == len(set(ids)) and len(set(jobs)) == len(jobs)
                 and not set(ids).intersection(parents) and set(rollup) <= set(ids)
                 and all(re.fullmatch(re.escape(team)+r'-[1-9]\d*', key) for key in ids+parents),
                 'Invalid Linear scope or overlapping assignments')
    pending = set(tasks)
    while pending:
        ready = {k for k in pending if not pending.intersection(graph[k])}
        require_plan(ready, 'Circular prerequisites')
        pending -= ready
    return spec


def verify_graph(spec, plan):
    """Exact leaf and parent identities, compare dependencies at assignment granularity."""
    check_contract(spec)
    require_plan(plan['tasks'] == spec['tasks'] and plan['rollup'] == spec['rollup']
                 and plan['parents'] == sorted(set(spec['rollup'].values()))
                 and plan['project'] == spec['project'] and plan['team'] == spec['team'],
                 'Tracker assignment scope changed')
    owners = {k: task for task, keys in spec['tasks'].items() for k in keys}
    observed = {task: set() for task in spec['tasks']}
    for k, deps in plan.get('dependencies', {}).items():
        require_plan(k in owners and type(deps) is list and deps and set(deps) <= owners.keys()
                     and len(set(deps)) == len(deps), 'Unknown or duplicate tracker dependency')
        observed[owners[k]].update(owners[dep] for dep in deps)
    require_plan(observed == {k:set(v) for k,v in spec['needs'].items()}, 'Tracker prerequisites changed')


def release(path, expected):
    path = Path(path)
    raw = path.read_bytes()
    require_plan(not path.is_symlink() and hashlib.sha256(raw).hexdigest() == expected,
                 'Changed plan release')
    return check_contract(json.loads(raw))


def check_detached(previous, marker, detached, starter):
    grant=json.loads((previous/'approved.json').read_bytes())
    progress=json.loads((previous/'state/ship.json').read_bytes())
    run=grant['run']
    confirmed=pin(dict(grant,active=True))
    require_plan(grant['active'] is False and grant['execution']['head']==starter and
                 marker==dict(run=run,grant=confirmed,state='started') and detached.get(run)==confirmed and
                 (previous/'state/paused').is_file() and progress.get('state')=='stopped' and
                 progress.get('head')==starter and progress.get('active_agents')==[],
                 'Prior run has no matching stopped and revoked detach record')


def build_contract(project, team, rows, mapping, parents, checks, jobs):
    keys = [r['id'] for r in rows]
    require_plan(len(keys) == len(set(keys)) and set(mapping) == set(keys)
                 and all(r['state'] in ('ready','todo') for r in rows), 'Resolve plan rows before release')
    files = sorted({p.strip() for row in rows for p in row['touches']})
    require_plan(all(row['touches'] for row in rows) and all(p and not p.startswith(('.', '/'))
                 and not re.search(r'[\\:*?\[\]{}]',p) and '..' not in PurePosixPath(p).parts
                 and str(PurePosixPath(p)) == p for p in files), 'Unsafe or missing work paths')
    return check_contract(dict(version=1, project=project, team=team, tasks=mapping, rollup=parents,
                               needs={r['id']:sorted(r['blocked_by']) for r in rows},
                               checks=checks, jobs=jobs, files=files))
