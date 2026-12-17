"""Notes verifier for the private Arc pilot. One-shot, no listener or model account."""
from contextlib import closing
import fcntl
import hashlib
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid

ROOT = Path.home() / 'engine-shadow.iD96T6um'
REPO = ROOT / 'notes-handoff-f6f8dbe' / 'notes'
REV = 'f6f8dbe3a2a45f66ff8847334fdfcfc422943039'
NODE = ROOT / 'runtime/node_modules/node-linux-x64/bin/node'
STATE = ROOT / 'runner-desk'
HOST = 'examplebox4'


def command(*args, folder=REPO, timeout=25, env=None):
    return subprocess.run(args, cwd=folder, timeout=timeout, stdin=subprocess.DEVNULL,
                          env=env, capture_output=True, check=True).stdout.decode('utf8')


def main():
    os.umask(0o077)
    run = str(uuid.UUID(sys.argv[1]))
    if socket.gethostname()!=HOST or not NODE.is_file():
        raise ValueError('Unregistered host')
    digest = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    STATE.mkdir(mode=0o700, exist_ok=True)
    def emit(stage, status):
        print(json.dumps(dict(run=run, host=HOST, stage=stage, status=status,
                              build=digest, revision=REV, at=time.time())), flush=True)
    with (STATE/'verify.lock').open('a+') as lock, closing(sqlite3.connect(STATE/'history.sqlite')) as db:
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        db.execute('CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, result TEXT)')
        previous = db.execute('SELECT result FROM runs WHERE id=?',(run,)).fetchone()
        if previous:
            emit('duplicate', previous[0])
            return
        db.execute("INSERT INTO runs VALUES(?, 'running')",(run,))
        db.commit()
        emit('register','passed')
        stage = 'handoff'
        try:
            emit(stage,'running')
            if command('git','rev-parse','HEAD').strip()!=REV:
                raise ValueError('Unexpected baseline')
            expected = ['DEMO-2074','DEMO-2075','DEMO-2077','DEMO-2078','DEMO-2080','DEMO-2081']
            queue = json.loads((REPO/'.engine/queue.json').read_text())
            plan = command('git','show',REV+':.engine/plan.md')
            if [i['id'] for i in queue]!=expected or any('| '+i+' |' not in plan for i in expected):
                raise ValueError('Unexpected queue')
            with tempfile.TemporaryDirectory(dir=STATE) as work:
                # Only use content from the pinned commit. Do not touch the paused product tree.
                archive = Path(work)/'baseline.tar'
                command('git','archive','--format=tar','--output='+str(archive),REV)
                command('tar','-xf',str(archive),folder=work)
                emit(stage,'passed')
                stage='unit'
                emit(stage,'running')
                results=command(NODE,'--test','test/notes.test.mjs',folder=work)
                if '# pass 1' not in results or '# fail 0' not in results:
                    raise ValueError('Unexpected unit results')
                emit(stage,'passed')
                stage='mock'
                emit(stage,'running')
                env=dict(os.environ,NODE_PATH=str(ROOT/'runtime/node_modules'),
                         PLAYWRIGHT_BROWSERS_PATH=str(ROOT/'runtime/browsers'))
                results=command(NODE,'.engine/mocks/notes-search/v1/interactions.cjs',
                                folder=work,timeout=70,env=env)
                if any(f'{w} px passed' not in results for w in (390,1440)):
                    raise ValueError('Missing browser evidence')
                emit(stage,'passed')
                stage='final'
                emit(stage,'running')
                if command('git','rev-parse','HEAD').strip()!=REV or command('git','status','--porcelain','--untracked-files=no').strip():
                    raise ValueError('Baseline changed')
            result='passed'
        except Exception as exc:
            result='failed'
            print(type(exc).__name__,file=sys.stderr)
            if isinstance(exc,subprocess.CalledProcessError):
                print(exc.stderr.decode(errors='replace')[:1000],file=sys.stderr)
        db.execute('UPDATE runs SET result=? WHERE id=?',(result,run))
        db.commit()
        emit(stage,result)
        if result!='passed':
            sys.exit(1)


if __name__=='__main__':
    main()
