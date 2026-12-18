"""Observe a pinned PDF browser verification round. No ticket, approval or dispatch capability."""
from contextlib import closing
import json
import secrets
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path
import desk_owner as owner
import desk_pdf_verify as verify

def browser():
    path=Path(__file__).with_name('desk_pdf_verify.py')
    with subprocess.Popen([sys.executable,'-I','-B',str(path)],cwd=path.parent,
          stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,
          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as p:
        for line in p.stdout:
            yield json.loads(line)
        if p.wait()!=0:
            raise owner.Hold('browser')

class Loop:
    def __init__(self,path,get=owner.github,run_browser=browser):
        self.path=Path(path)
        self.get=get
        self.run_browser=run_browser
        self.lock=threading.RLock()
        self.state={}
        self.previous=[]
        if self.path.is_file():
            with closing(sqlite3.connect(self.path)) as db:
                for data,seal in db.execute('SELECT data,seal FROM rounds ORDER BY rowid DESC LIMIT 5'):
                    row=json.loads(data)
                    if owner.digest(row)!=seal or (row.get('head'),row.get('base'))!=(verify.HEAD,verify.BASE):continue
                    if not self.state:self.state=row
                    self.previous.append(self.brief(row))

    @staticmethod
    def brief(state):
        return {k:state[k] for k in ('id','started','finished','status','passed','head')}

    def view(self):
        with self.lock:
            return dict(self.state,history=[x for x in self.previous if self.state.get('id')!=x['id']])

    def start(self):
        with self.lock:
            if self.state.get('status')!='running':
                self.state=dict(status='running',started=owner.stamp(),id=secrets.token_hex(12),
                        head=verify.HEAD,base=verify.BASE,passed=0,events=[],phase='source',dispatch=False)
                threading.Thread(target=self.run,daemon=True).start()
            return self.view()

    def advance(self,phase,**evidence):
        with self.lock:
            row=dict(name=self.state['phase'],when=owner.stamp(),**evidence)
            self.state.update(events=self.state['events']+[row],phase=phase,
                              passed=self.state['passed']+row.get('passed',0))

    def remote(self):
        m=owner.revision(3679,self.get(f'repos/{owner.REPO}/pulls/3679'))
        owner.require((m['base'],m['head'])==(verify.BASE,verify.HEAD),'changed')
        return m

    def run(self):
        try:
            initial=self.remote()
            self.advance('bundle')
            expected=['bundle',*verify.GROUPS,'integrity']
            i=0
            for event in self.run_browser():
                owner.require(i<len(expected) and event.get('step')==expected[i],'browser')
                key=expected[i]
                i+=1
                info={}
                if key=='bundle':
                    owner.require(event['source']==verify.SOURCE and isinstance(event['digest'],str)
                                  and len(event['digest'])==64,'browser')
                    info['bundle']=event['digest']
                elif key=='integrity':
                    owner.require(event.get('verified') is True,'browser')
                    # Do not report integrity until the verifier process has exited successfully.
                    continue
                else:
                    owner.require(event.get('passed')==verify.GROUPS[key],'browser')
                    info['passed']=event['passed']
                self.advance(expected[i],**info)
            owner.require(i==len(expected),'browser')
            self.advance('recheck')
            signals=owner.signals(self.get,initial)
            owner.require(self.remote()==initial,'changed')
            self.advance('complete',checks=signals['checks'],reviews=signals['reviews'])
            status=('unverified' if 'unavailable' in (signals['checks'],signals['reviews']) else
                    'checked' if signals['checks']=='passed' and signals['reviews']=='recorded' else 'held')
        except owner.Hold as e:
            status='stale' if str(e)=='changed' else 'failed'
        except Exception:
            status='unverified' if self.state['phase'] in ('source','recheck') else 'failed'
        with self.lock:
            self.state.update(status=status,finished=owner.stamp())
            try:
                with closing(sqlite3.connect(self.path)) as db,db:
                    db.execute('CREATE TABLE IF NOT EXISTS rounds(data TEXT NOT NULL,seal TEXT UNIQUE NOT NULL)')
                    db.execute('INSERT INTO rounds VALUES (?,?)',(owner.encode(self.state),owner.digest(self.state)))
                self.previous=[self.brief(self.state),*self.previous[:4]]
            except sqlite3.Error:
                self.state['unsaved']=True

