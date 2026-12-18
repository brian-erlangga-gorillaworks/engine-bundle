"""Isolated preparation tests. No real host mutation, transfer or grant."""
import io
import tempfile
import time
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock,patch
import zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
import desk_pdf_setup as pdf
import desk_project as p
from types import SimpleNamespace


class Prepare(unittest.TestCase):
    def setUp(self):
        self.temp=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.registry=p.desk_fleet.Registry(self.temp/'db')
        self.row=dict(host=pdf.HOST,scope='project/'+pdf.PDF,profile=1,paused=True,slot='primary',
                      model='gpt-6.2-sol',effort='high')
        self.registry.save(self.registry.read()['rev'],[self.row],{self.row['scope']})
        runs=SimpleNamespace(enabled=True,claims=p.desk_dispatch.Claims(self.registry.path))
        self.builds=p.ProjectBuilds(self.registry,runs,root=self.temp,remote=Mock(),tracker=Mock())
        self.paused=True
        self.steps=[]
        self.transfer=Mock(return_value=dict(digest='f'*64,node=True,dotnet=True))
        self.actions=pdf.Actions(self.local,self.transfer,self.temp/'data',lambda item:dict(item,worker='f'*64))

    def local(self,op,value=''):
        self.steps.append(op)
        if op=='inspect':
            return dict(paused=self.paused,fingerprint='sha' if self.paused else '')
        self.assertTrue(self.builds.claimed(pdf.HOST))
        if op=='release':
            self.assertEqual(value,'sha')
            self.paused=False
            return dict(released=True)
        if op=='verify':
            return dict(eligible=False,handled=25,reopened=0)
        if op=='prepare':
            return dict(digest='f'*64,paths=['test.cs'],count=1,size=20)
        raise AssertionError()

    def call(self,op='status',**kwargs):
        packet=dict(op=op,project=pdf.PDF,host=pdf.HOST)
        return self.actions.action(self.builds,{**packet,**kwargs})

    def done(self):
        end=time.monotonic()+4
        while self.actions.busy and time.monotonic()<end:
            time.sleep(.01)
        self.assertFalse(self.actions.busy)
        self.assertEqual(self.registry.read()['machines'],[self.row])
        self.builds.remote.assert_not_called()
        self.builds.tracker.assert_not_called()
        return self.call()

    def test_separate_consent(self):
        self.call('preflight')
        v=self.done()
        self.assertFalse(v['verify']['eligible'])
        self.assertTrue(v['paused'])
        self.transfer.assert_not_called()
        self.assertIn('warning',self.call('release',offer=v['offer'],confirmation='yes'))
        self.assertTrue(self.paused)
        self.call('release',offer=self.call()['offer'],confirmation='resume '+pdf.FEATURE[:8])
        v=self.done()
        self.assertFalse(v['paused'])
        self.transfer.assert_not_called()
        self.call('send',offer=v['offer'],confirmation='send ffffffff')
        self.done()
        self.transfer.assert_called_once()
        self.assertFalse(self.builds.claimed(pdf.HOST))
        self.assertEqual(pdf.Actions(self.local,self.transfer,self.temp/'data',lambda item:dict(item,worker='f'*64)).results['send']['digest'],'f'*64)

    def test_scope_and_invalid_packets(self):
        for v in [dict(host='minisforum1'),dict(project=p.desk_tracker.NOTES),dict(path='x'),dict(cmd='x')]:
            with self.assertRaises(ValueError):self.call(**v)
        with self.assertRaises(ValueError):self.call('release')
        v=self.call()
        self.registry.save(self.registry.read()['rev'],[dict(self.row,effort='medium')],{self.row['scope']})
        self.assertTrue(self.call('release',offer=v['offer'],confirmation='resume '+pdf.FEATURE[:8])['warning'])
        self.assertTrue(self.paused)

    def test_unknown_transfer_reserves(self):
        self.call('preflight')
        v=self.done()
        self.paused=False
        v=self.call()
        self.transfer.side_effect=TimeoutError('private')
        self.call('send',offer=v['offer'],confirmation='send ffffffff')
        v=self.done()
        self.assertTrue(v['uncertain'])
        self.assertTrue(self.builds.claimed(pdf.HOST))
        self.assertNotIn('private',v['warning'])
        self.call('send',offer='bad',confirmation='send ffffffff')
        self.transfer.assert_called_once()

    def test_exclusions_and_no_overwrites(self):
        for path in ['.git/config','.engine/golden/files/real/sample.json',pdf.SERVICE+'appsettings.json',
                     pdf.SERVICE+'customer.pdf',pdf.SERVICE+'../x.cs','production.env']:
            self.assertFalse(pdf.allowed(path))
        with patch('socket.gethostname',return_value=pdf.HOST):
            for key in ['ok/source.cs','../unexpected']:
                output=io.BytesIO()
                with zipfile.ZipFile(output,'w') as z:z.writestr(key,'data')
                raw=output.getvalue()
                args=(self.temp,pdf.HOST,pdf.PDF,pdf.sha(raw),raw)
                if key.startswith('..'):
                    with self.assertRaises(ValueError):pdf.receive(*args)
                else:
                    self.assertEqual(pdf.receive(*args)['state'],'copied')
                    self.assertEqual(pdf.receive(*args)['state'],'copied')
                    file=next(self.temp.rglob('source.cs'))
                    file.write_text('changed')
                    self.assertEqual(pdf.receive(*args)['state'],'exists')
                    self.assertEqual(file.read_text(),'changed')
