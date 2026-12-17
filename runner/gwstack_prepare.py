"""Read-only, operator-side full project preparation. No worker credentials or write tools."""
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlencode, quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gwstack_batches as batches
import gwstack_ticket_handoff as handoff

r, progress, require = batches.r, batches.progress, batches.require
OPEN = batches.OPEN.replace('state { type }', 'title state { name type } assignee { id }')
TOKEN = re.compile(r'(?<![0-9A-Z])([A-Z][0-9A-Z]*-[0-9]+)(?![0-9A-Z])', re.I)
LINKS = """query WorkLinks($id:String!, $after:String) {
  issue(id:$id) {
    id identifier updatedAt project { id }
    comments(first:50, after:$after) {nodes{body} pageInfo{endCursor hasNextPage}}
  }
}"""
ATTACHMENTS = LINKS.replace('comments(first:50', 'attachments(first:50').replace('nodes{body}', 'nodes{url}')


def references(query,remote,live,prs):
    """Retain only identifiers for PRs independently returned by the feature inventory."""
    link = re.compile(r'(?<![\w./])https://github\.com/'+re.escape(remote)+r'/pull/([1-9]\d*)(?=$|[/#?\s)>\]])',re.I)
    for key,row in live.items():
        if row['state']['type'] != 'started':
            continue
        for doc,field,value in ((LINKS,'comments','body'),(ATTACHMENTS,'attachments','url')):
            cursor, cursors = None, set()
            while True:
                item = query(doc,dict(id=row['id'],after=cursor))['issue']
                require(item['identifier']==key and item['project']==row['project'] and
                        item['id']==row['id'] and item['updatedAt']==row['updatedAt'], "Refresh changed review.")
                page = item[field]
                for node in page['nodes']:
                    for n in link.findall(node[value]):
                        if int(n) in prs:
                            prs[int(n)]['ids'].add(key)
                info = page['pageInfo']
                if info['hasNextPage'] is False:
                    break
                cursor = info['endCursor']
                require(info['hasNextPage'] is True and page['nodes'] and isinstance(cursor,str) and
                        cursor and cursor not in cursors, "Incomplete review references.")
                cursors.add(cursor)


def pulls(repo, branch, get, *, state='all'):
    """Include closed and merged PRs. References are leads, never acceptance evidence."""
    result = {}
    page = 1
    while True:
        data = get(repo, 'pulls?' + urlencode(dict(base=branch, state=state, per_page=100,
                                                   sort='created', direction='desc', page=page)))
        require(type(data) is list and len(data) <= 100, "Incomplete PR inventory.")
        for pr in data:
            n = pr['number']
            require(type(n) is int and n > 0 and n not in result and pr['base']['ref'] == branch
                    and (state == 'all' or (pr['state'] == state and not pr['merged_at']))
                    and pr['base']['repo']['full_name'] == repo and pr['state'] in ('open','closed')
                    and r.shadow.SHA.fullmatch(pr['head']['sha']), "Recheck GitHub scope.")
            words = ' '.join([pr['title'], pr['body'] or '', pr['head']['ref']])
            result[n] = dict(state='merged' if pr['merged_at'] else pr['state'], head=pr['head']['sha'],
                             ids=set(TOKEN.findall(words.upper())))
        if len(data) < 100:
            return result
        page += 1


def check_pickup(policy, issues, get):
    """Catch a PR opened between scheduling and pickup, including human drafts."""
    opened = pulls(policy['repository'],policy['feature'],get,state='open')
    for number, item in opened.items():
        conflicts = sorted(set(issues) & item['ids'])
        require(not conflicts, f"Reconcile existing PR #{number} before pickup of " + ', '.join(conflicts))


def aliases(rows,live):
    # A historical subject can use the plan key rather than the Linear ID.
    # Only accept a delimited title prefix matching the same approved local row.
    known = {r['tracker_id']:r['id'].upper() for r in rows if r.get('tracker_id')}
    links = {}
    for key,row in live.items():
        match = re.match(r'^\[([A-Z][0-9A-Z]*-[0-9]+)\]',row.get('title','').upper())
        if match and match[1].replace('-','') == known.get(key) and match[1] not in known:
            links.setdefault(match[1],set()).add(key)
    return {k:next(iter(v)) for k,v in links.items() if len(v)==1}


def inventory(rows, live, prs, commits, owners, review_states):
    known = {x['tracker_id']:x['state'] for x in rows if x['tracker_id']}
    items = []
    for key, row in sorted(live.items()):
        local = known.get(key)
        state = row['state']
        references = [dict(number=n, state=p['state'], head=p['head']) for n,p in prs.items() if key in p['ids']]
        opened = [x for x in references if x['state']=='open']
        evidence = commits.get(key, [])
        if local in (None, 'done', 'cancelled'):
            route = 'reconcile_scope'
        elif state['type'] == 'started' or local in ('in_progress','in_review'):
            if key in owners:
                route = 'owner_acceptance'
            elif len(opened) > 1:
                route = 'resolve_multiple_prs'
            elif opened:
                route = 'verify_existing_pr'
            elif evidence or any(x['state']=='merged' for x in references):
                route = 'verify_integration'
            else:
                route = 'recover_work'
        elif local == 'parked':
            route = 'parked'
        elif opened:
            route = 'verify_existing_pr'
        else:
            route = 'queued'
        items.append(dict(id=key, state=state['name'], assigned=bool(row['assignee']), local=local,
                          review=state['name'] in review_states, route=route, prs=references, commits=evidence[:5]))
    return items


def prepare(cfg, profile, query, get):
    repo, policy = cfg['repo'], cfg['delivery']
    project, remote, branch = policy['linear_project_id'], policy['repository'], policy['feature']
    require((project, remote, branch) == (profile['project'], profile['repository'], profile['feature']),
            "Project registration changed.")
    git = lambda *a:r.shadow.git(repo, '--no-replace-objects', *a).strip()
    def check():
        require(git('rev-parse','HEAD') == profile['revision'] and not git('status','--porcelain'),
                "Refresh the approved checkout.")
        ref = get(remote, 'git/ref/heads/'+quote(branch, safe='/'))
        require(ref['ref']=='refs/heads/'+branch and ref['object']['sha']==profile['base'],
                "Refresh the GitHub base.")
    check()
    r.delivery.delivery_project(cfg, r.gwstack.load_config(repo), remote, branch)
    seen = {}
    def read(doc, args):
        if doc == batches.OPEN:
            data = query(OPEN, args)
            for row in data['issues']['nodes']:
                seen[row['identifier']] = row
            return data
        require(doc in (progress.READ, progress.LABEL), "Unexpected planning operation.")
        return query(doc,args)
    preview = handoff.planning_preview(cfg,read)
    require(preview['revision'] == profile['revision'], "Approved revision changed.")
    text = git('show','HEAD:.engine/plan.md').lstrip('\ufeff')
    rows = r.gwstack.plan_tickets(text,strict=True,include_tracker=True)
    prs = pulls(remote,branch,get)
    remote_inventory = {k:dict(v,ids=v['ids'].copy()) for k,v in prs.items()}
    references(query,remote,seen,prs)
    commits = {}
    names = aliases(rows,seen)
    for line in git('log','--format=%H %s',profile['base']).splitlines():
        sha, _, subject = line.partition(' ')
        for key in {names.get(k,k) for k in TOKEN.findall(subject.upper())} & seen.keys():
            commits.setdefault(key,[]).append(sha)
    items = inventory(rows,seen,prs,commits,set(profile.get('owner_acceptance',[])),
                      set(profile.get('review_states',[progress.REVIEW])))
    blocked = [x['id'] for x in items if x['id'] in policy['tickets'] and x['route']!='queued']
    report = dict(project=project, repository=remote, feature=branch, base=profile['base'],
                  revision=profile['revision'], planning=preview, items=items,
                  open_prs=[n for n,p in prs.items() if p['state']=='open'], dispatch=False, holds=blocked)
    if not preview['actions'] and not blocked:
        golden = r.gwstack.load_yaml(git('show','HEAD:.engine/golden/golden.yaml').lstrip('\ufeff'))
        contracts = {f'{g}.{i}':case.get('accepts_ticket') for g in ('checks','files')
                     for i,case in enumerate(golden.get(g,[]),1)}
        host = policy['host_only_checks']
        protected = set(policy.get('flow_issues',[])) | {row['tracker_id'] for row in rows if row['id'] in host}
        claims = batches.reservations(repo,policy)
        opts = cfg['codex']
        require(not set(host).intersection(opts['ticket_checks']), "Host assignment overlaps worker.")
        queue = batches.inspect_plan(text,scope=policy['tickets'],checks={**opts['ticket_checks'],**host},
                 claims=claims,contracts=contracts,project=project,team=policy['linear_team'],query=read,
                 owner_flow=protected,rolling=True,capacity=lambda selected:batches._capacity(repo,opts,selected))
        require(claims == batches.reservations(repo,policy), "Ownership changed.")
        report['queue'] = dict(deferred=queue['deferred'],holds=queue['holds'],
                               first=(queue['next'] or {}).get('plan',{}).get('tasks',{}))
    versions = {k:x['updatedAt'] for k,x in seen.items()}
    seen.clear()
    batches.planning_delta(rows,project,read)
    require(versions == {k:x['updatedAt'] for k,x in seen.items()}, "Tracker changed during preparation.")
    check()
    require(remote_inventory == pulls(remote,branch,get), "Pull requests changed during preparation.")
    return report


def approved_map(cfg):
    """Read a modern /ticket handoff directly. Never overwrite the installed delivery profile."""
    policy = cfg['delivery']
    require('host_only_checks' in policy and 'tickets' in policy, "Confirm operator execution targets.")
    proposal,_ = handoff.inspect(cfg['repo'], rolling=True, policy=policy,
                                 installed=cfg['codex'].get('ticket_checks',{}))
    require(proposal['context_approved'] and proposal['operator_policy_checked']
            and not handoff.incomplete(proposal), "Reconcile the approved ticket handoff.")
    worker,host = proposal['proposed_worker_checks'],proposal['host_only_checks']
    require(not worker.keys() & host.keys() and len(worker)+len(host)==len(policy['tickets']),
            "Incomplete operator allocation.")
    return dict(count=len(policy['tickets']), proposed_worker_checks=worker, host_only_checks=host)


def run(path):
    profile = json.loads(Path(path).read_bytes())
    def pinned(field):
        file = Path(profile[field])
        require(hashlib.sha256(file.read_bytes()).hexdigest()==profile[field+'_sha256'], "Refresh operator input.")
        return file
    cfg = r.load_config(pinned('template'))
    cfg['repo'] = profile['repo']
    policy = cfg['delivery']
    policy['ownership_repo'] = profile.get('ownership_repo',cfg['repo'])
    # Older projects can supply a separate reviewed manifest. A missing or
    # invalid manifest must not fall back to inferred worker permissions.
    if 'coverage' in profile or 'coverage_sha256' in profile:
        coverage = json.loads(pinned('coverage').read_bytes())
    else:
        coverage = approved_map(cfg)
    # A publication review is scoped to one approved checkout. A description,
    # issue comment or a profile for another repository cannot amend the mapping.
    require(coverage.get('feature_head',profile['base']) == profile['base']
            and coverage.get('count') == len(policy['tickets'])
            and not coverage.get('unresolved'), "Refresh verification coverage.")
    policy['host_only_checks'] = coverage['host_only_checks']
    cfg['codex'].update(ticket_checks=coverage['proposed_worker_checks'],parallel_builders='auto')
    return prepare(cfg,profile,r.linear_api,r.delivery.api)


if __name__ == '__main__':
    print(json.dumps(run(sys.argv[1])))
