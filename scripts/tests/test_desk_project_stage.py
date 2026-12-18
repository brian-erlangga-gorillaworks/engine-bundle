"""No Arc, account, model, tracker or real assignment required."""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'runner'))
import desk_project_stage as s


class Staging(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.pid = str(uuid.uuid4())
        self.host = 'minisforum2'
        self.file = self.root/'packages'/self.pid/self.host/'package.json'
        self.file.parent.mkdir(parents=True)
        self.record = dict(project=self.pid,host=self.host,version=1,repository='example/demo',branch='feature/demo',
                           head='a'*40,base='b'*40,slot='primary',scope='c'*64,ownership='d'*64,engine='e'*64,config='f'*64)
        self.pkg = dict(release=self.record,helper=s.hashlib.sha256((s.HERE/'desk_project_remote.py').read_bytes()).hexdigest(),
                        tree='1'*64, profile='2'*64,bytes=123,approved=True)
        self.file.write_text(json.dumps(self.pkg))
        self.exchange = Mock(return_value=dict(state='installed',digest=self.pkg['tree']))
        self.digest = self.run_cli('status')['digest']
        self.db = sqlite3.connect(self.root/'pilot.db')
        self.addCleanup(self.db.close)
        self.db.executescript('CREATE TABLE config(id,rev,data);CREATE TABLE claims(machine,repo,revision,isolated,ticket,paths,token);')
        self.data = dict(host=self.host,paused=True,scope='project/'+self.pid,profile=1)
        self.db.execute('INSERT INTO config VALUES(1,42,?)',(json.dumps([self.data]),))
        self.db.execute('INSERT INTO claims VALUES(?,?,?,0,?,?,?)',(self.host,'example/demo','a'*40,
                        'setup-'+uuid.uuid4().hex,'[".engine"]','claim'))
        self.db.commit()

    def run_cli(self,op='stage'):
        return s.action(op,self.pid,self.host,getattr(self,'digest',None),root=self.root,exchange=self.exchange)

    def test_same_paused_claim_and_exact_receipt(self):
        self.assertEqual(self.run_cli()['state'],'installed')
        self.assertEqual(s.project_api.binding(self.root/'projects',self.pid,self.host), self.record)
        self.assertEqual(self.run_cli()['state'],'held')
        self.exchange.assert_called_once()
        self.assertIsNotNone(s.claim(self.root,self.record))

    def test_no_implicit_approval_or_stale_package(self):
        self.pkg['approved']=False
        self.file.write_text(json.dumps(self.pkg))
        self.assertEqual(self.run_cli()['state'],'held')
        self.pkg.update(approved=True,bytes=456)
        self.file.write_text(json.dumps(self.pkg))
        self.assertEqual(self.run_cli()['state'],'held')
        self.exchange.assert_not_called()

    def test_paused_assignment_and_setup_claim_required(self):
        self.db.execute('UPDATE config SET data=?',(json.dumps([dict(self.data,paused=False)]),))
        self.db.commit()
        self.assertEqual(self.run_cli()['state'],'held')
        self.db.execute('UPDATE config SET data=?',(json.dumps([self.data]),))
        self.db.execute('DELETE FROM claims')
        self.db.commit()
        self.assertEqual(self.run_cli()['state'],'held')
        self.exchange.assert_not_called()

    def test_missing_and_holds_do_not_contact_worker(self):
        self.file.unlink()
        self.assertEqual(self.run_cli()['state'],'missing')
        self.file.write_text('{"holds":["private_qa","paused"]}')
        self.assertIn('private files',self.run_cli()['reason'])
        self.assertEqual(self.run_cli('status')['holds'], ['private_qa','paused'])
        self.exchange.assert_not_called()

    def test_lost_response_or_changed_claim_is_uncertain(self):
        self.exchange.side_effect=TimeoutError()
        self.assertEqual(self.run_cli()['state'],'uncertain')
        def changed(package):
            self.db.execute('DELETE FROM claims')
            self.db.commit()
            return self.exchange.return_value
        self.exchange.side_effect=changed
        self.assertEqual(self.run_cli()['state'],'uncertain')
        self.assertFalse((self.root/'projects').exists())

    def test_remote_refusal(self):
        self.exchange.return_value=dict(state='held',code='preflight')
        self.assertEqual(self.run_cli()['state'],'held')
        self.assertFalse((self.root/'projects').exists())

    def test_transport_sends_only_fixed_endpoint_and_metadata(self):
        import desk_stage_notes, subprocess
        def check(cmd, script, env, timeout):
            compile(script,'arc','exec')
            self.assertNotIn(str(self.root),script)
            self.assertIn("check(record, 'check', None)",script)
            self.assertNotIn('OPENAI_API_KEY',env)
            return subprocess.CompletedProcess(cmd,0,b'{"state":"held","code":"source"}')
        with patch.object(desk_stage_notes,'_file_query',side_effect=check):
            self.assertEqual(s.install(self.pkg)['code'],'source')

    def test_installer_accepts_only_pinned_tree_and_rolls_back_failed_preflight(self):
        import types, socket
        source=self.root/'incoming'/self.pid
        for name in ('engine','state','repo/.git'):
            (source/name).mkdir(parents=True,exist_ok=True)
        (source/'runner.yaml').write_bytes(b'profile')
        self.pkg['profile']=s.hashlib.sha256(b'profile').hexdigest()
        helper=(s.HERE/'desk_project_remote.py').read_bytes()
        self.pkg['tree'],self.pkg['bytes']=s.inventory(source)
        def run(check):
            with patch.dict(sys.modules,fcntl=types.SimpleNamespace(flock=Mock(),LOCK_EX=1,LOCK_NB=2)), \
                    patch.object(socket,'gethostname',return_value=self.host), \
                    patch.object(s,'fingerprint',return_value=self.record['engine'],create=True):
                return s.remote_setup(self.root,self.host,self.pkg,helper,check)
        driver=Mock(return_value=dict(state='ready',initial=['DEMO-1']))
        (source/'runner.yaml').write_bytes(b'wrong')
        self.assertEqual(run(driver)['code'],'mismatch')
        driver.assert_not_called()
        (source/'runner.yaml').write_bytes(b'profile')
        self.assertEqual(run(Mock(side_effect=ValueError()))['code'],'preflight')
        self.assertTrue(source.is_dir())
        self.assertEqual(run(driver)['state'],'installed')
        driver.assert_called_once_with(self.record,'check',None)
        self.assertFalse((self.root/'projects'/self.pid/'approved.json').exists())
