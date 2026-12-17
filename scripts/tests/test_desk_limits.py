"""Disposable preferences, no real config mutations or worker operations."""
import contextlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
import desk_limits as limits
import desk_ship_remote as worker
import runner_desk as desk


class LimitsTests(unittest.TestCase):
    def setUp(self):
        self.home=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.app=desk.Desk(self.home/'fixture.db',True)
        self.build=self.app.builds
        self.addCleanup(self.app.close_reader)
        self.plan=dict(project=limits.NOTES,checks={'A':[],'B':[],'C':[]})
        self.enterContext(patch.object(desk.desk_build.stage,'PLAN',self.plan))
        self.enterContext(patch.object(worker,'PLAN',self.plan,create=True))

    def test_notes_changes_invalidate_old_offers_only(self):
        b=self.build
        b.offers={'old':('start',1234,{}),'proof':('checkpoint',1234,{})}
        current=limits.settings(b,limits.NOTES)
        self.assertEqual(current['builders'],'auto')
        packet=dict(project=limits.NOTES,revision=current['revision'],builders=2)
        self.assertEqual(limits.settings(b,limits.NOTES,packet)['builders'],2)
        self.assertEqual(limits.settings(b,limits.NOTES)['builders'],2)
        self.assertEqual(set(b.offers),{'proof'})
        self.assertIsNone(b.live)
        self.assertIsNone(b.get('lease'))
        with self.assertRaisesRegex(ValueError,'changed'):
            limits.settings(b,limits.NOTES,packet)
        with self.assertRaisesRegex(desk.desk_build.Blocked,'changed'):
            b.start(dict(limitsPref=dict(builders='auto',revision=0)))

    def test_notes_busy_and_unsupported_inputs(self):
        packet=dict(project=limits.NOTES,revision=0,builders=2)
        for bad in (0,-1,1.2,True,'2',4,None):
            with self.assertRaises(ValueError):
                limits.settings(self.build,limits.NOTES,dict(packet,builders=bad))
        with self.assertRaises(ValueError):
            limits.settings(self.build,limits.NOTES,dict(packet,run=8))
        self.build.put('lease',{'run':'held'})
        with self.assertRaisesRegex(ValueError,'busy'):
            limits.settings(self.build,limits.NOTES,packet)
        self.assertEqual(limits.notes_pref(self.build)['revision'],0)

    def test_only_parallel_width_changes_before_approval(self):
        cfg=dict(codex=dict(parallel_builders='auto',run_sessions='continuous',daily_sessions='continuous',
                            ticket_checks=self.plan['checks']),verification_lanes=dict(workers='auto'))
        self.assertIs(worker.with_builder_limit(cfg,{}),cfg)
        planned=worker.with_builder_limit(cfg,dict(builders=1))
        self.assertEqual(planned,dict(cfg,codex=dict(cfg['codex'],parallel_builders=1)))
        self.assertEqual(cfg['codex']['parallel_builders'],'auto')
        for bad in (True,-1,None,4,'auto '):
            with self.assertRaises(worker.Hold):
                worker.with_builder_limit(cfg,dict(builders=bad))
        with patch.object(worker,'PLAN',None),self.assertRaises(worker.Hold):
            worker.with_builder_limit(cfg,dict(builders=1))

    def pdf(self):
        self.config=self.home/'example-import.yaml'
        (self.home/'.engine').mkdir()
        (self.home/'.engine/config.yaml').write_text('swarm:\n  max_agents: 12\n')
        self.raw=b'# preserve\r\ncodex:\r\n  parallel_builders: auto\r\n  run_sessions: 5 # cap\r\n  daily_sessions: 8\r\n  timeout_seconds: 1800\r\nloop:\r\n  max_cycles: 2\r\n'
        self.config.write_bytes(self.raw)
        def load(file):
            lines=Path(file).read_text().split('loop:')[0].splitlines()[2:]
            values={k:int(v) if v.isdigit() else {'true':True,'false':False}.get(v,v) for k,v in (line.strip().split(' #')[0].split(': ') for line in lines)}
            return dict(codex=values,state_dir=self.home/'example-import',provider='codex',repo=self.home,
                        delivery=dict(linear_project_id=limits.PDF),loop=dict(verification='feature'))
        self.engine=SimpleNamespace(load_config=load,paused=lambda cfg:True,project_lock=lambda cfg:contextlib.nullcontext(),
            codex=SimpleNamespace(valid_session_limit=lambda v:type(v) is int and v>0),spent_today=lambda cfg:0,
            gwstack=SimpleNamespace(load_config=lambda repo:dict(swarm=dict(max_agents=12)),load_status=lambda repo:dict(agents=[])))
        snapshot=limits.pdf_settings(self.engine,self.home)
        return dict(project=limits.PDF,revision=snapshot['revision'],builders=3,run=8,daily=8)

    def test_local_save_only_selected_fields(self):
        packet=self.pdf()
        saved=limits.pdf_settings(self.engine,self.home,packet)
        self.assertEqual([saved[k] for k in ('builders','run','daily')],[3,8,8])
        self.assertEqual(self.config.read_bytes(),self.raw.replace(b'auto',b'3').replace(b'5 # cap',b'8 # cap'))
        with self.assertRaisesRegex(ValueError,'changed'):
            limits.pdf_settings(self.engine,self.home,packet)

    def test_local_controls_and_worker_readback(self):
        from unittest.mock import Mock
        packet=dict(self.pdf(),routing=dict(worker.BALANCED,builder='astra'))
        codex=self.engine.codex
        codex.target=lambda cfg,phase:dict(model='gpt-6.3-astra',effort='high')
        codex.subscription=SimpleNamespace(authorize=Mock(side_effect=RuntimeError('unverified')))
        with self.assertRaisesRegex(ValueError,'controls'):
            limits.pdf_settings(self.engine,self.home,packet)
        self.assertEqual(self.config.read_bytes(),self.raw)
        codex.subscription.authorize.side_effect=None
        with self.assertRaisesRegex(ValueError,'routing'):
            limits.pdf_settings(self.engine,self.home,dict(packet,routing=dict(packet['routing'],sweep='sol')))
        self.assertEqual(self.config.read_bytes(),self.raw)
        self.assertEqual(limits.pdf_settings(self.engine,self.home,packet)['routing'],packet['routing'])

    def test_local_write_fails_closed(self):
        packet=self.pdf()
        for items in [dict(project='other'),dict(daily=7),dict(builders=13),dict(run=True),dict(run='continuous'),dict(path='foo'),dict(daily=0)]:
            with self.assertRaises(ValueError):
                limits.pdf_settings(self.engine,self.home,dict(packet,**items))
        self.engine.paused=lambda cfg:False
        with self.assertRaisesRegex(ValueError,'busy'):
            limits.pdf_settings(self.engine,self.home,packet)
        self.assertEqual(self.config.read_bytes(),self.raw)


    def test_approval_binds_width_and_activation_rolls_back_on_failure(self):
        self.activation_fixture(None)

    def test_approval_binds_routing_and_rolls_back_on_failure(self):
        self.activation_fixture(dict(worker.BALANCED,builder='astra'))

    def activation_fixture(self,route):
        from unittest.mock import Mock
        from desk_progress import digest
        pilot=self.home/'pilot'
        repo=pilot/'notes'
        (repo/'.git').mkdir(parents=True)
        (repo/'.engine').mkdir()
        state=pilot/'state'
        state.mkdir()
        (state/'paused').touch()
        write=lambda p,v:p.write_text(json.dumps(v))
        read=lambda p:json.loads(Path(p).read_text())
        cfg=dict(codex=dict(parallel_builders='auto',run_sessions='continuous',daily_sessions='continuous'),
                 desk=dict(slot='primary'),linear={},loop={})
        write(pilot/'runner.yaml',cfg)
        write(repo/'.engine/status.json',dict(run=dict(state='paused'),agents=[]))
        engine=SimpleNamespace(load_config=read,gwstack=SimpleNamespace(read_yaml=read),
            paused=lambda c:True,check_config=lambda c:[],budget_left=lambda c:float('inf'),
            allowance=lambda c,k:float('inf'),atomic_json=write,capacity_problem=lambda *a:False,
            codex=SimpleNamespace(subscription=SimpleNamespace(authorize=Mock()),preflight=Mock()))
        describe=lambda c:dict(config=digest(c),slot=c['desk']['slot'],head='abc',branch=worker.BRANCH,session_limit='continuous',
            targets=worker.route_targets(dict(worker.BALANCED,builder='astra')
                      if c['codex'].get('model')=='gpt-6.3-astra' else worker.BALANCED))
        helpers=SimpleNamespace(describe=describe,digest=digest,validate=Mock())
        self.enterContext(patch.multiple(worker,create=True,
            pilot=pilot,state=state,repo=repo,cfg=cfg,runner=engine,worker=helpers,starter='abc',
            PLAN=dict(self.plan,starter='abc'),snapshot=lambda:('abc',[],'clean',True,0),
            git=Mock(),cycle_policy=lambda c:'continuous',matches_jobs=lambda j:True,
            verification_inputs=Mock(),require_runtime=lambda:dict(ok=True),verify_graph=Mock()))
        packet=dict(digest='clean',slot='primary',builders=2)
        if route:
            packet['routing']=route
        offer=worker.operator('plan',packet)
        if route:
            self.assertEqual(offer['execution']['targets'],worker.route_targets(route))
            self.assertNotIn('repair',offer['execution']['targets'])
        self.assertEqual(offer['builders'],2)
        self.assertEqual(read(pilot/'runner.yaml'),cfg)
        grant=dict(run='f'*32,approval='fixture',execution=offer['execution'],
                   linear_progress=dict(approved=True,approval='fixture',plan={}))
        activation=dict(packet,grant=grant,intent=offer['intent'])
        worker.cfg=cfg
        with self.assertRaisesRegex(worker.Hold,'changed'):
            worker.operator('activate',dict(activation,builders=1))
        self.assertEqual(read(pilot/'runner.yaml'),cfg)
        self.assertFalse((pilot/'approved.json').exists())
        worker.cfg=cfg
        if route:
            with self.assertRaisesRegex(worker.Hold,'changed'):
                worker.operator('activate',dict(activation,routing=worker.BALANCED))
            self.assertEqual(read(pilot/'runner.yaml'),cfg)
            worker.cfg=cfg
        engine.codex.preflight.side_effect=RuntimeError('fixture')
        with self.assertRaisesRegex(RuntimeError,'fixture'):
            worker.operator('activate',activation)
        self.assertEqual(read(pilot/'runner.yaml'),cfg)
        self.assertTrue((state/'paused').is_file())
        worker.cfg=cfg
        engine.codex.preflight.side_effect=None
        grant['run']='e'*32
        worker.operator('activate',activation)
        if route:
            self.assertFalse(read(pilot/'runner.yaml')['codex']['escalate'])
        self.assertEqual(read(pilot/'runner.yaml')['codex']['parallel_builders'],2)
        self.assertEqual(read(pilot/'approved.json')['execution']['config'],digest(read(pilot/'runner.yaml')))
