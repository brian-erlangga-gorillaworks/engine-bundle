"""Owner-only local staging. No credential transport, worker grants or tracker mutations."""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import http.client
import json
import os
import subprocess
import sys
import threading
import uuid
import desk_owner as owner

ROOT = Path.home()/'.gwstack-runner'
DB_SCRIPT = ROOT/'evaluations/pdf-four/review/qa/disposable.py'
DB_PIN = '0c59f15b03c6e17a13b249195f138b77d90d838528528fa1af1520cddd8e00d2'
HOST = 'minisforum4'
POLICY = {'scripts/pdf-scope-guard.py':'6e3ac3bc77ddd3ddddc04b94d126a35392a9a4e0',
          'workflows/pdf-scope-guard.yml':'a63a386b4a4e9195cc10930d1b5de46184902314'}


def policy_installed(get, base):
    return all(get(f'repos/{owner.REPO}/contents/.github/{name}?ref={base}').get('sha') == sha
               for name,sha in POLICY.items())


def windows_value(key):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment') as env:
            value, kind = winreg.QueryValueEx(env, key)
            if kind == winreg.REG_SZ and isinstance(value, str):
                return value.strip()
    except OSError:
        pass
    return ''


def linear_ok(key):
    if not key:
        return False
    connection = http.client.HTTPSConnection('api.linear.app', timeout=12)
    try:
        body=json.dumps({'query':'query ReadProject($id:String!){project(id:$id){id}}',
                         'variables':{'id':owner.PROJECT}})
        connection.request('POST','/graphql',body,{'Content-Type':'application/json','Authorization':key})
        response=connection.getresponse()
        data=json.loads(response.read(32768))
        return response.status==200 and not data.get('errors') and data['data']['project']['id']==owner.PROJECT
    finally:
        connection.close()


def access(get=owner.github, read=windows_value, linear=linear_ok):
    result=dict(github=False, linear=False, login=False, policy='unknown')
    try:
        owner.identity(get)
        branch=get(f'repos/{owner.REPO}/branches/feature%2Fmar-581')
        if branch['name']==owner.TARGET:
            base=branch['commit']['sha']
            if len(base)==40 and all(c in '0123456789abcdef' for c in base):
                result['github']=True
                result['policy']='installed' if policy_installed(get,base) else 'pending'
    except Exception:
        pass
    try:
        result['linear']=bool(linear(read('LINEAR_API_KEY')))
    except Exception:
        pass
    try:
        result['login']=bool(read('FBO_LOCAL_EMAIL') and read('FBO_LOCAL_PASSWORD'))
    except Exception:
        pass
    return result


def local_sql():
    """Run the existing pinned, network-disabled snapshot test without inheriting credentials."""
    raw=DB_SCRIPT.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=DB_PIN:
        return 'unavailable'
    docker=Path.home()/'AppData/Local/Programs/DockerDesktop/resources/bin/docker.exe'
    if not docker.is_file():
        return 'unavailable'
    env={k:v for k,v in os.environ.items() if k.upper() in
         {'SYSTEMROOT','WINDIR','USERPROFILE','HOMEDRIVE','HOMEPATH','APPDATA','LOCALAPPDATA','TEMP','TMP','SYSTEMDRIVE'}}
    env['PATH']=str(docker.parent)+os.pathsep+str(Path(os.environ['SystemRoot'])/'System32')
    # Use the verified bytes, never re-open a mutable script. No standalone report file.
    child="""
import json, sys
scope={'__name__':'qa_copy','__file__':sys.argv[1]}
exec(compile(sys.stdin.buffer.read(),sys.argv[1],'exec'),scope)
scope['DOCKER'][0]=sys.argv[2]
r={}
try:
    with scope['isolated'](r) as (name,password):
        rc,out=scope['query'](name,password,'SELECT COUNT(*) FROM [Phoenix].[sys].[tables];')
        r['schema_visible']=rc==0 and out.isdigit() and int(out)>0
except Exception:
    pass
print(json.dumps({k:r.get(k) is True for k in ('source_stopped','online','schema_visible','files_verified','removed','original_unchanged')}))
"""
    p=subprocess.run([sys.executable,'-I','-B','-c',child,str(DB_SCRIPT),str(docker)],
                     cwd=docker.parent,input=raw,env=env,capture_output=True,timeout=1200,
                     creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if p.returncode:
        return 'uncertain'
    r=json.loads(p.stdout)
    if r.get('source_stopped') is not True:
        return 'unavailable'
    if r.get('removed') is not True or r.get('original_unchanged') is not True:
        return 'uncertain'
    if not all(r.get(k) is True for k in ('files_verified','schema_visible','online')):
        return 'failed'
    return 'passed'


class Environment:
    def __init__(self, folder, probe=access, copy=local_sql):
        self.marker=Path(folder)/'pdf-qa-copy.lock'
        self.lock=threading.RLock()
        self.probe,self.copy=probe,copy
        self.state={'db':'uncertain' if self.marker.exists() else 'unchecked','busy':False}

    def view(self):
        with self.lock:
            return dict(self.state)

    def start(self,op):
        with self.lock:
            if op not in ('environment','test-copy','check-claude','test-claude'):
                return dict(error='invalid')
            if self.state['busy']:
                return self.view()
            if op=='test-copy':
                if self.marker.exists() or self.state['db']=='uncertain':
                    return dict(error='uncertain')
                try:
                    with self.marker.open('x') as f:
                        f.write(uuid.uuid4().hex)
                except OSError:
                    return dict(error='uncertain')
            self.state.update(busy=True,phase=op)
            threading.Thread(target=self.run,args=(op,),daemon=True).start()
            return self.view()

    def run(self,op):
        result={}
        try:
            if op in ('check-claude','test-claude'):
                import desk_pdf_claude
                result['sample' if op=='test-claude' else 'claude']=desk_pdf_claude.execute(op)
            elif op=='environment':
                result.update(access=self.probe(),checked=owner.stamp())
            else:
                result.update(db=self.copy(),tested=owner.stamp())
                if result['db'] in ('passed','failed','unavailable'):
                    self.marker.unlink()
        except Exception:
            if op in ('check-claude','test-claude'):
                result['sample' if op=='test-claude' else 'claude']=dict(state='uncertain')
            elif op=='test-copy':
                result.update(db='uncertain',tested=owner.stamp())
            else:
                result.update(access={},checked=owner.stamp())
        finally:
            with self.lock:
                self.state.update(result,busy=False,phase=None)

