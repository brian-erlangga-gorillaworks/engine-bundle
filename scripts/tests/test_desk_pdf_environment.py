"""Offline approval and sandbox safety tests. No external requests."""
from pathlib import Path
import unittest, tempfile, time, json, threading, sys
from unittest.mock import Mock, patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
import desk_pdf_environment as env
import desk_guard_decision as guard
import desk_owner as o
from test_desk_owner import Fake, USER

class Setup(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
    def test_concurrent_copy_and_interrupt(self):
        event=threading.Event()
        copy=Mock(side_effect=lambda: 'passed' if event.wait(3) else 'failed')
        e=env.Environment(self.root,copy=copy)
        self.assertTrue(e.start('test-copy')['busy'])
        self.assertTrue(e.start('test-copy')['busy'])
        self.assertEqual(env.Environment(self.root).start('test-copy'),{'error':'uncertain'})
        event.set()
        for _ in range(100):
            if not e.view()['busy']:break
            time.sleep(.02)
        self.assertEqual(e.view()['db'],'passed')
        self.assertEqual(copy.call_count,1)
        self.assertFalse(e.marker.exists())
    def test_unknown_cleanup_retains_hold(self):
        e=env.Environment(self.root,copy=Mock(side_effect=OSError('secret')))
        e.start('test-copy')
        for _ in range(100):
            if not e.view()['busy']:break
            time.sleep(.02)
        self.assertTrue(e.marker.exists())
        self.assertEqual(e.start('test-copy'),{'error':'uncertain'})
        self.assertNotIn('secret',json.dumps(e.view()))
    def test_tokens_and_diagnostics_redacted(self):
        fail=Mock(side_effect=ValueError('secret'))
        result=env.access(fail,lambda k:'secret',fail)
        self.assertEqual(result,dict(login=True,linear=False,github=False,policy='unknown'))
    def test_reject_arbitrary_operation(self):
        self.assertEqual(env.Environment(self.root).start('push'),dict(error='invalid'))
    def test_sql_unpinned(self):
        temp=self.root/'script.py'
        temp.write_text("raise RuntimeError()")
        with patch.object(env,'DB_SCRIPT',temp),patch.object(env.subprocess,'run') as run:
            self.assertEqual(env.local_sql(),'unavailable')
            run.assert_not_called()

class Publication(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.f=Fake()
        self.f.pr.update(number=3680,id=o.REVIEWS[3680][0],changed_files=3,additions=3,deletions=3)
        self.f.pr['head']['ref']=o.REVIEWS[3680][1]
        self.f.files=[dict(self.f.files[0],filename=k) for k in sorted(guard.PATHS)]
        self.base='a'*40
        self.policy=dict(env.POLICY)
        def fetch(path):
            if path.endswith('/pulls/3680'):return self.f.pr
            if '/branches/' in path:return dict(name=o.TARGET,commit=dict(sha=self.base))
            if '/contents/' in path:return dict(sha=self.policy[path.split('.github/')[1].split('?')[0]])
            return self.f(path)
        self.api=o.OwnerReview(Path(tmp.name)/'review.db',fetch)
        self.packet=dict(op='inspect',number=3680,project=o.PROJECT)
        self.send=Mock(side_effect=lambda body:dict(id=9,user=self.f.who,body=body))
        self.approve()
    def approve(self):
        inspect=self.api.action(self.packet,USER)
        result=self.api.action(dict(self.packet,op='approve',proof=inspect['token'],reason='checked',phrase='approve 3680 bbbbbbbb'),USER)
        self.seal=result['saved']['seal']
    def offer(self):
        token=self.api.action(self.packet,USER)['token']
        return dict(self.packet,op='publish-guard',token=token,seal=self.seal,phrase='post approve 3680 bbbbbbbb')
    def publish(self,p):
        return guard.publish(self.api,p,USER,self.send)
    def test_comment_bound_to_both_commits_and_one_receipt(self):
        p=self.offer()
        self.send.assert_not_called()
        self.assertEqual(self.publish(p)['comment'],'9')
        self.assertEqual(self.publish(p)['error'],'expired')
        self.assertEqual(self.publish(self.offer())['error'],'duplicate')
        self.send.assert_called_once_with('/approve-pdf-guard feature/mar-581 #3680 '+'b'*40+' '+'a'*40)
    def test_unknown_after_send_never_retries(self):
        self.send.side_effect=TimeoutError()
        self.assertEqual(self.publish(self.offer())['error'],'uncertain')
        self.assertEqual(self.publish(self.offer())['error'],'duplicate')
        self.assertEqual(self.send.call_count,1)
    def test_later_local_revoke_blocks_approval(self):
        p=self.offer()
        res=self.api.action(dict(self.packet,op='revoke',proof=self.seal,reason='changed',phrase='revoke 3680 bbbbbbbb'),USER)
        self.assertEqual(self.publish(p)['error'],'conflict')
        self.send.assert_not_called()
        self.seal=res['saved']['seal']
        self.assertEqual(self.publish(dict(self.offer(),phrase='post revoke 3680 bbbbbbbb'))['comment'],'9')
        self.send.assert_called_once_with('/revoke-pdf-guard')
    def test_reject_bad_confirm_and_extra_fields(self):
        for changes in [dict(number=3679),dict(body='other'),dict(phrase='approve'),dict(project='other')]:
            self.assertIn('error',self.publish(dict(self.offer(),**changes)))
        self.send.assert_not_called()
    def test_stale_base_or_policy(self):
        self.base='e'*40
        self.assertEqual(self.publish(self.offer())['error'],'changed')
        self.base='a'*40
        self.policy['scripts/pdf-scope-guard.py']='f'*40
        self.assertEqual(self.publish(self.offer())['error'],'policy')
        self.send.assert_not_called()
    def test_pre_send_read_error_allows_a_fresh_offer(self):
        p=self.offer()
        real=self.api.get
        calls=[]
        def offline(route):
            calls.append(route)
            if len(calls)>1 and '/branches/' in calls[-2]:
                raise OSError('offline')
            return real(route)
        self.api.get=offline
        self.assertEqual(self.publish(p)['error'],'unavailable')
        self.send.assert_not_called()
        self.api.get=real
        self.assertEqual(self.publish(self.offer())['comment'],'9')
    def test_withdraw_after_ready_and_rename(self):
        row=self.api.action(dict(self.packet,op='revoke',proof=self.seal,reason='changed',phrase='revoke 3680 bbbbbbbb'),USER)
        self.seal=row['saved']['seal']
        self.f.pr.update(draft=True,title='new')
        self.assertEqual(self.publish(dict(self.offer(),phrase='post revoke 3680 bbbbbbbb'))['comment'],'9')
        self.send.assert_called_once_with('/revoke-pdf-guard')
    def test_identity(self):
        p=self.offer()
        self.f.who['id']=123
        self.assertEqual(self.publish(p)['error'],'identity')
        self.send.assert_not_called()
    def test_diff_after_inspection(self):
        p=self.offer()
        self.f.pr['head']['sha']='c'*40
        self.assertEqual(self.publish(p)['error'],'changed')
        self.send.assert_not_called()

if __name__=='__main__':unittest.main()

