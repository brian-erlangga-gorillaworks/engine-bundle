"""Single-use Notes rehearsal, sent over stdin. No listener or model invocation."""
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
import zlib


CLAUDE_HASH='4b9d91c439fe61367d06c797a894a59838b82b8b381425660361cf04cfcc5257'


def verified_claude(binary):
    try:
        if binary.resolve()!=binary or not binary.is_file():
            return False
        for item in (binary,binary.parent):
            stat=item.stat()
            if stat.st_uid!=os.getuid() or stat.st_mode & 0o022:
                return False
        with binary.open('rb') as src:
            digest=hashlib.sha256()
            while block:=src.read(1024*1024):
                digest.update(block)
            return digest.hexdigest()==CLAUDE_HASH
    except (AttributeError, OSError, RuntimeError):
        return False


def status(root, tool, slot='primary'):
    # Use the providers' own status commands. Never return raw output to Desk.
    binary = root / "node_modules/.bin" / tool
    if tool=='claude' and binary.is_symlink():
        return 'unverified'
    if not binary.is_file():
        return 'unavailable'
    profile = root / (tool + '-home' if slot=='primary' else tool+'-'+slot)
    if tool=='claude' and (profile.is_symlink() or not verified_claude(binary)):
        return 'unverified'
    if not profile.is_dir():
        return 'signed-out'
    env = dict(PATH='/usr/local/bin:/usr/bin:/bin', HOME=str(Path.home()), LANG='C.UTF-8')
    env['CODEX_HOME' if tool == 'codex' else 'CLAUDE_CONFIG_DIR'] = str(profile)
    args = ['login','status'] if tool == 'codex' else ['auth','status','--json']
    try:
        p = subprocess.run([binary,*args],env=env,cwd=root,capture_output=True,text=True,
                           stdin=subprocess.DEVNULL,timeout=10)
        if tool == 'codex':
            message = (p.stdout+p.stderr).strip()
            if p.returncode == 0 and message == 'Logged in using ChatGPT':
                return 'plan'
            return 'signed-out' if message == 'Not logged in' else 'unverified'
        info = json.loads(p.stdout)
        if not isinstance(info,dict):
            return 'unverified'
        if info.get('loggedIn') is False:
            return 'signed-out'
        if (p.returncode == 0 and info.get('loggedIn') is True and info.get('authMethod') == 'claude.ai'
                and info.get('apiProvider') == 'firstParty' and info.get('configDirectory')==str(profile)
                and info.get('subscriptionType') in ('pro','max','team','enterprise','ultra')):
            expiry=info.get('loginExpiresAt')
            if expiry is not None:
                from datetime import datetime
                if not isinstance(expiry,str):
                    return 'unverified'
                end=datetime.fromisoformat(expiry.replace('Z','+00:00'))
                if end.tzinfo is None:
                    return 'unverified'
                if end.timestamp()<=time.time():
                    return 'signed-out'
            return 'plan'
    except (OSError,ValueError,subprocess.TimeoutExpired):
        pass
    return 'unverified'


def receive(host, run, digest, encoded):
    os.umask(0o077)
    if socket.gethostname()!=host:
        raise ValueError('Wrong runner')
    start=time.monotonic()
    blob=zlib.decompress(base64.b64decode(encoded,validate=True))
    if hashlib.sha256(blob).hexdigest()!=digest:
        raise ValueError('Delivery mismatch')
    packet=json.loads(blob)
    context=packet['context']
    tickets=packet['tickets']
    ids=['MAR-1094','MAR-1095','MAR-1097','MAR-1098','MAR-1100','MAR-1101']
    if [i['id'] for i in tickets]!=ids or any(i['blocked_by']!=ids[max(0,j-1):j] for j,i in enumerate(tickets)):
        raise ValueError('Plan differs')
    if not all(i in context['.engine/plan.md'] for i in ids):
        raise ValueError('Ticket missing')
    if not all('AC0'+str(n) in context['docs/prd/notes-search.md'] for n in range(1,7)):
        raise ValueError('Incomplete spec')
    node=shutil.which('node')
    if not node:
        raise RuntimeError('Node missing')
    root=Path.home()/'.local/share/runner-desk/notes-tools'
    accounts={k:status(root,k) for k in ('codex','claude')}
    ready=round(time.monotonic()-start,3)
    def run_check(folder,*args):
        return subprocess.run([node,*args],cwd=folder,env=dict(HOME=str(folder),LANG='C.UTF-8',PATH='/usr/bin:/bin'),
                              stdin=subprocess.DEVNULL,capture_output=True,timeout=18,text=True)
    with tempfile.TemporaryDirectory(prefix='notes-review-') as scratch:
        base=Path(scratch)
        for name,body in context.items():
            dest=base/name
            if not dest.resolve().is_relative_to(base.resolve()):
                raise ValueError('Outside work folder')
            dest.parent.mkdir(exist_ok=True,parents=True)
            dest.write_text(body,encoding='utf8')
        (base/'.engine/queue.json').write_text(json.dumps(tickets))
        before=run_check(base,'notes_search.mjs','.')
        if before.returncode!=1 or 'bugs=2' not in before.stdout:
            raise ValueError('Expected starter failures missing')
        red=round(time.monotonic()-start,3)
        # Only the comparison phase sees the previously tested solution.
        with tempfile.TemporaryDirectory(prefix='notes-reference-') as other:
            ref=Path(other)
            for name in ('server.mjs','test/notes.test.mjs'):
                (ref/name).parent.mkdir(exist_ok=True)
                (ref/name).write_text(packet['reference'][name],encoding='utf8')
            (ref/'notes_search.mjs').write_text(context['notes_search.mjs'])
            after=run_check(ref,'notes_search.mjs','.')
            tests=run_check(ref,'--test','test/notes.test.mjs')
            if after.returncode or 'bugs=0' not in after.stdout or tests.returncode or '# pass 2' not in tests.stdout:
                raise ValueError('Reference check failed')
    print(json.dumps(dict(host=host,run=run,digest=digest,accounts=accounts,ready=ready,red=red,
                          total=round(time.monotonic()-start,3),tickets=ids,first=ids[0],before=2,after=0)))
