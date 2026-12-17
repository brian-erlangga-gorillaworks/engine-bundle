"""Setup safety tests run without Arc, model calls, trackers or an operator grant."""
import hashlib
import json
import sys
import tempfile
from pathlib import Path
import unittest
import uuid
import zipfile
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"runner"))
import desk_project_install as installer


class Installation(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve()
        self.pid=str(uuid.uuid4())
        self.host='examplebox2'
        self.folder=self.root/'preparation'/self.pid/self.host/('1'*40)
        self.folder.mkdir(parents=True)
        self.spec=dict(project=self.pid,host=self.host,revision='1'*40,owner='2'*40)
        self.write('source','source',{'module.js':b'synthetic-private-value-44861a25526a'})
        metadata=dict(self.spec,repository='sample/product',engine='a'*64,ownership='b'*64)
        self.write('worker','digest',{'repo/.engine/portable.json':json.dumps(metadata),
                'source.json':json.dumps({'module.js':hashlib.sha256(b'synthetic-private-value-44861a25526a').hexdigest()})})

    def write(self,name,key,files):
        file=self.folder/(name+'.zip')
        with zipfile.ZipFile(file,'w') as z:
            for k,v in files.items():
                z.writestr(k,v)
        self.spec[key]=hashlib.sha256(file.read_bytes()).hexdigest()

    def test_metadata_not_source_content(self):
        maps=installer.inspect_archives(self.folder,self.spec)
        payload=installer.script(self.spec,maps)
        compile(payload,'worker.py','exec')
        self.assertIn(hashlib.sha256(b'synthetic-private-value-44861a25526a').hexdigest(),payload)
        self.assertNotIn('synthetic-private-value-44861a25526a',payload)
        self.assertNotIn(str(self.root),payload)

    def test_file_change_and_mismatched_source_are_held(self):
        (self.folder/'source.zip').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            installer.inspect_archives(self.folder,self.spec)
        self.write('source','source',{'module.js':'changed'})
        with self.assertRaises(ValueError):
            installer.inspect_archives(self.folder,self.spec)

    def test_unsafe_member_rejected(self):
        self.write('source','source',{'../module.js':'synthetic-private-value-44861a25526a'})
        with self.assertRaises(ValueError):
            installer.inspect_archives(self.folder,self.spec)

    def test_no_setup_claim_means_no_connection(self):
        with patch('desk_stage_notes._file_query') as sender:
            with self.assertRaises(Exception):
                installer.prepare(self.spec,root=self.root)
            sender.assert_not_called()

    def test_unacknowledged_install_is_never_replayed(self):
        with patch('desk_stage_notes._file_query',side_effect=TimeoutError()) as sender, \
                patch.object(installer.stage,'claim',return_value=(1,'setup','held')):
            self.assertEqual(installer.prepare(self.spec,root=self.root)['state'],'uncertain')
            sender.assert_called_once()
