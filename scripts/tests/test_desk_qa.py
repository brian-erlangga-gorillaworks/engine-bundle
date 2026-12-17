"""Local approval is keyed to one final worker result. No live workflow or user approval."""
from pathlib import Path
from unittest.mock import patch
import tempfile,sys,unittest,sqlite3
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
import desk_build as b
from desk_runs import Runs
from desk_fleet import Registry
import desk_qa_preview as preview


class ApprovalTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        db=Path(t.name)/'data.db'
        self.enterContext(patch.object(b.stage,'FEATURE',False))
        self.enterContext(patch.object(b.stage,'PLAN',None))
        self.build=b.Builds(Registry(db),Runs(db,True))
        self.result=dict(run='a'*32,head='b'*40,proof='c'*64,state='qa-ready',sessions=2)
        self.info=dict(engine=b.stage.ENGINE,head=self.result['head'],history=[self.result],
                       phase='ready',dirty=0,active=None,paused=True,activity={'checks':'passed'})
        self.build.put('snapshot',self.info)
        self.build.put('verified',dict(self.result,engine=b.stage.ENGINE))
        self.packet=dict(op='approve-qa',project=b.NOTES,confirmation='I approve',
                         **{k:self.result[k] for k in ('run','head','proof')})

    def approve(self,data):
        return self.build.action(data,reviewer='Fixture')

    def test_reviewer_must_be_authorized_outside_packet(self):
        for data in (self.packet,dict(self.packet,reviewer='Fixture')):
            with self.assertRaises(b.Blocked):
                self.build.action(data)
        with self.assertRaises(b.Blocked):
            self.approve(dict(self.packet,reviewer='Other'))
        self.assertIsNone(self.build.view()['qa'])
        self.assertEqual(self.approve(self.packet)['reviewer'],'Fixture')

    def test_explicit_confirmation_only(self):
        for phrase in ('',None,True,'I approved','approve','I approve now','I deny'):
            with self.assertRaises(b.Blocked):
                self.approve(dict(self.packet,confirmation=phrase))
        for change in (dict(head='1'*40),dict(run='1'*32),dict(proof='0'*64),dict(project='other'),dict(extra=True)):
            with self.assertRaises(b.Blocked):
                self.approve(dict(self.packet,**change))
        self.assertIsNone(self.build.view()['qa'])

    def test_stale_or_held_result_cannot_be_approved(self):
        for change in (dict(phase='stopped'),dict(active='busy'),dict(paused=False),dict(dirty=1),
                       dict(history=[]),dict(activity={'checks':'failed'}),dict(activity={'reviewHeld':True}),
                       dict(history=[dict(self.result,state='held')]),dict(head='c'*40)):
            self.build.put('snapshot',dict(self.info,**change))
            with self.assertRaises(b.Blocked):
                self.approve(self.packet)
        self.build.put('snapshot',self.info)
        self.build.put('lease',dict(run='busy'))
        with self.assertRaises(b.Blocked):
            self.approve(self.packet)
        self.build.put('lease',None)
        self.build.put('verified',dict(self.result,engine='other'))
        with self.assertRaises(b.Blocked):
            self.approve(self.packet)

    def test_idempotent_durable_decision_never_follows_new_run(self):
        with ThreadPoolExecutor(2) as pool:
            results=list(pool.map(self.approve,[self.packet,dict(self.packet,confirmation=' i approve ')]))
        self.assertEqual(results[0],results[1])
        self.assertTrue(results[0]['approved'])
        self.assertNotIn('confirmation',results[0])
        other=b.Builds(self.build.registry,self.build.runs)
        self.assertEqual(other.view()['qa'],results[0])
        self.assertEqual(sum(e['kind']=='human-qa' for e in other.view()['events']),1)
        for change in (dict(run='2'*32),dict(proof='1'*64)):
            newer=dict(self.result,**change)
            other.put('snapshot',dict(self.info,history=[newer]))
            other.put('verified',dict(newer,engine=b.stage.ENGINE))
            self.assertTrue(other.view()['info']['verified'])
            self.assertIsNone(other.view()['qa'])

    def test_unknown_and_changed_previews_fail_closed(self):
        with self.assertRaises(KeyError):
            preview.snapshot('bad')
        with tempfile.TemporaryDirectory() as t:
            (Path(t)/'revision.json').write_text('{}')
            with patch.dict(preview.ARTIFACTS,{'bad':(Path(t),'a'*64)}),self.assertRaises(ValueError):
                preview.snapshot('bad')

    def test_reviewed_artifact_bound_to_exact_receipt(self):
        import json,hashlib
        folder=self.build.file.parent
        blobs={'server.mjs':b'// fixture','notes.html':b'<title>ok</title>'}
        for name,data in blobs.items():
            (folder/name).write_bytes(data)
        sha=lambda data:hashlib.sha256(data).hexdigest()
        raw=json.dumps(dict(head=self.result['head'],hashes={k:sha(v) for k,v in blobs.items()})).encode()
        (folder/'revision.json').write_bytes(raw)
        for run,digest in [('1'*32,sha(raw)),(self.result['run'],'0'*64)]:
            with self.assertRaises(ValueError):
                preview.register(self.build.file,run,folder,digest)
        preview.register(self.build.file,self.result['run'],folder,sha(raw))
        preview.register(self.build.file,self.result['run'],folder,sha(raw))
        with sqlite3.connect(self.build.file) as db:
            identity=self.build.result_state(db)['identity']
            saved=preview.registered(db,identity,folder)
            for key in ('project','engine','proof','run','head'):
                self.assertIsNone(preview.registered(db,dict(identity,**{key:'changed'}),folder))
        db.close()
        (folder/'notes.html').write_bytes(b'changed')
        self.assertEqual(preview.snapshot(self.result['head'],saved),blobs)
        (saved[0]/'server.mjs').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            preview.snapshot(self.result['head'],saved)
        self.assertIsNone(self.build.view()['qa'])
