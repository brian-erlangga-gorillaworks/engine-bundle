"""Cross-project preparation, no network, assignment, model, or mutation."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
import gwstack_prepare as p


class Preparation(unittest.TestCase):
    def row(self, n, state='started'):
        return dict(id=str(n), identifier=f'DEMO-{n}', project={'id':'inventory'}, updatedAt='date',
                    assignee=None, state=dict(name='In Review' if state=='started' else 'Todo',type=state))

    def test_recovery_never_grants_a_builder_or_completes_work(self):
        live = {f'DEMO-{n}':self.row(n,'started' if n<=6 else 'unstarted') for n in range(1,10)}
        rows = [dict(tracker_id=k,state='in_review' if i<6 else 'todo') for i,k in enumerate(live)]
        prs = {1:dict(ids={'DEMO-1','DEMO-2','DEMO-7'},head='c'*40,state='open'),
               2:dict(ids={'DEMO-2'},head='d'*40,state='open'),
               3:dict(ids={'DEMO-3','DEMO-4'},head='b'*40,state='merged'),
               4:dict(ids={'DEMO-5'},head='a'*40,state='closed')}
        data = p.inventory(rows,live,prs,{'DEMO-6':['f'*40]},['DEMO-4'],['In Review'])
        self.assertEqual([i['route'] for i in data],[
            'verify_existing_pr','resolve_multiple_prs','verify_integration','owner_acceptance',
            'recover_work','verify_integration','verify_existing_pr','queued','queued'])

    def test_comment_links_on_later_pages_and_attachments(self):
        row=self.row(10)
        def query(doc, args):
            self.assertEqual(args['id'],'10')
            more = doc==p.LINKS and args['after'] is None
            page=dict(pageInfo=dict(hasNextPage=more,endCursor='next' if more else None))
            if doc==p.LINKS:
                page['nodes']=[dict(body='https://github.com/team/other/pull/28 '
                                        'https://github.com/team/shop/pull/281' if more else
                                        '[review](https://github.com/team/shop/pull/9#foo)')]
                return dict(issue=dict(row,comments=page))
            self.assertEqual(doc,p.ATTACHMENTS)
            page['nodes']=[dict(url='https://github.com/Team/Shop/pull/7')]
            return dict(issue=dict(row,attachments=page))
        prs={k:dict(ids=set()) for k in (7,9,28)}
        p.references(query,'team/shop',{'DEMO-10':row},prs)
        self.assertFalse(prs[28]['ids'])
        for n in (7,9):
            self.assertEqual(prs[n]['ids'],{'DEMO-10'})

    def test_changed_comment_snapshot_rejected(self):
        row=self.row(2)
        with self.assertRaises(ValueError):
            p.references(lambda *_:dict(issue=dict(row,updatedAt='later')),'team/shop',{'DEMO-2':row},{})

    def test_unrelated_project_rejected_before_network(self):
        profile=dict(project='other',repository='team/shop',feature='work')
        cfg=dict(repo='unused',delivery=dict(linear_project_id='inventory',repository='team/shop',feature='work'))
        with self.assertRaises(ValueError):
            p.prepare(cfg,profile,self.fail,self.fail)

    def test_multiple_github_pages_and_other_base(self):
        def pr(n):
            return dict(number=n, base=dict(ref='work',repo={'full_name':'team/shop'}),
                        title='Address DEMO-30',state='closed',merged_at=None,
                        head=dict(ref='change',sha='a'*40),body='DEMO-1 and DEMO-11')
        data = p.pulls('team/shop','work',lambda _,url:[pr(i) for i in range(1,101)]
                       if url.endswith('page=1') else [pr(101)])
        self.assertEqual(len(data),101)
        self.assertEqual(data[101]['ids'],{'DEMO-30','DEMO-1','DEMO-11'})
        with self.assertRaises(ValueError):
            p.pulls('team/shop','other',lambda *_:[pr(12)])

    def test_legacy_plan_alias_requires_same_ticket_and_unambiguous_key(self):
        row=dict(tracker_id='DEMO-1',id='DEMO03')
        live={'DEMO-1':dict(title='[DEMO-03] Inventory reconciliation')}
        self.assertEqual(p.aliases([row],live),{'DEMO-03':'DEMO-1'})
        self.assertFalse(p.aliases([dict(row,id='B204')],live))
        self.assertFalse(p.aliases([row,dict(row,tracker_id='DEMO-03')],live))
