"""Real repositories, disjoint review fixtures and no network."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
import gwstack_operator as op

git=op.r.gwstack.git


class Joined(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.dest=self.root/'combined'
        original=self.root/'source'
        original.mkdir()
        git(str(original),'init','-q','-b','work')
        git(str(original),'config','user.name','Test')
        git(str(original),'config','user.email','fixture')
        (original/'.engine').mkdir()
        (original/'.engine/plan.md').write_text("## Milestone 0\n| W1 | Pick | api | | todo | | DEMO-3 |\n"
            "| W2 | Pack | web | | todo | | DEMO-4 |\n| W3 | Ship | api | | todo | | DEMO-5 |\n")
        git(str(original),'add','.')
        git(str(original),'commit','-qm','base')
        self.base=git(str(original),'rev-parse','HEAD').strip()
        self.groups=[]

    def group(self,key,path,extra=False):
        directory=self.root/key
        op.r.parallel._clone(str(self.root/'source'),'work',self.base,directory)
        repo=str(directory)
        (directory/path).write_text(key)
        git(repo,'add',path)
        git(repo,'commit','-qm','ticket')
        tip=git(repo,'rev-parse','HEAD').strip()
        ref='refs/gwstack/reviewed/'+tip
        git(repo,'update-ref',ref,tip)
        op.r.parallel._mark(directory/'.engine/plan.md',[key])
        if extra:
            (directory/'other').write_text('not reviewed')
        git(repo,'add','.')
        git(repo,'commit','-qm','include plan')
        head=git(repo,'rev-parse','HEAD').strip()
        unit=dict(ticket=key,head=tip,ref=ref,base=self.base)
        self.groups.append(dict(repo=repo,paths={key:[path]},head=head,units=[unit]))

    def join(self):
        return op._join_groups(self.dest,'work',self.base,self.groups,lambda:None)

    def test_join_keeps_remaining_work_and_does_not_claim_acceptance(self):
        self.group('W1','pick.py')
        self.group('W2','pack.js')
        report=self.join()
        self.assertFalse(report['qa_ready'] or report['dispatch'])
        self.assertEqual(report['tickets'],['W1','W2'])
        self.assertEqual((self.dest/'pack.js').read_text(),'W2')
        self.assertEqual((self.dest/'pick.py').read_text(),'W1')
        plan=(self.dest/'.engine/plan.md').read_text()
        self.assertEqual(plan.count(' done '),2)
        self.assertEqual(plan.count(' todo '),1)
        self.assertFalse(git(str(self.dest),'remote').strip())
        for g in self.groups:
            self.assertEqual(git(g['repo'],'rev-parse','HEAD').strip(),g['head'])
        with self.assertRaises(ValueError):
            self.join()

    def test_reject_overlap(self):
        self.group('W1','common.py')
        self.group('W2','common.py')
        with self.assertRaisesRegex(ValueError,'overlap'):
            self.join()

    def test_reject_unreviewed_tree(self):
        self.group('W1','a')
        self.group('W2','b',True)
        with self.assertRaisesRegex(ValueError,'Unreviewed'):
            self.join()

    def prepare_host(self):
        original = self.root/'source'
        golden = original/'.engine/golden'
        (golden/'files').mkdir(parents=True)
        (golden/'.gitignore').write_text('files/\n')
        (golden/'files/sample.txt').write_text('synthetic')
        (golden/'files/unrelated.txt').write_text('outside')
        (golden/'golden.yaml').write_text('files:\n  - file: files/sample.txt\n'
            '    path: [read]\n    expect: {count: 1}\n    run: python verify.py file\n'
            'checks:\n  - kind: regression\n    check: joint output\n'
            '    broken_run: python verify.py broken\n    run: python verify.py fixed\n')
        (original/'.engine/config.yaml').write_text('branch: {base: main, feature: work}\n'
            'commands:\n  e2e: python verify.py smoke\n')
        (original/'verify.py').write_text("import sys,os\nfrom pathlib import Path\n"
            "assert os.environ['GWSTACK_LINEAR']=='off'\n"
            "assert Path('pick.py').read_text()=='W1' and Path('pack.js').read_text()=='W2'\n"
            "assert Path('.engine/golden/files/sample.txt').read_text()=='synthetic'\n"
            "assert not Path('.engine/golden/files/unrelated.txt').exists()\n"
            "sys.exit(42 if sys.argv[1]=='broken' else 0)\n")
        git(str(original),'add','.')
        git(str(original),'commit','-qm','host proof')
        self.base=git(str(original),'rev-parse','HEAD').strip()
        self.group('W1','pick.py')
        self.group('W2','pack.js')
        self.host=dict(repo=str(original),provider='codex',protected_branches=['main'],base_branch='main',
                       delivery=dict(feature='work'),codex={},linear=dict(api_key_env='LINEAR_API_KEY'))
        self.inputs=op.r.proof.plan(str(original))[2]
        self.report=self.join()

    def check_host(self):
        return op._host_checks(self.host,self.dest,self.report,self.inputs,lambda:None)

    def test_host_join_runs_actual_commands_and_only_bound_inputs(self):
        self.prepare_host()
        shim=[sys.executable,'-c','import subprocess,sys;sys.exit(subprocess.call(sys.argv[1:]))']
        with patch.object(op.r.codex,'verification_prefix',return_value=shim):
            result=self.check_host()
        self.assertFalse(result['dispatch'] or result['qa_ready'])
        self.assertEqual([c['id'] for c in result['checks']],['e2e','files.1','checks.1.broken','checks.1'])
        self.assertNotIn('synthetic',str(result))
        for g in self.groups:
            self.assertFalse((Path(g['repo'])/'.engine/golden/files/sample.txt').exists())

    def test_host_changed_sample_stops_before_verification(self):
        self.prepare_host()
        (self.root/'source/.engine/golden/files/sample.txt').write_text('changed')
        with patch.object(op.r.proof,'run') as run, self.assertRaises(op.r.ship.Stop):
            self.check_host()
        run.assert_not_called()
        self.assertFalse((self.dest/'.engine/golden/files/sample.txt').exists())
