"""Generic project control for North Star.

One Start and Pause for any configured project, a machine readiness checklist with fixes and
device-code sign-ins, hold reasons with unblock actions, a decisions inbox that writes to Linear
and plan.md, and a live run view with a concurrency control.

Projects are data in ~/.gwstack-runner/desk/projects.json, edited from the dashboard. Only the fixed
script in desk_control_remote.py travels over Arc. Config values and owner answers travel as JSON
data that the script parses, never as code.
"""
import json
import os
from pathlib import Path
import re
import threading
import time
import uuid

import desk_fleet
import desk_stage_notes

CONFIG = Path.home() / '.gwstack-runner' / 'desk' / 'projects.json'
SEED = Path(__file__).with_name('desk_projects.seed.json')
REMOTE = Path(__file__).with_name('desk_control_remote.py')
STATUS_TTL = 20
READY_TTL = 300
OWNER_LABELS = {'needs-owner', 'needs owner', 'owner-decision', 'owner decision', 'parked', 'decision'}
TEXT = re.compile(r'[^\x00-\x08\x0b-\x1f\x7f]*')


class Invalid(ValueError):
    pass


API_VERSION = 1
# Holds that make Start unsafe. Everything else is shown but does not disable Start.
BLOCKING = ('assignment', 'unreachable')


def fix_action(fix):
    """Readiness items carry 'login:<tool>' for a sign-in; anything else is re-checked."""
    if fix and fix.startswith('login:'):
        return dict(op='login', tool=fix.split(':', 1)[1], label='Sign in')
    return dict(op='ready', label='Check again')


def lifecycle(project, run, items, holds, inbox, ready):
    """The fields the Build & tests lifecycle page reads: preflight list, Start confirm, Needs-your-input cards.

    Shapes are documented in docs/north-star-control-api.md.
    """
    preflight = []
    for hold in holds:
        if hold['id'] in BLOCKING:
            preflight.append(dict(id=hold['id'], label={'assignment': 'Machine assignment',
                                                        'unreachable': 'Machine reachable'}[hold['id']],
                                  ok=False, required=True, detail=hold['reason'], fix=hold['fix']))
    for item in items:
        preflight.append(dict(id=item['id'], label=item['label'], ok=bool(item['ok']),
                              required=bool(item.get('required', True)), detail=item.get('detail', ''),
                              fix=None if item['ok'] else fix_action(item.get('fix'))))
    if not items and not any(p['id'] == 'unreachable' for p in preflight):
        preflight.append(dict(id='checking', label='Machine readiness', ok=False, required=True,
                              detail=(ready or {}).get('error') or 'Checking the machine…',
                              fix=dict(op='ready', label='Check again')))
    failing = [p for p in preflight if p['required'] and not p['ok']]
    running = run.get('state') == 'running'
    waiting = [d for d in inbox if not d.get('pending')]
    can_start = not failing and not running and run.get('state') not in ('checking', 'unknown')
    confirm = dict(title=('Resume ' if run.get('state') == 'paused' else 'Start ') + project['name'],
                   host=project['host'], home=project['home'], spell=project['spell'], launcher=project['launcher'],
                   brief=project['brief'], agents=run.get('concurrency'), resumes=run.get('state') == 'paused',
                   command=project['launcher'] + ' <name> spell ' + project['spell'] + ' <brief>',
                   pendingDecisions=sum(1 for d in inbox if d.get('pending')), openDecisions=len(waiting),
                   notes=[n for n in (
                       'Recorded decisions are written to the plan first.' if any(d.get('pending') for d in inbox) else '',
                       str(len(waiting)) + ' open decision(s) stay parked until answered.' if waiting else '',
                   ) if n])
    cards = []
    for d in inbox:
        cards.append(dict(id='decision:' + d['id'], kind='decision', ticket=d['id'], title=d['title'] or d['id'],
                          source=d['source'], url=d.get('url') or '', pending=bool(d.get('pending')),
                          detail='Answer recorded. It reaches the plan at the next Start.' if d.get('pending') else
                          'Your answer goes to Linear as a comment and into plan.md under Owner decisions.',
                          action=None if d.get('pending') else dict(op='decide', ticket=d['id'], label='Record decision',
                                                                    answer=True)))
    for hold in holds:
        if hold['id'] in BLOCKING or hold['id'].startswith('ready:') or hold['id'] == 'decisions':
            continue
        action = dict(hold['fix'], answer=False)
        if action['op'] == 'concurrency':
            action['value'] = max(1, int(run.get('concurrency') or 2) - 1)
        cards.append(dict(id='hold:' + hold['id'], kind='hold', title=hold['reason'], detail='',
                          soft=bool(hold.get('soft')), action=action))
    return dict(preflight=preflight, canStart=can_start,
                startBlocked='' if can_start else 'Already running.' if running else
                (failing[0]['label'] + ': ' + failing[0]['detail']) if failing else run.get('reason', ''),
                confirm=confirm, needsInput=cards)


def need(ok, reason='invalid'):
    if not ok:
        raise Invalid(reason)


def clean_text(value, limit):
    need(isinstance(value, str), 'text')
    value = value.strip()
    need(0 < len(value) <= limit and TEXT.fullmatch(value), 'text')
    return value


def validate(key, data):
    need(isinstance(data, dict), 'config')
    need(str(uuid.UUID(key)) == key, 'project')
    project = dict(
        name=clean_text(data.get('name', ''), 80),
        host=data.get('host'),
        home=data.get('home'),
        spell=data.get('spell', 'ship'),
        brief=clean_text(data.get('brief', ''), 2000),
        launcher=data.get('launcher', 'run.sh'),
    )
    need(project['host'] in desk_fleet.HOSTS, 'host')
    need(isinstance(project['home'], str) and
         re.fullmatch(r'~/[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*', project['home']) and
         '..' not in project['home'].split('/'), 'home')
    need(project['spell'] in ('ship', 'sweep', 'ticket'), 'spell')
    need(isinstance(project['launcher'], str) and re.fullmatch(r'[A-Za-z0-9._-]{1,40}', project['launcher']), 'launcher')
    return project


class Projects:
    """Owner-edited project table. A missing file starts from the bundled seed."""

    def __init__(self, path=CONFIG, seed=SEED):
        self.path = Path(path)
        self.seed = Path(seed)
        self.lock = threading.Lock()

    def read(self):
        with self.lock:
            source = self.path if self.path.is_file() else self.seed
            try:
                raw = json.loads(source.read_text(encoding='utf-8-sig'))
            except (OSError, ValueError):
                return {}
            projects = {}
            for key, value in (raw.get('projects') or {}).items() if isinstance(raw, dict) else []:
                try:
                    projects[key] = validate(key, value)
                except (Invalid, ValueError, TypeError):
                    continue
            return projects

    def get(self, key):
        return self.read().get(key)

    def save(self, key, data):
        project = validate(key, data)
        current = self.read()
        with self.lock:
            current[key] = project
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps(dict(version=1, projects=current), indent=2), encoding='utf-8')
            os.replace(tmp, self.path)
        return project


def remote_call(arc, host, op, timeout=90, **args):
    code = REMOTE.read_text(encoding='utf-8') + '\nmain(json.loads(' + repr(json.dumps(dict(args, op=op))) + '))\n'
    out = arc(code, timeout=timeout, file_stdio=True, host=host)
    result = json.loads(out.strip().splitlines()[-1])
    need(isinstance(result, dict) and 'error' not in result, 'remote')
    return result


class Linear:
    """The one write path to Linear from North Star: comments and labels on owner decisions."""

    ISSUES = """
query Decisions($project:ID!,$after:String){
  issues(first:80,after:$after,filter:{project:{id:{eq:$project}},state:{type:{nin:["completed","canceled"]}}}){
    pageInfo{hasNextPage endCursor}
    nodes{id identifier title url state{name type} labels(first:25){nodes{id name}}}
  }
}"""
    COMMENT = 'mutation($id:String!,$body:String!){commentCreate(input:{issueId:$id,body:$body}){success}}'
    LABELS = 'mutation($id:String!,$labels:[String!]){issueUpdate(id:$id,input:{labelIds:$labels}){success}}'

    def __init__(self, query=None):
        if query is None:
            import desk_tracker
            query = desk_tracker.query
        self.query = query

    def owner_issues(self, project):
        rows, after = [], None
        for _ in range(10):
            page = self.query(self.ISSUES, project=project, after=after)['issues']
            for node in page['nodes']:
                labels = [l for l in node['labels']['nodes']]
                state = (node.get('state') or {}).get('name', '')
                if any(l['name'].lower() in OWNER_LABELS for l in labels) or state.lower() in ('parked', 'needs owner', 'blocked'):
                    rows.append(dict(id=node['identifier'], uuid=node['id'], title=node['title'][:200], url=node['url'],
                                     state=state, labels=[l['name'] for l in labels], labelIds=[l['id'] for l in labels]))
            if not page['pageInfo']['hasNextPage']:
                break
            after = page['pageInfo']['endCursor']
        return rows

    def answer(self, issue, text):
        self.query(self.COMMENT, id=issue['uuid'], body='**Owner decision (from North Star)**\n\n' + text)
        keep = [i for i, name in zip(issue['labelIds'], issue['labels']) if name.lower() not in OWNER_LABELS]
        if len(keep) != len(issue['labelIds']):
            self.query(self.LABELS, id=issue['uuid'], labels=keep)


class Control:
    def __init__(self, projects=None, arc=None, linear=None, fleet=None, clock=time.time):
        self.projects = projects or Projects()
        self.arc = arc or desk_stage_notes.arc
        self.linear = linear or Linear()
        self.fleet = fleet
        self.clock = clock
        self.lock = threading.Lock()
        self.status = {}
        self.ready = {}
        self.decisions = {}
        self.logins = {}
        self.busy = set()

    # ------------------------------------------------------------- background reads

    def _refresh(self, kind, key, fn):
        name = kind + '/' + key
        with self.lock:
            if name in self.busy:
                return
            self.busy.add(name)

        def work():
            try:
                value = dict(fn(), at=self.clock())
            except Exception as exc:  # A failed read is shown as unreachable, never as a pass.
                value = dict(error='unreachable' if not isinstance(exc, Invalid) else str(exc), at=self.clock())
            with self.lock:
                getattr(self, kind)[key] = value
                self.busy.discard(name)
        threading.Thread(target=work, daemon=True).start()

    def _cached(self, kind, key, ttl, fn, fresh=False):
        with self.lock:
            value = getattr(self, kind).get(key)
        if fresh or not value or self.clock() - value['at'] > ttl:
            self._refresh(kind, key, fn)
        with self.lock:
            return getattr(self, kind).get(key), (kind + '/' + key) in self.busy

    def wait(self, timeout=120):
        end = time.time() + timeout
        while time.time() < end:
            with self.lock:
                if not self.busy:
                    return True
            time.sleep(0.02)
        return False

    # ------------------------------------------------------------- view

    def assigned(self, key):
        """Machines the fleet assigns to this project. The project's own host comes first."""
        try:
            machines = (self.fleet() if self.fleet else {}).get('machines', [])
        except Exception:
            machines = []
        return [m['host'] for m in machines if m.get('scope') == 'project/' + key]

    def view(self, key, fresh=False):
        project = self.projects.get(key)
        if not project:
            hosts = self.assigned(key)
            setup = dict(id='unconfigured', reason='Set up how North Star starts this project.',
                         fix=dict(op='configure', label='Set up project'))
            return dict(api=API_VERSION, project=key, configured=False, hosts=desk_fleet.HOSTS,
                        suggested=hosts[0] if hosts else '', holds=[setup],
                        preflight=[dict(id='unconfigured', label='Project setup', ok=False, required=True,
                                        detail=setup['reason'], fix=setup['fix'])],
                        canStart=False, startBlocked=setup['reason'], confirm=None,
                        needsInput=[dict(id='hold:unconfigured', kind='hold', title=setup['reason'], detail='',
                                         soft=False, action=dict(setup['fix'], answer=False))])
        host = project['host']
        status, checking = self._cached('status', key, STATUS_TTL,
                                        lambda: remote_call(self.arc, host, 'status', home=project['home']), fresh)
        ready, readying = self._cached('ready', host + '|' + project['home'], READY_TTL,
                                       lambda: remote_call(self.arc, host, 'readiness', home=project['home']), fresh)
        decisions, deciding = self._cached('decisions', key, 120, lambda: dict(items=self.linear.owner_issues(key)), fresh)
        run = self.run_view(status)
        items = (ready or {}).get('items') or []
        inbox = self.inbox(status, decisions)
        public = {k: project[k] for k in ('name', 'host', 'home', 'spell', 'brief', 'launcher')}
        assigned = self.assigned(key)
        holds = self.holds(project, run, status, ready, inbox, assigned)
        view = dict(api=API_VERSION, project=key, configured=True, config=public, run=run,
                    checking=checking or readying or deciding,
                    readiness=dict(items=items, checked=(ready or {}).get('checked'),
                                   error=(ready or {}).get('error')),
                    holds=holds, decisions=inbox, logins={t: v for (h, t), v in self.logins.items() if h == host},
                    assigned=assigned, hosts=desk_fleet.HOSTS)
        return view | lifecycle(project, run, items, holds, inbox, ready)

    def run_view(self, status):
        if not status:
            return dict(state='checking', reason='Reading the machine…')
        if status.get('error'):
            return dict(state='unknown', reason='Could not reach the machine. Check its Arc connection.')
        ship = status.get('ship') or {}
        running = status.get('running')
        state = 'running' if running else 'paused' if status.get('paused') else 'idle'
        working = ship.get('state') not in (None, '', 'stopped', 'done', 'failed', 'held')
        reason = (('Working: ' + str(ship['state']) + '.' if working else 'Working.') if running else
                  'Paused. Start resumes it.' if state == 'paused' else
                  ('Last run: ' + str(ship.get('state')) + '. ' + str(ship.get('reason') or '')).strip() if ship else
                  'Ready to start.')
        keep = ('agents', 'tickets', 'total', 'done', 'eta', 'started', 'log', 'tail', 'rateLimits', 'concurrency',
                'override', 'liveConcurrency', 'head', 'checked')
        return dict(state=state, reason=reason, ship={k: ship.get(k) for k in
                                                      ('state', 'reason', 'branch', 'head', 'builds', 'sweeps', 'reviews',
                                                       'sessions', 'cost_usd', 'updated_at') if k in ship},
                    **{k: status.get(k) for k in keep})

    def inbox(self, status, decisions):
        items = {}
        for row in (decisions or {}).get('items') or []:
            items[row['id']] = dict(id=row['id'], title=row['title'], url=row['url'], source='linear',
                                    state=row['state'], labels=row['labels'])
        for row in (status or {}).get('parked') or []:
            items.setdefault(row['id'], dict(id=row['id'], title=row.get('title', ''), url='', source='plan',
                                             state='parked', labels=[]))
            items[row['id']]['plan'] = True
        pending = {p.get('ticket') for p in (status or {}).get('pending') or []}
        for item in items.values():
            item['pending'] = item['id'] in pending
        question = (status or {}).get('needsOwner') or ''
        result = sorted(items.values(), key=lambda x: x['id'])
        if question:
            result.insert(0, dict(id='run', title=question, url='', source='report', state='needs owner', labels=[],
                                  pending='run' in pending))
        return result

    def holds(self, project, run, status, ready, inbox, assigned):
        holds = []
        host = project['host']
        if assigned and host not in assigned:
            holds.append(dict(id='assignment', reason='Machines assigns this project to ' + ', '.join(assigned) +
                              ', but Start uses ' + host + '.', fix=dict(op='configure', label='Change machine')))
        if run['state'] == 'unknown':
            holds.append(dict(id='unreachable', reason=host + ' did not answer. Check that it is on and connected to Arc.',
                              fix=dict(op='refresh', label='Check again')))
        for item in (ready or {}).get('items') or []:
            if not item['ok'] and item.get('required', True):
                fix = item.get('fix')
                holds.append(dict(id='ready:' + item['id'], reason=item['label'] + ': ' + item['detail'],
                                  fix=dict(op='login', tool=fix.split(':')[1], label='Sign in') if fix and fix.startswith('login:')
                                  else dict(op='ready', label='Check again')))
        if run['state'] == 'paused':
            holds.append(dict(id='paused', reason='The run is paused.', fix=dict(op='start', label='Resume')))
        status = status or {}
        for name, data in (status.get('holds') or {}).items():
            text = {'review-hold': 'A pull request is waiting for owner review', 'sweep-hold': 'A sweep finding is waiting'}[name]
            holds.append(dict(id=name, reason=text + (': ' + data['summary'] if data.get('summary') else '.'),
                              detail=data, fix=dict(op='unhold', hold=name, label='Mark reviewed')))
        engine_run = status.get('run') or {}
        if engine_run.get('state') in ('paused', 'stopped') and run['state'] != 'running':
            holds.append(dict(id='run-stopped', reason='The plan is ' + engine_run['state'] +
                              (': ' + engine_run.get('stop_reason') if engine_run.get('stop_reason') else '.'),
                              fix=dict(op='unhold', hold='run-stopped', label='Clear and allow work')))
        ship = status.get('ship') or {}
        if (run['state'] == 'idle' and ship.get('state') in ('stopped', 'blocked', 'held') and ship.get('reason')
                and not status.get('holds')):
            holds.append(dict(id='last-stop', reason='The last run stopped: ' + str(ship['reason'])[:300],
                              fix=dict(op='start', label='Start again')))
        waiting = [d for d in inbox if not d.get('pending')]
        if waiting:
            holds.append(dict(id='decisions', reason=(str(len(waiting)) + ' tickets need' if len(waiting) != 1 else '1 ticket needs') +
                              ' your decision.', fix=dict(op='decisions', label='Answer'), soft=True))
        limits = (status.get('rateLimits') or {}).get('count') or 0
        if run['state'] == 'running' and limits:
            holds.append(dict(id='rate-limits', reason=str(limits) + (' rate-limit message' if limits == 1 else ' rate-limit messages') + ' in the latest log.',
                              fix=dict(op='concurrency', label='Lower concurrency'), soft=True))
        return holds

    # ------------------------------------------------------------- actions

    def action(self, packet):
        op = packet.get('op')
        key = packet.get('project')
        if op == 'configure':
            need(set(packet) == {'op', 'project', 'config'}, 'invalid')
            project = self.projects.save(key, packet['config'])
            self.forget(key)
            return self.view(key, fresh=True) | dict(saved=project['name'])
        project = self.projects.get(key)
        need(project is not None, 'unconfigured')
        host, home = project['host'], project['home']
        call = lambda name, timeout=90, **args: remote_call(self.arc, host, name, timeout=timeout, home=home, **args)
        if op in ('refresh', 'ready'):
            need(set(packet) == {'op', 'project'}, 'invalid')
            return self.view(key, fresh=True)
        if op == 'start':
            need(set(packet) == {'op', 'project'}, 'invalid')
            problems = [h for h in self.holds(project, self.run_view(self.status.get(key)), self.status.get(key),
                                              self.ready.get(host + '|' + home), [], self.assigned(key))
                        if h['id'].startswith('ready:') or h['id'] in ('unreachable', 'assignment')]
            need(not problems, 'not-ready')
            result = call('start', timeout=120, spell=project['spell'], brief=project['brief'], launcher=project['launcher'])
        elif op == 'pause':
            need(set(packet) == {'op', 'project'}, 'invalid')
            result = call('pause')
        elif op == 'concurrency':
            need(set(packet) == {'op', 'project', 'value'} and type(packet['value']) is int and 1 <= packet['value'] <= 12, 'invalid')
            result = call('concurrency', value=packet['value'])
        elif op == 'unhold':
            need(set(packet) == {'op', 'project', 'hold'} and packet['hold'] in ('review-hold', 'sweep-hold', 'paused', 'run-stopped'), 'invalid')
            result = call('unhold', hold=packet['hold'])
        elif op == 'decide':
            need(set(packet) == {'op', 'project', 'ticket', 'answer'}, 'invalid')
            answer = clean_text(packet['answer'], 1500)
            ticket = packet['ticket']
            need(isinstance(ticket, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,40}', ticket), 'ticket')
            issue = next((i for i in (self.decisions.get(key) or {}).get('items') or [] if i['id'] == ticket), None)
            parked = any(p['id'] == ticket for p in (self.status.get(key) or {}).get('parked') or []) or ticket == 'run'
            need(issue or parked, 'ticket')
            linear = False
            if issue:
                self.linear.answer(issue, answer)
                linear = True
            result = dict(call('decide', ticket=ticket, answer=answer), linear=linear)
        elif op in ('login', 'login-poll', 'login-send'):
            tool = packet.get('tool')
            need(tool in ('gh', 'claude', 'codex'), 'invalid')
            if op == 'login':
                need(set(packet) == {'op', 'project', 'tool'}, 'invalid')
                result = remote_call(self.arc, host, 'login_start', timeout=60, tool=tool)
            elif op == 'login-poll':
                need(set(packet) == {'op', 'project', 'tool'}, 'invalid')
                result = remote_call(self.arc, host, 'login_read', timeout=40, tool=tool)
            else:
                need(set(packet) == {'op', 'project', 'tool', 'code'} and isinstance(packet['code'], str), 'invalid')
                code = packet['code'].strip()
                need(re.fullmatch(r'[A-Za-z0-9#_.~+/=-]{4,600}', code), 'code')
                result = remote_call(self.arc, host, 'login_send', timeout=40, tool=tool, text=code)
            with self.lock:
                self.logins[(host, tool)] = dict(result, at=self.clock())
            if result.get('state') == 'done':
                self.forget(key, ready=True)
            return dict(project=key, login=result)
        else:
            raise Invalid('invalid')
        self.forget(key, ready=op == 'start')
        return dict(self.view(key, fresh=True), result=result)

    def forget(self, key, ready=False):
        with self.lock:
            self.status.pop(key, None)
            self.decisions.pop(key, None)
            if ready:
                project = self.projects.get(key)
                if project:
                    self.ready.pop(project['host'] + '|' + project['home'], None)
