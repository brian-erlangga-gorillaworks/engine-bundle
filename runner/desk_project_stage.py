"""Install an operator-qualified, already machine-local release. Never run a model.

The only Arc input is the fixed installer, its pinned endpoint and public metadata.
No checkout, Git credentials, private fixtures or grant travel through the browser.
"""
import argparse
import base64
from contextlib import closing
import hashlib
import inspect as source
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import desk_project as project_api

DESK = Path.home()/'.gwstack-runner/desk'
REASONS = {
    'private_qa': 'Full verification needs private files kept on the original machine. Prepare a host-verified release before setup.',
    'paused': 'The project owner pause is still active.',
    'source': 'Prepare a clean checkout and its checks on the assigned machine.',
    'dependencies': 'Verify project dependencies on the worker.',
    'existing': 'A release already exists. Reconcile it before replacing anything.',
    'mismatch': 'Worker package differs from the reviewed version. Requalify it.',
    'preflight': 'Worker verification failed. Check project state, dependencies, sign-in and approved inputs.',
}


def require(condition):
    if not condition:
        raise ValueError('Invalid worker package')


def inventory(folder):
    """Hash a frozen, unpacked operator package, including paths and executable modes."""
    value = hashlib.sha256()
    total = 0
    for path in sorted(folder.rglob('*'), key=lambda p: p.relative_to(folder).as_posix()):
        require(not path.is_symlink() and (path.is_file() or path.is_dir()))
        name = path.relative_to(folder).as_posix()
        value.update(name.encode() + b'\0' + str(path.stat().st_mode).encode() + b'\0')
        if path.is_file():
            h = hashlib.sha256()
            with path.open('rb') as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                    total += len(chunk)
                    h.update(chunk)
            value.update(h.digest())
    return value.hexdigest(), total


def remote_setup(folder, host, package, helper, check):
    """Linux side. Move only an exact inert candidate, never replace an installation."""
    import socket
    import fcntl
    from contextlib import redirect_stdout
    import io
    record = package['release']
    require(socket.gethostname() == host == record['host'])
    require(hashlib.sha256(helper).hexdigest() == package['helper'])
    project = record['project']
    incoming, live = (folder/name/project for name in ('incoming', 'projects'))
    endpoint = folder/'verification.py'
    require(folder.resolve() == folder and all(p.resolve() == p for p in (incoming, live, endpoint)))
    if not incoming.is_dir():
        return {'state': 'held', 'code': 'source'}
    with (folder/'.setup.lock').open('a+b') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if os.path.lexists(live) or (endpoint.exists() and endpoint.read_bytes() != helper):
            return {'state':'held','code':'existing'}
        if inventory(incoming) != (package['tree'], package['bytes']):
            return {'state':'held','code':'mismatch'}
        require(set(p.name for p in incoming.iterdir()) <= {'runner.yaml','engine','repo','state','runtime','browsers'})
        require(not any((incoming/'state').iterdir()) and (incoming/'repo/.git').is_dir())
        require(not (incoming/'repo/.git/objects/info/alternates').exists())
        require(not (incoming/'repo/.engine/golden/files/real').exists())
        require(hashlib.sha256((incoming/'runner.yaml').read_bytes()).hexdigest() == package['profile'])
        require(fingerprint(incoming/'engine') == record['engine'])
        if not endpoint.exists():
            with endpoint.open('xb') as out:
                out.write(helper)
        live.parent.mkdir(exist_ok=True, mode=0o700)
        incoming.rename(live)
        try:
            # inspect() checks the exact Git revision, base, ownership, subscription,
            # scope, sandbox, queue and absence of any prior approval.
            with redirect_stdout(io.StringIO()):
                probe = check(record, 'check', None)
            require(probe['state'] == 'ready' and probe['initial'])
            require(not (live/'approved.json').exists())
        except Exception:
            live.rename(incoming)
            return {'state':'held','code':'preflight'}
        return {'state':'installed','digest':package['tree']}


def read_package(root, project, host):
    file = root/'packages'/project/host/'package.json'
    require(file.resolve() == file)
    if not file.exists():
        return None
    require(file.is_file() and file.stat().st_size <= 16384)
    pkg = json.loads(file.read_bytes())
    if set(pkg) == {'holds'}:
        require(type(pkg['holds']) is list and 0 < len(pkg['holds']) <= len(REASONS))
        return dict(holds=pkg['holds'], reason=' '.join(REASONS[k] for k in pkg['holds']))
    require(set(pkg) == {'release','tree','helper','profile','bytes','approved'})
    require(pkg['approved'] is True and type(pkg['bytes']) is int and pkg['bytes'] > 0)
    rec = pkg['release']
    require(set(rec) == {'version','project','host','repository','branch','head','base','slot',
                         'engine','scope','config','ownership'})
    require(type(rec['version']) is int and rec['version']==1 and (project,host)==(rec['project'],rec['host']))
    require(re.fullmatch('primary|[a-f0-9]{32}', rec['slot']))
    require(re.fullmatch(r'[\w.-]+/[\w.-]+',rec['repository']) and re.fullmatch(r'[\w./-]{1,180}',rec['branch']))
    require(rec['head']!=rec['base'] and all(re.fullmatch('[0-9a-f]{40}',rec[k]) for k in ('head','base')))
    for value in [pkg['tree'],pkg['profile'],pkg['helper'],*(rec[k] for k in ('config','engine','scope','ownership'))]:
        require(re.fullmatch('[0-9a-f]{64}', value))
    require(hashlib.sha256((HERE/'desk_project_remote.py').read_bytes()).hexdigest()==pkg['helper'])
    return pkg


def claim(root, record):
    with closing(sqlite3.connect((root/'pilot.db').as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        rev, data = db.execute('SELECT rev,data FROM config WHERE id=1').fetchone()
        rows = [row for row in json.loads(data) if row['host']==record['host']]
        require(len(rows)==1 and rows[0]['paused'] is True and rows[0]['scope']=='project/'+record['project']
                and rows[0]['profile']==1 and rows[0].get('slot','primary')==record['slot'])
        ticket, paths, token = db.execute(
            'SELECT ticket,paths,token FROM claims WHERE machine=? AND repo=? AND revision=? AND isolated=0',
            (record['host'],record['repository'],record['head'])).fetchone()
        require(re.fullmatch('setup-[a-f0-9]{32}',ticket) and json.loads(paths)==['.engine'] and token)
        return rev, ticket, token


def install(pkg):
    from desk_stage_notes import _file_query
    host = pkg['release']['host']
    helper = (HERE/'desk_project_remote.py').read_bytes()
    require(hashlib.sha256(helper).hexdigest()==pkg['helper'])
    script = helper.decode().split('# Entry point for installed worker')[0]
    script += '\n' + source.getsource(inventory) + '\n' + source.getsource(remote_setup)
    script += '\nimport base64\nprint(json.dumps(remote_setup(Path.home()/".local/share/runner-desk",'
    script += repr(host)+',json.loads('+repr(json.dumps(pkg))+'),base64.b64decode('+repr(base64.b64encode(helper))+'),request)))\n'
    cmd = [shutil.which('az'),'ssh','arc','-g','Example-Arc-RG','-n',host,'--','-T','-o','BatchMode=yes','python3 -I -B -']
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith(
        ('OPENAI_', 'CODEX_', 'ANTHROPIC_', 'LINEAR_', 'GH_', 'GITHUB_'))}
    reply = _file_query(cmd, script, env, 840)
    require(reply.returncode == 0 and len(reply.stdout) <= 4096)
    return json.loads(reply.stdout)


def action(op, project, host, digest=None, *, root=DESK, exchange=install):
    uncertain = False
    try:
        project_api.validate_project(project)
        require(host in project_api.desk_fleet.HOSTS and op in ('status','stage'))
        target = root/'projects'/project/(host+'.json')
        require(target.resolve()==target)
        if os.path.lexists(target):
            return dict(state='held',reason=REASONS['existing'])
        package = read_package(root,project,host)
        if package is None:
            return dict(state='missing',reason=REASONS['source'])
        if 'reason' in package:
            return dict(state='held', **package)
        record = package['release']
        offer = dict(repository=record['repository'], revision=record['head'], branch=record['branch'],
                     bytes=package['bytes'], digest=project_api.digest(package))
        if op == 'status':
            return dict(offer,state='available',reason='Verify and install this prepared checkout. Setup does not start a build.')
        require(digest == offer['digest'])
        key = claim(root,record)
        uncertain = True
        reply = exchange(package)
        if reply['state']=='held' and reply['code'] in REASONS:
            return dict(state='held',reason=REASONS[reply['code']])
        require(reply == dict(state='installed',digest=package['tree']))
        require(key==claim(root,record) and read_package(root,project,host)==package)
        target.parent.mkdir(parents=True,exist_ok=True)
        require(target.resolve()==target)
        import tempfile
        with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as stream:
            stream.write(json.dumps(record,sort_keys=True).encode())
        try:
            os.link(stream.name,target)
        finally:
            Path(stream.name).unlink()
        return dict(offer,state='installed',reason='Worker installed. Run Check before approving a build.')
    except Exception:
        if uncertain:
            return dict(state='uncertain',reason='Setup not confirmed. Keep the machine reserved and reconcile before retrying.')
        return dict(state='held',reason='Check the approved package, assignment and setup claim.')


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('op',choices=('status','stage'))
    p.add_argument('--project',required=True)
    p.add_argument('--host',required=True)
    p.add_argument('--digest')
    args=p.parse_args()
    result=action(args.op,args.project,args.host,args.digest)
    print(json.dumps(result))
    sys.exit(0 if result['state'] in ('available','installed') else 2 if result['state']=='uncertain' else 1)
