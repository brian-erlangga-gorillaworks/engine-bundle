"""Qualification-only tests for snapshot identity and loop closeout."""
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'runner'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_desk_owner import Fake
import desk_pdf_loop as p
import desk_pdf_verify as v

def events():
    yield dict(step='bundle',digest='a'*64,source=v.SOURCE)
    for name,total in v.GROUPS.items():yield dict(step=name,passed=total)
    yield dict(step='integrity',verified=True)

class LoopTests(unittest.TestCase):
    def setUp(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path=Path(root.name)/'rounds.db'
        self.get=Fake()
        self.get.pr['head']['sha']=v.HEAD
        self.get.pr['base']['sha']=v.BASE
        self.loop=p.Loop(self.path,self.get,events)
    def finish(self):
        for _ in range(200):
            if self.loop.view()['status']!='running':return self.loop.view()
            time.sleep(.01)
        self.fail('round did not settle')
    def test_guard_hold_survives_restart(self):
        self.loop.start()
        row=self.finish()
        self.assertEqual((row['passed'],row['status'],row['dispatch']),(80,'held',False))
        self.assertEqual(row['events'][-1]['checks'],'guard')
        self.assertEqual(row,p.Loop(self.path,self.get,events).view())
        self.loop.start()
        self.assertEqual(self.finish()['history'][0]['id'],row['id'])
    def test_no_doubled_execution(self):
        wait=threading.Event()
        def slow():
            wait.wait(3);yield from events()
        self.loop.run_browser=slow
        started=self.loop.start()
        self.assertEqual(self.loop.start()['id'],started['id'])
        wait.set()
        self.assertEqual(self.finish()['status'],'held')
    def test_missing_receipt(self):
        self.loop.run_browser=lambda: iter(list(events())[:-1])
        self.loop.start()
        row=self.finish()
        self.assertEqual((row['status'],row['phase']),('failed','integrity'))
    def test_wrong_count(self):
        rows=list(events())
        rows[2]['passed']-=1
        self.loop.run_browser=lambda:iter(rows)
        self.loop.start()
        self.assertEqual(self.finish()['status'],'failed')
    def test_nonzero_after_output(self):
        def fail():
            yield from events()
            raise RuntimeError()
        self.loop.run_browser=fail
        self.loop.start()
        self.assertEqual(self.finish()['status'],'failed')
    def test_stale_before(self):
        self.get.pr['base']['sha']='0'*40
        self.loop.start()
        row=self.finish()
        self.assertEqual((row['status'],row['passed']),('stale',0))
    def test_stale_after(self):
        def move():
            yield from events()
            self.get.pr['head']['sha']='3'*40
        self.loop.run_browser=move
        self.loop.start()
        row=self.finish()
        self.assertEqual((row['status'],row['passed']),('stale',80))
    def test_github_down(self):
        self.get.offline=True
        self.loop.start()
        self.assertEqual(self.finish()['status'],'unverified')

if __name__=='__main__':unittest.main()

