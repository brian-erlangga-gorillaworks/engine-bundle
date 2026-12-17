"""Loopback-only project verification, fixed request shape and local owner checks."""
import http.client
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
import runner_desk as rd


class ProjectHTTP(unittest.TestCase):
    def setUp(self):
        home=self.enterContext(tempfile.TemporaryDirectory())
        self.desk=rd.Desk(Path(home)/'fixture.db',True)
        self.addCleanup(self.desk.close_reader)
        self.key='00000000-0000-4000-8000-000000000123'
        self.desk.seen.update({'project/'+self.key,'project/'+rd.tracker.NOTES})
        self.adapter=Mock()
        self.desk.project_builds=self.adapter
        self.adapter.view.return_value=dict(project=self.key,state='idle',machines=[],checks=[])
        self.adapter.action.return_value=dict(project=self.key,state='checking',machines=[],checks=[])
        self.owner=self.enterContext(patch.object(rd.desk_reviewer,'local_owner',return_value=True))
        self.server=self.enterContext(rd.ThreadingHTTPServer(('127.0.0.1',0),rd.Handler))
        self.server.desk=self.desk
        threading.Thread(target=self.server.serve_forever,kwargs={'poll_interval':0.01},daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.origin='http://127.0.0.1:'+str(self.server.server_port)
        self.packet=dict(project=self.key,host='examplebox2',op='check')

    def call(self,data=None,key=None,origin=None,route='/api/project-build'):
        client=http.client.HTTPConnection(*self.server.server_address,timeout=3)
        try:
            if data is None:
                client.request('GET',route+'/'+(key or self.key),headers={'X-Desk':'read'})
            else:
                headers={'X-Desk':'draft','Content-Type':'application/json'}
                if origin!='':headers['Origin']=origin or self.origin
                client.request('POST',route,json.dumps(data),headers)
            reply=client.getresponse()
            return reply.status,json.load(reply)
        finally:
            client.close()

    def test_read_only_until_explicit_action(self):
        self.assertEqual(self.call(),(200,self.adapter.view.return_value))
        self.adapter.view.assert_called_once_with(self.key)
        self.adapter.action.assert_not_called()
        self.assertEqual(self.call(self.packet),(200,self.adapter.action.return_value))
        self.adapter.action.assert_called_once_with(self.packet)
        approve=dict(self.packet,op='start',token='approved-offer')
        self.assertEqual(self.call(approve)[0],200)
        self.adapter.action.assert_called_with(approve)

    def test_unsupported_and_unlisted_project(self):
        for key in (rd.tracker.NOTES,'99984810-4be2-5cd9-a8b6-9f9662846139','not-a-project'):
            self.assertEqual(self.call(key=key)[0],404)
            self.assertEqual(self.call(dict(self.packet,project=key))[0],400)
        for values in (dict(path='fixture'),dict(policy={}),dict(executable='x'),dict(host='other'),
                       dict(op='start'),dict(op='start',token=''),dict(op='reset'),dict(token='unused')):
            self.assertEqual(self.call(dict(self.packet,**values))[0],400)
        self.adapter.view.assert_not_called()
        self.adapter.action.assert_not_called()

    def test_local_owner_and_enabled_required(self):
        self.assertEqual(self.call(self.packet,origin='https://example.invalid')[0],403)
        self.assertEqual(self.call(self.packet,origin='')[1],dict(error='owner'))
        self.owner.return_value=None
        self.assertEqual(self.call(self.packet)[1],dict(error='owner'))
        self.owner.return_value=True
        self.desk.runs.enabled=False
        self.assertEqual(self.call(self.packet)[1],dict(error='owner'))
        self.adapter.action.assert_not_called()

    def test_unqualified_full_project_cannot_fall_back_to_partial_dispatch(self):
        self.desk.seen.add('project/'+rd.tracker.PDF)
        self.adapter.view.return_value.update(project=rd.tracker.PDF)
        packet=dict(self.packet,project=rd.tracker.PDF,op='start',token='fixture')
        status,view=self.call(packet)
        self.assertEqual(status,200)
        self.assertTrue(view['fullRunRequired'])
        self.assertFalse(view['deliveryReady'])
        self.assertEqual(view['state'],'held')
        self.adapter.action.assert_not_called()

    def test_lost_ack_is_uncertain(self):
        self.adapter.action.side_effect=TimeoutError('private details')
        self.assertEqual(self.call(dict(self.packet,op='start',token='test')),(200,dict(error='uncertain')))
        self.adapter.action.assert_called_once()

    def test_setup_is_local_owner_only_and_cannot_launch(self):
        def post(**kwargs):
            return self.call(dict(self.packet,op='status'),route='/api/project-setup',**kwargs)
        self.desk.worker_setup.action=Mock(return_value={'state':'missing'})
        self.assertEqual(post(origin='')[1],{'error':'owner'})
        self.owner.return_value=False
        self.assertEqual(post()[1],{'error':'owner'})
        self.owner.return_value=True
        self.assertEqual(self.call(dict(self.packet,project=rd.tracker.NOTES),route='/api/project-setup')[0],400)
        self.desk.worker_setup.action.assert_not_called()
        self.assertEqual(post(),(200,{'state':'missing'}))
        self.adapter.action.assert_not_called()

    def test_prepare_owner_only(self):
        self.desk.pdf_setup.action=Mock(return_value={'paused':True})
        packet=dict(self.packet,op='status')
        def post(data=packet,**kwargs):return self.call(data,route='/api/project-prepare',**kwargs)
        self.assertEqual(post(origin='')[1],{'error':'owner'})
        self.owner.return_value=False
        self.assertEqual(post()[1],{'error':'owner'})
        self.owner.return_value=True
        self.assertEqual(post(dict(packet,project=rd.tracker.NOTES))[0],400)
        self.desk.pdf_setup.action.assert_not_called()
        self.assertEqual(post(),(200,{'paused':True}))
        self.adapter.action.assert_not_called()
