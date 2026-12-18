"""Worker setup uses real temporary assignment and claim storage. No network."""
import json
import threading
import time
import unittest
from unittest.mock import Mock
import test_desk_project as fixtures
import desk_worker_setup as w


class SetupTest(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.ProjectTest()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.f = fixture
        self.f.release.unlink()
        self.client = Mock()
        self.controller = w.WorkerSetup(self.client)
        self.offer = dict(state='available', repository=fixture.row['repository'], branch=fixture.row['branch'],
                          revision=fixture.row['head'], digest='f'*64, bytes=4321)
        self.client.return_value = self.offer

    def call(self, op='status', **fields):
        return self.controller.action(self.f.desk, dict(project=self.f.project,host=self.f.host,op=op,**fields))

    def view(self):
        return self.controller.decorate(self.f.desk,self.f.desk.view(self.f.project))

    def finish(self):
        until = time.monotonic()+3
        while time.monotonic()<until and self.view()['state']=='preparing':
            time.sleep(.01)
        self.assertFalse(self.f.launches)
        self.assertTrue(self.f.registry.read()['machines'][0]['paused'])
        return self.view()

    def test_no_package_and_no_freeform_input(self):
        self.assertTrue(self.view()['machines'][0]['needsSetup'])
        self.client.return_value=dict(state='missing',reason='Verify private inputs.',holds=['private_qa'],path='private')
        self.assertNotIn('path', self.call())
        self.assertEqual(self.call()['holds'],['private_qa'])
        self.assertEqual(self.call('stage',digest='f'*64)['state'],'held')
        for options in (dict(op='start'),dict(op='stage'),dict(op='stage',digest='invalid'),
                        dict(op='status',path='unsafe'),dict(op='status',token='bad')):
            with self.assertRaises(ValueError):
                self.call(**options)
        self.assertFalse(self.f.desk.claimed(self.f.host))

    def test_consent_bound_to_digest_and_assignment(self):
        self.assertEqual(self.call()['state'],'available')
        self.assertEqual(self.call('stage',digest='a'*64)['state'],'held')
        self.call()
        registry=self.f.registry
        registry.save(registry.read()['rev'], [dict(self.f.machine,effort='medium')], {self.f.machine['scope']})
        self.assertEqual(self.call('stage',digest='f'*64)['state'],'held')
        self.assertFalse(self.f.desk.claimed(self.f.host))
        self.assertEqual(self.client.call_count,2)

    def test_setup_does_not_start_and_is_exclusive(self):
        wait = threading.Event()
        self.call()
        def stage(project, host, digest):
            self.assertTrue(self.f.desk.claimed(host))
            self.assertTrue(wait.wait(3))
            self.f.release.write_text(json.dumps(self.f.row))
            return dict(state='installed',digest=digest)
        self.client.side_effect=stage
        try:
            self.assertEqual(self.call('stage',digest='f'*64)['state'],'preparing')
            self.assertEqual(self.call('stage',digest='f'*64)['state'],'preparing')
            self.assertEqual(self.view()['state'],'preparing')
        finally:
            wait.set()
        self.assertEqual(self.finish()['state'],'idle')
        # The CLI treats an existing checkout as a conflict on replacement.
        # Verify the new binding without re-entering the installer.
        self.assertEqual(self.call()['state'],'installed')
        self.assertEqual(self.client.call_count,2)
        self.assertFalse(self.f.desk.claimed(self.f.host))

    def test_unknown_outcome_keeps_claim(self):
        self.call()
        self.client.side_effect=TimeoutError('private')
        self.call('stage',digest='f'*64)
        self.assertEqual(self.finish()['state'],'uncertain')
        self.assertTrue(self.f.desk.claimed(self.f.host))
        self.assertNotIn('private',str(self.call()))
        self.assertEqual(self.client.call_count,2)

    def test_confirmed_hold_releases_claim(self):
        self.call()
        self.client.return_value=dict(state='held',reason='Release changed')
        self.call('stage',digest='f'*64)
        self.assertEqual(self.finish()['state'],'unconfigured')
        self.assertFalse(self.f.desk.claimed(self.f.host))
