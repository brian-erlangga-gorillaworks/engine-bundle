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
        # Generic adapter tests must not inherit the operator's live PDF registration.
        self.desk.preparation=rd.desk_full_prepare.Preparation(Path(home)/'profiles')
        self.key='71f5b6fd-4c89-40c2-8d34-d1899f45f6ab'
        self.desk.seen.update({'project/'+self.key,'project/'+rd.tracker.NOTES,'project/'+rd.tracker.PDF})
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
        self.packet=dict(project=self.key,host='minisforum2',op='check')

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
        for key in (rd.tracker.NOTES,'c20da000-01d1-474d-966a-6c419c6824f3','not-a-project'):
            self.assertEqual(self.call(key=key)[0],404)
            self.assertEqual(self.call(dict(self.packet,project=key))[0],400)
        for values in (dict(path='fixture'),dict(policy={}),dict(executable='x'),dict(host='other'),
                       dict(op='start'),dict(op='start',token=''),dict(op='reset'),dict(token='unused')):
            self.assertEqual(self.call(dict(self.packet,**values))[0],400)
        self.adapter.view.assert_not_called()
        self.adapter.action.assert_not_called()

    def test_pdf_registration_never_converts_review_into_start(self):
        key=rd.tracker.PDF
        self.adapter.view.return_value=dict(project=key,state='held',machines=[],checks=[])
        register=self.desk.preparation.root/key/'registration.json'
        register.parent.mkdir(parents=True)
        register.write_text('{}')
        self.desk.pr_status.view=Mock(return_value={'items':{'3679':{'state':'merged'}}})
        self.desk.pdf_loop.start=Mock(return_value={'status':'running'})
        self.assertTrue(self.call(key=key)[1]['fullRunRequired'])
        start=dict(self.packet,project=key,op='start',token='invalid')
        self.assertEqual(self.call(start)[1]['state'],'held')
        verify=dict(project=key,op='verify')
        def send(packet,**kw):
            return self.call(packet,route='/api/owner-review',**kw)
        self.assertEqual(send(verify,origin='')[1],{'error':'owner'})
        self.assertEqual(send(dict(verify,host='other'))[1],{'error':'invalid'})
        self.assertEqual(send(dict(verify,project=self.key))[1],{'error':'owner'})
        self.adapter.view.return_value['state']='running'
        self.assertEqual(send(verify)[1],{'error':'busy'})
        self.desk.pdf_loop.start.assert_not_called()
        self.adapter.view.return_value['state']='held'
        self.assertEqual(send(verify)[1],{'error':'revision'})
        self.desk.pr_status.view.return_value={'items':{'3679':{'state':'open'}}}
        self.assertEqual(send(verify)[1],{'status':'running'})
        self.desk.pdf_loop.start.assert_called_once_with()
        self.adapter.action.assert_not_called()

    def test_only_owner_on_permitted_runner(self):
        packet=dict(host='minisforum4',profile=2,slot='primary',install=True)
        with patch.object(rd,'sign_in',return_value=dict(opened=True)) as action:
            send=lambda data,**kw:self.call(data,route='/api/sign-in',**kw)
            self.assertEqual(send(dict(packet,host='minisforum1'))[0],403)
            self.assertEqual(send(packet,origin='')[0],403)
            self.owner.return_value=None
            self.assertEqual(send(packet)[0],403)
            action.assert_not_called()
            self.owner.return_value=True
            self.assertEqual(send(packet)[1],dict(opened=True))
            action.assert_called_once_with(self.desk,**packet)

    def test_local_owner_and_enabled_required(self):
        self.assertEqual(self.call(self.packet,origin='https://example.invalid')[0],403)
        self.assertEqual(self.call(self.packet,origin='')[1],dict(error='owner'))
        self.owner.return_value=None
        self.assertEqual(self.call(self.packet)[1],dict(error='owner'))
        self.owner.return_value=True
        self.desk.runs.enabled=False
        self.assertEqual(self.call(self.packet)[1],dict(error='owner'))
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
