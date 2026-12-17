"""Local Windows process-tree tests. The only commands are temporary fixtures."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'runner'))
import desk_build as build
import desk_stage_notes as stage

if os.name == 'nt':
    import msvcrt
    import desk_windows_job as job


FIXTURE = """
from pathlib import Path
import msvcrt, os, subprocess, sys, time

role = sys.argv[1]
folder = Path(__file__).parent
with (folder/role).open('w+b') as marker:
    marker.write(b'1')
    marker.flush()
    marker.seek(0)
    msvcrt.locking(marker.fileno(),msvcrt.LK_NBLCK,1)
    if role=='child':
        child=subprocess.Popen([sys.executable,'-I','-B',__file__,'grandchild'],
             close_fds=False,creationflags=subprocess.CREATE_NO_WINDOW,
             stdin=sys.stdin,stdout=sys.stdout,stderr=sys.stderr)
        deadline=time.monotonic()+4
        while not (folder/'grandchild.ready').exists():
            if time.monotonic()>deadline: sys.exit(3)
            time.sleep(.01)
        print('{}',flush=True)
    (folder/(role+'.ready')).touch()
    if role=='child' and os.environ.get('NS_FIXTURE')=='exit':
        sys.exit(0)
    time.sleep(8)
"""


def locked(path):
    with path.open('r+b') as f:
        try:
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            return True
        msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
        return False


@unittest.skipUnless(os.name=='nt','Windows Job Objects')
class QueryTreeTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix='North Star jobs ')
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.helper=self.root/'local.py'
        self.helper.write_text(FIXTURE)
        self.stub=self.root/'local stub.cmd'
        self.stub.write_text(f'@echo off\n"{sys.executable}" -I -B "{self.helper}" child\n')
        self.control=subprocess.Popen([sys.executable,'-I','-B',str(self.helper),'control'],
                           stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                           creationflags=subprocess.CREATE_NO_WINDOW)
        self.addCleanup(self.stop_control)
        deadline=time.monotonic()+4
        while not (self.root/'control.ready').exists():
            self.assertLess(time.monotonic(),deadline)
            time.sleep(.01)
        self.assertTrue(locked(self.root/'control'))

    def stop_control(self):
        # Only the separate fixture process we started, through its original handle.
        if self.control.poll() is None:
            self.control.terminate()
        self.control.wait(3)

    def assert_clean(self):
        # Job accounting can reach zero just before Windows releases the
        # last file locks. The fixture itself sleeps for eight seconds.
        deadline=time.monotonic()+1
        for role in ('child','grandchild'):
            self.assertTrue((self.root/(role+'.ready')).is_file(),role)
            while locked(self.root/role):
                self.assertLess(time.monotonic(),deadline,role)
                time.sleep(.005)
        self.assertIsNone(self.control.poll())
        self.assertTrue(locked(self.root/'control'))

    def check_timeout(self,op):
        # Replace the command, local verifier and payload. The actual stage.arc
        # branch runs only the temporary .cmd with a shorter test deadline.
        native=stage._file_query
        calls=[]
        def local_only(cmd,code,env,timeout):
            self.assertEqual(cmd[0],str(self.stub))
            self.assertEqual(timeout,50 if op=='status' else 180)
            self.assertIn(repr(op),code)
            calls.append(op)
            return native([str(self.stub)],'x'*524288,env,1.5)
        started=time.monotonic()
        with patch.object(build.desk_notes_health,'verify_local'), \
             patch.object(stage,'runtime_source',return_value=''), \
             patch.object(stage.shutil,'which',return_value=str(self.stub)), \
             patch.object(stage,'_file_query',side_effect=local_only), \
             patch.object(stage.subprocess,'run',side_effect=AssertionError('unexpected pipe fallback')), \
             patch.dict(os.environ,NS_FIXTURE='hang'):
            with self.assertRaises(subprocess.TimeoutExpired):
                build.exchange(op,run='fake')
        self.assertEqual(calls,[op])
        self.assertLess(time.monotonic()-started,4)
        self.assert_clean()

    def test_status_timeout(self):
        self.check_timeout('status')

    def test_finish_timeout_even_after_output(self):
        self.check_timeout('finish')

    def test_reconcile_timeout(self):
        self.check_timeout('reconcile')

    def test_success_closes_orphaned_output_writer(self):
        result=stage._file_query([str(self.stub)],'x'*524288,dict(os.environ,NS_FIXTURE='exit'),4)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(result.stdout.strip(),b'{}')
        self.assert_clean()

    def test_another_query_keeps_its_own_job(self):
        from concurrent.futures import ThreadPoolExecutor
        script="import time,sys;print(sys.stdin.read(),flush=True);time.sleep(2.7)"
        with ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(stage._file_query,[sys.executable,'-I','-B','-c',script],
                               'other job',os.environ.copy(),5)
            self.check_timeout('finish')
            result=future.result(5)
            self.assertEqual(result.returncode,0)
            self.assertEqual(result.stdout.strip(),b'other job')

    def test_enrollment_failure_never_starts_command(self):
        with patch.object(job,'_update',return_value=False), patch.object(job,'_create') as create:
            with self.assertRaises(OSError):
                stage._file_query([str(self.stub)],'dummy',os.environ.copy(),1)
            create.assert_not_called()
        self.assertFalse((self.root/'child').exists())
        self.assertIsNone(self.control.poll())
        self.assertTrue(locked(self.root/'control'))
