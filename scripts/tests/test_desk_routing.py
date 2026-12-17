"""Offline project routing, plan integrity and projection tests."""
from pathlib import Path
import sys
import json
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
import desk_limits as limits
import desk_routing as routes
import desk_ship_remote as remote
import runner_desk as desk


class RoutingTests(unittest.TestCase):
    def test_invalid_targets_rejected(self):
        for value in (None, 'astra', {}, dict(routes.BALANCED,review='other'),
                      dict(routes.BALANCED,builder=True),dict(routes.BALANCED,sweep='sol'),
                      dict(routes.BALANCED,model='unknown')):
            with self.assertRaisesRegex(ValueError,'routing'):
                routes.route_targets(value)
        with patch.object(remote,'PLAN',None,create=True), self.assertRaises(remote.Hold):
            remote.with_routing({},dict(routing=routes.BALANCED))

    def test_notes_preference_updates_only_paused_assigned_worker(self):
        temp=self.enterContext(tempfile.TemporaryDirectory())
        app=desk.Desk(Path(temp)/'routing.db',True)
        self.addCleanup(app.close_reader)
        stage=desk.desk_build.stage
        plan=dict(project=limits.NOTES,checks={'T1':[]})
        self.enterContext(patch.object(stage,'PLAN',plan))
        scope='project/'+limits.NOTES
        row=dict(host=stage.HOST,scope=scope,profile=1,paused=True,slot='primary',
                 model='gpt-6.2-sol',effort='high')
        start=app.registry.save(app.registry.read()['rev'],[row],{scope})
        route=dict(routes.BALANCED,builder='astra')
        packet=dict(project=limits.NOTES,revision=0,builders='auto',routing=route)
        app.builds.offers={'offer':('start',0,{})}
        limits.notes_settings(app.builds,packet)
        self.assertFalse(app.builds.offers)
        after=app.fleet_view()
        self.assertEqual(after['rev'],start['rev']+1)
        self.assertEqual(after['machines'],[dict(row,model='gpt-6.3-astra')])
        self.assertEqual(after['notesTarget'],limits.assigned_model(app.builds))
        self.assertIsNone(app.builds.get('lease'))
        with self.assertRaisesRegex(ValueError,'changed'):
            limits.notes_settings(app.builds,packet)
        self.assertEqual(limits.notes_settings(app.builds)['routing'],route)

    def test_project_activity_excludes_other_checkouts_and_text(self):
        root=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        state=root/'example-import'
        state.mkdir()
        repo=root/'ExampleApp'
        (repo/'.engine').mkdir(parents=True)
        branch='feature/example-import'
        (repo/'.engine/status.json').write_text(json.dumps(dict(run=dict(state='running',branch=branch))))
        target=dict(model='gpt-6.2-sol',effort='high')
        valid=dict(repo=str(repo),report=dict(summary='private',branch=branch),requested=target,provider='codex',
                   tokens_in=50,tokens_out=3,spell='ship',launched=True)
        clone=Path(tempfile.gettempdir())/'gwstack-unit-test'/'0'
        rows=[valid,dict(valid,repo=str(clone),ticket='T1'),dict(valid,repo='other'),dict(valid,provider='other'),
              dict(valid,report=dict(branch='other'))]
        (state/'runs.jsonl').write_text('\n'.join(map(json.dumps,rows)))
        (state/'ship.json').write_text(json.dumps(dict(branch=branch,state='ship',
            active_agents=[dict(role='builder',ticket='T2',input='private',**target)])))
        usage=routes.local_usage(root,repo)
        self.assertEqual(len(usage['ledger']),2)
        self.assertEqual(usage['agents'],[dict(role='builder',ticket='T2',**target)])
        self.assertNotIn('private',json.dumps(usage))
        (state/'paused').touch()
        self.assertEqual(routes.local_usage(root,repo)['agents'],[])

    def test_mock_version_must_match_approved_context(self):
        import hashlib
        root=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()/'.engine'
        name='.engine/mocks/pdf-timesheet-import/v25/index.html'
        file=root.parent/name
        (file.parent/'proof').mkdir(parents=True)
        file.write_bytes(b'new design')
        (file.parent/'proof/match-1440.png').write_bytes(b'picture')
        manifest=dict(approved=True,sources=dict(mock=[name]),hashes={name:hashlib.sha256(file.read_bytes()).hexdigest()})
        (root/'context.json').write_text(json.dumps(manifest))
        self.assertEqual(desk.pdf_frames(root)[0][:2],('v25','Desktop'))
        file.write_bytes(b'changed')
        self.assertEqual(desk.pdf_frames(root),[])
        file.write_bytes(b'new design')
        (root/'context.json').write_text(json.dumps(dict(manifest,approved=False)))
        self.assertEqual(desk.pdf_frames(root),[])
