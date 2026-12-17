"""Exercise two arbitrary projects through the dispatch boundary without network writes."""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
import uuid
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'runner'))
import desk_project as p
import desk_project_remote as remote


class ProjectTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.project = str(uuid.uuid4())
        self.host = p.desk_fleet.HOSTS[-1]
        self.machine = dict(host=self.host, model='gpt-6.2-sol', effort='high', slot='primary',
                            scope='project/'+self.project, paused=True, profile=1)
        registry = p.desk_fleet.Registry(self.root/'test.db')
        registry.save(registry.read()['rev'], [self.machine], {self.machine['scope']})
        self.registry = registry
        self.runs = SimpleNamespace(enabled=True, claims=p.desk_dispatch.Claims(registry.path))
        self.row = dict(project=self.project, host=self.host, version=1, slot='primary',
                        head='a'*40, base='b'*40, engine='c'*64, config='d'*64, scope='e'*64,
                        ownership=p.digest([]), repository='example/alpha', branch='feature/alpha')
        self.release = self.root/self.project/(self.host+'.json')
        self.release.parent.mkdir()
        self.release.write_text(json.dumps(self.row))
        self.spec = dict(self.row, provider='codex', action='feature-ship', session_limit='continuous',
                         targets=dict(ship=dict(model=self.machine['model'],effort='high')))
        self.launches = []
        self.tracker = Mock()
        self.desk = p.ProjectBuilds(registry, self.runs, root=self.root, remote=self.worker, tracker=self.tracker)
        self.failed = False

    def worker(self, record, op, grant=None, admit=None):
        if op=='check':
            return dict(state='ready', execution=self.spec, tickets=['DEMO-1','DEMO-2'], initial=['DEMO-1'])
        self.assertFalse(self.registry.read()['machines'][0]['paused'])
        self.launches.append(grant)
        if self.failed:
            raise TimeoutError()
        for phase in ('pickup','integrate'):
            admit(dict(grant=p.digest(grant), phase=phase, ticket='DEMO-1', completed=[]))
        return dict(state='qa-ready', run=grant['run'], grant=p.digest(grant), closed=True,
                    head='d'*40, proof='a'*64, sessions=8)

    def act(self, op, **kw):
        self.desk.action(dict(project=self.project,host=self.host,op=op,**kw))
        for _ in range(300):
            v=self.desk.view(self.project)
            if v['state'] not in ('checking','running'):
                return v
            time.sleep(0.01)
        self.fail('No terminal state')

    def test_specific_approval_and_no_replay(self):
        offer=self.act('check')
        self.assertEqual(offer['state'],'ready',offer)
        self.assertFalse(self.launches)
        self.assertEqual(self.act('start',token=offer['token'])['state'],'qa-ready')
        self.assertEqual(self.tracker.call_count,4)
        self.assertEqual(self.act('start',token=offer['token'])['state'],'held')
        self.assertEqual(len(self.launches),1)
        self.assertTrue(self.registry.read()['machines'][0]['paused'])
        self.assertFalse(self.desk.claimed(self.host))

    def test_unassigned_and_unconfigured_never_route_to_notes(self):
        other=str(uuid.uuid4())
        self.assertEqual(self.desk.view(other)['state'],'unassigned')
        self.release.unlink()
        self.assertEqual(self.desk.view(self.project)['state'],'unconfigured')
        self.assertEqual(self.act('check')['state'],'held')
        with self.assertRaises(ValueError):
            self.desk.view(p.desk_tracker.NOTES)
        self.assertFalse(self.launches)

    def test_project_switch_cannot_reuse_token(self):
        offer=self.act('check')
        self.machine['scope']='project/'+str(uuid.uuid4())
        self.registry.save(self.registry.read()['rev'], [self.machine], {self.machine['scope']})
        self.assertEqual(self.act('start',token=offer['token'])['state'],'unassigned')
        self.assertFalse(self.launches)

    def test_tracker_hold_blocks_before_claim(self):
        offer=self.act('check')
        self.tracker.side_effect=p.Hold('Tracker changed')
        self.assertEqual(self.act('start',token=offer['token'])['state'],'held')
        self.assertFalse(self.launches)
        self.assertFalse(self.desk.claimed(self.host))

    def test_drift_and_unsafe_request(self):
        offer=self.act('check')
        self.spec['head']='9'*40
        self.assertEqual(self.act('start',token=offer['token'])['state'],'held')
        with self.assertRaises(ValueError):
            self.act('check',command='bad')
        self.assertFalse(self.launches)

    def test_timeout_preserves_claim(self):
        offer=self.act('check')
        self.failed=True
        self.assertEqual(self.act('start',token=offer['token'])['state'],'uncertain')
        self.assertTrue(self.desk.claimed(self.host))
        self.assertEqual(self.act('check')['state'],'uncertain')
        self.assertEqual(len(self.launches),1)
        self.assertTrue(self.registry.read()['machines'][0]['paused'])

    def test_expiry_or_changed_model(self):
        offer=self.act('check')
        self.desk.offers[self.project]['validUntil']=0
        self.assertEqual(self.act('start',token=offer['token'])['state'],'held')
        self.machine['effort']='low'
        self.registry.save(self.registry.read()['rev'], [self.machine], {self.machine['scope']})
        self.assertEqual(self.act('check')['state'],'held')
        self.assertFalse(self.launches)

    def test_linear_recheck_ignores_only_integrated_dependencies(self):
        page=dict(nodes=[],pageInfo=dict(hasNextPage=False))
        issue=dict(identifier='DEMO-2',archivedAt=None,assignee=None,state=dict(type='unstarted'),
                   labels=page,project=dict(id=self.project),inverseRelations=dict(page,nodes=[
                       dict(type='blocks',issue=dict(identifier='DEMO-1',state=dict(type='unstarted')))]))
        with patch.object(p.desk_tracker,'query',return_value=dict(issue=issue)):
            with self.assertRaises(p.Hold):
                p.live_tickets(self.project,['DEMO-2'])
            p.live_tickets(self.project,['DEMO-2'],['DEMO-1'])
            issue['labels']['nodes']=[dict(name='needs-human-review')]
            with self.assertRaises(p.Hold):
                p.live_tickets(self.project,['DEMO-2'],['DEMO-1'])
