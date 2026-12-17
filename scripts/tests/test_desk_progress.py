"""No real profiles, staging, network calls, worker or tracker mutations."""
from pathlib import Path
import json
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
import desk_build as build
import desk_progress as progress
import desk_ship_remote as remote
import test_desk_build as base

stage=build.stage


def preview(*args):
    # Use the fixture's selected plan, independent of import-time release markers.
    spec=progress.selected()
    tasks=progress.scope()['tasks']
    parents=progress.scope()['parents']
    return dict(project=build.NOTES,team='DEMO',tasks=spec['tasks'],parents=parents,
                rollup=spec['rollup'],blocked='label',dependencies={k:v for k,v in spec['needs'].items() if v},
                versions={key:[key,'1'] for key in tasks+parents})


class ProgressTests(unittest.TestCase):
    setUp=base.BuildTests.setUp
    wait=base.BuildTests.wait
    op=base.BuildTests.op

    def feature(self):
        cm=patch.multiple(stage,FEATURE=True,START=stage.FEATURE_START,ROOT=stage.FEATURE_ROOT)
        cm.start()
        self.addCleanup(cm.stop)
        self.fake.head=stage.START
        self.fake.limit=self.fake.available='continuous'
        self.fake.cycles='continuous'

    def test_profile_and_held_reason(self):
        import tempfile, hashlib
        folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        fixture=dict(loop=dict(max_cycles='continuous'),delivery=dict(enabled=False),
                     codex=dict(ticket_checks=progress.selected()['checks'],parallel_builders='auto'))
        raw=json.dumps(fixture).encode()
        (folder/'profile.json').write_bytes(raw)
        with patch.object(stage,'LEGACY_HOME',folder):
            with self.assertRaisesRegex(ValueError,'changed Notes profile'):
                stage.feature_profile()
            with patch.object(stage,'LEGACY_PROFILE_DIGEST',hashlib.sha256(raw).hexdigest()):
                selected=stage.feature_profile()
        self.assertEqual(set(selected),{'loop','codex','delivery'})
        self.assertEqual(tuple(selected['codex']['ticket_checks']),progress.TASKS)
        self.assertEqual(selected['loop']['max_cycles'],'continuous')
        self.assertEqual(selected['codex']['parallel_builders'],'auto')
        self.assertFalse(selected['delivery']['enabled'])
        self.assertEqual(remote.failure_reason("Confirm whether a failed replacement search should retain focus in Search titles or automatically move it to the new Retry."),'search-focus')
        self.assertEqual(remote.failure_reason('Confirm whether private text'),'owner-decision')
        self.assertEqual(remote.failure_reason('private text'),'unknown')
        self.assertEqual(remote.failure_reason('Build cycle limit reached'),'cycle-limit')

    def test_validates_scope(self):
        plan=preview()
        progress.validate_plan(plan)
        for change in [dict(parents=[]),dict(tasks={'DEMO-2082':['DEMO-2082']}),dict(team='OTHER'),
                       dict(dependencies={}),dict(rollup={}),dict(versions={}),dict(blocked='')]:
            with self.assertRaises(ValueError):
                progress.validate_plan(dict(plan,**change))

    def test_no_implicit_progress_or_switch(self):
        local=self.op('plan')
        self.assertEqual(local['channel'],'local')
        with self.assertRaises(build.Blocked):
            self.op('start',token=local['token'],linearApproval='extra')
        self.feature()
        with patch.object(progress,'preview',side_effect=ValueError):
            with self.assertRaisesRegex(build.Blocked,'linear-preview'):
                self.op('plan')
        with patch.object(progress,'preview',side_effect=preview):
            plan=self.op('plan')
            with self.assertRaises(build.Blocked):
                self.op('start',token=plan['token'])
            with self.assertRaisesRegex(build.Blocked,'linear-approval'):
                self.op('start',token=plan['token'],linearApproval='wrong')
        self.assertNotIn('activate',self.fake.calls)

    def test_approved_channel_and_verified_journal(self):
        self.feature()
        with patch.object(progress,'preview',side_effect=preview):
            plan=self.op('plan')
        self.assertEqual(plan['tracker']['tasks'],progress.scope()['tasks'])
        self.assertNotIn('versions',plan['tracker'])
        channel={}
        dispatch=self.fake.dispatch
        def connected(*args,**kwargs):
            channel.update(kwargs)
            return dispatch(*args)
        self.fake.dispatch=connected
        run=self.op('start',token=plan['token'],linearApproval=plan['tracker']['digest'])['run']
        self.assertTrue(self.fake.arrived.wait(3))
        self.assertEqual(channel,dict(resource_group='Example-Arc-RG',journal=str(self.b.approval(run).parent.resolve())))
        grant=self.fake.grant
        self.assertEqual(grant['linear_progress'],dict(approved=True,plan=preview(),approval=grant['approval']))
        path=Path(channel['journal'])/('linear-'+run+'.json')
        event=dict(seq=1,head=stage.START,stage='unit-build',tasks=['DEMO-2074'],reason='',writes=[])
        data=dict(run=run,grant=progress.digest(grant),pending='DEMO-2074',events=[event])
        path.write_text(json.dumps(data))
        self.assertEqual(self.b.view()['tracker']['state'],'pending')
        event['writes']=['DEMO-2074','DEMO-2073']
        del data['pending']
        path.write_text(json.dumps(data))
        self.wait()
        self.assertEqual(self.b.view()['tracker']['events'],[event])
        for invalid in (dict(data,grant='wrong'),dict(data,events=[dict(event,writes=['DEMO-2082'])])):
            path.write_text(json.dumps(invalid))
            self.assertEqual(self.b.view()['tracker']['events'],[])

    def test_review_proof_is_revision_scoped(self):
        head='b'*40
        root=self.path.parent.resolve()
        folder=root/'units'
        folder.mkdir()
        path=folder/(head+'.json')
        record=dict(ticket='DEMO-2074',branch=remote.BRANCH,head=head,ref='refs/gwstack/reviewed/'+head,
                    integrated='a'*40,status='integrated',repo=str(root),
                    rounds=[dict(head=head,verdict='clean',checks=['test','checks.1'],findings=[dict(priority='blue')])])
        with patch.multiple(remote,repo=root,git=lambda *a:head.encode(),create=True):
            path.write_text(json.dumps(record))
            proof=remote.ticket_receipts(root,'a'*40)
            self.assertEqual(proof[0]['grades'],dict(red=0,yellow=0,blue=1))
            path.write_text(json.dumps(dict(record,head='c'*40)))
            self.assertEqual(remote.ticket_receipts(root,'a'*40),[])

    def test_live_grades_require_matching_snapshot(self):
        row=dict(ticket='DEMO-2074',base='b'*40,head='c'*40,verdict='changes',counts=dict(red=2,yellow=0,blue=0))
        data=dict(branch=remote.BRANCH,head='a'*40,ticket_rounds=[
            dict(row,private='hidden'),dict(row,ticket='DEMO-2097'),dict(row,counts=dict(red=-2,yellow=0,blue=0))])
        self.assertEqual(remote.reported_rounds(data,'a'*40),[row])
        self.assertEqual(remote.reported_rounds(data,'b'*40),[])
