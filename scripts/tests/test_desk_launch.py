import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
import desk_launch as launch
import desk_fleet as fleet
import desk_catalog as catalog


class FirstRun(unittest.TestCase):
    def test_repo(self):
        self.assertEqual(launch.repository('https://github.com/team/project.git'),'team/project')
        for bad in ('--help','team/..','https://example.com/org/name','team/repo?ref=secret','team/repo/other'):
            with self.assertRaises(ValueError):
                launch.repository(bad)

    def test_detect(self):
        self.assertEqual(launch.recipe({}, {'server.js'})['run'],'node server.js')
        vite = launch.recipe(dict(scripts=dict(dev='vite'),devDependencies=dict(vite='7')),{'package-lock.json'})
        self.assertEqual(vite['install'],'ci')
        self.assertIn('--port 3000',vite['run'])
        for files in ({'pnpm-lock.yaml'},{'compose.yaml'},{'.env.example'},{'backend.sln'}):
            with self.assertRaises(launch.Setup):
                launch.recipe(dict(scripts=dict(start='node server')),files)
        with self.assertRaises(launch.Setup):
            launch.recipe({},set())

    def test_only_regular_source(self):
        pkg = dict(scripts=dict(start='node main.js'))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf,'w') as f:
            f.writestr('demo/package.json',json.dumps(pkg))
            for path in ('main.js','../outside','.env','.npmrc','.git/config','node_modules/a.js'):
                f.writestr('demo/'+path,'stub')
        raw = launch.source(buf.getvalue(),launch.recipe(pkg,set()))
        with tarfile.open(fileobj=io.BytesIO(raw)) as t:
            self.assertEqual(t.getnames(),['package.json','main.js'])

    def test_confirm_commit(self):
        api = launch.Launcher()
        with patch.object(launch,'inspect',return_value={'sha':'a'*40,'run':'npm start','install':''}):
            api.action('demo','check','org/repo')
        for repo,sha in [('org/other','a'*40),('org/repo','b'*40)]:
            with self.assertRaises(ValueError):
                api.action('demo','start',repo,sha)

    def test_catalog(self):
        fixture = dict(description='',teams=dict(nodes=[]),externalLinks=dict(nodes=[
            dict(label='Repository',url='https://github.com/org/project')]),
            documents=dict(nodes=[dict(title='Mock',url='https://linear.app/a',
                content='![phone](https://uploads.linear.app/aaa/bbb/ccc) ![no](https://example.com/a)')]))
        with patch.object(catalog.tracker,'query',return_value={'project':fixture}):
            data=catalog.catalog('test')
        self.assertEqual(data['repos'],['org/project'])
        self.assertEqual(len(data['images']),1)

    def test_separate_developers(self):
        with tempfile.TemporaryDirectory() as d, patch.dict('os.environ',{'RUNNER_DESK_SHARED_DIR':d}):
            a=fleet.Registry(Path(d)/'a.db')
            b=fleet.Registry(Path(d)/'b.db')
            args=('minisforum2',1)
            slot=a.add_account(*args,'Company')['id']
            a.record(*args,slot,'plan')
            self.assertFalse(b.read()['accounts'])
            a.publish(*args,slot)
            b.validate_slot(*args,slot)
            self.assertEqual(b.read()['accounts'][0]['label'],'Company')
            self.assertFalse(b.read()['checks'])
            self.assertTrue(b.read()['shared'])
            self.assertTrue(fleet.Registry(Path(d)/'a.db').read()['checks'])
