"""No external calls or live decisions. Exercise the real handler in a disposable database."""
import copy
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import http.client
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
import desk_owner as o

N=3679
USER='domain\\operator'

class Fake:
    def __init__(self):
        ref=lambda name,x:dict(repo=dict(full_name=o.REPO,id=o.REPO_ID),ref=name,sha=x*40)
        self.who=dict(id=o.OWNER,type='User',login='test-owner')
        self.pr=dict(number=N,id=o.REVIEWS[N][0],state='open',merged=False,base=ref(o.TARGET,'a'),
                     head=ref(o.REVIEWS[N][1],'b'),title='MAR-1124 test',draft=False,
                     additions=1,deletions=1,changed_files=1)
        self.files=[dict(filename='src/module.ts',sha='e'*40,status='modified',patch='@@ -1 +1 @@\n-a\n+b',
                         additions=1,deletions=1,changes=2)]
        self.calls=[]
        self.offline=False
    def __call__(self,route):
        self.calls.append(route)
        if self.offline:raise OSError('private diagnostics')
        if route=='user':return self.who
        if '/check-runs?' in route:return {'total_count':1,'check_runs':[dict(head_sha=self.pr['head']['sha'],status='completed',conclusion='failure',app=dict(slug='github-actions'),name='guard')]}
        if '/reviews?' in route:return []
        if '/files?' in route:
            start=(int(route.rsplit('=',1)[1])-1)*100
            return self.files[start:start+100]
        if route!=f'repos/{o.REPO}/pulls/{N}':raise AssertionError(route)
        return self.pr

class Decisions(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.path=Path(td.name)/'review.db'
        self.fake=Fake()
        self.api=o.OwnerReview(self.path,self.fake)
        self.packet=dict(op='inspect',number=N,project=o.PROJECT)
    def inspect(self):
        return self.api.action(self.packet,USER)
    def decide(self, view, op='approve', **changes):
        return {**self.packet,'op':op,'proof':view['token'],'reason':'Reviewed exact diff',
                'phrase':o.challenge(op,N,'b'*40),**changes}
    def test_false_identity(self):
        self.fake.who['id']+=1
        self.assertEqual(self.inspect(),{'error':'identity'})
        self.assertFalse(self.path.exists())
    def test_decision_is_not_ci_or_peer_review(self):
        view=self.inspect()
        self.api.action(self.decide(view),USER)
        result=self.inspect()
        self.assertEqual(result['state'],'approve')
        self.assertEqual(result['signals']['checks'],'guard')
        self.assertEqual(result['signals']['reviews'],'none')
        self.assertNotIn('grant',result)
    def test_no_injected_fields(self):
        packet=self.decide(self.inspect())
        for extra in [dict(repo='override'),dict(approved=True),dict(head='b'*40),dict(project='other'),
                      dict(number=3),dict(number=3679.0),dict(op='start'),dict(op='merge')]:
            self.assertIn('error',self.api.action({**packet,**extra},USER))
        self.assertEqual([],self.api.ledger.events(N))
    def test_bound_and_one_use(self):
        packet=self.decide(self.inspect())
        self.assertEqual(self.api.action(packet,'other')['error'],'expired')
        self.assertEqual(self.api.action(packet,USER)['error'],'expired')
        self.assertEqual(self.api.action(self.decide(self.inspect(),phrase='yes'),USER)['error'],'phrase')
        self.assertEqual(self.api.action(self.decide(self.inspect(),reason=' '),USER)['error'],'reason')
        self.assertEqual([],self.api.ledger.events(N))
    def test_expired(self):
        packet=self.decide(self.inspect())
        with patch.object(o.time,'monotonic',return_value=10**12):
            self.assertEqual(self.api.action(packet,USER)['error'],'expired')
    def test_changed_file_even_if_same_count(self):
        packet=self.decide(self.inspect())
        self.fake.files[0]['patch']+='x'
        self.assertEqual(self.api.action(packet,USER)['error'],'changed')
    def test_changed_ref(self):
        for part in ['head','base']:
            packet=self.decide(self.inspect())
            self.fake.pr[part]['sha']='c'*40
            self.assertEqual(self.api.action(packet,USER)['error'],'changed')
    def test_wrong_target_or_fork(self):
        for k,v in [('ref','sprint'),('ref','develop'),('repo',dict(id=9,full_name='x/FBO'))]:
            f=Fake()
            f.pr['base'][k]=v
            self.assertEqual(o.OwnerReview(self.path,f).action(self.packet,USER)['error'],'changed')
    def test_read_race(self):
        def move(route):
            row=self.fake(route)
            if '/files?' in route:self.fake.pr['head']['sha']='7'*40
            return row
        self.api.get=move
        self.assertEqual(self.inspect(),{'error':'changed'})
    def test_missing_or_incomplete_patch(self):
        for value in (None,'@@ -1 +1 @@\n-a','@@ -1 +1 @@\n-a\n+b\u202e'):
            self.fake.files[0]['patch']=value
            self.assertEqual(self.inspect(),{'error':'incomplete'})
    def test_duplicates_and_pagination(self):
        self.fake.files=[{**self.fake.files[0],'filename':str(i)} for i in range(101)]
        self.fake.pr.update(changed_files=101,additions=101,deletions=101)
        self.assertEqual(len(self.inspect()['manifest']['files']),101)
        self.fake.files[-1]['filename']='0'
        self.assertEqual(self.inspect(),{'error':'incomplete'})
    def test_replay_concurrency(self):
        packets=[self.decide(self.inspect()) for _ in range(2)]
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda p:self.api.action(p,USER),packets))
        self.assertEqual(sum('saved' in r for r in results),1)
        self.assertIn({'error':'conflict'},results)
        self.assertEqual(len(self.api.ledger.events(N)),1)
    def test_revoke_offline_and_persist(self):
        row=self.api.action(self.decide(self.inspect()),USER)['saved']
        self.api=o.OwnerReview(self.path,self.fake)
        self.assertEqual(self.inspect()['state'],'approve')
        self.fake.pr['head']['sha']='c'*40
        self.assertEqual(self.inspect()['state'],'stale')
        self.fake.offline=True
        p=self.decide({'token':row['seal']},'revoke')
        self.assertIn('error',self.api.action(p,'other'))
        self.assertEqual(self.api.action(p,USER)['saved']['decision'],'revoke')
        self.assertEqual(self.api.action(p,USER)['error'],'conflict')
        events=self.api.ledger.events(N)
        self.assertEqual(events[1]['previous'],row['seal'])
        self.assertNotIn('@@',json.dumps(events))
    def test_decline_and_tamper(self):
        self.api.action(self.decide(self.inspect(),'decline'),USER)
        self.assertEqual(self.inspect()['state'],'decline')
        with closing(sqlite3.connect(self.path)) as db, db:
            with self.assertRaises(sqlite3.IntegrityError):db.execute('DELETE FROM events')
            db.execute('DROP TRIGGER prevent_UPDATE')
            db.execute('UPDATE events SET seal=?',('x',))
        self.assertEqual(self.inspect(),{'error':'audit'})
    def test_outage(self):
        packet=self.decide(self.inspect())
        self.fake.offline=True
        self.assertEqual(self.api.action(packet,USER),{'error':'unavailable'})
        self.assertEqual([],self.api.ledger.events(N))

    def test_http_owner_and_origin(self):
        import runner_desk as rd
        with rd.ThreadingHTTPServer(('127.0.0.1',0),rd.Handler) as server:
            port=server.server_port
            server.desk=SimpleNamespace(runs=SimpleNamespace(enabled=True),
                scope_reviews=self.api,selected_project=lambda x:x)
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                def send(origin='local',owner=USER):
                    with patch.object(rd.desk_reviewer,'local_owner',return_value=owner):
                        headers={'Content-Type':'application/json','X-Desk':'draft'}
                        if origin:headers['Origin']=f'http://127.0.0.1:{port}' if origin=='local' else origin
                        with closing(http.client.HTTPConnection('127.0.0.1',port,timeout=4)) as c:
                            c.request('POST','/api/owner-review',json.dumps(self.packet),headers)
                            r=c.getresponse()
                            return r.status,json.loads(r.read())
                self.assertEqual(send('https://elsewhere.invalid')[0],403)
                self.assertEqual(send(None)[1],{'error':'owner'})
                self.assertEqual(send(owner=None)[1],{'error':'owner'})
                self.assertEqual(self.fake.calls,[])
                self.assertEqual(send()[1]['state'],'pending')
                server.desk.runs.enabled=False
                self.assertEqual(send()[1],{'error':'owner'})
            finally:
                server.shutdown()

if __name__=='__main__':unittest.main()

