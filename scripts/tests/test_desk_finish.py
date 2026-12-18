"""Offline tests of the closeout boundary. No actual Arc command is invoked."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
import desk_build as build
import desk_ship_remote as remote

class FinishTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.path=self.root/'approved.json'
        self.grant=dict(run='a'*32,active=True,execution=dict(slot='primary'),owner_guidance='original')
        self.path.write_text(json.dumps(self.grant))
        self.packet=dict(run=self.grant['run'],grant=build.desk_progress.digest(self.grant))
        self.write=Mock(side_effect=lambda path,data:path.write_text(json.dumps(data)))
        self.enterContext(patch.dict(sys.modules,fcntl=SimpleNamespace(flock=Mock(),LOCK_EX=1)))
        self.enterContext(patch.multiple(remote,create=True,pilot=self.root,state=self.root,
            runner=SimpleNamespace(atomic_json=self.write),worker=SimpleNamespace(digest=build.desk_progress.digest)))

    def test_confirm_requires_paused_and_inactive_readback_even_after_stop(self):
        ack=dict(self.packet,control='finish',revoked=True,paused=True)
        self.assertEqual(remote.operator('finish',self.packet),ack)
        self.assertEqual(json.loads(self.path.read_text()),dict(self.grant,active=False))
        self.assertTrue((self.root/'paused').is_file())
        self.assertEqual(remote.operator('finish',self.packet),ack)
        self.write.assert_called_once()

    def test_no_change_to_unmatched_grant_or_pause_state(self):
        for change in [dict(run='b'*32),dict(owner_guidance='edited'),dict(active=1)]:
            grant=dict(self.grant,**change)
            self.path.write_text(json.dumps(grant))
            with self.assertRaisesRegex(remote.Hold,'changed'):
                remote.operator('finish',self.packet)
            self.assertEqual(json.loads(self.path.read_text()),grant)
            self.assertFalse((self.root/'paused').exists())
        self.write.assert_not_called()

    def test_failed_readback_is_not_a_confirmation(self):
        self.write.side_effect=None
        with self.assertRaisesRegex(remote.Hold,'uncertain'):
            remote.operator('finish',self.packet)

    def test_manual_reconcile_binds_ack_and_receipt_separately(self):
        receipt=dict(self.packet,state='held')
        (self.root/('feature-'+self.packet['run']+'.json')).write_text(json.dumps(receipt))
        self.assertEqual(remote.operator('reconcile',self.packet),
                         dict(self.packet,control='finish',revoked=True,paused=True,receipt=receipt))

    def test_malformed_or_mismatched_reply_is_never_confirmation(self):
        ack=dict(self.packet,control='finish',revoked=True,paused=True)
        for reply in [None,{},dict(control='finish'),dict(ack,grant='0'*64),dict(ack,run='b'*32),
                      dict(ack,paused=False),dict(ack,revoked=1),dict(ack,control='stop')]:
            controller=object.__new__(build.Builds)
            controller.metrics=build.Metrics()
            controller.remote=Mock(return_value=reply)
            with self.assertRaisesRegex(build.Blocked,'uncertain'):
                build.Builds.close_grant(controller,'finish',self.grant)
            controller.remote.assert_called_once_with('finish',**self.packet)

    def test_file_transport_only_for_status_and_closeout(self):
        with patch.object(build.desk_notes_health,'verify_local'), patch.object(build.stage,'arc',return_value='{}') as arc:
            for op,timeout in [('status',50),('finish',180),('reconcile',180),('activate',180),('test',475)]:
                build.exchange(op,**self.packet)
                opts=dict(timeout=timeout)
                if op in ('status','finish','reconcile'):
                    opts['file_stdio']=True
                self.assertEqual(arc.call_args.kwargs,opts)
            self.assertEqual(arc.call_count,5)

    @unittest.skipUnless(os.name=='nt','Windows batch launcher')
    def test_nonzero_exit_ignores_apparent_ack_and_does_not_retry(self):
        with patch.object(build.stage.shutil,'which',return_value='stub.cmd'), \
             patch.object(build.stage,'_file_query',return_value=subprocess.CompletedProcess([],1,b'{}',b'')) as call, \
             patch.object(build.stage.subprocess,'run',side_effect=AssertionError('unexpected subprocess')):
            with self.assertRaises(RuntimeError):
                build.stage.arc('dummy',timeout=180,file_stdio=True)
            call.assert_called_once()
