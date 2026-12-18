"""All networking here is limited to a temporary loopback fixture."""
import base64
import hashlib
import http.client
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
import runner_desk as rd
from desk_captures import Captures
from desk_metrics import Metrics
from desk_reviewer import reviewer


class Dashboard(unittest.TestCase):
    def setUp(self):
        temp=self.enterContext(tempfile.TemporaryDirectory())
        self.db=Path(temp)/'test.db'
        self.desk=rd.Desk(self.db,True)
        self.desk.registry.share=None
        self.addCleanup(self.desk.close_reader)

    def test_no_stale_accounts_or_assignments(self):
        old=self.desk.read('fleet')
        self.assertEqual(old,self.desk.read('fleet'))
        with sqlite3.connect(self.db) as db:
            db.execute('UPDATE config SET rev=rev+1')
            db.execute('INSERT INTO profile_checks VALUES(?,?,?)',('sample','test',1))
        db.close()
        fresh=self.desk.read('fleet')
        self.assertEqual(fresh['rev'],old['rev']+1)
        self.assertIn('sample',fresh['checks'])
        self.assertEqual(fresh,self.desk.registry.read())

    def test_separate_images_and_revalidate(self):
        raw=b'\x89PNG\r\n\x1a\nsample'
        digest=hashlib.sha256(raw).hexdigest()
        frame=dict(imageHash=digest,png=base64.b64encode(raw).decode())
        self.desk.builds.put('snapshot',dict(engine=rd.desk_build.stage.ENGINE,
            starter=rd.desk_build.stage.START,revisions=[dict(frame,alternate=frame)],earlierPreview=frame))
        srv=self.enterContext(rd.ThreadingHTTPServer(('127.0.0.1',0),rd.Handler))
        srv.desk=self.desk
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        self.addCleanup(srv.shutdown)
        def get(path,status=200,**headers):
            c=http.client.HTTPConnection('127.0.0.1',srv.server_port,timeout=3)
            try:
                c.request('GET','/api/'+path,headers=headers)
                r=c.getresponse()
                self.assertEqual(r.status,status)
                return r.read(),r.getheader('ETag')
            finally:
                c.close()
        h={'X-Desk':'read','X-North-Star-Captures':'digest'}
        body,tag=get('runs',**h)
        self.assertNotIn(b'"png"',body)
        self.assertEqual(body.count(b'captureDigest'),3)
        get('runs',304,**dict(h,**{'If-None-Match':tag}))
        original,other=get('runs',**{'X-Desk':'read','If-None-Match':tag})
        self.assertNotEqual(tag,other)
        self.assertIn(b'"png"',original)
        get('capture/'+digest,403)
        get('capture/'+('a'*64),404,**h)
        get('capture/../other',404,**h)
        self.assertEqual(get('capture/'+digest,**h)[0],raw)
        data=json.loads(get('diagnostics',**h)[0])
        self.assertEqual(data['runs']['count'],3)
        self.assertNotIn('finish',data)

    def test_bad_or_oversize_image(self):
        for capacity,digest in ((512,'a'*64),(2,None)):
            raw=b'\x89PNG\r\n\x1a\nsample'
            frame=dict(imageHash=digest or hashlib.sha256(raw).hexdigest(),png=base64.b64encode(raw).decode())
            cache=Captures(capacity)
            cache.separate(dict(revisions=[frame]))
            self.assertNotIn('png',frame)
            self.assertNotIn('captureDigest',frame)
            self.assertEqual(cache.size,0)

    def test_bounded_timings_and_unauthorized_project(self):
        m=Metrics()
        for _ in range(140):
            with m.measure('finish'):
                pass
        with self.assertRaises(TimeoutError),m.measure('finish'):
            raise TimeoutError()
        self.assertEqual(m.view()['finish']['count'],120)
        self.assertEqual(m.view()['finish']['errors'],1)
        with patch('desk_reviewer._owner') as launch:
            self.assertIsNone(reviewer(None,'other'))
            launch.assert_not_called()


    def test_owner_lookup_fails_closed(self):
        from types import SimpleNamespace
        from desk_tracker import NOTES
        request=SimpleNamespace(client_address=('127.0.0.1',45678),server=SimpleNamespace(server_port=8797))
        with patch('desk_reviewer.os.name','nt'), patch('desk_reviewer._owner',side_effect=OSError()) as check:
            self.assertIsNone(reviewer(request,NOTES))
            check.assert_called_once_with(45678,8797)
            request.client_address=('example.invalid',12345)
            self.assertIsNone(reviewer(request,NOTES))
            self.assertEqual(check.call_count,1)


    @unittest.skipUnless(sys.platform=='win32','Windows task priority')
    def test_scheduled_priority_in_disposable_process(self):
        import subprocess
        script=('import ctypes,runner_desk as rd; k=ctypes.windll.kernel32; '
                'print(k.GetPriorityClass(ctypes.c_void_p(-1))); rd.interactive_priority(); print(k.GetPriorityClass(ctypes.c_void_p(-1)))')
        for mode in (subprocess.BELOW_NORMAL_PRIORITY_CLASS,subprocess.NORMAL_PRIORITY_CLASS):
            values=subprocess.check_output([sys.executable,'-B','-c',script],cwd=Path(rd.__file__).parent,
                    creationflags=mode|subprocess.CREATE_NO_WINDOW,timeout=15,text=True)
            self.assertEqual(values.split(),[str(mode),str(subprocess.NORMAL_PRIORITY_CLASS)])
