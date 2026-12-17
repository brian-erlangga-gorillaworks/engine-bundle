"""Offline preflight regressions. No npm, Arc, browser or model launch."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
import desk_runtime as runtime
import desk_ship_remote as remote
import desk_stage_notes as stage
import desk_notes_health as health


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.modules=Path(temp.name).resolve()/'node_modules'
        self.modules.mkdir()
        self.restore(self.modules,['playwright','playwright-core'])

    def restore(self,modules,names):
        for name in names:
            (modules/name).mkdir()
            (modules/name/'package.json').write_text(json.dumps(
                dict(name=name,version=runtime.RUNTIME_PINS[name][0])))

    def test_read_only_health_reports_dependency_before_launch(self):
        with patch.object(runtime,'install_missing') as install:
            result=runtime.check_runtime(None,None,self.modules)
        self.assertEqual(result['code'],'axe-core')
        self.assertFalse(result['ok'])
        install.assert_not_called()

    def test_repairs_once_then_reuses_verified_runtime(self):
        with patch.object(runtime,'install_missing',side_effect=self.restore) as install, \
                patch.object(runtime,'runtime_smoke',return_value='passed') as smoke:
            trial=runtime.check_runtime(None,None,self.modules,repair=True)
            self.assertEqual(trial['attempts'],2)
            self.assertTrue(trial['ok'])
            self.assertEqual(trial['repaired'],['axe-core'])
            second=runtime.check_runtime(None,None,self.modules,repair=True)
            self.assertEqual(second['attempts'],1)
            self.assertEqual(second['repaired'],[])
            install.assert_called_once_with(self.modules,['axe-core'])
            self.assertEqual(smoke.call_count,2)

    def test_incomplete_install_or_timeout_never_loops(self):
        for effect,reason in [(None,'axe-core'),(subprocess.TimeoutExpired('npm',32),'install')]:
            with patch.object(runtime,'install_missing',side_effect=effect) as install:
                result=runtime.check_runtime(None,None,self.modules,repair=True)
                self.assertEqual(result['code'],reason)
                self.assertFalse(result['ok'])
                install.assert_called_once()

    def test_existing_different_version_is_preserved(self):
        self.restore(self.modules,['axe-core'])
        f=self.modules/'axe-core/package.json'
        f.write_text('{"name":"axe-core","version":"0.0.0"}')
        with patch.object(runtime,'install_missing') as install:
            self.assertEqual(runtime.check_runtime(None,None,self.modules,repair=True)['code'],'version')
            install.assert_not_called()
        self.assertIn('0.0.0',f.read_text())

    def test_packages_are_fixed_and_script_free(self):
        with patch.object(subprocess,'run') as run:
            with self.assertRaises(ValueError):
                runtime.install_missing(self.modules,['arbitrary'])
            run.assert_not_called()
            def inspect(argv,**opts):
                self.assertIn('--ignore-scripts',argv)
                lock=json.loads((opts['cwd']/'package-lock.json').read_text())
                package=lock['packages']['node_modules/axe-core']
                self.assertEqual(package['integrity'],runtime.RUNTIME_PINS['axe-core'][1])
                self.assertTrue(package['resolved'].startswith('https://registry.npmjs.org/axe-core/'))
                (opts['cwd']/'node_modules').mkdir()
                self.restore(opts['cwd']/'node_modules',['axe-core'])
            run.side_effect=inspect
            runtime.install_missing(self.modules,['axe-core'])
            self.assertEqual(runtime.runtime_missing(self.modules),[])

    def test_missing_browser_or_dead_ui_tool_holds(self):
        self.restore(self.modules,['axe-core'])
        for code in ('ui-verifier','chromium','runtime-timeout','unsafe-runtime'):
            with patch.object(runtime,'runtime_smoke',return_value=code),patch.object(runtime,'install_missing') as install:
                self.assertFalse(runtime.check_runtime(None,None,self.modules,repair=True)['ok'])
                install.assert_not_called()

    def test_original_blocker_precedes_uncommitted_warning(self):
        self.assertEqual(remote.failure_reason('Build cycle limit reached. Check outstanding work and resume /ship.'),'cycle-limit')
        self.assertEqual(remote.failure_reason('Repair paused. Resume with 3 available sessions.'),'repair-budget')
        reason='Make axe-core available in the local runtime. Uncommitted changes outside live files.'
        self.assertEqual(remote.failure_reason(reason),'axe-core')
        self.assertEqual(remote.failure_reason('Verification failed. Uncommitted files.'),'checks')
        self.assertEqual(remote.failure_reason('Uncommitted changes.'),'dirty')

    def test_prevention_inventory_requires_matching_committed_files(self):
        repo=self.modules.parent
        (repo/'.engine').mkdir()
        (repo/'.engine/config.yaml').write_text('regression_policy: first')
        folder=repo/'tests/gwstack/duplicate'
        folder.mkdir(parents=True)
        for f in ('rule.json','check.py'):
            (folder/f).write_text('fixture')
        revisions=[dict(head='now',base='before')]
        def read_git(*args):
            if args[0]=='ls-tree' and args[3]=='now':
                return b'tests/gwstack/duplicate/check.py\ntests/gwstack/duplicate/rule.json\n'
            return b''
        with patch.object(remote,'repo',repo,create=True),patch.object(remote,'runner',create=True) as engine,patch.object(remote,'git',side_effect=read_git) as git:
            engine.correct.inventory.return_value=({'duplicate':{'PRIVATE':'before'}},
                                                   {'duplicate':dict(layer='test',cases=['PRIVATE'])})
            engine.correct.first_failure.return_value=True
            engine.correct.pending.return_value={}
            result=remote.prevention_evidence('now',revisions)
            self.assertEqual(result['items'],[dict(cause='duplicate',layer='test',cases=1,observed=1,missing=0,added=True)])
            self.assertNotIn('PRIVATE',json.dumps(result))
            self.assertIsNone(remote.prevention_evidence('before',revisions))
            git.side_effect=lambda *args: b'dirty' if args[0]=='diff' else read_git(*args)
            self.assertIsNone(remote.prevention_evidence('now',revisions))

    def test_repair_policy_is_explicit_and_counts_stay_separate(self):
        cfg=dict(provider='codex',loop={'max_cycles':3},codex=dict(focused_repairs=True,
                 run_sessions='continuous',daily_sessions='continuous'))
        self.assertEqual(remote.cycle_policy(cfg),3)
        cfg['loop']['max_cycles']='continuous'
        self.assertEqual(remote.cycle_policy(cfg),'continuous')
        with self.assertRaises(remote.Hold):
            remote.cycle_policy(dict(cfg,provider='claude'))
        for invalid in [0,-1,True,'3','infinite',None]:
            with self.assertRaises(remote.Hold):
                remote.cycle_policy(dict(cfg,loop=dict(max_cycles=invalid)))
        self.assertEqual(remote.failure_reason('The same sweep finding survived the stronger repair. Parked for human review.'),'stalled')
        self.assertEqual(remote.failure_reason('Conflicting requirements at badcafe'),'requirements')
        self.assertEqual(remote.failure_reason('Review round limit reached'),'round-limit')

    def test_current_failed_check_is_bounded(self):
        failed=dict(head='a',branch=remote.BRANCH,label='prevent.deadline',expected=0,actual=1,repo='private')
        result=remote.failed_label(dict(failed_check=failed),'a')
        self.assertEqual(result,dict(label='prevent.deadline',expected=0,actual=1))
        self.assertIsNone(remote.failed_label(dict(failed_check=failed),'b'))
        self.assertIsNone(remote.failed_label(dict(failed_check=dict(failed,label='not a check')),'a'))

    def test_assembled_packets_compile(self):
        import desk_upgrade
        for packet in (desk_upgrade.VERIFY,desk_upgrade.INSTALL):
            compile(packet,'upgrade','exec')
        for code in (stage.INSTALL,health.PROBE,Path(remote.__file__).read_text()):
            compile(stage.runtime_source()+code,'arc-packet','exec')
