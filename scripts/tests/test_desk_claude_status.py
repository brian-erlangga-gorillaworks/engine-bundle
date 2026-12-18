import unittest, json, sys, tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
import desk_receive as receive
import desk_handoff as handoff
import desk_pr_status as prs
import desk_owner as owner

class Claude(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.profile=self.root/'claude-home'
        self.binary=self.root/'node_modules/.bin/claude'
        self.info=dict(loggedIn=True,authMethod='claude.ai',apiProvider='firstParty',subscriptionType='max',
                       configDirectory=str(self.profile),loginExpiresAt='2099-01-01T00:00:00Z')
    def check(self,expected,**fields):
        command=SimpleNamespace(returncode=0,stdout=json.dumps(dict(self.info,**fields)))
        with patch.object(receive,'verified_claude',return_value=True), patch.object(receive.subprocess,'run',return_value=command) as run:
            self.assertEqual(receive.status(self.root,'claude'),expected)
            if run.called:
                self.assertEqual(set(run.call_args.kwargs['env']),{'PATH','HOME','LANG','CLAUDE_CONFIG_DIR'})
                self.assertEqual(run.call_args.args[0][1:],['auth','status','--json'])
    def test_setup_and_cancel(self):
        self.check('unavailable')
        self.binary.parent.mkdir(parents=True)
        self.binary.touch()
        self.check('signed-out')
        self.profile.mkdir()
        self.check('signed-out',loggedIn=False)
        self.check('plan')
        self.check('signed-out',loginExpiresAt='2001-01-01T00:00:00Z')
    def test_no_false_plan(self):
        self.binary.parent.mkdir(parents=True)
        self.binary.touch()
        self.profile.mkdir()
        for bad in [dict(apiProvider='bedrock'), dict(authMethod='apiKey'),dict(loggedIn='yes'),
                    dict(configDirectory='wrong'),dict(loginExpiresAt='malformed'),dict(subscriptionType=None)]:
            self.check('unverified',**bad)
    def test_reject_unverified_existing_binary(self):
        self.binary.parent.mkdir(parents=True)
        self.binary.write_bytes(b'wrong client')
        self.profile.mkdir()
        with patch.object(receive.subprocess,'run') as run:
            self.assertEqual(receive.status(self.root,'claude'),'unverified')
            run.assert_not_called()
        self.assertIn('--check',handoff.login_command('minisforum4',2,'primary',False)[-1])
    def test_install(self):
        cmd=handoff.login_command('minisforum4',2,'primary',True)[-1]
        self.assertNotIn('npm install',cmd)
        self.assertIn('python3 -I -B -',cmd)
        self.assertIn('claude auth login --claudeai',cmd)
        self.assertNotIn('--console',cmd)

class Status(unittest.TestCase):
    def setUp(self):
        self.pr=dict(base=dict(ref=owner.TARGET,repo=dict(id=owner.REPO_ID,full_name=owner.REPO)),
                     number=3680,id=owner.REVIEWS[3680][0],state='closed',merged=True,
                     merged_at='today',merge_commit_sha='a'*40)
    def test_merged_is_not_reviewable(self):
        self.assertEqual(prs.read(lambda _:self.pr,3680),dict(state='merged',sha='a'*40))
        self.pr.update(merged=False)
        self.assertEqual(prs.read(lambda _:self.pr,3680),dict(state='closed'))
    def test_fails_closed_on_network_loss(self):
        p=prs.Status(get=lambda _:self.pr)
        p.update()
        self.assertEqual(p.view()['items']['3680']['state'],'merged')
        p.get=lambda _:None
        p.update()
        self.assertEqual(p.view()['items']['3680']['state'],'unknown')
    def test_wrong_target(self):
        self.pr['base']['ref']='sprint'
        with self.assertRaises(ValueError):
            prs.read(lambda _:self.pr,3680)

