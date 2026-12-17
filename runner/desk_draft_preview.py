"""Isolated Notes previews. No host execution of worker code, credentials, mounts or network."""
import base64
import json
import re
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from desk_process import BACKGROUND_FLAGS

# Local, pinned Node 22. Missing images are reported, never downloaded.
IMAGE='node@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070'
BRIDGE=r"""
import {createInterface} from 'node:readline';
import {writeFileSync,readFileSync} from 'node:fs';
const io=createInterface({input:process.stdin,terminal:false});
const write=process.stdout.write.bind(process.stdout);
console.log=console.error;
let server, files;
for await (const line of io){
 const msg=JSON.parse(line);
 if(!server){
  files=msg;
  for(const [key,b] of Object.entries(files)) writeFileSync(key,Buffer.from(b,'base64'));
  ({server}=await import('file:///tmp/server.mjs'));
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  write('ready\n');
  continue;
 }
 try{
  const {path,method,body,key}=msg;
  const headers={'Content-Type':'application/json'};
  if(key) headers['Idempotency-Key']=key;
  const resp=await fetch('http://127.0.0.1:'+server.address().port+path,
    {method,body:method==='POST'?body:undefined,headers,redirect:'error',signal:AbortSignal.timeout(4000)});
  const data=path==='/'&&files['notes.html'] ? files['notes.html'] : Buffer.from(await resp.arrayBuffer()).toString('base64');
  write(JSON.stringify([resp.status,resp.headers.get('x-total-count'),data])+'\n');
 }catch{write('null\n')}
}
process.exit(0);
"""

def check_files(result,head):
    files=result['files']
    if result['head']!=head or set(files) not in ({'server.mjs'},{'server.mjs','notes.html'}):
        raise ValueError()
    for value in files.values():
        if not isinstance(value,str) or not 0<len(base64.b64decode(value,validate=True))<=524288:
            raise ValueError()
    return files


class Page(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def serve(self):
        app=self.server.app
        authority='127.0.0.1:'+str(self.server.server_port)
        url='http://'+authority
        if (self.headers.get('Host')!=authority or self.headers.get('Origin',url)!=url
                or self.headers.get('Sec-Fetch-Site','none') not in ('same-origin','none','same-site')
                or (self.command!='GET' and self.headers.get('Origin')!=url)):
            return self.send_error(403)
        page=self.path=='/' and self.command=='GET'
        if not page and (len(self.path)>8192 or not re.fullmatch(r'/api/notes(?:/[0-9]+)?(?:\?[^#\s]*)?',self.path)):
            return self.send_error(404)
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<=size<=65536:
                raise ValueError()
            self.connection.settimeout(8)
            code,count,raw=app.request(dict(path=self.path,method=self.command,
                body=self.rfile.read(size).decode(),key=self.headers.get('Idempotency-Key','')[:256]))
            if type(code)!=int or not 200<=code<600 or 300<=code<400:
                raise ValueError()
            data=base64.b64decode(raw,validate=True)
            if page:
                label='Unverified preview · '+app.head[:8]+' · '+('Notes UI' if app.has_page else 'Starter UI')+' · Temporary data'
                banner='<div style="background:#19233c;color:#fff;text-align:center;padding:8px;font:14px system-ui">'+label+'</div>'
                data=re.sub(r'(<body\b[^>]*>)',lambda m:m.group(0)+banner,data.decode(),count=1,flags=re.I).encode()
        except Exception:
            return self.send_error(502)
        self.send_response(code)
        self.send_header('Content-Type',('text/html' if page else 'application/json')+'; charset=utf-8')
        self.send_header('Content-Security-Policy',"default-src 'none'; connect-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Cache-Control','no-store')
        if isinstance(count,str) and re.fullmatch('[0-9]{1,9}',count):
            self.send_header('X-Total-Count',count)
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET=do_POST=do_DELETE=serve


class Session:
    def __init__(self,host,head,files):
        self.host,self.head,self.has_page=host,head,'notes.html' in files
        self.lock=threading.Lock()
        self.http=None
        self.used=time.monotonic()
        self.proc=subprocess.Popen([shutil.which('docker') or 'docker','--context','desktop-linux','run',
            '--rm','--pull=never','-i','--read-only','--network=none','--cap-drop=ALL',
            '--security-opt=no-new-privileges','--user=1000:1000','--memory=160m','--cpus=0.5',
            '--pids-limit=32','--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=8m,mode=1777','-w','/tmp',
            IMAGE,'node','--input-type=module','-e',BRIDGE,'preview'],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            creationflags=BACKGROUND_FLAGS)
        try:
            if self.exchange(files,25)!=b'ready\n':
                raise ValueError()
            status,_,body=self.request(dict(method='GET',path='/',body='',key=''))
            if status!=200 or not base64.b64decode(body,validate=True):
                raise ValueError()
            self.http=ThreadingHTTPServer(('127.0.0.1',0),Page)
            self.http.app=self
            threading.Thread(target=self.http.serve_forever,daemon=True).start()
            threading.Thread(target=self.expire,daemon=True).start()
        except Exception:
            self.close()
            raise

    def exchange(self,msg,limit):
        timer=threading.Timer(limit,self.proc.kill)
        timer.daemon=True
        timer.start()
        try:
            self.proc.stdin.write(json.dumps(msg).encode()+b'\n')
            self.proc.stdin.flush()
            return self.proc.stdout.readline(1024*1024)
        finally:
            timer.cancel()

    def request(self,msg):
        with self.lock:
            self.used=time.monotonic()
            return json.loads(self.exchange(msg,8))

    def expire(self):
        while self.proc.poll() is None and time.monotonic()-self.used<3600:
            time.sleep(15)
        self.close()

    def close(self):
        if self.http:
            self.http.shutdown()
            self.http.server_close()
        with self.lock:
            if self.proc.poll() is None:
                try:
                    self.proc.stdin.close()
                    self.proc.wait(3)
                except (OSError,subprocess.TimeoutExpired):
                    self.proc.kill()
                    self.proc.wait(3)


def committed_files(worker,head):
    import desk_stage_notes as stage
    if stage.PLAN and head==stage.START:
        repo=stage.FEATURE_HOME/'notes'
        # The approved clean starter embeds its page. Read Git objects, never working changes.
        files={}
        for name in ('server.mjs','notes.html'):
            def git(*args):
                return subprocess.check_output(['git','--no-replace-objects',*args],cwd=repo,
                    creationflags=BACKGROUND_FLAGS,timeout=5,stderr=subprocess.DEVNULL)
            row=git('ls-tree',head,'--',name)
            if not row and name=='notes.html':
                continue
            if not row.startswith(b'100644 blob '):
                raise ValueError()
            files[name]=base64.b64encode(git('cat-file','blob',head+':'+name)).decode()
        return check_files(dict(head=head,files=files),head)
    return check_files(worker.remote('preview',head=head),head)


class DraftPreview:
    def __init__(self):
        self.lock=threading.Lock()
        self.current=None

    def start(self,worker,head):
        if not re.fullmatch('[a-f0-9]{40}',head):
            raise ValueError()
        if not self.lock.acquire(False):
            return dict(state='occupied')
        try:
            app=self.current
            if not app or app.proc.poll() is not None or (app.host,app.head)!=(worker.host,head):
                files=committed_files(worker,head)
                try:
                    session=Session(worker.host,head,files)
                except Exception:
                    return dict(state='container')
                self.current=session
                if app:
                    app.close()
                app=session
            app.used=time.monotonic()
            return dict(state='draft',head=head,host=worker.host,port=app.http.server_port,hasPage=app.has_page)
        finally:
            self.lock.release()
