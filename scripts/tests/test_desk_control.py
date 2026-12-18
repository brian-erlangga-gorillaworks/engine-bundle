"""Project control: config validation, the worker script on a real temp folder, holds and actions.

No Arc, Linear or model calls. The worker script runs locally with processes and CLIs faked.
"""
import ast
import contextlib
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'runner'))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import desk_control as control  # noqa: E402
import desk_control_remote as remote  # noqa: E402

LOCK = threading.Lock()
KEY = '22222222-2222-4222-8222-222222222222'
PLAN = """# Plan

## Milestone 0

| id | title | department | blocked_by | state |
|----|-------|------------|------------|-------|
| M0-01 | Skeleton | code | none | done |
| M0-02 | Rounding | code | none | parked |
"""


class Worker:
    """Runs the real worker script against a temp project folder."""

    def __init__(self, root):
        self.home = Path(root) / 'proj'
        self.repo = self.home / 'app'
        (self.repo / '.git').mkdir(parents=True)
        (self.repo / '.engine').mkdir()
        (self.home / 'state').mkdir()
        (self.home / 'logs').mkdir()
        (self.home / 'run.sh').write_text('#!/bin/sh\n')
        (self.home / 'runner.yaml').write_text('provider: claude\n')
        (self.repo / '.engine' / 'plan.md').write_text(PLAN, encoding='utf-8')
        (self.repo / '.engine' / 'status.json').write_text(json.dumps(dict(
            run=dict(state='running'), agents=[dict(id='b1', role='owner', state='working', ticket='M0-02')],
            tickets=[dict(id='M0-01', state='done'), dict(id='M0-02', state='parked'), dict(id='M0-03', state='todo')])))
        self.running = False
        self.signed = {'gh': False, 'claude': True}
        self.started = []
        self.calls = []

    def run(self, cmd, timeout=20, cwd=None):
        if cmd[:2] == ['gh', 'auth']:
            return (0, '') if self.signed['gh'] else (1, 'no')
        if cmd[:2] == ['claude', 'auth']:
            return 0, json.dumps(dict(authMethod='claude.ai' if self.signed['claude'] else 'none'))
        return (0, '') if cmd[0] == 'git' else (127, '')

    def arc(self, code, timeout=100, *, file_stdio=False, host=None):
        last = code.rstrip().splitlines()[-1]
        args = json.loads(ast.literal_eval(re.fullmatch(r'main\(json\.loads\((.+)\)\)', last).group(1)))
        self.calls.append((host, dict(args)))
        out = io.StringIO()
        # Control polls from background threads; patches must not interleave across them.
        with LOCK, patch.object(remote, 'processes', lambda root: ['1 python gwstack_runner.py'] if self.running else []), \
                patch.object(remote, 'run', self.run), \
                patch.object(remote, 'which', lambda n: '/usr/bin/' + n if n in ('git', 'gh', 'claude') else None), \
                patch.object(remote, 'home_dir', lambda home: str(self.home)), \
                patch.object(remote, 'spawn', lambda cmd, **kw: self.started.append((cmd, kw))), \
                contextlib.redirect_stdout(out):
            remote.main(args)
        return out.getvalue()


class FakeLinear:
    def __init__(self):
        self.answers = []
        self.issues = [dict(id='SBX-7', uuid='u7', title='Pick a rule', url='https://linear.app/x/issue/SBX-7', state='Todo',
                            labels=['needs-owner', 'bug'], labelIds=['l1', 'l2'])]

    def owner_issues(self, project):
        return self.issues

    def answer(self, issue, text):
        self.answers.append((issue['id'], text))


class ControlTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.worker = Worker(self.tmp)
        self.projects = control.Projects(self.tmp / 'projects.json', self.tmp / 'missing-seed.json')
        self.linear = FakeLinear()
        self.fleet = dict(machines=[dict(host='minisforum1', scope='project/' + KEY)])
        self.c = control.Control(self.projects, arc=self.worker.arc, linear=self.linear, fleet=lambda: self.fleet)
        self.addCleanup(self.c.wait)  # Runs before the folder is removed.
        self.config = dict(name='Alpha', host='minisforum1', home='~/proj', spell='ship', brief='Build it.', launcher='run.sh')

    def view(self):
        self.c.view(KEY, fresh=True)
        self.assertTrue(self.c.wait())
        return self.c.view(KEY)

    def act(self, **packet):
        result = self.c.action(dict(packet, project=KEY))
        self.assertTrue(self.c.wait())
        return result

    def test_unconfigured_project_offers_setup_and_validates(self):
        v = self.c.view(KEY)
        self.assertFalse(v['configured'])
        self.assertEqual(v['suggested'], 'minisforum1')
        self.assertEqual(v['holds'][0]['fix']['op'], 'configure')
        for bad in (dict(home='/etc'), dict(home='~/../x'), dict(host='elsewhere'), dict(brief=''), dict(spell='rm'),
                    dict(launcher='../run.sh'), dict(name='x' * 81), dict(brief='a\x00b')):
            with self.assertRaises(control.Invalid, msg=bad):
                self.c.action(dict(op='configure', project=KEY, config=dict(self.config, **bad)))
        with self.assertRaises(ValueError):
            self.c.action(dict(op='configure', project='not-a-uuid', config=self.config))
        self.assertFalse((self.tmp / 'projects.json').exists())

    def test_seed_supplies_default_projects_until_saved(self):
        seed = self.tmp / 'seed.json'
        seed.write_text(json.dumps(dict(projects={KEY: self.config, 'bad': {}})))
        projects = control.Projects(self.tmp / 'p.json', seed)
        self.assertEqual(list(projects.read()), [KEY])
        projects.save(KEY, dict(self.config, name='Renamed'))
        seed.unlink()
        self.assertEqual(projects.get(KEY)['name'], 'Renamed')

    def test_blockers_fix_buttons_and_start(self):
        self.projects.save(KEY, self.config)
        (self.worker.home / 'state' / 'review-hold.json').write_text(json.dumps(dict(summary='PR #9 needs review')))
        v = self.view()
        ids = {h['id']: h for h in v['holds']}
        self.assertEqual(ids['ready:gh']['fix'], dict(op='login', tool='gh', label='Sign in'))
        self.assertEqual(ids['review-hold']['fix']['op'], 'unhold')
        self.assertTrue(ids['decisions']['soft'])
        self.assertEqual({d['id'] for d in v['decisions']}, {'SBX-7', 'M0-02'})
        self.assertEqual(v['run']['state'], 'idle')
        self.assertEqual(v['run']['agents'][0]['id'], 'b1')
        # Lifecycle page fields: preflight row with its fix, Start disabled with a reason, cards to answer.
        self.assertEqual(v['api'], 1)
        gh = next(p for p in v['preflight'] if p['id'] == 'gh')
        self.assertEqual((gh['ok'], gh['required'], gh['fix']), (False, True, dict(op='login', tool='gh', label='Sign in')))
        self.assertTrue(all(p['fix'] is None for p in v['preflight'] if p['ok']))
        self.assertFalse(v['canStart'])
        self.assertTrue(v['startBlocked'].startswith(gh['label']))
        cards = {c['id']: c for c in v['needsInput']}
        self.assertEqual(cards['decision:SBX-7']['action'], dict(op='decide', ticket='SBX-7', label='Record decision', answer=True))
        self.assertEqual(cards['hold:review-hold']['action']['op'], 'unhold')
        self.assertNotIn('hold:ready:gh', cards)
        self.assertEqual(v['confirm']['host'], self.config['host'])
        self.assertEqual(v['confirm']['openDecisions'], 2)
        with self.assertRaisesRegex(control.Invalid, 'not-ready'):
            self.act(op='start')
        self.assertEqual(self.worker.started, [])
        self.worker.signed['gh'] = True
        self.act(op='ready')
        self.view()
        self.act(op='unhold', hold='review-hold')
        self.assertTrue(self.view()['canStart'])
        self.assertFalse((self.worker.home / 'state' / 'review-hold.json').exists())
        self.assertEqual(len(list((self.worker.home / 'state').glob('review-hold.released-*.json'))), 1)
        result = self.act(op='start')
        self.assertTrue(result['result']['started'])
        cmd, kw = self.worker.started[0]
        self.assertEqual(cmd[:2], ['setsid', 'nohup'])
        self.assertEqual(cmd[4:], ['spell', 'ship', 'Build it.'])
        self.assertTrue(kw['env']['GWSTACK_MAX_AGENTS_FILE'].endswith('max_agents'))
        start = json.loads((self.worker.home / 'state' / 'run-start.json').read_text())
        self.assertEqual(start['done'], 1)

    def test_running_project_reports_live_view_and_controls(self):
        self.projects.save(KEY, self.config)
        self.worker.running = True
        self.worker.signed['gh'] = True
        (self.worker.home / 'logs' / 'ship-1.log').write_text('ok\nHTTP 429 rate limit hit\nok\n')
        (self.worker.home / 'state' / 'run-start.json').write_text(json.dumps(dict(at=time.time() - 600, done=0)))
        v = self.view()
        run = v['run']
        self.assertEqual(run['state'], 'running')
        self.assertEqual(run['rateLimits']['count'], 1)
        self.assertEqual(run['eta'], 1200)  # one ticket in 10 minutes, two left
        self.assertTrue(any(h['id'] == 'rate-limits' and h['soft'] for h in v['holds']))
        with self.assertRaises(control.Invalid):
            self.act(op='concurrency', value=13)
        result = self.act(op='concurrency', value=3)
        self.assertEqual(result['result']['value'], 3)
        self.assertEqual((self.worker.home / 'state' / 'max_agents').read_text(), '3')
        self.assertEqual(self.view()['run']['concurrency'], 3)
        self.assertEqual(self.act(op='start')['result'], dict(started=False, reason='already running'))
        self.act(op='pause')
        self.assertTrue((self.worker.home / 'state' / 'paused').exists())

    def test_decisions_write_linear_and_plan(self):
        self.projects.save(KEY, self.config)
        self.view()
        with self.assertRaises(control.Invalid):
            self.act(op='decide', ticket='NOPE-1', answer='x')
        with self.assertRaises(control.Invalid):
            self.act(op='decide', ticket='SBX-7', answer='   ')
        result = self.act(op='decide', ticket='SBX-7', answer='Use quarter hours.')
        self.assertTrue(result['result']['linear'] and result['result']['applied'])
        self.assertEqual(self.linear.answers, [('SBX-7', 'Use quarter hours.')])
        self.act(op='decide', ticket='M0-02', answer='Round up.')
        plan = (self.worker.repo / '.engine' / 'plan.md').read_text(encoding='utf-8')
        self.assertIn('| M0-02 | Rounding | code | none | todo |', plan)
        self.assertIn('## Owner decisions', plan)
        self.assertIn('- M0-02 (', plan)
        self.assertIn('): Round up.', plan)
        self.assertIn('- SBX-7 (', plan)
        # status.json still says parked until the runner rewrites it; the plan row decides.
        self.act(op='refresh')
        self.assertNotIn('M0-02', [d['id'] for d in self.view()['decisions']])

    def test_decision_waits_for_next_start_while_running(self):
        self.projects.save(KEY, self.config)
        self.worker.running = True
        self.view()
        result = self.act(op='decide', ticket='M0-02', answer='Round up.')
        self.assertFalse(result['result']['applied'])
        self.assertNotIn('Owner decisions', (self.worker.repo / '.engine' / 'plan.md').read_text(encoding='utf-8'))
        self.assertTrue(next(d for d in self.view()['decisions'] if d['id'] == 'M0-02')['pending'])
        self.worker.running = False
        self.worker.signed['gh'] = True
        self.act(op='ready')
        self.act(op='start')
        self.assertIn('): Round up.', (self.worker.repo / '.engine' / 'plan.md').read_text(encoding='utf-8'))

    def test_unreachable_machine_and_assignment_mismatch_block_start(self):
        self.projects.save(KEY, dict(self.config, host='minisforum3'))
        self.c.arc = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('relay'))
        v = self.view()
        ids = [h['id'] for h in v['holds']]
        self.assertIn('unreachable', ids)
        self.assertIn('assignment', ids)
        self.assertEqual(v['run']['state'], 'unknown')
        with self.assertRaisesRegex(control.Invalid, 'not-ready'):
            self.act(op='start')

    def test_device_code_login_flow_is_data_only(self):
        self.projects.save(KEY, self.config)
        with self.assertRaises(control.Invalid):
            self.act(op='login', tool='bash')
        with self.assertRaises(control.Invalid):
            self.act(op='login-send', tool='claude', code='a; rm -rf ~')
        folder = self.tmp / 'logins'
        with patch.object(remote, 'login_folder', lambda: str(folder.mkdir(exist_ok=True) or folder)), \
                patch.object(remote.time, 'sleep', lambda s: None):
            (folder.mkdir(exist_ok=True))
            (folder / 'gh.log').write_text('\x1b[1m! First copy your one-time code: ABCD-1234\x1b[0m\nOpen https://github.com/login/device\n')
            result = self.act(op='login-poll', tool='gh')['login']
            self.assertEqual((result['code'], result['url'], result['state']), ('ABCD-1234', 'https://github.com/login/device', 'running'))
            self.act(op='login-send', tool='claude', code='abc#def_123')
            self.assertEqual((folder / 'claude.in').read_text(), 'abc#def_123')
            (folder / 'gh.exit').write_text('0')
            self.assertEqual(self.act(op='login-poll', tool='gh')['login']['state'], 'done')
        self.assertEqual(self.c.view(KEY)['logins']['gh']['state'], 'done')

    def test_remote_payload_is_data_not_code(self):
        self.projects.save(KEY, dict(self.config, brief="'); import os; os.system('x') #"))
        self.worker.signed['gh'] = True
        self.view()
        self.act(op='start')
        self.assertEqual(self.worker.started[0][0][-1], "'); import os; os.system('x') #")
        start = next(args for host, args in self.worker.calls if args['op'] == 'start')
        self.assertEqual(start['brief'], "'); import os; os.system('x') #")


class QueueCapTest(unittest.TestCase):
    def test_operator_cap_file(self):
        import gwstack_queue
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'max_agents'
            with patch.dict('os.environ', GWSTACK_MAX_AGENTS_FILE=str(path)):
                self.assertEqual(gwstack_queue.operator_cap(6), 6)
                path.write_text('2')
                self.assertEqual(gwstack_queue.operator_cap(6), 2)
                path.write_text('40')
                self.assertEqual(gwstack_queue.operator_cap(6), 6)


if __name__ == '__main__':
    unittest.main()
