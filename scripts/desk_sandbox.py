"""North Star sandbox: the real dashboard and server on a spare port with a simulated worker.

No Arc, Linear, GitHub or model calls. Use it to drive the dashboard end to end (Playwright sweeps,
manual checks) without touching the live dashboard or a real machine:

    python -B scripts/desk_sandbox.py --port 8798

The simulated worker runs the real desk_control_remote.py functions against a temporary project
folder, with process, sign-in and CLI checks faked. Two synthetic projects: "Sandbox Alpha" is set up
with blockers to clear, "Sandbox Beta" is not set up yet.
"""
import argparse
import ast
import contextlib
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runner'))

remote = None  # desk_control_remote, imported in main() after HOME points at the sandbox.

TEAM = '11111111-1111-4111-8111-111111111111'
ALPHA = '22222222-2222-4222-8222-222222222222'
BETA = '33333333-3333-4333-8333-333333333333'

PLAN = """# Sandbox plan

## Milestone 0

| id | title | department | blocked_by | state |
|----|-------|------------|------------|-------|
| M0-01 | Skeleton | code | none | done |
| M0-02 | Import screen | code | M0-01 | todo |
| M0-03 | Choose rounding rule | code | none | parked |
| M0-04 | Export | code | M0-02 | todo |
"""


class Worker:
    """One simulated machine. Holds sign-in state and the fake runner process."""

    def __init__(self, base, scenario):
        self.base = Path(base)
        self.home = self.base / 'alpha-run'
        self.signed = {'gh': scenario == 'ready', 'claude': True, 'codex': False}
        self.running = False
        self.reads = {}
        self.lock = threading.Lock()
        self.calls = threading.Lock()  # remote.main patches module globals and stdout
        repo = self.repo = self.home / 'app'
        (repo / '.git').mkdir(parents=True)
        (repo / '.engine').mkdir()
        (self.home / 'logs').mkdir()
        (self.home / 'state').mkdir()
        (self.home / 'run.sh').write_text('#!/bin/sh\n', encoding='utf-8')
        (self.home / 'runner.yaml').write_text('provider: claude\nstate_dir: ' + str(self.home / 'state').replace('\\', '/') +
                                               '\nrepo: ' + str(repo).replace('\\', '/') + '\n', encoding='utf-8')
        (self.home / '.env').write_text('LINEAR_API_KEY=sandbox\n', encoding='utf-8')
        (repo / '.engine' / 'plan.md').write_text(PLAN, encoding='utf-8')
        (repo / '.engine' / 'config.yaml').write_text('swarm:\n  max_agents: 4\n', encoding='utf-8')
        tickets = [dict(id=f'M0-{i:02d}', title=t, state=s) for i, (t, s) in
                   enumerate([('Skeleton', 'done'), ('Import screen', 'todo'), ('Choose rounding rule', 'parked'),
                              ('Export', 'todo'), ('Totals', 'todo'), ('Errors', 'todo')], 1)]
        self.write_status(dict(run=dict(state='running', stop_reason=''), agents=[], tickets=tickets, followups=[]))
        if scenario != 'ready':
            (self.home / 'state' / 'review-hold.json').write_text(json.dumps(
                dict(branch='feature/sandbox', head='a' * 40, summary='PR #12 touches shared files and needs your review.')), encoding='utf-8')
            (self.home / 'state' / 'ship.json').write_text(json.dumps(
                dict(state='stopped', reason='Waiting for owner review of PR #12.', builds=2, sweeps=1, reviews=1, head='a' * 40)), encoding='utf-8')
        threading.Thread(target=self.tick, daemon=True).start()

    def status_path(self):
        return self.repo / '.engine' / 'status.json'

    def write_status(self, data):
        self.status_path().write_text(json.dumps(data, indent=2), encoding='utf-8')

    def tick(self):
        step = 0
        while True:
            time.sleep(3)
            with self.lock:
                if not self.running:
                    continue
                if (self.home / 'state' / 'paused').exists():
                    self.running = False
                    self.log('Paused. Resume when ready.')
                    continue
                data = json.loads(self.status_path().read_text(encoding='utf-8'))
                step += 1
                todo = [t for t in data['tickets'] if t['state'] in ('todo', 'in_progress')]
                if todo:
                    todo[0]['state'] = 'done' if todo[0]['state'] == 'in_progress' else 'in_progress'
                now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
                active = [t for t in data['tickets'] if t['state'] == 'in_progress']
                data['agents'] = [dict(id=f'builder-{i+1}', role='owner', department='code', ticket=t['id'],
                                       model='claude-opus-5-5', state='working', started_at=now, updated_at=now)
                                  for i, t in enumerate(active)] + [dict(id='qa-1', role='qa', department='qa', ticket='',
                                                                          model='claude-sonnet-5-5', state='waiting',
                                                                          started_at=now, updated_at=now)]
                self.write_status(data)
                self.log('dispatch step %d' % step)
                if step % 4 == 0:
                    self.log('API error 429: rate limit reached, retrying in 20s')
                if not todo:
                    self.running = False
                    (self.home / 'state' / 'ship.json').write_text(json.dumps(dict(state='done', reason='All tickets done.')), encoding='utf-8')

    def log(self, line):
        logs = sorted((self.home / 'logs').iterdir())
        path = logs[-1] if logs else self.home / 'logs' / 'ship-sandbox.log'
        with path.open('a', encoding='utf-8') as fh:
            fh.write(time.strftime('%H:%M:%S ') + line + '\n')

    # ---- fakes for desk_control_remote

    def processes(self, root):
        return ['4242 python3 gwstack_runner.py spell ship'] if self.running and str(self.home) in root else []

    def which(self, name):
        return '/usr/bin/' + name if name in ('git', 'gh', 'claude') else None

    def run(self, cmd, timeout=20, cwd=None):
        if cmd[:2] == ['gh', 'auth']:
            return (0, 'Logged in') if self.signed['gh'] else (1, 'not logged in')
        if cmd[:2] == ['claude', 'auth']:
            return (0, json.dumps(dict(authMethod='claude.ai'))) if self.signed['claude'] else (1, json.dumps(dict(authMethod='none')))
        if cmd[0] == 'git' and 'log' in cmd:
            return 0, 'a' * 40 + ' Sandbox head'
        if cmd[0] == 'git':
            return 0, ''
        return 127, ''

    def start(self, args):
        with self.lock:
            self.running = True
            log = self.home / 'logs' / (args[1] + '.log')
            log.write_text('started ' + args[1] + '\n', encoding='utf-8')

    def login(self, tool, op, text=''):
        n = self.reads.get(tool, 0)
        waiting = dict(tool=tool, state='running', needsCode=tool == 'claude',
                       url='https://github.com/login/device' if tool == 'gh' else 'https://claude.ai/oauth/authorize?sandbox=1',
                       code='ABCD-1234' if tool == 'gh' else '', tail='Waiting for sign-in')
        if op == 'start':
            self.reads[tool] = 0
            return waiting
        if op == 'send':
            self.signed[tool] = True
            return dict(tool=tool, state='done', url='', code='', needsCode=False, tail='Login successful')
        self.reads[tool] = n + 1
        if tool == 'gh' and n >= 2:
            self.signed[tool] = True
            return dict(tool=tool, state='done', url='', code='', needsCode=False, tail='Logged in as sandbox')
        return waiting if not self.signed[tool] else dict(tool=tool, state='done')

    def arc(self, code, timeout=100, *, file_stdio=False, host=None):
        literal = re.fullmatch(r"main\(json\.loads\((.+)\)\)", code.rstrip().splitlines()[-1]).group(1)
        args = json.loads(ast.literal_eval(literal))
        time.sleep(0.4)  # Feel like a remote call.
        if host == 'minisforum3':
            raise RuntimeError('Arc relay unavailable')
        op = args['op']
        if op.startswith('login_'):
            return json.dumps(self.login(args['tool'], {'login_start': 'start', 'login_read': 'read', 'login_send': 'send'}[op], args.get('text', '')))
        args['home'] = '~/alpha-run'
        out = io.StringIO()
        with self.calls, patched(remote, processes=self.processes, which=self.which, run=self.run,
                     home_dir=lambda home: str(self.home), supports_override=lambda root: True,
                     spawn=lambda cmd, **kw: self.start(cmd[2:])), \
                contextlib.redirect_stdout(out):
            remote.main(args)
        return out.getvalue()


@contextlib.contextmanager
def patched(target, **values):
    old = {k: getattr(target, k) for k in values}
    for k, v in values.items():
        setattr(target, k, v)
    try:
        yield
    finally:
        for k, v in old.items():
            setattr(target, k, v)


class FakeLinear:
    def __init__(self):
        self.issues = [dict(id='SBX-7', uuid='44444444-4444-4444-8444-444444444444', title='Which rounding rule applies to half hours?',
                            url='https://linear.app/sandbox/issue/SBX-7', state='Todo', labels=['needs-owner'],
                            labelIds=['l1'])]
        self.comments = []

    def owner_issues(self, project):
        return [dict(i) for i in self.issues] if project == ALPHA else []

    def answer(self, issue, text):
        self.comments.append((issue['id'], text))
        self.issues = [i for i in self.issues if i['id'] != issue['id']]


def install_fakes(desk_module, tracker, catalog, fleet):
    tracker.workspace = lambda: dict(viewer=dict(id='sandbox-user', name='Sandbox Owner'),
                                     teams=[dict(id=TEAM, name='sandbox', key='SBX', icon=None, color='#888')])
    tracker.projects = lambda team: dict(projects=[dict(id=ALPHA, name='Sandbox Alpha', url='', icon=None, color='#c66', status=dict(name='Started')),
                                                   dict(id=BETA, name='Sandbox Beta', url='', icon=None, color='#66c', status=dict(name='Planned'))])
    tracker.summary = lambda mode, key: dict(counts={'Todo': 2}, total=2, stale=0, probes=[], stats=dict(days=[], median=None, p90=None, cycles=[]),
                                             issues=[dict(id='SBX-7', uuid='44444444-4444-4444-8444-444444444444', title='Which rounding rule applies to half hours?',
                                                          status='Todo', kind='unstarted', tagged=False, ready=False, high=False, action='Decision', bug=False,
                                                          review=False, url='https://linear.app/sandbox/issue/SBX-7', priority=2,
                                                          team=dict(id=TEAM, name='sandbox'), project=dict(id=ALPHA, name='Sandbox Alpha'), assignee=None)])
    tracker.resources = lambda key: dict(links=[], url='')
    tracker.detail = lambda key: dict(id=key, url='', description='', comments=[], attachments=[], documents=[])
    catalog.catalog = lambda key: dict(repos=[], images=[], links=[], defaults=[], labels={})
    fleet.arc = lambda: dict(machines=[])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--port', type=int, default=8798)
    parser.add_argument('--scenario', choices=('blocked', 'ready'), default='blocked')
    args = parser.parse_args()
    if args.port in (8794, 8797):
        parser.error('Ports 8794 and 8797 belong to North Star itself. Pick another.')
    base = Path(tempfile.mkdtemp(prefix='north-star-sandbox-'))
    # Every module that reads ~/.gwstack-runner at import time sees the empty sandbox home instead.
    os.environ['HOME'] = os.environ['USERPROFILE'] = str(base / 'home')
    global remote
    import desk_control_remote as remote
    import desk_stage_notes
    worker = Worker(base, args.scenario)
    desk_stage_notes.arc = worker.arc
    import runner_desk
    import desk_tracker
    import desk_catalog
    import desk_fleet
    install_fakes(runner_desk, desk_tracker, desk_catalog, desk_fleet)
    db = base / 'desk' / 'pilot.db'
    db.parent.mkdir(parents=True)
    (db.parent / 'projects.json').write_text(json.dumps(dict(version=1, projects={ALPHA: dict(
        name='Sandbox Alpha', host='minisforum1', home='~/alpha-run', spell='ship', launcher='run.sh',
        brief='Build the sandbox plan. Never touch main.')})), encoding='utf-8')
    with ThreadingHTTPServer(('127.0.0.1', args.port), runner_desk.Handler) as server:
        server.desk = runner_desk.Desk(db, False)
        server.desk.control.arc = worker.arc
        server.desk.control.linear = FakeLinear()
        print(f'http://127.0.0.1:{server.server_port}/  (sandbox data in {base})', flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
