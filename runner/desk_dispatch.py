"""Approved-feature planning and local claims. No Linear writes, models or /ship calls."""
from contextlib import closing
from dataclasses import dataclass, field
import json
from pathlib import PurePosixPath
import sqlite3
import uuid
import time


@dataclass(frozen=True)
class Work:
    key: str
    repo: str
    revision: str
    paths: tuple
    dependencies: tuple = ()
    state: str = field(default='todo', compare=False)
    critical: bool = False


@dataclass(frozen=True)
class Resolution:
    revision: str
    human: bool
    approved: bool
    merged: bool = False


def decide(job, approved, completed, resolution=None, retagged=False):
    """All inputs come from trusted run state. A ticket label alone never grants execution."""
    if job.state in {'done', 'duplicate', 'canceled'}:
        return 'closed'
    if not job.repo or not job.revision or job not in approved or not job.paths:
        return 'hold'
    for path in job.paths:
        if (not path or path.startswith('/') or any(c in path for c in '\\:*?[]')
                or {'','.','..'}.intersection(path.split('/'))):
            return 'hold'
    if any(key not in completed for key in job.dependencies):
        return 'waiting'
    if job.state in {'needs-human','needs-merge'} or (job.critical and job.state=='verified'):
        if not (retagged and resolution and resolution.human is True and
                resolution.revision == job.revision and resolution.approved is True):
            return 'needs-human-review'
        if job.critical or job.state=='needs-merge':
            return 'reconcile-merge' if resolution.merged is True else 'needs-human-review'
        return 'agent-ready'
    return {'todo':'agent-ready', 'repair':'agent-ready', 'building':'building',
            'reviewing':'reviewing', 'verified':'reconcile'}.get(job.state,'hold')


def overlap(paths, other):
    for left in paths:
        for right in other:
            a, b = PurePosixPath(left.casefold()), PurePosixPath(right.casefold())
            if a.is_relative_to(b) or b.is_relative_to(a):
                return True
    return False


class Claims:
    """Single dispatcher database. Unknown or crashed jobs hold until reconciled."""
    def __init__(self, file):
        self.file = file
        with closing(sqlite3.connect(file)) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS claims(
                ticket TEXT PRIMARY KEY, repo TEXT, revision TEXT, paths TEXT,
                machine TEXT UNIQUE, token TEXT UNIQUE, isolated INTEGER)''')

    def acquire(self, machine, job, approved, completed, *, isolated=False,
                resolution=None, retagged=False):
        if not machine or decide(job, approved, completed, resolution, retagged) != 'agent-ready':
            return None
        with closing(sqlite3.connect(self.file)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='manual'").fetchone():
                if db.execute('SELECT 1 FROM manual WHERE host=? AND until>?',(machine,time.time())).fetchone():
                    return None
            for paths, separate, rev in db.execute('SELECT paths,isolated,revision FROM claims WHERE repo=?',(job.repo,)):
                if not (isolated and separate and rev==job.revision) or overlap(job.paths,json.loads(paths)):
                    return None
            token = uuid.uuid4().hex
            added = db.execute('INSERT OR IGNORE INTO claims VALUES(?,?,?,?,?,?,?)',
                               (job.key,job.repo,job.revision,json.dumps(job.paths),machine,token,int(isolated)))
            return token if added.rowcount else None

    def release(self, ticket, token):
        with closing(sqlite3.connect(self.file)) as db, db:
            return bool(db.execute('DELETE FROM claims WHERE ticket=? AND token=?',(ticket,token)).rowcount)


def preview(step):
    # Fixed synthetic milestones. Exercise the same readiness and review decisions as the pilot.
    if step not in range(8):
        raise ValueError()
    spec = [
        ('DEMO-21','Match note titles','api/search.py',(),False),
        ('DEMO-22','Keep the active filter','ui/filters.ts',(),False),
        ('DEMO-23','Restrict results to the workspace','api/access.py',('DEMO-21','DEMO-22'),True),
        ('DEMO-24','Ignore delayed search responses','ui/search.ts',('DEMO-22',),False)]
    states = [
        ['todo','todo','todo'],
        ['building','building','todo'],
        ['reviewing','reviewing','todo'],
        ['done','done','todo','todo'],
        ['done','done','reviewing','building'],
        ['done','done','needs-merge','done'],
        ['done','done','needs-merge','done'],
        ['done','done','done','done']][step]
    jobs = [Work(k, 'notes', 'demo-v1',(p,),deps,state,critical)
            for (k,_,p,deps,critical),state in zip(spec,states)]
    done = {j.key for j in jobs if j.state=='done'}
    proof = Resolution('demo-v1',True,True,True) if step == 6 else None
    return dict(step=step, rows=[dict(id=j.key,title=spec[i][1],
                status=decide(j, set(jobs), done, proof, step==6)) for i,j in enumerate(jobs)])
