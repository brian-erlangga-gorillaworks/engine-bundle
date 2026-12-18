"""Assemble two pre-approved, machine-local inputs. Never start, grant or publish."""
import argparse
import hashlib
import inspect
import json
import os
from pathlib import Path
import re
import shutil
import sys
import uuid
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import desk_project_stage as stage
from desk_project_package import draft
from desk_project_remote import fingerprint, require
from desk_project_plan import safe_path


def assemble(root, spec, inputs, helper):
    import socket, subprocess, tempfile
    pid = spec['project']
    require(str(uuid.UUID(pid))==pid and spec['host']==socket.gethostname())
    incoming=root/'incoming'/pid
    require(incoming.resolve()==incoming and not os.path.lexists(incoming) and not os.path.lexists(root/'projects'/pid))
    dest=root/'projects'/pid
    incoming.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=incoming.parent) as scratch:
        temp=Path(scratch)/'release'
        temp.mkdir(mode=0o700)
        repo=temp/'repo'
        for key,expected in inputs.items():
            folder=root/'source-candidates'/pid/spec[key]
            require(folder.resolve()==folder and folder.is_dir())
            for name,checksum in expected.items():
                require(safe_path(name))
                source=folder/name
                require(source.resolve()==source and source.is_file())
                data=source.read_bytes()
                require(hashlib.sha256(data).hexdigest()==checksum)
                path=(repo if key=='source' else temp)/name
                path.parent.mkdir(parents=True,exist_ok=True)
                with path.open('xb') as out:
                    out.write(data)
        require(fingerprint(temp/'engine')==spec['engine'])
        require(json.loads((temp/'source.json').read_bytes())==inputs['source'])
        (temp/'source.json').unlink()
        record=json.loads((repo/'.engine/portable.json').read_bytes())
        require(all(record[k]==spec[k] for k in ('owner','revision','engine','project','host','source','ownership','repository')))
        branch='codex/portable-'+record['revision'][:12]
        # No original Git objects, hooks, secrets or authority. The local parent is a
        # projection of the input, never used as proof of upstream integration.
        env={k:v for k,v in os.environ.items() if k in ('HOME','PATH','SystemRoot','TMP','TEMP','LANG')}
        env.update(GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull,GIT_TERMINAL_PROMPT='0')
        def git(*args):
            return subprocess.run(['git','-C',str(repo),*args],env=env,stdin=subprocess.DEVNULL,
                                  capture_output=True,check=True,timeout=120,
                                  creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)).stdout.decode().strip()
        git('init','-q','-b','codex/portable-baseline')
        git('config','core.autocrlf','false')
        git('config','user.name','North Star')
        git('config','user.email','local@invalid.example')
        git('config','push.default','nothing')
        git('add','-f','--','.',':(exclude).engine')
        git('commit','-qm','Approved source projection '+spec['revision'])
        git('checkout','-qb',branch)
        status=dict(run=dict(feature='Scoped ticket checks',linear_project=pid,branch=branch,mode='full',
                              state='running',stop_reason=''),agents=[],tickets=[],followups=[])
        with (repo/'.engine/status.json').open('x') as f:
            json.dump(status,f)
        git('add','-f','--','.engine')
        git('commit','-qm','Bind scoped work to approved host contract')
        require(not git('remote') and not git('status','--porcelain'))
        ownership=repo/'.git/gwstack-ownership'/(hashlib.sha256(branch.encode()).hexdigest()+'.json')
        ownership.parent.mkdir()
        (temp/'ownership.json').rename(ownership)
        profile=(temp/'profile.yaml').read_text(encoding='utf-8')
        (temp/'profile.yaml').unlink()
        for name in ('repo','state','engine'):
            profile+=('state_dir' if name=='state' else name)+': "'+(dest/name).as_posix()+'"\n'
        cli=(root/'notes-tools/node_modules/.bin/codex').as_posix()
        require(profile.count('\ncodex:\n')==1)
        profile=profile.replace('\ncodex:\n','\ncodex:\n  cli: "'+cli+'"\n')
        (temp/'state').mkdir(mode=0o700)
        (temp/'runner.yaml').write_text(profile,encoding='utf-8')
        temp.rename(incoming)
        try:
            proposal=draft(root,pid,spec['engine'],spec['ownership'],helper_digest=helper)
            release=proposal['release']
            require(release['repository']==record['repository'] and release['branch']==branch
                    and release['project']==pid and release['slot']=='primary' and proposal['approved'] is False)
        except Exception:
            incoming.rename(temp)
            raise
    return dict(state='prepared',draft=proposal,revision=release['head'],digest=spec['digest'],
                reason='Prepared on the worker. Confirm setup to check this revision. No build started.')


def script(spec,inputs):
    remote=(HERE/'desk_project_remote.py').read_bytes()
    head=remote.decode().split('# Entry point for installed worker')[0]
    code=head+'\nimport contextlib\n'+''.join('\n'+inspect.getsource(fn) for fn in (stage.inventory,safe_path,draft,assemble))
    params=json.dumps((spec,inputs,hashlib.sha256(remote).hexdigest()))
    return code+"""
try:
    with redirect_stdout(io.StringIO()):
        result=assemble(Path.home()/'.local/share/runner-desk',*json.loads("""+repr(params)+"""))
    print(json.dumps(result))
except Exception:
    print(json.dumps(dict(state='held')))
"""


def inspect_archives(folder, spec):
    maps={}
    for key,name in [('source','source'),('digest','worker')]:
        path=folder/(name+'.zip')
        require(path.resolve()==path and hashlib.sha256(path.read_bytes()).hexdigest()==spec[key])
        with zipfile.ZipFile(path) as z:
            items=z.namelist()
            require(items and len(items)==len(set(items)) and all(safe_path(n) for n in items))
            maps[key]={n:hashlib.sha256(z.read(n)).hexdigest() for n in items}
            if key=='digest':
                record=json.loads(z.read('repo/.engine/portable.json'))
                require(all(record[k]==spec[k] for k in ('owner','revision','project','host','source')))
                require(json.loads(z.read('source.json'))==maps['source'])
                spec.update({k:record[k] for k in ('ownership','repository','engine')})
    return maps


def prepare(spec, root=stage.DESK):
    from desk_stage_notes import _file_query
    from desk_project import validate_project
    validate_project(spec['project'])
    require(spec['host'] in stage.project_api.desk_fleet.HOSTS)
    for k in ('owner','revision','source','digest'):
        require(re.fullmatch('[a-f0-9]{40}' if k in ('owner','revision') else '[a-f0-9]{64}',spec[k]))
    folder=root/'preparation'/spec['project']/spec['host']/spec['revision']
    inputs=inspect_archives(folder,spec)
    record=dict(project=spec['project'],host=spec['host'],slot='primary',repository=spec['repository'],head=spec['revision'])
    key=stage.claim(root,record)
    payload=script(spec,inputs)
    cmd=[shutil.which('az'),'ssh','arc','-g','GW-Arc-RG','-n',spec['host'],'--','-T','-o','BatchMode=yes','python3 -I -B -']
    env={k:v for k,v in os.environ.items() if not k.upper().startswith(('OPENAI_', 'ANTHROPIC_', 'CODEX_', 'GH_', 'GITHUB_', 'LINEAR_'))}
    try:
        response=_file_query(cmd,payload,env,840)
        require(response.returncode==0 and len(response.stdout)<8192)
        result=json.loads(response.stdout)
        if result==dict(state='held'):
            return dict(state='held',reason='Inspect the received files, package or existing checkout before continuing.')
        require(stage.claim(root,record)==key and result['state']=='prepared' and result['digest']==spec['digest'])
        package=result['draft']
        release=package['release']
        require(package['approved'] is False and release['head']==result['revision'] and release['slot']=='primary'
                and all(release[k]==spec[k] for k in ('host','project','engine','ownership','repository'))
                and release['branch']=='codex/portable-'+spec['revision'][:12]
                and package['helper']==hashlib.sha256((HERE/'desk_project_remote.py').read_bytes()).hexdigest())
        return result
    except Exception:
        return dict(state='uncertain',reason='Keep the reservation. Inspect the worker before retrying.')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for key in ('project','host','revision','owner','source','digest'):
        parser.add_argument('--'+key,required=True)
    try:
        result=prepare(vars(parser.parse_args()))
    except Exception:
        result=dict(state='held',reason='Recheck the approved inputs, owner scope and machine reservation.')
    print(json.dumps(result))
    sys.exit({'prepared':0,'held':1,'uncertain':2}[result['state']])