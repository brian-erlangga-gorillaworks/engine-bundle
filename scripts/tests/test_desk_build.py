"""Offline control-plane tests. No sign-in, Arc, Linear or model calls."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
import desk_build as build
from desk_fleet import Registry
from desk_runs import Runs


class Pilot:
    def __init__(self):
        self.arrived=threading.Event()
        self.finish=threading.Event()
        self.calls=[]
        self.held=False
        self.transport_error=False
        self.history=[]
        self.limit=6
        self.cycles=3
        self.available=5
        self.sessions=3
        self.guidance_version=0
        self.head=build.stage.START
        self.dirty=False
        self.broken=False
        self.active=None

    def remote(self,op,**packet):
        self.calls.append(op)
        if op=='status':
            return dict(digest='abc',head=self.head,starter=build.stage.START,engine=build.stage.ENGINE,cycleLimit=self.cycles,
                        dirty=self.dirty,active=self.active,history=self.history,paused=not self.active,
                        phase='ready' if self.history else 'stopped')
        if op=='diff':
            return dict(digest='abc',files=[],policy=dict(manual=True,blocked=False))
        if op=='test':
            return dict(digest='abc',checks=[dict(ok=not self.broken) for _ in range(7)],ui=dict(ok=True))
        if op=='checkpoint':
            assert packet['confirm']=='human-size-review'
            return dict(checkpoint='d'*40)
        if op=='plan':
            if self.dirty:
                raise build.Blocked('dirty')
            return dict(guidanceVersion=self.guidance_version,cycleLimit=self.cycles,runtime=dict(ok=True),execution=dict(engine=build.stage.FINGERPRINT,host=build.HOST,project=build.NOTES,
                action='feature-ship',version=1,provider='codex',
                slot=packet.get('slot','primary'),repository='pilot/notes-search',targets={'ship':build.TARGET},head=self.head,
                base=build.stage.BASE,branch='codex/notes-search',session_limit=self.limit,scope='fixed'),intent='abc',available=self.available)
        if op=='activate':
            self.grant=packet['grant']
            self.active=self.grant['run']
            return dict(activated=self.active,runtime=dict(ok=True))
        if op in ('stop','pause'):
            assert packet['run']==self.active
            self.held=True
        elif op in ('finish','reconcile'):
            assert packet==dict(run=self.grant['run'],grant=build.desk_progress.digest(self.grant))
            self.active=None
            ack=dict(packet,control='finish',paused=True,revoked=True)
            if op=='finish':
                return ack
            if self.history:
                return dict(ack,receipt=self.history[0])
            raise build.Blocked('uncertain')
        else:
            raise AssertionError(op)
        return {}

    def dispatch(self,registry,transport,claims,read):
        grant=read()
        job=transport.Work('feature-'+grant['run'],'pilot/notes-search',self.head,('.engine',))
        lease=claims.acquire(build.HOST,job,{job},set())
        assert lease and not registry.read()['machines'][0]['paused']
        slot=grant['execution']['slot']
        assert registry.read()['machines'][0].get('slot','primary')==slot
        assert registry.read()['checks']['minisforum2/1/'+slot]['state']=='plan'
        self.arrived.set()
        assert self.finish.wait(5)
        result=dict(run=grant['run'],sessions=self.sessions,state='held' if self.held else 'qa-ready',
                    grant=hashlib.sha256(json.dumps(grant,sort_keys=True,separators=(',',':')).encode()).hexdigest(),
                    head=self.head,proof='b'*64)
        self.history=[result]
        if self.transport_error:
            raise OSError()
        assert claims.release(job.key,lease)
        return result


class BuildTests(unittest.TestCase):
    def setUp(self):
        # Legacy fixtures always exercise local-only grants, independent of installed release markers.
        self.enterContext(patch.object(build.stage,'FEATURE',False))
        self.enterContext(patch.object(build.stage,'PLAN',None))
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name).resolve()/'pilot.db'
        self.r=Registry(self.path)
        self.row=dict(host=build.HOST,scope=build.SCOPE,paused=True,profile=1,slot='primary',**build.TARGET)
        self.r.save(0,[self.row],{build.SCOPE})
        self.runs=Runs(self.path,True)
        self.fake=Pilot()
        self.b=build.Builds(self.r,self.runs,self.fake.remote,lambda:self.fake)
        self.addCleanup(self.wait)

    def op(self,name,**kw):
        if name=='guidance' and 'host' not in kw:
            # The dashboard binds guidance to the machine and assignment revision it showed.
            kw.update(host=build.HOST,rev=self.r.read()['rev'])
        return self.b.action(dict(project=build.NOTES,op=name,**kw))

    def test_guidance_bound_to_machine_and_assignment_revision(self):
        rev=self.r.read()['rev']
        with self.assertRaisesRegex(build.Blocked,'invalid'):
            self.b.action(dict(project=build.NOTES,op='guidance',revision=0,text='No binding'))
        with self.assertRaisesRegex(build.Blocked,'changed'):
            self.op('guidance',revision=0,text='Other machine',host='minisforum3',rev=rev)
        # The assignment moved after the dialog opened: the old packet is refused and nothing is stored.
        self.r.save(rev,[dict(self.row,host='minisforum3')],{build.SCOPE})
        with self.assertRaisesRegex(build.Blocked,'changed'):
            self.op('guidance',revision=0,text='Stale tab',host=build.HOST,rev=rev)
        self.assertEqual(self.b.view()['guidance']['revision'],0)
        # With no assignment at all, the default host must not accept it either.
        self.r.save(rev+1,[],{build.SCOPE})
        with self.assertRaisesRegex(build.Blocked,'changed'):
            self.op('guidance',revision=0,text='Unassigned',host=build.HOST,rev=rev+2)
        self.assertEqual(self.b.view()['guidance']['revision'],0)

    def wait(self):
        self.fake.finish.set()
        until=time.time()+4
        while self.b.live and time.time()<until:
            time.sleep(.01)
        self.assertIsNone(self.b.live)
        thread=getattr(self.b,'worker',None)
        if thread:
            thread.join(3)

    def launch(self):
        token=self.op('plan')['token']
        self.assertNotIn('activate',self.fake.calls)
        ident=self.op('start',token=token)['run']
        self.assertTrue(self.fake.arrived.wait(3))
        return ident

    def test_launch_watches_immediately_then_relaxes_after_pickup(self):
        sequence=[]
        self.b.live=dict(run='new',state='running')
        class Done:
            def is_set(self):
                return False
            def wait(self,seconds):
                sequence.append(seconds)
                return seconds==14 or len(sequence)>5
        def refresh():
            known='new' if sequence else 'old'
            sequence.append('probe')
            return dict(active='new',history=[dict(run=known)])
        self.b.refresh=refresh
        self.b.watch(Done())
        self.b.live=None
        self.assertEqual(sequence,['probe',3,'probe',14])

    def test_transfer_waits_for_approval_and_keeps_checkpoint(self):
        self.fake.guidance_version=1
        self.op('refresh')
        dest=self.r.add_account(build.HOST,1,'Work')
        packet={'from':'primary','slot':dest['id'],'rev':self.r.read()['rev'],'digest':'abc','text':'Continue at this checkpoint','revision':0}
        with self.assertRaisesRegex(build.Blocked,'assignment'):
            self.op('plan',handoff=dict(packet,slot='a'*32))
        with self.assertRaisesRegex(build.Blocked,'changed'):
            self.op('plan',handoff=dict(packet,digest='stale'))
        with self.assertRaisesRegex(build.Blocked,'guidance-unsupported'):
            self.op('plan',handoff=dict(packet,text=''))
        before=self.r.read()['machines']
        plan=self.op('plan',handoff=packet)
        self.assertTrue(plan['handoff'])
        self.assertEqual(plan['account'],'Work')
        self.assertEqual(self.r.read()['machines'],before)
        self.assertNotIn('activate',self.fake.calls)
        targets=[]
        self.b.transport=lambda slot:targets.append(slot) or self.fake
        self.op('start',token=plan['token'])
        self.assertTrue(self.fake.arrived.wait(3))
        self.assertEqual(targets,[dest['id']])
        self.assertEqual(self.fake.grant['owner_guidance'],packet['text'])
        self.assertEqual(self.fake.grant['execution']['head'],self.fake.head)
        self.wait()
        row=self.r.read()['machines'][0]
        self.assertEqual(row['slot'],dest['id'])
        self.assertTrue(row['paused'])

    def test_account_boundary_checks(self):
        import desk_ship_remote as remote
        import os
        from unittest.mock import patch
        cfg={'desk':{'slot':'primary'}}
        pilot=self.path.parent.resolve()/'stage'/'pilot'
        slot='a'*32
        old={'active':False}
        with patch.object(remote,'pilot',pilot,create=True),patch.dict(os.environ):
            with self.assertRaisesRegex(remote.Hold,'hold'):
                remote.transfer_config(cfg,slot,old,{'state':'ship'})
            with self.assertRaisesRegex(remote.Hold,'provider-limit'):
                remote.transfer_config(cfg,slot,old,{'state':'stopped','reason':'Usage limit'})
            with self.assertRaisesRegex(remote.Hold,'assignment'):
                remote.transfer_config(cfg,'../other',old,{'state':'stopped'})
            with self.assertRaisesRegex(remote.Hold,'login'):
                remote.transfer_config(cfg,slot,old,{'state':'stopped'})
            home=remote.account_home(slot)
            home.mkdir(parents=True)
            new=remote.transfer_config(cfg,slot,old,{'state':'stopped'})
            self.assertEqual(os.environ['CODEX_HOME'],str(home))
            self.assertEqual(new['desk']['slot'],slot)
            self.assertEqual(cfg['desk']['slot'],'primary')

    def test_continuous_approval_and_receipt(self):
        self.fake.limit=self.fake.available='continuous'
        self.fake.sessions=125
        before=int(time.time())
        self.launch()
        self.assertEqual(self.fake.grant['execution']['session_limit'],'continuous')
        self.assertLessEqual(before+86400,self.fake.grant['expires'])
        self.assertLessEqual(self.fake.grant['expires'],int(time.time())+86400)
        self.wait()
        self.assertFalse(self.b.view()['uncertain'])
        self.assertIn('finish',self.fake.calls)

    def test_cycle_policy_change_needs_a_current_plan_and_no_implicit_start(self):
        self.fake.limit=self.fake.available='continuous'
        self.op('refresh')
        self.fake.cycles='continuous'
        with self.assertRaisesRegex(build.Blocked,'changed'):
            self.op('plan')
        self.op('refresh')
        self.assertEqual(self.op('plan')['cycleLimit'],'continuous')
        self.assertNotIn('activate',self.fake.calls)

    def test_guidance_requires_explicit_approval_and_version(self):
        self.op('guidance',revision=0,text='Check duplicate titles')
        with self.assertRaisesRegex(build.Blocked,'guidance-unsupported'):
            self.op('plan')
        self.assertNotIn('activate',self.fake.calls)
        self.fake.guidance_version=1
        plan=self.op('plan')
        self.assertEqual(plan['ownerGuidance'],'Check duplicate titles')
        with self.assertRaisesRegex(build.Blocked,'changed'):
            self.op('guidance',revision=0,text='stale')
        self.op('guidance',revision=1,text='Test focus after retry')
        with self.assertRaisesRegex(build.Blocked,'expired'):
            self.op('start',token=plan['token'])
        run=self.launch()
        self.assertEqual(self.fake.grant['owner_guidance'],'Test focus after retry')
        saved=self.b.view()['guidance']
        self.assertEqual(saved['approved'],run)
        self.assertEqual(saved['text'],'')
        self.op('guidance',revision=saved['revision'],text='Next request')
        self.assertEqual(self.fake.grant['owner_guidance'],'Test focus after retry')
        self.wait()
        self.assertEqual(self.b.view()['guidance']['text'],'Next request')

    def test_guidance_validation(self):
        for text in (True,7,'test'+chr(0),'a'*1201,' blank '):
            with self.assertRaisesRegex(build.Blocked,'invalid'):
                self.op('guidance',revision=0,text=text)
        self.assertEqual(self.b.view()['guidance']['revision'],0)

    def test_revision_evidence_binds_sweep_to_head(self):
        import desk_ship_remote as remote
        from unittest.mock import patch
        head='a'*40
        root=self.path.parent.resolve()
        key='2026-12-16-0123456789'
        folder=root/'.engine'/'sweep'/key
        folder.mkdir(parents=True)
        (folder/'bugs.json').write_text('[{"severity":"blocking","title":"Missing confirmation"}]')
        triage=folder/'triage.json'
        def git(*args):
            if args[0]=='rev-list':
                return head.encode()
            if args[0]=='show':
                return b'1000'
            if args[0]=='rev-parse':
                return b'abcd'
            if '--name-only' in args:
                return b'verify/search.cjs'
            if '--numstat' in args:
                return b'10\t2\tserver.mjs\n'
            return b''
        session=dict(launched=True,spell='sweep',head=head,capture=key,bugs=1)
        with patch.multiple(remote,repo=root,git=git,starter='b'*40,create=True):
            triage.write_text(json.dumps({'head':'other'}))
            self.assertNotIn('findings',remote.revision_evidence(head,[session])[0])
            triage.write_text(json.dumps({'head':head}))
            row=remote.revision_evidence(head,[session])[0]
            self.assertEqual(row['protectedChanges'],['verify/search.cjs'])
            self.assertEqual(row['changes'][0]['removed'],2)
            self.assertEqual(row['findings'][0]['title'],'Missing confirmation')
            interrupted=remote.revision_evidence(head,[dict(session,outcome='blocked',bugs=None)])[0]
            self.assertEqual(interrupted['sweepState'],'incomplete')
            self.assertNotIn('findings',interrupted)
            self.assertEqual(len(interrupted['observations']),1)
            history=[str(n)*40 for n in range(1,7)]+[head]
            def trail(*args):
                return '\n'.join(reversed(history)).encode() if args[0]=='rev-list' else git(*args)
            with patch.object(remote,'git',trail):
                rows=remote.revision_evidence(head,[session])
                self.assertEqual([r['head'] for r in rows],history)
                self.assertEqual(rows[0]['sweepState'],'none')
                self.assertEqual(rows[-1]['commitCount'],7)
            self.assertNotIn('findings',remote.revision_evidence(head,[dict(session,capture='../other')])[0])

    def test_nested_sweep_frames_and_ancestor_fallback(self):
        import desk_ship_remote as remote
        from unittest.mock import patch
        import os,struct,zlib
        def png(w):
            def chunk(key,data):
                return struct.pack('>I',len(data))+key+data+struct.pack('>I',zlib.crc32(key+data))
            return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,800,8,2,0,0,0))+
                    chunk(b'IDAT',zlib.compress(bytes((w*3+1)*800)))+chunk(b'IEND',b''))
        key='2026-12-16-aaaaaaaaaa'
        root=self.path.parent.resolve()
        folder=root/'.engine'/'sweep'/key
        shots=folder/'evidence'/'recovery'/'phone'
        shots.mkdir(parents=True)
        for i,width in enumerate([320,1440,390,6000,380]):
            file=shots/f'frame{i}.png'
            data=png(width)
            file.write_bytes(data[:-7] if i==4 else data)
            os.utime(file,(100+i,100+i))
        result=remote.sweep_images(folder,640000,True)
        self.assertEqual((result['width'],result['captured'],result['alternate']['width']),(390,102,1440))
        self.assertEqual(remote.sweep_images(folder,10),{})
        head='a'*40
        step=dict(launched=True,spell='sweep',head=head,capture=key)
        with patch.multiple(remote,repo=root,git=lambda *args:b'',starter='b'*40,create=True):
            def prior(rows=None):
                return remote.earlier_preview('c'*40,[step],rows or [])
            (folder/'triage.json').write_text(json.dumps({'head':'wrong'}))
            self.assertIsNone(prior())
            (folder/'triage.json').write_text(json.dumps({'head':head}))
            self.assertEqual(prior()['head'],head)
            self.assertIsNone(prior([dict(head='d'*40,png='x')]))
            self.assertIsNone(prior([dict(head=head)]))

    def test_limit_contract(self):
        self.assertTrue(build.accepts_sessions(3,3))
        self.assertTrue(build.accepts_sessions('continuous',0))
        for limit,used in [(3,4),(False,0),(0,0),('unlimited',7),('continuous',-1),
                           ('continuous',True),('continuous',1.2),('continuous','3')]:
            self.assertFalse(build.accepts_sessions(limit,used))
        for self.fake.limit,self.fake.available in [('continuous',3),(3,'continuous'),(6,2),
                                                    ('unlimited','unlimited'),(True,True)]:
            with self.assertRaisesRegex(build.Blocked,'changed'):
                self.op('plan')
        self.assertNotIn('activate',self.fake.calls)

    def test_only_exact_repair_uses_original_inputs(self):
        from unittest.mock import Mock
        import desk_runtime
        runner=Mock()
        runner.ship.feature.return_value=('branch','head')
        runner.proof.plan.return_value=([('base',),('prevent.case',)],)
        runner.proof.recovery_inputs.return_value=([('recovery',)],)
        cfg=dict(repo=str(self.path.parent),state_dir=str(self.path.parent))
        hold=self.path.parent/'sweep-hold.json'
        hold.write_text('{"head":"old"}')
        self.assertEqual(desk_runtime.verification_inputs(runner,cfg),[('base',)])
        hold.write_text('{"head":"head"}')
        runner.findings.instruction.return_value=''
        self.assertEqual(desk_runtime.verification_inputs(runner,cfg),[('base',)])
        runner.findings.instruction.return_value='repair'
        self.assertEqual(desk_runtime.verification_inputs(runner,cfg),[('recovery',)])
        runner.proof.recovery_inputs.assert_called_once()

    def test_live_activity_excludes_inactive_and_private_fields(self):
        from unittest.mock import patch,Mock
        import desk_ship_remote as remote
        runner=Mock()
        runner.paused.return_value=False
        row=dict(role='sweep',model='model',effort='high',prompt='private')
        progress=dict(active_agents=[row,dict(role='invalid')],checked_head='old',checks='passed')
        with patch.multiple(remote,state=self.path.parent,runner=runner,cfg={},create=True):
            snap=remote.activity(progress,dict(active=True),'head',[])
            self.assertEqual(snap['agents'],[dict(role='sweep',model='model',effort='high')])
            self.assertEqual(snap['checks'],'unknown')
            self.assertFalse(remote.activity(progress,dict(active=False),'head',[])['agents'])
            runner.paused.return_value=True
            self.assertFalse(remote.activity(progress,dict(active=True),'head',[])['agents'])

    def test_release_isolates_evidence_but_shares_lease(self):
        from unittest.mock import patch
        self.op('refresh')
        before=self.b.get('snapshot')
        self.assertEqual(before['engine'],build.stage.ENGINE)
        with patch.object(build.stage,'ENGINE','0'*40):
            for key in ('snapshot','proof','verified','notice'):
                self.assertIsNone(self.b.get(key))
                self.b.put(key,{'old':True})
            self.b.put('lease',{'engine':build.stage.ENGINE})
        self.assertEqual(self.b.get('snapshot'),before)
        self.assertFalse(self.b.view()['proof'])
        self.assertIsNone(self.b.get('notice'))
        self.assertIsNone(self.b.get('verified'))
        with self.assertRaisesRegex(build.Blocked,'busy'):
            self.op('plan')

    def test_fresh_receipt_and_replay(self):
        ident=self.launch()
        self.assertIn(build.HOST,self.runs.inspect()['occupied'])
        with self.assertRaises(RuntimeError):
            self.r.save(self.r.read()['rev'],[],set())
        self.wait()
        self.assertFalse(self.runs.inspect()['occupied'])
        self.assertTrue(self.r.read()['machines'][0]['paused'])
        self.assertFalse(json.loads(self.b.approval(ident).read_text())['active'])
        self.op('refresh')
        self.assertTrue(self.b.view()['info']['verified'])
        self.fake.head='f'*40
        self.op('refresh')
        self.assertFalse(self.b.view()['info']['verified'])
        self.assertEqual(self.fake.calls.count('activate'),1)

    @unittest.skipUnless(build.stage.EXPORT.is_dir(),'requires the pinned Desk export')
    def test_pinned_dispatcher_with_simulated_worker(self):
        transport=build.adapter()
        self.b.transport=lambda:transport
        def remote(op,**packet):
            if op=='activate':
                transport.inspect=lambda:dict(state='inspection',paused=False,login=True,controls=True,
                    sandbox=True,execution=packet['grant']['execution'])
            return self.fake.remote(op,**packet)
        self.b.remote=remote
        def send(key):
            assert key and len(key)==64
            self.fake.arrived.set()
            assert self.fake.finish.wait(5)
            receipt=dict(state='qa-ready',run=self.fake.active,grant=key,sessions=3,head=self.fake.head,proof='b'*64)
            self.fake.history=[receipt]
            return receipt
        transport._exchange=send
        self.test_fresh_receipt_and_replay()

    def test_invalid_or_stale_approval(self):
        with self.assertRaises(build.Blocked):
            self.op('start',token='guess')
        with self.assertRaises(build.Blocked):
            self.op('plan',model='other')
        token=self.op('plan')['token']
        self.r.save(1,[self.row],{build.SCOPE})
        with self.assertRaisesRegex(build.Blocked,'changed'):
            self.op('start',token=token)
        with self.assertRaisesRegex(build.Blocked,'expired'):
            self.op('start',token=token)
        self.assertNotIn('activate',self.fake.calls)

    def test_paused_and_stop_are_run_bound(self):
        ident=self.launch()
        with self.assertRaisesRegex(build.Blocked,'changed'):
            self.op('stop',run='another')
        self.op('pause',run=ident)
        self.assertTrue(self.b.view()['control']=='pause')
        self.op('stop',run=ident)
        self.assertFalse(json.loads(self.b.approval(ident).read_text())['active'])
        self.wait()
        self.assertFalse(self.b.view()['info']['verified'])

    def test_lost_closeout_reply_keeps_claim_until_manual_reconcile(self):
        from subprocess import TimeoutExpired
        def remote(op,**packet):
            reply=self.fake.remote(op,**packet)
            if op=='finish':
                raise TimeoutExpired('fake',180)
            return reply
        self.b.remote=remote
        with patch.object(self.fake,'dispatch',wraps=self.fake.dispatch) as dispatch:
            run=self.launch()
            self.wait()
            self.assertEqual(self.b.get('verified')['run'],run)
            self.assertEqual(self.b.get('lease')['run'],run)
            self.assertTrue(self.runs.inspect()['occupied'])
            self.assertTrue(self.b.view()['uncertain'])
            self.assertFalse(self.b.view()['info']['verified'])
            saved=self.b.view()['closeout']
            self.assertEqual(set(saved),{'run','state','head','at'})
            self.assertEqual((saved['run'],saved['state'],saved['head']),(run,'qa-ready',self.fake.head))
            self.assertEqual(build.Builds(self.r,self.runs,remote,lambda:self.fake).view()['closeout'],saved)
            self.assertIs(json.loads(self.b.approval(run).read_text())['active'],False)
            with self.assertRaisesRegex(build.Blocked,'busy'):
                self.op('plan')
            self.op('reconcile')
            self.assertFalse(self.runs.inspect()['occupied'])
            self.assertIsNone(self.b.view()['closeout'])
            self.assertEqual(self.fake.calls.count('finish'),1)
            self.assertEqual(self.fake.calls.count('activate'),1)
            dispatch.assert_called_once()

    def test_show_saved_hold_while_waiting_for_release(self):
        arrived=threading.Event()
        release=threading.Event()
        def remote(op,**packet):
            if op=='finish':
                arrived.set()
                assert release.wait(5)
            return self.fake.remote(op,**packet)
        self.b.remote=remote
        run=self.launch()
        self.fake.held=True
        self.fake.finish.set()
        try:
            self.assertTrue(arrived.wait(3))
            current=self.b.view()
            self.assertEqual(current['job']['state'],'finishing')
            self.assertEqual(current['closeout']['state'],'held')
            self.assertEqual(current['closeout']['run'],run)
        finally:
            release.set()
        self.wait()
        self.assertIsNone(self.b.view()['closeout'])

    def test_unconfirmed_preflight_closeout_preserves_claim(self):
        def remote(op,**packet):
            if op=='finish':
                raise build.Blocked('changed')
            reply=self.fake.remote(op,**packet)
            if op=='activate':
                reply['runtime']['ok']=False
            return reply
        self.b.remote=remote
        run=self.op('start',token=self.op('plan')['token'])['run']
        self.wait()
        self.assertFalse(self.fake.arrived.is_set())
        self.assertTrue(self.b.view()['uncertain'])
        self.assertEqual(self.b.get('lease')['run'],run)
        self.assertTrue(self.runs.inspect()['occupied'])

    def test_disconnect_holds_until_reconciled(self):
        self.fake.transport_error=True
        self.b.event('receipt',dict(run='older',state='qa-ready',engine=build.stage.ENGINE))
        self.launch()
        self.wait()
        self.assertTrue(self.b.view()['uncertain'])
        self.assertIsNone(self.b.view()['closeout'])
        with self.assertRaisesRegex(build.Blocked,'busy'):
            self.op('plan')
        self.b=build.Builds(self.r,self.runs,self.fake.remote,lambda:self.fake)
        self.op('reconcile')
        self.assertFalse(self.runs.inspect()['occupied'])
        self.assertFalse(self.b.view()['uncertain'])

    def test_checkpoint_requires_review_and_seven_checks(self):
        self.fake.dirty=True
        with self.assertRaisesRegex(build.Blocked,'dirty'):
            self.op('plan')
        self.assertIsNone(self.op('diff')['token'])
        self.fake.broken=True
        self.op('test')
        self.assertIsNone(self.op('diff')['token'])
        self.fake.broken=False
        self.op('test')
        token=self.op('diff')['token']
        self.op('checkpoint',token=token)
        with self.assertRaises(build.Blocked):
            self.op('checkpoint',token=token)
        self.assertNotIn('activate',self.fake.calls)

    def test_runtime_gate_holds_without_dispatch(self):
        def remote(op,**kw):
            answer=self.fake.remote(op,**kw)
            if op=='plan':
                answer['runtime']={'ok':False}
            return answer
        self.b.remote=remote
        with self.assertRaisesRegex(build.Blocked,'runtime-preflight'):
            self.op('plan')
        self.assertNotIn('activate',self.fake.calls)
        self.assertFalse(self.runs.inspect()['occupied'])

    def test_change_between_plan_and_dispatch_never_reaches_model(self):
        def remote(op,**kw):
            answer=self.fake.remote(op,**kw)
            if op=='activate':
                answer.pop('runtime')
            return answer
        self.b.remote=remote
        self.op('start',token=self.op('plan')['token'])
        self.wait()
        self.assertFalse(self.fake.arrived.is_set())
        self.assertIsNone(self.fake.active)
        self.assertFalse(self.runs.inspect()['occupied'])

    def test_seven_passes_alone_do_not_release_checkpoint(self):
        self.b.put('proof',dict(digest='abc',checks=[{'ok':True}]*7,ui=dict(ok=False)))
        self.assertIsNone(self.op('diff')['token'])

    def test_outcome_buckets_are_independent_of_refresh_count(self):
        rows=[dict(run=str(i),state='held',reason=code) for i,code in enumerate(
            ['axe-core','sandbox','review','checks','dirty','unknown'])]
        rows.extend([dict(run='pending',state='started'),dict(run='done',state='qa-ready')])
        self.b.outcomes(rows)
        self.b.outcomes(rows)
        self.b.outcomes([dict(run='0',state='held')])
        self.assertEqual(self.b.view()['outcomes'],{'environment':2,'implementation':2,'other':2,'qa-ready':1})

    def test_no_arbitrary_runtime_packages(self):
        with self.assertRaisesRegex(build.Blocked,'invalid'):
            self.op('runtime',package='unapproved')
        self.assertFalse(self.fake.calls)

    def test_disabled_wrong_route_and_reservations(self):
        self.runs.enabled=False
        with self.assertRaisesRegex(build.Blocked,'disabled'):
            self.op('plan')
        self.runs.enabled=True
        self.runs.reserve(build.HOST,True)
        with self.assertRaisesRegex(build.Blocked,'busy'):
            self.op('plan')
        self.runs.reserve(build.HOST,False)
        self.r.save(1,[dict(self.row,effort='medium')],{build.SCOPE})
        with self.assertRaisesRegex(build.Blocked,'assignment'):
            self.op('plan')
        self.assertNotIn('activate',self.fake.calls)
