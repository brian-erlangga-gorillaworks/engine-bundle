"""Authenticated operator preparation for registered projects. Never start a job from a read."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys
import threading
import time
import uuid

ROOT = Path.home()/'.gwstack-runner'/'desk'/'full-preparation'


def fingerprint(root):
    files = {path.relative_to(root).as_posix():hashlib.sha256(path.read_bytes()).hexdigest()
             for path in root.rglob('*') if path.is_file()}
    return hashlib.sha256(json.dumps(files,sort_keys=True).encode()).hexdigest()


def load(root, key):
    if str(uuid.UUID(key)) != key:
        raise ValueError()
    directory = root/key
    record = json.loads((directory/'registration.json').read_bytes())
    profile = directory/'profile.json'
    engine = directory/'engine'
    if (hashlib.sha256(profile.read_bytes()).hexdigest()!=record['profile']
            or json.loads(profile.read_bytes())['project']!=key
            or fingerprint(engine)!=record['engine']):
        raise ValueError()
    return engine,profile,record


def execute(root,key):
    engine,profile,record=load(root,key)
    result=subprocess.run([sys.executable,'-I','-B',str(engine/'runner'/'gwstack_prepare.py'),str(profile)],
            cwd=engine, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            check=True, timeout=360, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    report=json.loads(result.stdout)
    if (report['project']!=key or report['dispatch'] is not False
            or report['planning']['open_count']!=len(report['items']) or load(root,key)[2]!=record):
        raise ValueError()
    return report


class Preparation:
    def __init__(self,root=ROOT):
        self.root=root
        self.lock=threading.Lock()
        self.tasks={}
        self.cooldown={}

    def registered(self,key):
        return str(uuid.UUID(key))==key and (self.root/key/'registration.json').is_file()

    def view(self,key):
        with self.lock:
            return dict(registered=True, **self.tasks.get(key,{}))

    def report(self,key,view):
        if view.get('project')!=key:
            raise ValueError()
        state=view.get('state')
        active=state in ('running','checking','uncertain','returned','preparing')
        return dict(project=key,machines=view.get('machines',[]),checks=[],tickets=[],
                    state=state if active else 'held',fullRunRequired=True,deliveryReady=False,
                    qa_ready=False,repairs=self.view(key),reason=view.get('reason') if active else
                    'Delivery has not passed the full operator preflight.')

    def start(self,key,packet):
        if not self.registered(key) or packet!={'op':'prepare','project':key}:
            raise ValueError()
        with self.lock:
            if not self.tasks.get(key,{}).get('busy') and time.monotonic()>=self.cooldown.get(key,0):
                self.tasks[key]=dict(busy=True)
                self.cooldown[key]=time.monotonic()+15
                threading.Thread(target=self.run,args=(key,),daemon=True).start()
        return self.view(key)

    def run(self,key):
        try:
            result=execute(self.root,key)
            status=dict(report=result)
        except subprocess.TimeoutExpired:
            status=dict(error='timeout')
        except Exception:
            status=dict(error='recheck')
        status.update(busy=False,checked=datetime.now(timezone.utc).isoformat())
        with self.lock:
            self.tasks[key]=status
