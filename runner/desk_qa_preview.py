"""Run a checked, revision-specific Notes artifact on loopback, separate from the demo."""
from pathlib import Path
import hashlib
import re
import sqlite3
from contextlib import closing
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time

from desk_process import BACKGROUND_FLAGS

# Only reviewed entry points, never an arbitrary repo path or run command from a browser.
ARTIFACTS = {
    'ef99be50012df1d7dd36fb432665ec148c10ea4a': (
        Path.home()/'.gwstack-runner/evaluations/north-star-demo-20261216/fresh-04/snapshot',
        'ae41e7c60d48a9219e11669bdfe92013eee64b507a76b820238e36ff5049c91d'),
}
LAUNCH = """
import {server} from './server.mjs';
import {writeFileSync} from 'node:fs';
let idle;
function touch() {
  clearTimeout(idle);
  idle = setTimeout(() => process.exit(0), 60*60*1000);
}
server.on('request',touch);
server.listen(0,'127.0.0.1',()=>{
  touch();
  writeFileSync('port', String(server.address().port));
});
process.stdin.on('end',()=>process.exit(0));
process.stdin.resume();
"""


def snapshot(head,artifact=None,*,inventory_bytes=None):
    folder, digest = artifact or ARTIFACTS[head]
    raw = (folder/'revision.json').read_bytes() if inventory_bytes is None else inventory_bytes
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError('Snapshot inventory changed')
    inventory = json.loads(raw)
    if inventory['head'] != head:
        raise ValueError('Wrong preview revision')
    files = {}
    for name in ('server.mjs','notes.html'):
        if (folder/name).stat().st_size > 8*1024*1024:
            raise ValueError('Preview file exceeds limit')
        data = (folder/name).read_bytes()
        if hashlib.sha256(data).hexdigest() != inventory['hashes'][name]:
            raise ValueError('Preview content changed')
        files[name] = data
    return files


class VerifiedPreview:
    def __init__(self):
        self.lock = threading.Lock()
        self.child = self.folder = self.identity = None

    def close(self):
        if self.child:
            self.child.stdin.close()
            try:
                self.child.wait(2)
            except subprocess.TimeoutExpired:
                self.child.terminate()
                self.child.wait(2)
            self.child = None
        if self.folder:
            self.folder.cleanup()
            self.folder = None

    def start(self, run, head, artifact=None):
        with self.lock:
            files = snapshot(head,artifact)
            if self.child and self.child.poll() is None:
                if self.identity != (run,head):
                    return dict(state='occupied')
                return self.ready()
            self.close()
            self.folder = tempfile.TemporaryDirectory(prefix='north-star-notes-')
            folder = Path(self.folder.name)
            try:
                for name,data in files.items():
                    (folder/name).write_bytes(data)
                env = {k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','PATH','TEMP','TMP','WINDIR')}
                self.child = subprocess.Popen([shutil.which('node') or 'node','--input-type=module','-e',LAUNCH,'preview'],
                    env=env,cwd=folder,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,creationflags=BACKGROUND_FLAGS)
                self.identity = (run,head)
                deadline = time.monotonic()+5
                while self.child.poll() is None and time.monotonic() < deadline:
                    if (folder/'port').exists() and (folder/'port').stat().st_size:
                        return self.ready()
                    time.sleep(.025)
                raise OSError('Preview did not start')
            except Exception:
                self.close()
                raise

    def ready(self):
        port = int((Path(self.folder.name)/'port').read_text())
        if not 0 < port < 65536 or self.child.poll() is not None:
            raise ValueError('Preview closed')
        return dict(state='ready',run=self.identity[0],head=self.identity[1],port=port)


def artifact_key(identity):
    raw=json.dumps(identity,sort_keys=True,separators=(',',':')).encode()
    return 'notes-node-v1/'+hashlib.sha256(raw).hexdigest()


def registered(db, identity, directory):
    if not identity:
        return None
    if identity['head'] in ARTIFACTS:
        return ARTIFACTS[identity['head']]
    row=db.execute('SELECT data FROM build_state WHERE name=?',(artifact_key(identity),)).fetchone()
    if row and re.fullmatch('[0-9a-f]{64}',row[0]):
        folder=directory/'reviewed-notes'/row[0]
        if all((folder/name).is_file() for name in ('revision.json','server.mjs','notes.html')):
            return folder,row[0]
    return None


def register(database, run, source, digest):
    from desk_build import Builds
    # Local operator only. The reviewed digest covers both executable files.
    if not re.fullmatch('[a-f0-9]{64}',digest) or not re.fullmatch('[a-f0-9]{32}',run):
        raise ValueError('Expected full run and inventory digest')
    with closing(sqlite3.connect(database.resolve().as_uri()+'?mode=rw',uri=True)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        identity=Builds.result_state(db).get('identity')
        if not identity or identity['run']!=run:
            raise ValueError('No matching verified receipt')
        head=identity['head']
        if head in ARTIFACTS:
            raise ValueError('Already pinned')
        with (source/'revision.json').open('rb') as f:
            raw=f.read(262145)
        if len(raw)>262144:
            raise ValueError('Oversize inventory')
        files=snapshot(head,(source,digest),inventory_bytes=raw)
        root=database.parent/'reviewed-notes'
        root.mkdir(mode=0o700,exist_ok=True)
        dest=root/digest
        if not dest.exists():
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                staged=Path(tmp)/'artifact'
                staged.mkdir()
                for name,data in {**files,'revision.json':raw}.items():
                    (staged/name).write_bytes(data)
                staged.rename(dest)
        snapshot(head,(dest,digest))
        key=artifact_key(identity)
        db.execute('INSERT OR IGNORE INTO build_state(name,data) VALUES(?,?)',(key,digest))
        if registered(db,identity,root.parent)!=(dest,digest):
            raise ValueError('A different artifact is already registered')
