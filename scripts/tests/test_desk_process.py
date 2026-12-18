"""Windows Desk keeps unattended console tools invisible, including batch launchers."""
import ast
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

RUNNER = Path(__file__).resolve().parents[2] / 'runner'
sys.path.insert(0, str(RUNNER))
import desk_process
import desk_reload_idle as reload_idle
import desk_stage_notes as stage


class BackgroundProcessTests(unittest.TestCase):
    def test_reload_waits_for_terminal_receipt_and_no_other_work(self):
        final=dict(run='expected',state='held')
        info=dict(paused=True,active=None,history=[final])
        status=dict(occupied=[],build=dict(info=info))
        self.assertTrue(reload_idle.idle(status,'expected'))
        self.assertFalse(reload_idle.idle(status,'other'))
        for prop in (dict(operation='start'),dict(job={'state':'preparing'}),dict(uncertain=True),
                     dict(notice='offline'),dict(info=dict(info,paused=False)),dict(info=dict(info,active='expected'))):
            self.assertFalse(reload_idle.idle(dict(status,build=dict(status['build'],**prop)),'expected'))
        self.assertFalse(reload_idle.idle(dict(status,occupied=['minisforum2']),'expected'))
        final['state']='started'
        self.assertFalse(reload_idle.idle(status,'expected'))

    def test_status_payload_does_not_block_the_timeout_if_azure_never_reads(self):
        large = 'x' * (256 * 1024)
        with self.assertRaises(subprocess.TimeoutExpired):
            stage._file_query([sys.executable, '-c', 'import time; time.sleep(4)'],
                                large, os.environ.copy(), .25)
        echo = stage._file_query([sys.executable, '-c', 'import sys; print(len(sys.stdin.read()))'],
                                   large, os.environ.copy(), 10)
        self.assertEqual(echo.stdout.strip(), str(len(large)).encode())
        self.assertEqual(echo.stderr, b'')

    def test_status_probe_keeps_pipes_and_window_policy(self):
        with patch.object(stage.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, b'ok')) as run:
            self.assertEqual(stage.arc('probe', timeout=6), 'ok')
        options = run.call_args.kwargs
        self.assertEqual(options['creationflags'], getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        self.assertEqual(options['input'], b'probe')
        self.assertTrue(options['capture_output'])
        self.assertEqual(options['timeout'], 6)

    def test_local_desk_calls_only_open_a_console_for_sign_in(self):
        for module in ('desk_stage_notes', 'desk_notes_health', 'desk_fleet', 'desk_runs',
                       'desk_launch', 'desk_handoff', 'runner_desk'):
            tree = ast.parse((RUNNER / (module + '.py')).read_text(encoding='utf8'))
            for fn in (item for item in ast.walk(tree) if isinstance(item, ast.FunctionDef)):
                for call in (item for item in ast.walk(fn) if isinstance(item, ast.Call)):
                    if ast.unparse(call.func) not in ('subprocess.run', 'subprocess.Popen', 'subprocess.check_output'):
                        continue
                    flags = next((ast.unparse(k.value) for k in call.keywords if k.arg=='creationflags'), '')
                    expected = ('subprocess.CREATE_NEW_CONSOLE' if (module,fn.name)==('desk_handoff','login_terminal')
                                else 'BACKGROUND_FLAGS')
                    self.assertEqual(flags, expected, f'{module}:{call.lineno}')

    @unittest.skipUnless(os.name == 'nt', 'Windows batch launcher')
    def test_noninteractive_batch_and_child_have_no_visible_console(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / 'probe.py').write_text(
                'import ctypes as c, sys\n'
                'window = c.windll.kernel32.GetConsoleWindow\n'
                'window.restype = c.c_void_p\n'
                'visible = c.windll.user32.IsWindowVisible\n'
                'visible.argtypes = [c.c_void_p]\n'
                'print(visible(window()), sys.stdin.read())\n')
            cmd = folder / 'probe.cmd'
            cmd.write_text(f'@echo off\n"{sys.executable}" -B probe.py\n')
            out = subprocess.run([str(cmd)], cwd=temp, input=b'payload', capture_output=True,
                                 creationflags=desk_process.BACKGROUND_FLAGS, check=True, timeout=10)
            self.assertEqual(out.stdout.strip(), b'0 payload')
