"""Local Docker previews for trusted single-service npm apps."""
import io
import json
import re
import subprocess
import tarfile
import threading
import time
import zipfile
from http.client import HTTPConnection, HTTPException
from pathlib import PurePosixPath

from desk_process import BACKGROUND_FLAGS

IMAGE = 'node:22-alpine'
LIMIT = 48 * 1024 * 1024


class Setup(Exception):
    pass


def repository(value):
    if not isinstance(value, str):
        raise ValueError()
    name = value.strip().removeprefix('https://github.com/').rstrip('/').removesuffix('.git')
    if not re.fullmatch(r'[0-9a-zA-Z][0-9a-zA-Z-]{0,38}/[0-9a-zA-Z_][0-9a-zA-Z._-]{0,99}', name):
        raise ValueError()
    return name


def command(*args, data=b'', timeout=25):
    try:
        return subprocess.run(args, creationflags=BACKGROUND_FLAGS, input=data, capture_output=True, check=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        raise Setup('Check GitHub CLI access and the repository name.' if args[0]=='gh'
                    else 'Check Docker Desktop, the Node image and the app’s startup settings.') from None


def github(repo, suffix, *opts):
    if suffix.startswith('zipball/'):
        args = ['gh','api','--hostname','github.com','repos/'+repository(repo)+'/'+suffix]
        try:
            with subprocess.Popen(args,creationflags=BACKGROUND_FLAGS, stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL) as proc:
                timer = threading.Timer(90,proc.kill)
                timer.start()
                try:
                    raw = proc.stdout.read(LIMIT+1)
                    if len(raw)>LIMIT:
                        proc.kill()
                        raise Setup('Source archive exceeds 48 MB. Use a local checkout.')
                    if proc.wait()!=0:
                        raise Setup('Cannot download this revision. Check GitHub CLI access.')
                    return raw
                finally:
                    timer.cancel()
        except OSError:
            raise Setup('Check GitHub CLI access.') from None
    return command('gh','api','--hostname','github.com','repos/'+repository(repo)+'/'+suffix,*opts)


def recipe(pkg, files):
    if not isinstance(pkg,dict) or not isinstance(pkg.get('scripts',{}),dict):
        raise Setup('Check package.json and its scripts.')
    if ('workspaces' in pkg or files & {'pnpm-workspace.yaml','lerna.json','nx.json'}
            or any(f.endswith(('.sln','.slnx','.csproj')) for f in files)):
        raise Setup('This looks like a multi-service app. Follow its setup guide to start the required services.')
    if files & {'yarn.lock','pnpm-lock.yaml','bun.lock','bun.lockb'} or not re.fullmatch(r'npm(@.+)?',str(pkg.get('packageManager','npm'))):
        raise Setup('This preview currently supports npm. Use the repository’s package manager locally.')
    if files & {'.env.example','.env.sample','.env.template','compose.yaml','compose.yml','docker-compose.yml','docker-compose.yaml'}:
        raise Setup('This project declares environment settings or services. Review its setup before launching.')
    scripts = pkg.get('scripts',{})
    if scripts.get('dev'):
        run = 'npm run dev'
        if re.match(r'^vite(?:\s|$)',str(scripts['dev'])):
            run += ' -- --host 0.0.0.0 --port 3000 --strictPort'
    elif scripts.get('start'):
        run = 'npm start'
    elif 'server.js' in files:
        run = 'node server.js'
    else:
        raise Setup('No web start command found. Add a dev or start script to package.json, or use server.js.')
    install = ''
    if any(pkg.get(k) for k in ('dependencies','devDependencies','optionalDependencies')):
        install = 'ci' if 'package-lock.json' in files else 'install'
    return dict(run=run, install=install)


def inspect(repo):
    sha = github(repo,'commits/HEAD','--jq','.sha').decode().strip()
    if not re.fullmatch('[0-9a-f]{40}',sha):
        raise Setup('Could not identify the latest commit.')
    files = {f['path'] for f in json.loads(github(repo,'git/trees/'+sha))['tree']}
    if 'package.json' not in files:
        raise Setup('No package.json at the root. This launcher currently supports a single Node web app.')
    raw = github(repo,'contents/package.json?ref='+sha,'-H','Accept: application/vnd.github.raw+json')
    return dict(sha=sha, **recipe(json.loads(raw),files))


def source(zip_bytes, plan):
    """Repackage regular source files only. Never extract repository paths on the host."""
    stream = io.BytesIO()
    size = 0
    paths = set()
    root = set()
    pkg = None
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive, tarfile.open(fileobj=stream,mode='w') as out:
        for z in archive.infolist():
            p = PurePosixPath(z.filename)
            if p.is_absolute() or '..' in p.parts or '\\' in z.filename or len(p.parts)<2:
                continue
            path = '/'.join(p.parts[1:])
            if len(p.parts)==2:
                root.add(p.name)
            if (z.is_dir() or any(v in ('.git','node_modules','.npmrc','.netrc') or v.startswith('.env') for v in p.parts)
                    or (z.external_attr>>16)&0o170000 not in (0,0o100000)):
                continue
            size += z.file_size
            if size>LIMIT or len(paths)>6000 or path in paths:
                raise Setup('Repository too large or contains duplicate paths. Use a local checkout.')
            paths.add(path)
            buf = archive.read(z)
            if path=='package.json':
                pkg = json.loads(buf)
            info = tarfile.TarInfo(path)
            info.size = len(buf)
            info.mode = 0o755 if (z.external_attr>>16)&0o111 else 0o644
            out.addfile(info,io.BytesIO(buf))
    if recipe(pkg,root)!={k:plan[k] for k in ('run','install')}:
        raise Setup('Startup configuration changed. Check the repository again.')
    return stream.getvalue()


def launch(archive, plan):
    # All shell words are selected by recipe(). No client-provided commands or mounts.
    script = 'cp -R /src /tmp/app && cd /tmp/app && '
    if plan['install']:
        script += 'npm '+plan['install']+' --ignore-scripts --no-audit --no-fund && '
    script += 'exec '+plan['run']
    cid = command('docker','create','--rm','--user','node','--cap-drop=ALL','--security-opt=no-new-privileges',
                  '--memory=768m','--cpus=1','--pids-limit=160','--log-opt','max-size=2m',
                  '--label','runner-desk=local-preview','-e','PORT=3000','-e','HOST=0.0.0.0',
                  '-p','127.0.0.1::3000','-w','/src',IMAGE,'sh','-c',script,timeout=150).decode().strip()
    if not re.fullmatch('[0-9a-f]{64}',cid):
        raise Setup('Docker did not create a preview.')
    try:
        command('docker','cp','-',cid+':/src',data=archive)
        command('docker','start',cid)
        port = int(command('docker','port',cid,'3000/tcp').decode().strip().split(':')[-1])
        for count in range(90):
            conn = HTTPConnection('127.0.0.1',port,timeout=1)
            try:
                conn.request('GET','/')
                if conn.getresponse().status<500:
                    return cid, port
            except (OSError,HTTPException):
                pass
            finally:
                conn.close()
            if count%5==0 and command('docker','inspect','-f','{{.State.Running}}',cid).strip()!=b'true':
                break
            time.sleep(1)
        raise Setup('App did not respond. Check dependencies, settings and the HTTP listener on 0.0.0.0 at PORT 3000.')
    except Exception:
        try:
            command('docker','rm','-f',cid)
        except Setup:
            pass
        raise


class Launcher:
    def __init__(self):
        self.lock = threading.Lock()
        self.jobs = {}

    def action(self, project, op, repo='', sha=''):
        if op=='status':
            with self.lock:
                active = self.jobs.get(project,{}).get('cid')
            if active:
                running = command('docker','ps','--no-trunc','--filter','id='+active,'--format','{{.ID}}').decode().strip()
                if running!=active:
                    with self.lock:
                        if self.jobs.get(project,{}).get('cid')==active:
                            self.jobs.pop(project)
        if op=='check':
            repo = repository(repo)
            try:
                checked = dict(state='checked',repo=repo,**inspect(repo))
            except Setup as e:
                checked = dict(state='setup',repo=repo,message=str(e))
            except (ValueError,KeyError,TypeError):
                checked = dict(state='setup',repo=repo,message='Could not read the repository manifest.')
        with self.lock:
            job = self.jobs.get(project,{})
            if op=='status' or job.get('state')=='starting':
                return self.public(job)
            if op=='stop':
                if job.get('cid'):
                    command('docker','rm','-f',job['cid'])
                self.jobs.pop(project,None)
                return dict(state='idle')
            if job.get('state')=='ready':
                return self.public(job)
            if op=='check':
                self.jobs[project] = job = checked
            elif op=='start' and job.get('state')=='checked' and job['repo']==repo and job['sha']==sha:
                job.update(state='starting')
                threading.Thread(target=self.start,args=(job,),daemon=True).start()
            else:
                raise ValueError()
            return self.public(job)

    @staticmethod
    def public(job):
        return {k:v for k,v in job.items() if k!='cid'} or dict(state='idle')

    def start(self, job):
        try:
            raw = github(job['repo'],'zipball/'+job['sha'])
            cid,port = launch(source(raw,job),job)
            result = dict(state='ready',cid=cid,port=port)
        except Setup as e:
            result = dict(state='setup',message=str(e))
        except Exception:
            result = dict(state='setup',message='Could not start this revision. Check the archive and Docker.')
        with self.lock:
            job.update(result)
