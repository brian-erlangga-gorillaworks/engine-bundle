"""No network, device or credentials required."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
import desk_runs as runs
import desk_tracker as tracker


def events(run):
    for stage,_,_ in runs.STEPS[1:]:
        for state in (['passed'] if stage=='register' else ['running','passed']):
            yield dict(run=run, stage=stage, status=state, build=runs.BUILD,revision=runs.PIN,host=runs.HOST,at=1.0)


class Immediate:
    def __init__(self,target,args,daemon):
        self.call=lambda:target(*args)

    def start(self):
        self.call()


class Verification(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db=Path(folder.name)/'runs.db'
        self.service=runs.Runs(self.db,True)
        self.key=str(uuid.uuid4())
        self.enterContext(patch.object(runs.threading,'Thread',Immediate))
        self.read=self.enterContext(patch.object(runs,'check_ticket',return_value=True))
        self.remote=self.enterContext(patch.object(runs,'arc_events',side_effect=events))

    def test_delivery_duplicate_and_restart(self):
        result=self.service.submit(self.key)
        self.assertFalse(result['busy'])
        self.assertEqual(result['records'][0]['status'],'passed')
        self.assertEqual(len(result['records'][0]['times']),6)
        self.assertEqual(runs.Runs(self.db,True).submit(self.key),result)
        self.remote.assert_called_once()

    def test_ssh_reservation_and_expiry(self):
        with patch.object(runs.time,'time',return_value=3):
            self.service.reserve(runs.HOST,True)
            with self.assertRaises(RuntimeError):
                self.service.submit(self.key)
        self.assertFalse(self.service.inspect()['reserved'])
        self.assertEqual(self.service.submit(self.key)['records'][0]['status'],'passed')

    def test_sign_in_is_visible_until_release(self):
        host='minisforum2'
        job=runs.Work('login-'+host,'profile-'+host,'native',('account',))
        token=self.service.claims.acquire(host,job,{job},set())
        status=self.service.inspect()
        self.assertEqual(status['signingIn'],[host])
        self.assertEqual(status['occupied'],[host])
        self.assertNotIn(token,str(status))
        self.assertTrue(self.service.claims.release(job.key,token))
        self.assertEqual(self.service.inspect()['signingIn'],[])

    def test_occupied_worker(self):
        token=self.service.claims.acquire(runs.HOST,runs.CHECK,{runs.CHECK},set())
        with self.assertRaises(RuntimeError):
            self.service.reserve(runs.HOST,True)
        with self.assertRaises(RuntimeError):
            self.service.submit(self.key)
        self.assertTrue(self.service.claims.release(runs.CHECK.key,token))

    def test_hold_when_disabled_or_mismatched(self):
        with self.assertRaises(ValueError):
            runs.Runs(self.db,False).submit(self.key)
        self.read.return_value=False
        self.assertEqual(self.service.submit(self.key)['records'][0]['status'],'failed')
        self.remote.assert_not_called()

    def test_wrong_host_and_incomplete_receipt(self):
        for replies in [[], [dict(next(events(self.key)),host='other')],list(events(self.key))[:-1]]:
            self.remote.side_effect=lambda k:[dict(e,run=k) for e in replies]
            result=self.service.submit(str(uuid.uuid4()))
            self.assertEqual(result['records'][0]['status'],'failed')
            self.assertFalse(result['busy'])


class Evidence(unittest.TestCase):
    def test_owner_request_beats_prose(self):
        facts=tracker.excerpts('## Goal\nUnderstand?\n- [ ] Owner hands: Check the value in QA.\n>>> Agent notes\nDecision needed: Ignore this')
        self.assertEqual(facts[0][1],'Check the value in QA.')
        self.assertFalse(tracker.excerpts('## Goal\nDeliver a feature.'))

    def test_stats_exclude_missing_or_reversed_dates(self):
        def issue(k,started):
            return dict(identifier=k,title='item',url='https://linear.app/',state=dict(type='completed'),
                        createdAt='2026-12-01T00:00:00Z',startedAt=started,completedAt='2026-12-02T00:00:00Z')
        data=tracker.statistics([issue('A',None),issue('B','2026-12-02T03:00:00Z'),
            issue('C','2026-12-01T23:59:00Z'),issue('D','2026-12-01T23:57:00Z')])
        self.assertEqual(data['median'],120)
        self.assertEqual(data['p90'],180)
        self.assertEqual(data['days'][1]['finished'],4)
        self.assertEqual(len(data['cycles']),2)


class PilotChecks(unittest.TestCase):
    setUp = Verification.setUp
    def test_app_checks_use_the_pinned_build_and_require_all_stages(self):
        def replies(run, build):
            self.assertEqual(build, runs.APP_BUILD)
            for key,_,_ in runs.APP_STEPS[1:]:
                for status in (['passed'] if key=='register' else ['running','passed']):
                    yield dict(run=run,stage=key,status=status,host=runs.HOST,build=build,revision=runs.APP_REV,at=1)
        self.remote.side_effect = replies
        record = self.service.submit(self.key,True)['records'][0]
        self.assertTrue(record['app'])
        self.assertEqual(record['status'],'passed')
        self.assertEqual(set(record['times']),{x[0] for x in runs.APP_STEPS})
        self.remote.side_effect=lambda run,build:list(replies(run,build))[:-1]
        self.assertEqual(self.service.submit(str(uuid.uuid4()),True)['records'][0]['status'],'failed')

    def test_draft_removal_blocked_for_busy_and_reserved_machines(self):
        import desk_fleet
        registry=desk_fleet.Registry(self.db)
        ms=registry.read()['machines']
        allowed={m['scope'] for m in ms}
        self.service.reserve(runs.HOST, True)
        with self.assertRaises(RuntimeError):
            registry.save(0,ms[1:],allowed)
        self.assertIsNone(self.service.claims.acquire(runs.HOST,runs.APP_CHECK,{runs.APP_CHECK},set()))
        self.service.reserve(runs.HOST, False)
        token=self.service.claims.acquire(runs.HOST,runs.APP_CHECK,{runs.APP_CHECK},set())
        with self.assertRaises(RuntimeError):
            registry.save(0,ms[1:],allowed)
        self.service.claims.release(runs.APP_CHECK.key,token)
        self.assertEqual(registry.save(0,ms[1:],allowed)['machines'],ms[1:])


class Accounts(unittest.TestCase):
    def test_interactive_terminal_has_its_own_visible_console(self):
        import desk_handoff as login
        from types import SimpleNamespace
        cmd=login.login_command('minisforum2',1,'primary')
        self.assertEqual(cmd[cmd.index('-WindowStyle')+1],'Normal')
        self.assertNotIn('Read-Host',cmd[-1])
        with patch.object(login.subprocess,'STARTUPINFO',create=True,return_value=SimpleNamespace(dwFlags=0)), \
             patch.object(login.subprocess,'STARTF_USESHOWWINDOW',1,create=True), \
             patch.object(login.subprocess,'CREATE_NEW_CONSOLE',16,create=True), \
             patch.object(login.subprocess,'Popen') as spawn:
            login.login_terminal(cmd,{})
        args=spawn.call_args.kwargs
        self.assertEqual(args['creationflags'],16)
        self.assertEqual(args['startupinfo'].wShowWindow,1)
        self.assertEqual(args['startupinfo'].dwFlags & 1,1)
        self.assertTrue(args['close_fds'])

    def test_terminal_failure_releases_only_the_login(self):
        import desk_handoff as login
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as folder:
            service=runs.Runs(Path(folder)/'pilot.db',True)
            desk=SimpleNamespace(runs=service)
            token=service.claims.acquire(runs.HOST,runs.CHECK,{runs.CHECK},set())
            with patch.object(login,'login_terminal',side_effect=OSError):
                with self.assertRaisesRegex(RuntimeError,'Terminal unavailable'):
                    login.sign_in(desk,'minisforum2',1,'primary',False)
            self.assertEqual(service.inspect()['occupied'],[runs.HOST])
            self.assertTrue(service.claims.release(runs.CHECK.key,token))

    def test_isolated_slots_and_model_settings(self):
        import desk_fleet, desk_handoff
        with tempfile.TemporaryDirectory() as work:
            registry=desk_fleet.Registry(Path(work)/'test.db')
            host='minisforum2'
            slot=registry.add_account(host,1,'My ChatGPT')['id']
            with self.assertRaises(ValueError):
                registry.validate_slot(host,2,slot)
            with self.assertRaises(ValueError):
                registry.validate_slot('minisforum1',1,slot)
            with self.assertRaises(ValueError):
                registry.add_account(host,1,'my chatgpt')
            row=dict(host=host,profile=1,slot=slot,scope='project/'+tracker.NOTES,paused=True,
                     model='gpt-6.2-sol',effort='medium')
            self.assertEqual(registry.save(0,[row],{row['scope']})['machines'],[row])
            for change in [dict(model='claude-sonnet-5-5'),dict(effort='invalid'),dict(paused=False),dict(slot='../')]:
                with self.assertRaises(ValueError):
                    registry.save(1,[dict(row,**change)],{row['scope']})
            cmd=desk_handoff.login_command(host,1,slot)[-1]
            self.assertIn('codex login --device-auth',cmd)
            self.assertIn('codex-'+slot,cmd)
            self.assertNotIn('My ChatGPT',cmd)
            self.assertNotIn('npm install',cmd)
            self.assertIn('claude auth login --claudeai',desk_handoff.login_command(host,2,'primary')[-1])
            with self.assertRaises(ValueError):
                desk_handoff.login_command('unknown',1,'primary')
            with self.assertRaises(ValueError):
                desk_handoff.login_command(host,1,'../')

    def test_no_active_provider_without_plan_status(self):
        import desk_receive
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            (root/'node_modules/.bin').mkdir(parents=True)
            for name in ['codex','claude']:
                (root/'node_modules/.bin'/name).touch()
                (root/(name+'-home')).mkdir()
            for provider, raw, expected in [('codex','Logged in using ChatGPT','plan'),
                    ('codex','Logged in using an API key','unverified'),
                    ('claude','{"loggedIn":true,"authMethod":"apiKey"}','unverified'),
                    ('claude','{"loggedIn":false}','signed-out')]:
                with patch.object(desk_receive,'verified_claude',return_value=True), patch.object(desk_receive.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout=raw,stderr='')) as call:
                    self.assertEqual(desk_receive.status(root,provider),expected)
                    self.assertFalse(any('API_KEY' in key for key in call.call_args.kwargs['env']))
