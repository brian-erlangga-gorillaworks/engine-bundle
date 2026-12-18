"""Notes verifier for the private Arc pilot. One-shot, no listener or model account."""
from contextlib import closing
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
REV = '9510c8350e16b6b12e3645b17ebed8138367c2c09bc0f5a22a73064cf45be3a7'
NODE = ROOT / 'runtime/node_modules/node-linux-x64/bin/node'
STATE = ROOT / 'runner-desk'
HOST = 'minisforum4'


def snapshot(root):
    sources = {name:(root/name).read_text(encoding='utf8') for name in
               ('server.mjs','test/notes.test.mjs','verify/search.cjs')}
    sources['notes_search.mjs']=(Path(__file__).resolve().parents[1]/'evals/checks/notes_search.mjs').read_text(encoding='utf8')
    return json.dumps(sources,sort_keys=True).encode('ascii')


def main():
    import fcntl
    os.umask(0o077)
    run = str(uuid.UUID(sys.argv[1]))
    if socket.gethostname()!=HOST or not NODE.is_file():
        raise ValueError('Unregistered host')
    digest = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    def emit(stage, status):
        print(json.dumps(dict(run=run, host=HOST, stage=stage, status=status,
                              build=digest, revision=REV, at=time.time())), flush=True)
    with (STATE/'verify.lock').open('a+') as lock, closing(sqlite3.connect(STATE/'history.sqlite')) as db:
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        db.execute('CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, result TEXT)')
        db.execute("INSERT INTO runs VALUES(?, 'running')",(run,))
        db.commit()
        emit('register','passed')
        stage='unit'
        result='failed'
        try:
            packet=(STATE/('app-'+REV+'.json')).read_bytes()
            if hashlib.sha256(packet).hexdigest()!=REV:
                raise ValueError('Wrong app snapshot')
            with tempfile.TemporaryDirectory(dir=STATE) as work:
                for name, text in json.loads(packet).items():
                    target=Path(work,name)
                    target.parent.mkdir(exist_ok=True)
                    target.write_text(text,encoding='utf8')
                env=dict(HOME=work,PATH='/usr/bin:/bin',LANG='C.UTF-8',NODE_PATH=str(ROOT/'runtime/node_modules'),
                         PLAYWRIGHT_BROWSERS_PATH=str(ROOT/'runtime/browsers'))
                def check(args,*markers):
                    output=subprocess.run([NODE,*args],cwd=work,timeout=50,env=env,stdin=subprocess.DEVNULL,
                               capture_output=True,check=True).stdout.decode()
                    if any(m not in output for m in markers):
                        raise RuntimeError('Evidence missing')
                emit(stage,'running')
                check(['--test','test/notes.test.mjs'],'# pass 2','# fail 0')
                check(['notes_search.mjs','.'],'bugs=0')
                emit(stage,'passed')
                for stage in ('search','mutations','recovery','layout'):
                    emit(stage,'running')
                    check(['verify/search.cjs',stage],stage+' 390 passed',stage+' 1440 passed')
                    emit(stage,'passed')
            result='passed'
        except Exception as exc:
            emit(stage,'failed')
            if isinstance(exc,subprocess.CalledProcessError):
                print(exc.stderr.decode(errors='replace')[:600],file=sys.stderr)
            raise
        finally:
            db.execute('UPDATE runs SET result=? WHERE id=?',(result,run))
            db.commit()


if __name__=='__main__':
    main()
