"""Generate only a draft from a qualified incoming checkout, never a grant."""
from pathlib import Path
from types import SimpleNamespace
import hashlib
import json
import socket
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_desk_project_stage as fixture
import desk_project_package as p


class Package(unittest.TestCase):
    def setUp(self):
        f=self.f=fixture.Staging()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.src=f.root/'incoming'/f.pid
        for name in ('state','engine','repo/.git'):
            (self.src/name).mkdir(parents=True,exist_ok=True)
        final=f.root/'projects'/f.pid
        self.cfg=dict(repo=str(final/'repo'), state_dir=str(final/'state'),engine=str(final/'engine'),
                      desk=dict(project=f.pid),delivery=dict(enabled=False,autonomous=False),
                      provider='codex',loop=dict(verification='feature'))
        (self.src/'runner.yaml').write_bytes(b'test')
        self.engine=p.fingerprint(self.src/'engine')
        self.ownership=hashlib.sha256(b'[]').hexdigest()
        r=SimpleNamespace(load_config=lambda _:self.cfg, paused=lambda _:False,
                          owners=SimpleNamespace(load=lambda _:[]),gwstack=SimpleNamespace(ROOT='old'),
                          check_acceptance=lambda _:None)
        self.worker=SimpleNamespace(r=r,digest=fixture.s.project_api.digest,
            describe=lambda c:dict(f.record,engine=self.engine,host=socket.gethostname()))

    def draft(self):
        return p.draft(self.f.root,self.f.pid,self.engine,self.ownership,loader=self.worker)

    def test_draft_is_unapproved_and_anchors_installed_paths(self):
        pkg=self.draft()
        self.assertFalse(pkg['approved'])
        self.assertEqual(pkg['release']['config'],self.worker.digest(self.cfg))
        self.assertEqual(self.worker.r.gwstack.ROOT,'old')
        self.assertFalse((self.f.root/'projects').exists())
        self.assertFalse((self.src/'approved.json').exists())
        self.assertEqual(pkg['tree'],p.inventory(self.src)[0])

    def test_draft_rejects_drift_grants_private_and_paused(self):
        self.worker.r.paused=lambda _:True
        with self.assertRaises(ValueError):
            self.draft()
        self.worker.r.paused=lambda _:False
        with self.assertRaises(ValueError):
            p.draft(self.f.root,self.f.pid,self.engine,'d'*64,loader=self.worker)
        for name in ('approved.json','repo/.engine/golden/files/real'):
            path=self.src/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.touch()
            with self.assertRaises(ValueError):
                self.draft()
            path.unlink()
