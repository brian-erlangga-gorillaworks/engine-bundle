"""Only a revoked, paused and fully idle worker may lose a stale assignment."""
from contextlib import closing
from pathlib import Path
import json
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
import desk_build as build
import desk_ship_remote as remote
import desk_fleet
import desk_runs


class Detach(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        flag=patch.object(build.stage,'FEATURE',True)
        flag.start()
        self.addCleanup(flag.stop)
        self.db=Path(tmp.name).resolve()/'test.db'
        self.runs=desk_runs.Runs(self.db,True)
        self.reg=desk_fleet.Registry(self.db)
        self.run='e'*32
        self.head=build.stage.START
        self.key='feature-'+self.run
        self.claim=dict(key=self.key,run=self.run,head=self.head,engine=build.stage.ENGINE,token='test')
        self.m=dict(host=build.HOST,scope=build.SCOPE,profile=1,paused=True,**build.TARGET)
        self.info=dict(phase='stopped',reason='paused',paused=True,engine=build.stage.ENGINE,
            starter=self.head,head=self.head,dirty=0,digest='snapshot',active=self.run,
            history=[dict(run=self.run,state='started')],activity={'agents':[]})
        with closing(sqlite3.connect(self.db)) as db,db:
            db.execute('UPDATE config SET rev=22,data=? WHERE id=1',(json.dumps([self.m]),))
            db.execute('INSERT INTO claims VALUES(?,?,?,?,?,?,?)',
                (self.key,'pilot/notes-search',self.head,'[]',build.HOST,'test',0))
        self.b=build.Builds(self.reg,self.runs,self.call)
        self.b.put('snapshot',self.info)
        self.b.put('lease',self.claim)
        self.b.put('control','pause')
        self.g=self.b.approval(self.run)
        self.g.parent.mkdir(parents=True)
        self.grant=dict(run=self.run,active=False,execution=dict(project=build.NOTES,host=build.HOST,
             engine=build.stage.FINGERPRINT,head=self.head))
        self.g.write_text(json.dumps(self.grant))
        self.packet=dict(op='detach-paused',project=build.NOTES,run=self.run,rev=22)
        self.lost=False

    def call(self,op,**data):
        if op=='status':
            return self.info.copy()
        self.assertEqual(op,'detach-paused')
        self.info['active']=None
        if self.lost:
            raise TimeoutError()
        return dict(run=self.run,head=data.get("integrated_head") or self.head,grant=data['grant'],revoked=True,receipt='missing')

    def test_detach_after_lost_response(self):
        self.assertTrue(self.b.view()['removable'])
        self.lost=True
        with self.assertRaises(TimeoutError):
            self.b.action(self.packet)
        self.assertEqual(self.b.get('lease'),self.claim)
        self.lost=False
        self.assertTrue(self.b.action(self.packet)['removed'])
        self.assertIsNone(self.b.get('lease'))
        self.assertFalse(self.runs.inspect()['occupied'])
        self.assertFalse(self.reg.read()['machines'])
        self.assertTrue(self.b.view()['detached'])
        self.assertEqual(self.b.view()['info']['history'][0]['state'],'started')
        self.assertEqual(json.loads(self.g.read_text()),self.grant)
        self.b.put('snapshot',dict(self.info,head='a'*40))
        self.assertFalse(self.b.view()['detached'])
        with self.assertRaises(build.Blocked):
            self.b.action(self.packet)

    def test_hold_on_uncertainty_or_changed_target(self):
        for fields in [dict(active='f'*32),dict(phase='ship'),dict(reason='unknown'),dict(dirty=1),
                       dict(paused=False),dict(activity=dict(agents=[{}])),dict(head='a'*40),dict(history=[])]:
            with patch.dict(self.info,fields),self.assertRaises(build.Blocked):
                self.b.action(self.packet)
        with self.assertRaises(build.Blocked):
            self.b.action(dict(self.packet,rev=21))
        self.b.put('lease',dict(self.claim,token='drift'))
        with self.assertRaises(build.Blocked):
            self.b.action(self.packet)
        self.assertEqual(self.reg.read()['machines'][0]['host'],build.HOST)
        self.assertEqual(self.runs.inspect()['occupied'],[build.HOST])

    def test_autonomous_risk_requires_operator_and_revocation(self):
        self.b.put('control',None)
        self.info['reason']='strict-review'
        with self.assertRaises(build.Blocked):
            self.b.action(self.packet)
        for fields in [dict(reason='unknown'),dict(paused=False),dict(active='f'*32),dict(dirty=1)]:
            with patch.dict(self.info,fields),self.assertRaises(build.Blocked):
                self.b.detach_paused(self.run,22,risk_hold=True)
        self.assertTrue(self.b.detach_paused(self.run,22,risk_hold=True)['removed'])
        self.assertTrue(self.b.view()['detached'])

    def test_partial_stop_requires_integration_evidence(self):
        self.b.put("control",None)
        head="c"*40
        self.info.update(reason="unknown",head=head,active=None)
        with self.assertRaises(build.Blocked):
            self.b.detach_paused(self.run,22,integrated_head=head)
        self.info["ticketReviews"]=[dict(integrated=head,verdict="clean")]
        for fields in [dict(active=self.run),dict(dirty=1),dict(reason="paused"),dict(activity=dict(agents=[{}]))]:
            with patch.dict(self.info,fields),self.assertRaises(build.Blocked):
                self.b.detach_paused(self.run,22,integrated_head=head)
        self.assertTrue(self.b.detach_paused(self.run,22,integrated_head=head)["removed"])
        self.assertEqual(self.b.get("detached-"+self.run)["retiredHead"],head)

    def test_remote_requires_matching_marker_and_clean_stop(self):
        from types import SimpleNamespace
        root=self.db.parent
        (root/'paused').touch()
        grant=dict(self.grant,active=True)
        digest=build.desk_progress.digest
        key=digest(grant)
        file=root/'approved.json'
        file.write_text(json.dumps(grant))
        marker=dict(run=self.run,state='started',grant=key)
        path=root/(self.key+'.json')
        path.write_text(json.dumps(marker))
        progress=dict(state='stopped',reason='paused',head=self.head,active_agents=[])
        packet=dict(head=self.head,run=self.run,grant=key,digest='scope')
        def finish(op,data):
            file.write_text(json.dumps(self.grant))
        env=dict(state=root,pilot=root,starter=self.head,project=build.NOTES,worker=SimpleNamespace(digest=digest),
                 snapshot=lambda:(self.head,{},'scope',True,0),control=finish)
        with patch.dict(remote.__dict__,env):
            for fields in [dict(active_agents=[{}]),dict(state='running'),dict(head='b'*40),{}]:
                (root/'ship.json').write_text(json.dumps(dict(progress,**fields)))
                if fields:
                    with self.assertRaises(remote.Hold):
                        remote.operator('detach-paused',packet)
            with self.assertRaises(remote.Hold):
                remote.operator('detach-paused',dict(packet,grant='wrong'))
            self.assertTrue(json.loads(file.read_text())['active'])
            self.assertEqual(remote.operator('detach-paused',packet)['receipt'],'missing')
            self.assertEqual(json.loads(path.read_text()),marker)
            self.assertFalse(json.loads(file.read_text())['active'])
            reason=('Held work. P1: P1 needs separate risk review before integration. '
                    'P2: Requires the strict review path. 705 changed lines, over max_auto_lines 600')
            self.assertEqual(remote.failure_reason(reason),'strict-review')
            self.assertNotEqual(remote.failure_reason(reason+'; P3: unrelated'),'strict-review')
            (root/'ship.json').write_text(json.dumps(dict(progress,reason=reason)))
            packet['risk_hold']=True
            file.write_text(json.dumps(grant))
            with self.assertRaises(remote.Hold):
                remote.operator('detach-paused',packet)
            file.write_text(json.dumps(self.grant))
            self.assertEqual(remote.operator('detach-paused',packet)['receipt'],'missing')
            self.assertEqual(json.loads(path.read_text()),marker)

            packet.update(integrated_head="c"*40,risk_hold=False)
            (root/"ship.json").write_text(json.dumps(dict(progress,reason="Cannot validate run state (ValueError).")))
            with self.assertRaises(remote.Hold):
                remote.operator("detach-paused",packet)
            (root/("stop-"+self.run+".json")).write_text(json.dumps(dict(marker,state="stopped",tracker="unconfirmed")))
            with patch.object(remote,"ticket_receipts",return_value=[dict(integrated="c"*40,verdict="clean")]), patch.object(remote,"git",return_value=b""):
                with self.assertRaises(remote.Hold):
                    remote.operator("detach-paused",packet)
                with patch.object(remote,"snapshot",return_value=("c"*40,{},"scope",True,0)):
                    self.assertEqual(remote.operator("detach-paused",packet)["head"],"c"*40)
            self.assertEqual(json.loads(path.read_text()),marker)
