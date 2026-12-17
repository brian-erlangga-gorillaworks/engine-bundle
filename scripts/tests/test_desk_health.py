"""No live model, host or Linear connection required."""
from pathlib import Path
import json
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
import desk_notes_health as pilot
import desk_handoff


class HealthTest(unittest.TestCase):
    def test_free_windows_port_does_not_depend_on_http_refusal_timeout(self):
        with patch.object(desk_handoff.socket,'socket') as sock, patch.object(desk_handoff,'HTTPConnection') as http:
            http.return_value.request.side_effect=TimeoutError
            self.assertEqual(desk_handoff.Preview.state(),'stopped')
            sock.return_value.__enter__.return_value.bind.assert_called_once_with(('127.0.0.1',8796))
            http.assert_not_called()

    def test_running_notes_reused_and_unrelated_listener_never_replaced(self):
        with patch.object(desk_handoff.socket,'socket') as sock, patch.object(desk_handoff,'HTTPConnection') as http, \
                patch.object(desk_handoff.subprocess,'Popen') as launch:
            sock.return_value.__enter__.return_value.bind.side_effect=OSError
            response=http.return_value.getresponse.return_value
            response.status=200
            preview=desk_handoff.Preview()
            response.read.return_value=b'aria-label="Search titles"'
            self.assertEqual(preview.start(),{'state':'ready'})
            response.read.return_value=b'other app'
            self.assertEqual(preview.start(),{'state':'occupied'})
            http.return_value.request.side_effect=TimeoutError
            self.assertEqual(preview.start(),{'state':'occupied'})
            launch.assert_not_called()

    def setUp(self):
        self.snapshot=dict(host=pilot.HOST,engine=pilot.ENGINE,starter=pilot.START,head=pilot.START,
             phase='not-started',login=False,controls=False,controlsUntil=0,branch=True,contract=True,paused=True,
             sandbox='loopback',sameHead=False,updated=0,builds=0,sweeps=0,reviews=0,sessions=0)

    def read(self,**changes):
        with patch.object(pilot,'verify_local'),patch.object(pilot,'arc',return_value=json.dumps(dict(self.snapshot,**changes))):
            return pilot.read()

    def test_environment_failure_is_not_a_build(self):
        result=self.read()
        self.assertFalse(result['login'])
        self.assertEqual(result['sandbox'],'loopback')
        self.assertEqual(result['sessions'],0)
        self.assertEqual(result['phase'],'not-started')

    def test_wrong_receipt(self):
        for changes in [dict(host='examplebox4'),dict(engine='old'),dict(head='bad'),
                        dict(sessions=-1),dict(login='true'),dict(sandbox='unknown')]:
            with self.assertRaises(ValueError):
                self.read(**changes)
        self.assertEqual(self.read(phase='unexpected')['phase'],'unknown')

    def test_redirect_means_reachable_only_for_expected_route(self):
        with patch.object(desk_handoff,'HTTPConnection') as conn:
            conn.return_value.getresponse.return_value.status=302
            data=desk_handoff.pdf_check()
            self.assertTrue(next(x['ok'] for x in data if x['port']==7066))
            self.assertFalse(next(x['ok'] for x in data if x['port']==5080))
            self.assertEqual(conn.call_args.args[0],'localhost')
