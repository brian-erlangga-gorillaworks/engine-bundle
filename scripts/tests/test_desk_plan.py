"""Release graph validation using cases unrelated to the Notes pilot."""
import sys
import json
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
import desk_plan as plan
import desk_progress as progress
import desk_stage_notes as stage
import desk_build as build


class GraphTests(unittest.TestCase):
    def test_detach_is_scoped_and_cannot_mark_work_complete(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'state').mkdir()
            (root/'state/paused').touch()
            grant=dict(active=False,execution=dict(head='s'),run='old')
            key=plan.pin(dict(grant,active=True))
            marker=dict(run='old',grant=key,state='started')
            stopped=dict(head='s',state='stopped',active_agents=[])
            prior={'old':key}
            def verify(record=grant, state=stopped, local=prior):
                (root/'approved.json').write_text(json.dumps(record))
                (root/'state/ship.json').write_text(json.dumps(state))
                plan.check_detached(root,marker,local,'s')
            verify()
            self.assertEqual(marker['state'],'started')
            for change in [dict(record=dict(grant,active=True)),dict(state=dict(stopped,head='other')),
                           dict(state=dict(stopped,active_agents=['builder'])),dict(local={}),
                           dict(state=dict(stopped,state='running')),dict(local={'old':'stale'})]:
                with self.assertRaises(ValueError):
                    verify(**change)

    def test_pin_rejects_changed_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            import hashlib
            path=Path(tmp)/'contract.json'
            path.write_bytes(json.dumps(self.contract).encode())
            expected=hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(plan.release(path,expected),self.contract)
            path.write_bytes(json.dumps(dict(self.contract,project='elsewhere')).encode())
            with self.assertRaises(ValueError):
                plan.release(path,expected)

    def setUp(self):
        self.contract=plan.build_contract('project','DEMO',
            [dict(id=k,blocked_by=deps,touches=[k+'.py'],state='todo') for k,deps in
             [('X9',[]),('X1',['X9']),('J5',[]),('F2',['X1','J5'])]],
            {'J5':['DEMO-13'],'X1':['DEMO-50','DEMO-51'],'X9':['DEMO-1'],'F2':['DEMO-2']},
            {'DEMO-13':'DEMO-4','DEMO-2':'DEMO-4'},
            dict(J5=['ui'],X1=['api'],X9=['api'],F2=['diff']),['ui','api','diff'])
        self.graph=dict(project='project',team='DEMO',tasks=self.contract['tasks'],parents=['DEMO-4'],
                        rollup=self.contract['rollup'],dependencies={'DEMO-50':['DEMO-1'],'DEMO-2':['DEMO-13','DEMO-51']},
                        versions={'DEMO-'+k:[k,'1'] for k in ['1','2','4','13','50','51']},blocked='label')

    def test_validate_live_groups_and_exact_edges(self):
        with patch.object(stage,'PLAN',self.contract):
            self.assertEqual(progress.public(self.graph)['assignments'],self.contract['tasks'])
            for diff in [dict(project='x'),dict(parents=[]),dict(rollup={}),dict(versions={}),
                         dict(dependencies={'DEMO-2':['DEMO-50','DEMO-13']}),
                         dict(dependencies={'DEMO-51':['DEMO-1'],'DEMO-2':['DEMO-50','DEMO-13','DEMO-1']}),
                         dict(dependencies={'DEMO-51':['DEMO-1'],'DEMO-2':['DEMO-50','DEMO-12']})]:
                with self.assertRaises(ValueError):
                    progress.validate_plan(dict(self.graph,**diff))
            self.assertTrue(build.valid_checks([dict(name=k) for k in self.contract['jobs']]))
            self.assertFalse(build.valid_checks([dict(name=k) for k in ['ui','api','api']]))

    def test_no_dependency_field_on_independent_assignments(self):
        spec=dict(self.contract,needs={k:[] for k in self.contract['tasks']},rollup={})
        graph=dict(self.graph,rollup={},parents=[])
        del graph['dependencies']
        plan.verify_graph(spec,graph)

    def test_invalid_contract(self):
        for diff in [dict(needs=dict(self.contract['needs'],X9=['F2'])),
                     dict(tasks=dict(self.contract['tasks'],J5=['DEMO-1'])),
                     dict(checks=dict(self.contract['checks'],J5=['unknown'])),
                     dict(jobs=['api','api','diff'])]:
            with self.assertRaises(ValueError):
                plan.check_contract(dict(self.contract,**diff))
