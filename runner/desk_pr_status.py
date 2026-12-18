"""Short-lived GitHub status for the two PDF prerequisite PRs. Never grants approval."""
import re
import threading
import time
import desk_owner as owner


def read(get, number):
    data=get(f'repos/{owner.REPO}/pulls/{number}')
    ident,branch,_=owner.REVIEWS[number]
    if not (data['id']==ident and data['number']==number and data['base']['ref']==owner.TARGET
            and data['base']['repo']['id']==owner.REPO_ID and data['base']['repo']['full_name']==owner.REPO):
        raise ValueError()
    if data['state']=='closed' and data['merged'] is True and data['merged_at']:
        sha=data['merge_commit_sha']
        if re.fullmatch('[a-f0-9]{40}',sha):
            return dict(state='merged',sha=sha)
    if data['merged'] is False:
        if data['state']=='closed':
            return dict(state='closed')
        if data['state']=='open' and data['head']['ref']==branch and data['head']['repo']['id']==owner.REPO_ID:
            return dict(state='conflict' if data.get('mergeable') is False else 'open')
    raise ValueError()


class Status:
    def __init__(self,get=owner.github):
        self.lock=threading.RLock()
        self.get=get
        self.state={}
        self.last=None
        self.busy=False

    def view(self,refresh=False):
        with self.lock:
            age=time.monotonic()-self.last if self.last is not None else float('inf')
            if not self.busy and (age>=120 or refresh and age>=3):
                self.busy=True
                threading.Thread(target=self.update,daemon=True).start()
            return dict(busy=self.busy,items=dict(self.state))

    def update(self):
        for number in (3680,3679):
            try:
                item=read(self.get,number)
            except Exception:
                item=dict(state='unknown')
            with self.lock:
                self.state[str(number)]=item
        with self.lock:
            self.last=time.monotonic()
            self.busy=False

