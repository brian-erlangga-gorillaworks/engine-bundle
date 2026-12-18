"""Offline fixtures for project summaries and the single approved pilot."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "runner"))
import desk_tracker as desk
import desk_dispatch as dispatch
import desk_fleet as fleet
import approved_probe as probe


def issue(identifier, state, kind):
    return dict(id=identifier, identifier=identifier, title="Example", state=dict(name=state, type=kind),
                labels=dict(nodes=[dict(name="agent-ready")], pageInfo=dict(hasNextPage=False)))


def page(rows, after=None):
    return dict(nodes=rows, pageInfo=dict(hasNextPage=bool(after), endCursor=after))


class SummaryTest(unittest.TestCase):
    def test_pages_and_stale_labels(self):
        probe, handoff = sorted(desk.PROBES)
        pages = {None: page([issue('A','Done','completed'), issue('B','Duplicate','canceled')], 'page2'),
                 'page2': page([issue('C','In Review','started'),issue(probe,'Todo','unstarted'),
                                issue(handoff,'Done','completed')])}
        result = desk.summarize(desk.pages(lambda after:pages[after]))
        self.assertEqual((result['total'],result['stale']), (3,2))
        self.assertEqual([row['id'] for row in result['issues']], ['C'])
        self.assertEqual([row['status'] for row in result['probes']], ['Todo','Done'])

    def test_partial_data_never_reported_as_a_fresh_count(self):
        a = issue('A','Todo','unstarted')
        for data in [page([a,a]), page([a], 'repeat')]:
            with self.assertRaises(ValueError):
                list(desk.pages(lambda after: data))

    def test_cache_preserves_last_success(self):
        cache = desk.Cache()
        first = cache.get('p', lambda:dict(total=9), ttl=0)
        result = cache.get('p', lambda:1/0)
        self.assertTrue(result['error'])
        self.assertEqual(first['at'], result['at'])
        self.assertEqual(result['total'],9)
        self.assertNotIn('division',str(result))

    def test_holds_and_mixed_labels(self):
        a=issue('A','In Review','started')
        a['labels']['nodes'] += [dict(name='high-risk'),dict(name='Bug')]
        info = desk.classify(a)
        self.assertTrue(info['bug'])
        self.assertEqual(info['action'],'Human merge')
        self.assertIsNone(info['project'])
        a['state'] = dict(name='Done',type='completed')
        self.assertEqual(desk.summarize([a])['issues'],[])
        a['state'] = dict(name='Todo',type='unstarted')
        a['labels']['nodes'].append(dict(name='agent-blocked'))
        self.assertEqual(desk.classify(a)['action'],'Blocked')

    def test_link_types(self):
        urls = ['javascript:bad','https://github.com/company/repo/pull/123',
                'https://linear.app/team/doc','https://github.com.example.org/company/repo/pull/1']
        result = desk.links([dict(url=u) for u in urls])
        self.assertEqual([r['pr'] for r in result],[True,False,False])
        self.assertEqual(result[0]['title'],'PR #123')


class DispatchTest(unittest.TestCase):
    def test_approval_and_dependency(self):
        j=dispatch.Work('B','repo','v1',('web/search',),('A',))
        self.assertEqual(dispatch.decide(j,set(),{'A'}),'hold')
        self.assertEqual(dispatch.decide(j,{j},set()),'waiting')
        self.assertEqual(dispatch.decide(j,{j},{'A'}),'agent-ready')

    def test_approval_bound_to_scope_and_not_state(self):
        from dataclasses import replace
        j=dispatch.Work('B','repo','v1',('web/search',))
        self.assertEqual(dispatch.decide(replace(j,state='repair'),{j},set()),'agent-ready')
        self.assertEqual(dispatch.decide(replace(j,paths=('other',)),{j},set()),'hold')
        self.assertEqual(dispatch.decide(replace(j,critical=True),{j},set()),'hold')

    def test_critical_gate(self):
        j=dispatch.Work('B','repo','v1',('web/search',),state='needs-merge',critical=True)
        proof=dispatch.Resolution('v1',True,True,True)
        for p,tag in [(None,True),(proof,False),(dispatch.Resolution('v2',True,True,True),True),
                      (dispatch.Resolution('v1',True,True,False),True),
                      (dispatch.Resolution('v1',False,True,True),True)]:
            self.assertEqual(dispatch.decide(j,{j},set(),p,tag),'needs-human-review')
        self.assertEqual(dispatch.decide(j,{j},set(),proof,True),'reconcile-merge')

    def test_parallel_claims(self):
        with tempfile.TemporaryDirectory() as temp:
            store=dispatch.Claims(Path(temp)/'test.sqlite')
            x,y,z=[dispatch.Work(i,'repo','v1',(p,)) for i,p in [('X','web'),('Y','WEB/shared'),('Z','backend')]]
            def start(pair):
                machine,job=pair
                return store.acquire(machine,job,{x,y,z},set(),isolated=True)
            with ThreadPoolExecutor(max_workers=3) as pool:
                winners=list(pool.map(start,[('a',x),('b',x),('c',x)]))
            self.assertEqual(sum(bool(w) for w in winners),1)
            self.assertIsNone(start(('d',y)))
            self.assertIsNone(store.acquire('d',z,{z},set()))
            self.assertTrue(start(('d',z)))
            self.assertFalse(store.release('X','old'))
            self.assertTrue(store.release('X',next(w for w in winners if w)))

    def test_settings_conflicts_and_hosts(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg=fleet.Registry(Path(tmp)/'config.db')
            ms=reg.read()['machines']
            allowed={m['scope'] for m in ms}
            reg.save(0,ms,allowed)
            with self.assertRaises(RuntimeError):
                reg.save(0,ms,allowed)
            for invalid in [dict(host='unknown'),dict(profile=-1),dict(scope='unknown'),dict(paused=1)]:
                with self.assertRaises(ValueError):
                    reg.save(1,[dict(ms[0],**invalid)],allowed)

    def test_running_assignment_does_not_lock_other_machines(self):
        # Report bug 3: an unchanged running row (saved unpaused by its owner) must not block edits elsewhere.
        import json, sqlite3
        from contextlib import closing
        with tempfile.TemporaryDirectory() as tmp:
            reg=fleet.Registry(Path(tmp)/'config.db')
            allowed={m['scope'] for m in reg.read()['machines']}
            scope=sorted(allowed)[0]
            row=dict(host='minisforum4',scope=scope,profile=1,paused=True,model='gpt-6.2-sol',effort='high')
            reg.save(reg.read()['rev'],[row],allowed)
            active=dict(row,paused=False)
            with closing(sqlite3.connect(reg.path)) as db, db:
                db.execute('UPDATE config SET data=? WHERE id=1',(json.dumps([active]),))
            other=dict(host='minisforum1',scope=scope,profile=0,paused=True)
            saved=reg.save(reg.read()['rev'],[active,other],allowed)
            self.assertEqual([m['host'] for m in saved['machines']],['minisforum4','minisforum1'])
            with self.assertRaisesRegex(ValueError,'Unsupported preference'):
                reg.save(saved['rev'],[dict(active,effort='low'),other],allowed)


class ApprovedTest(unittest.TestCase):
    def test_reject_changed_facts_and_other_host(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with patch.object(probe.socket,'gethostname',return_value='another'):
                self.assertFalse(probe.check(folder,probe.EXPECTED)['eligible'])
            with patch.object(probe.socket,'gethostname',return_value='minisforum4'):
                for field in probe.EXPECTED:
                    changed = {**probe.EXPECTED, field:'unexpected'}
                    self.assertFalse(probe.check(folder, changed)['eligible'])
                self.assertEqual(list(folder.iterdir()),[])

    def test_claim_is_single_use(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(probe.socket,'gethostname',return_value='minisforum4'), patch.object(probe.pilot.subprocess,'run') as test:
            test.return_value.returncode = 0
            test.return_value.stderr = b"OK"
            with ThreadPoolExecutor(max_workers=3) as pool:
                results = list(pool.map(lambda _: probe.check(Path(tmp), probe.EXPECTED), range(3)))
            self.assertEqual(sum(row['executed'] for row in results),1)
            self.assertFalse(probe.check(Path(tmp), probe.EXPECTED)['executed'])
            test.assert_called_once()
