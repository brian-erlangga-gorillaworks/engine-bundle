"""Pinned browser-only PDF verifier. No application credentials, delivery or live database."""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import types

DATA=Path.home()/'.gwstack-runner/evaluations/pdf-four'
RUNTIME=DATA/'runtime/v4'
HOST_PIN='dc29fdf11b460000cf48096f2c151097dca1fdb03401273cc78b6cb38cbbcc8b'
ENGINE=Path.home()/'.codex/worktrees/notes-parallel/engine-bundle'
SOURCE='a4197f8dc96f2cd1d0b4caff7cf8df28d9eec510'
HEAD='4f2cfde665c2e9f8fb3a441d3fd6fc8675a94074'
REVIEWED_TREE='d57e678f5bf7f22584bcade07ec7a30e061a94d6'
ORIGINAL='14428bd54872a563de589c79b09eb9eef0c2d9cc'
BASE='b57602d5200d44cd9358722bcc0b4426d9a09e7f'
SOURCE_BASE='a90d32475a1bff32da9a3ca091a616ba5cac6fbf'
DRIVER='.engine/verify/pdf_built.py'
GROUPS={'M059':20,'M064':12,'GW2':20,'M401':28}

def need(ok):
    if not ok:
        raise ValueError('Verification input or outcome mismatch')

def emit(**row):
    print(json.dumps(row),flush=True)

def runtime():
    path=RUNTIME/'host_runtime.py'
    source=path.read_bytes()
    need(path.resolve()==path and hashlib.sha256(source).hexdigest()==HOST_PIN)
    mod=types.ModuleType('_pdf_bound_runtime')
    mod.__file__=str(path)
    sys.modules[mod.__name__]=mod
    exec(compile(source,str(path),'exec'),mod.__dict__)
    return mod

def prepare(h,root):
    source=DATA/'lint/FBO'
    reviewed=DATA/'lint/scope'
    app=h.APP
    need(h.git(reviewed,'rev-parse',HEAD+'^{tree}').decode().strip()==REVIEWED_TREE)
    need(h.git(reviewed,'rev-list','--parents','-1',HEAD).decode().strip().split()==[HEAD,BASE])
    need(h.git(reviewed,'rev-parse',ORIGINAL+'^').decode().strip()==SOURCE)
    need(h.git(source,'rev-parse',SOURCE+'^').decode().strip()==SOURCE_BASE)
    for path,pin in ((app,'c9247f88e9882b8931dffda8c146fa91263e0b4e'),(DRIVER,'f58dbe7685d0abf8d586d746c72b2aa6773d7673')):
        for repo,rev in ((source,SOURCE),(reviewed,HEAD)):
            need(h.git(repo,'rev-parse',rev+':'+path).decode().strip()==pin)
    def git(*args):
        return h.git(root,*args)
    git('init','-q','-b','codex/browser-proof')
    (root/'.git/objects/info/alternates').write_text((source/'.git/objects').resolve().as_posix()+'\n',newline='\n')
    (root/'.git/HEAD').write_text(SOURCE+'\n',newline='\n')
    for name,value in [('autocrlf','false'),('longpaths','true'),('sparsecheckout','true'),('sparsecheckoutcone','false')]:
        git('config','core.'+name,value)
    files=[app+'/src/app/pdf-timesheet/',app+'/e2e/pdf/',app+'/e2e/package.json',app+'/e2e/package-lock.json',DRIVER]
    (root/'.git/info/sparse-checkout').write_text(''.join('/'+n+'\n' for n in files))
    git('read-tree','--reset','-u','HEAD')
    need((root/DRIVER).read_bytes()==git('show',SOURCE+':'+DRIVER))

def main():
    need(sys.flags.isolated and sys.dont_write_bytecode and os.name=='nt')
    h=runtime()
    with tempfile.TemporaryDirectory(dir=RUNTIME,prefix='verify-') as scratch:
        root=Path(scratch)
        prepare(h,root)
        with h.hydrate(root,head=SOURCE,engine=ENGINE,tickets=tuple(GROUPS),service=False) as session:
            need(session.app_build_input==h.APP_HASH and session.dist_digest and
                 not any(k.startswith(('GITHUB_','AZURE_','OPENAI_','LINEAR_','CODEX_','FBO_')) for k in session.env))
            emit(step='bundle',digest=session.dist_digest,source=SOURCE)
            # The reviewed driver's browser() runs the same strict assertions against the
            # verified build. It rejects missing, retried, skipped or partial coverage.
            cmd=('import runpy,sys,tempfile;from pathlib import Path;'
                 'd=runpy.run_path(sys.argv[1]);'
                 'd["browser"]([sys.argv[2]],d["APP"]/"dist",tempfile.gettempdir(),dict(d["os"].environ))')
            for key,count in GROUPS.items():
                r=subprocess.run([sys.executable,'-I','-B','-c',cmd,DRIVER,key],cwd=root,
                        env=session.env,capture_output=True,stdin=subprocess.DEVNULL,
                        creationflags=subprocess.CREATE_NO_WINDOW,timeout=360)
                need(r.returncode==0 and r.stdout.decode().strip()==f'{key} {count} passed')
                emit(step=key,passed=count)
    emit(step='integrity',verified=True)

if __name__=='__main__':
    main()

