"""Project-scoped Verification. Only an operator-staged worker can receive a grant."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import subprocess
import threading
import time
import uuid

import desk_dispatch
import desk_fleet
import desk_tracker
import desk_delivery_readiness as readiness


class Hold(ValueError):
    """Only static, operator-safe diagnostics may be displayed."""


def require(condition, message):
    if not condition:
        raise Hold(message)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def validate_project(project):
    require(type(project) is str and re.fullmatch(r'[0-9a-f-]{36}', project)
            and str(uuid.UUID(project)) == project and project != desk_tracker.NOTES,
            'Select a project with its own worker.')


def binding(root, project, host):
    validate_project(project)
    require(host in desk_fleet.HOSTS, 'Unknown machine.')
    file = root / project / (host + '.json')
    require(file.resolve() == file and file.is_file() and file.stat().st_size <= 131072,
            'This assignment needs a verified project checkout on the worker.')
    record = json.loads(file.read_text(encoding='utf-8'))
    require(record['project'] == project and record['host'] == host and record['version'] == 1 and re.fullmatch('primary|[a-f0-9]{32}', record['slot'])
            and re.fullmatch(r'[a-f0-9]{64}', record['engine'])
            and re.fullmatch(r'[a-f0-9]{40}', record['head'])
            and re.fullmatch(r'[a-f0-9]{40}', record['base'])
            and re.fullmatch(r'[a-f0-9]{64}', record['config'])
            and re.fullmatch(r'[a-f0-9]{64}', record['scope'])
            and re.fullmatch(r'[a-f0-9]{64}', record['ownership'])
            and re.fullmatch(r'[\w.-]+/[\w.-]+', record['repository'])
            and re.fullmatch(r'[\w./-]{1,180}', record['branch']),
            'The saved release does not match this project or machine.')
    return record


def exchange(record, operation, grant=None, admit=None):
    """Run only our fixed client on an assigned host. No user-supplied shell text."""
    from desk_stage_notes import _file_query
    command = [shutil.which('az'), 'ssh', 'arc', '-g', 'Example-Arc-RG', '-n', record['host'],
               '--', '-T', '-o', 'BatchMode=yes', 'python3 -I -B -']
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(('OPENAI_', 'ANTHROPIC_', 'LINEAR_', 'CODEX_', 'GH_', 'GITHUB_'))}
    script = Path(__file__).with_name('desk_project_remote.py').read_text(encoding='utf-8')
    payload = json.dumps([record, operation, grant], allow_nan=False)
    if operation == 'run':
        # The fixed, operator-installed endpoint reads data only. No product paths,
        # browser arguments or commands are accepted by the SSH client.
        command[-1] = 'python3 -I -B ~/.local/share/runner-desk/verification.py'
        with subprocess.Popen(command, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True, encoding='utf-8',
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)) as proc:
            timer = threading.Timer(86700, proc.kill)
            timer.start()
            try:
                print(payload, file=proc.stdin, flush=True)
                while True:
                    packet = json.loads(proc.stdout.readline(16384))
                    if 'event' not in packet:
                        require(proc.wait(timeout=60) == 0, 'Worker closure unconfirmed.')
                        return packet
                    admit(packet['event'])
                    print(digest(packet['event']), file=proc.stdin, flush=True)
            finally:
                timer.cancel()
                if proc.poll() is None:
                    proc.kill()
    reply = _file_query(
        command, script.split('# Entry point for installed worker')[0] + '\nmain(*json.loads(' + repr(payload) + '))\n', env, 240)
    if reply.returncode or len(reply.stdout) > 262144:
        raise Hold('Worker unavailable. Check the Arc connection and project setup.')
    return json.loads(reply.stdout)


def live_tickets(project, tickets, completed=()):
    # Read-only, fresh at preview and again before authorization. The feature worker
    # never receives Linear credentials or authorizes publication.
    require(tickets and len(set(tickets)) == len(tickets), 'Reconcile the work list.')
    doc = """query($id:String!){issue(id:$id){identifier archivedAt assignee{id}
        project{id} state{type} labels(first:100){nodes{name} pageInfo{hasNextPage}}
        inverseRelations(first:100){nodes{type issue{identifier state{type}}} pageInfo{hasNextPage}}}}"""
    for ticket in tickets:
        require(re.fullmatch(r'[A-Z][0-9A-Z_]*-\d+', ticket), 'Missing Linear issue ID.')
        issue = desk_tracker.query(doc, id=ticket)['issue']
        require(issue and issue['identifier'] == ticket and (issue.get('project') or {}).get('id') == project
                and not issue['archivedAt'] and not issue['assignee'] and issue['state']['type'] == 'unstarted',
                'A selected Linear issue changed, is assigned or is outside this project.')
        for name in ('labels', 'inverseRelations'):
            require(not issue[name]['pageInfo']['hasNextPage'], 'Resolve incomplete Linear evidence.')
        labels = {x['name'].casefold() for x in issue['labels']['nodes']}
        require(not labels.intersection({'agent-blocked', 'needs-human-review', 'needs-owner',
                                         'high-risk', 'blocked', 'external-dep', 'proof-owed', 'needs owner',
                                         'checkpoint', 'agent-ready'}) and not any(t.startswith('⏸') for t in labels),
                'Resolve the Linear hold, risk or external claim before pickup.')
        require(all(x['type'] != 'blocks' or x['issue']['state']['type'] == 'completed'
                    or x['issue']['identifier'] in completed
                    for x in issue['inverseRelations']['nodes']), 'A Linear prerequisite is still open.')


class ProjectBuilds:
    def __init__(self, registry, runs, *, root=None, remote=exchange, tracker=live_tickets):
        self.registry, self.runs = registry, runs
        self.root = root or Path.home() / '.gwstack-runner/desk/projects'
        self.remote, self.tracker = remote, tracker
        self.lock = threading.RLock()
        self.views, self.offers = {}, {}

    def machines(self, project):
        validate_project(project)
        fleet = self.registry.read()
        return fleet['rev'], [m for m in fleet['machines'] if m['scope'] == 'project/' + project]

    def claimed(self, host):
        with closing(sqlite3.connect(self.registry.path)) as db:
            return bool(db.execute('SELECT 1 FROM claims WHERE machine=?', (host,)).fetchone())

    def view(self, project):
        # Read the assignment revision and its displayed state in the same transition.
        with self.lock:
            return self._view(project)

    def _view(self, project):
        rev, machines = self.machines(project)
        result = dict(project=project, machines=[{k:m[k] for k in ('host','model','effort')} for m in machines],
                      checks=[], tickets=[])
        if not machines:
            return dict(result, state='unassigned', reason='Assign a machine to this project.')
        with self.lock:
            state = self.views.get(project, {})
            if state and state.get('fleet') == rev:
                if state['state'] != 'ready' or state['validUntil'] > time.time():
                    return dict(result, **{k:v for k,v in state.items() if k != 'fleet'})
                self.offers.pop(project, None)
                self.views.pop(project, None)
        if any(self.claimed(m['host']) for m in machines):
            return dict(result, state='uncertain', reason='A machine has a claim. Reconcile it before retrying.')
        if not any((self.root/project/(m['host']+'.json')).is_file() for m in machines):
            return dict(result, state='unconfigured', reason='Assignment saved. The worker needs this project’s verified checkout, engine and checks.')
        return dict(result, state='idle', reason='Check this project before approving a build.')

    def assignment(self, project, host, revision):
        rev, machines = self.machines(project)
        found = [m for m in machines if m['host'] == host]
        require(self.runs.enabled and rev == revision and len(found) == 1 and host in desk_fleet.HOSTS,
                'Assignment changed. Check again.')
        m = found[0]
        require(type(m['paused']) is bool and type(m['profile']) is int and m['profile'] == 1, 'Select a Codex plan assignment.')
        return m

    def set_active(self, job, claim, expected, rev, active):
        """Only the holder of the exact assignment and job can change its standby state."""
        with closing(sqlite3.connect(self.registry.path)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            saved, data = db.execute('SELECT rev,data FROM config WHERE id=1').fetchone()
            require(not active or saved == rev, 'Assignment changed.')
            rows = json.loads(data)
            matches = [row for row in rows if row['host'] == expected['host']]
            require(len(matches)==1 and matches[0]==dict(expected, paused=active),
                    'Assignment changed during the claim.')
            require(db.execute('SELECT 1 FROM claims WHERE ticket=? AND machine=? AND token=? AND repo=? AND revision=?',
                               (job.key, expected['host'], claim, job.repo, job.revision)).fetchone(), 'Claim changed.')
            matches[0]['paused'] = not active
            db.execute('UPDATE config SET rev=rev+1, data=? WHERE id=1', (json.dumps(rows),))
            return saved+1

    def action(self, request):
        project, host, op = (request[k] for k in ('project','host','op'))
        require(op in ('check','start') and set(request) == {'project','host','op'} | ({'token'} if op=='start' else set()),
                'Unsupported request.')
        if project==readiness.PDF:
            return readiness.report(self.view(project))
        rev, _ = self.machines(project)
        with self.lock:
            current = self.views.get(project, {})
            if current.get('state') in ('checking','running','uncertain'):
                return self.view(project)
            try:
                self.assignment(project, host, rev)
                require(not self.claimed(host), 'Machine already claimed.')
                offer = self.offers.pop(project, None)
                if op == 'start':
                    require(offer and offer['host']==host and offer['rev']==rev and type(request['token']) is str
                            and secrets.compare_digest(request['token'], offer['token'])
                            and offer['validUntil'] > time.time(), 'Approval expired or changed. Check again.')
                self.views[project] = dict(fleet=rev, host=host, state='checking', reason='Rechecking worker and project.')
                threading.Thread(target=self.execute, args=(project, host, rev, offer if op=='start' else None),
                                 daemon=True).start()
            except Hold as exc:
                self.views[project] = dict(fleet=rev, state='held', reason=str(exc))
        return self.view(project)

    def execute(self, project, host, rev, offer):
        if project==readiness.PDF:
            return readiness.report(self.view(project))
        checks = []
        details = dict(fleet=rev, host=host, checks=checks)
        def show(state, reason, **fields):
            with self.lock:
                self.views[project] = dict(details, state=state, reason=reason, **fields)
        def passed(name, detail):
            checks.append(dict(name=name, ok=True, detail=detail))
        claim = job = None
        uncertain = activated = False
        try:
            row = self.assignment(project, host, rev)
            require(row['paused'] is True, 'Machine is already active.')
            passed('Assignment', host)
            record = binding(self.root, project, host)
            details.update(repository=record['repository'], branch=record['branch'], revision=record['head'])
            passed('Project release', record['head'][:10])
            probe = self.remote(record, 'check')
            require(probe.get('state') == 'ready', 'Worker preflight held. Check the checkout, base, approvals, subscription and verification inputs.')
            spec = probe['execution']
            require(all(spec[k] == record[k] for k in ('project','host','repository','branch','head','base','engine','config','scope'))
                    and spec['slot'] == row.get('slot','primary') and spec['targets']['ship'] ==
                    dict(model=row['model'], effort=row['effort']) and spec['provider']=='codex',
                    'Recheck the engine, account, model, revision and proof policy.')
            passed('Worker', 'Pinned code, plan login, spending controls and sandbox passed.')
            details['tickets'] = probe['tickets']
            require(probe['initial'] and set(probe['initial']) <= set(probe['tickets']), 'Check initial scope.')
            self.tracker(project, probe['initial'])
            passed('Linear', 'Selected issues and dependencies checked. No tracker writes.')
            self.assignment(project, host, rev)
            require(binding(self.root, project, host) == record, 'Release changed. Check again.')
            if not offer:
                until = int(time.time()) + 300
                item = dict(host=host, rev=rev, token=secrets.token_hex(24), validUntil=until,
                            expires=int(time.time())+86400, proof=digest([record, probe]))
                with self.lock:
                    self.offers[project] = item
                    show('ready', 'Local worker only. No publication or Linear changes.',
                         **{k:item[k] for k in ('token','validUntil','expires')})
                return
            require(offer['proof']==digest([record, probe]) and offer['validUntil']>time.time(),
                    'Preflight changed. Review again.')
            run = uuid.uuid4().hex
            grant = dict(execution=spec, run=run, active=True, approval='North Star local owner',
                         expires=offer['expires'])
            job = desk_dispatch.Work('feature-'+run, spec['repository'], spec['head'], ('.engine',))
            claim = self.runs.claims.acquire(host, job, {job}, set())
            require(claim, 'Machine or repository reserved.')
            self.assignment(project, host, rev)
            with self.lock:
                rev = self.set_active(job, claim, row, rev, True)
                activated = True
                details.update(run=run, fleet=rev)
                show('running', 'Worker authorized for this project.')
            uncertain = True
            def admit(event):
                self.assignment(project, host, rev)
                require(event['grant'] == digest(grant) and event['phase'] in ('pickup','integrate')
                        and event['ticket'] in probe['tickets'] and set(event['completed']) <= set(probe['tickets'])
                        and event['ticket'] not in event['completed'] and time.time() < grant['expires']
                        and binding(self.root, project, host) == record, 'Reconcile the live work list.')
                self.tracker(project, [event['ticket']], event['completed'])
            reply = self.remote(record, 'run', grant, admit)
            require(reply['run']==run and reply['grant']==digest(grant) and reply['closed'] is True and
                    reply['state'] in ('held','qa-ready') and type(reply['sessions']) is int and reply['sessions']>=0
                    and (spec['session_limit']=='continuous' or reply['sessions']<=spec['session_limit']),
                    'Check the worker receipt.')
            if reply['state']=='qa-ready':
                require(reply['sessions']>=2 and re.fullmatch('[0-9a-f]{40}',reply['head'])
                        and re.fullmatch('[0-9a-f]{64}',reply['proof']), 'Check final proof.')
            folder = self.root/project/'receipts'
            folder.mkdir(mode=0o700, exist_ok=True)
            with (folder/(run+'.json')).open('x', encoding='utf8') as stream:
                json.dump(dict(approval=dict(grant,active=False), receipt=reply), stream)
            with self.lock:
                details['fleet'] = self.set_active(job, claim, row, rev, False)
                activated = False
                require(self.runs.claims.release(job.key,claim), 'Confirm the machine release before retrying.')
                claim = None
                uncertain = False
                show(reply['state'], 'Independent verification passed.' if reply['state']=='qa-ready'
                     else 'Worker held. Review the run evidence.', revision=reply.get('head',spec['head']))
        except Exception as exc:
            reason = str(exc) if isinstance(exc, Hold) else 'Preflight unavailable. Check worker configuration and Linear access.'
            checks.append(dict(name='Verification',ok=False,detail=reason))
            show('uncertain' if uncertain else 'held', 'Receipt unconfirmed. Reconcile before retrying.' if uncertain else reason)
        finally:
            if activated:
                # A lost receipt is never a fresh launch opportunity.
                try:
                    details['fleet'] = self.set_active(job, claim, row, rev, False)
                except Exception:
                    pass
                uncertain = True
                show('uncertain', 'Worker receipt or release unconfirmed. Reconcile before retrying.')
            if claim and not uncertain and not self.runs.claims.release(job.key, claim):
                show('uncertain', 'Confirm the machine release before retrying.')
