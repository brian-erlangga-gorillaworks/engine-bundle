"""Verification dependencies for the isolated Notes runtime, also sent as source over Arc."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

# The Notes contract and the engine UI verifier are separate consumers of NODE_PATH.
# Nothing supplied by a ticket, model, product manifest or stderr selects a package.
RUNTIME_PINS = {
    'axe-core': ('4.10.3', 'sha512-Xm7bpRXnDSX2YE2YFfBk2FnF0ep6tmG7xPh8iHee8MIcrgq762Nkce856dYtJYLkuIoYZvGfTs/PbZhideTcEg=='),
    'playwright-core': ('1.57.0', 'sha512-agTcKlMw/mjBWOnD6kFZttAAGHgi/Nw0CZ2o6JqWSbMlI219lAFLZZCyqByTsvVAJq5XA5H8cA6PrvBRpBWEuQ=='),
    'playwright': ('1.57.0', 'sha512-ilYQj1s8sr2ppEJ2YVadYBN0Mb3mdo9J0wQ+UuDhzYqURwSoW4n1Xs5vs7ORwgDGmyEh33tRMeS8KhdkMoLXQw==')
}
RUNTIME_ERRORS = {'axe-core','playwright','playwright-core','node','chromium','ui-verifier',
                  'driver','sandbox','install','version','unsafe-runtime','runtime-timeout','contract'}


def runtime_missing(modules):
    if not modules.is_dir() or modules.resolve()!=modules:
        raise ValueError('unsafe-runtime')
    missing=[]
    for name,(version,_) in RUNTIME_PINS.items():
        package=modules/name
        if package.is_symlink():
            raise ValueError('unsafe-runtime')
        if not package.exists():
            missing.append(name)
            continue
        manifest=package/'package.json'
        if not manifest.is_file() or manifest.is_symlink():
            raise ValueError('version')
        data=json.loads(manifest.read_text())
        if data.get('name')!=name or data.get('version')!=version:
            raise ValueError('version')
    return missing


def install_missing(modules,missing):
    """Download only exact integrity-pinned tarballs. Leave all existing packages in place."""
    if not missing or missing!=runtime_missing(modules):
        raise ValueError('unsafe-runtime')
    deps={name:RUNTIME_PINS[name][0] for name in missing}
    packages={'':{'dependencies':deps}}
    for name,version in deps.items():
        packages['node_modules/'+name]=dict(version=version,integrity=RUNTIME_PINS[name][1],
            resolved=f'https://registry.npmjs.org/{name}/-/{name}-{version}.tgz')
    with tempfile.TemporaryDirectory(dir=modules.parent) as scratch:
        folder=Path(scratch)
        (folder/'package.json').write_text(json.dumps(dict(private=True,dependencies=deps)))
        (folder/'package-lock.json').write_text(json.dumps(dict(lockfileVersion=3,packages=packages)))
        subprocess.run(['npm','ci','--ignore-scripts','--no-audit','--no-fund','--no-progress',
                        '--registry=https://registry.npmjs.org/','--fetch-retries=0','--fetch-timeout=18000'],
                       env=dict(HOME=scratch,PATH='/usr/bin:/bin',LANG='C.UTF-8'),cwd=folder,
                       check=True,stdin=subprocess.DEVNULL,capture_output=True,timeout=32)
        for name in missing:
            source=folder/'node_modules'/name
            target=modules/name
            manifest=json.loads((source/'package.json').read_text())
            if (source.resolve()!=source or manifest['name']!=name or manifest['version']!=deps[name]
                    or target.exists() or target.is_symlink() or modules.resolve()!=modules):
                raise ValueError('unsafe-runtime')
            source.rename(target)


# Run the real verifier on a tiny local page. A green result here is tool readiness only.
RUNTIME_SMOKE = r"""
const fs=require('node:fs'), path=require('node:path'), http=require('node:http');
const {execFile}=require('node:child_process');
function fail(name){console.log(name);process.exit(1)}
if(Number(process.versions.node.split('.')[0])<22)fail('node');
const [tool,driver,contract]=process.argv.slice(1);
for(const f of [tool,driver,contract])if(!fs.existsSync(f))fail('driver');
for(const [name,entry] of [['playwright','playwright'],['playwright-core','playwright-core'],['axe-core','axe-core/axe.min.js']]){
  try{
    const base=path.join(process.env.NODE_PATH,name);
    const file=fs.realpathSync(require.resolve(entry));
    if(!file.startsWith(base+path.sep))fail('unsafe-runtime');
    if(name==='axe-core')fs.readFileSync(file);else require(entry);
  }catch{fail(name)}
}
const server=http.createServer((req,res)=>{
 res.writeHead(200,{'Content-Type':'text/html; charset=utf-8'});
 res.end('<!doctype html><html lang="en"><title>Desk check</title><main><h1>Notes</h1><button>Save note</button></main></html>');
});
server.on('error',()=>fail('sandbox'));
server.listen(0,'127.0.0.1',()=>{
 const url='http://127.0.0.1:'+server.address().port;
 execFile(process.execPath,[tool,url,'--widths','390,1440'],{timeout:24000},(err,out)=>{
  server.close();
  if(err)fail(/browser will not start|browser did not start/i.test(out)?'chromium':'ui-verifier');
  try{
    const result=JSON.parse(out.trim().split('\n').pop());
    if(!result.ok||result.targets!==1||String(result.widths)!=='390,1440')fail('ui-verifier');
    console.log('passed');
  }catch{fail('ui-verifier')}
 });
});
"""


def verification_inputs(runner,cfg):
    """A pinned repair starts before its new regression checks exist. QA always uses proof.plan."""
    root=Path(cfg['repo'])
    hold=Path(cfg['state_dir'])/'sweep-hold.json'
    if hold.is_file() and not hold.is_symlink():
        saved=json.loads(hold.read_text())
        branch,head=runner.ship.feature(cfg)
        if saved.get('head')==head and runner.findings.instruction(saved,str(root),branch,head):
            return runner.proof.recovery_inputs(str(root))[0]
    jobs=runner.proof.plan(str(root))[0]
    return [row for row in jobs if not row[0].startswith('prevent.')]


def matches_jobs(jobs):
    pinned=globals().get('PLAN')
    labels=[x[0] for x in jobs if not x[0].startswith('prevent.')]
    return labels==pinned['jobs'] if pinned else len(labels)==7


def runtime_smoke(runner,cfg):
    root=Path(cfg['repo'])
    engine=Path(cfg['engine'])
    jobs=verification_inputs(runner,cfg)
    if not matches_jobs(jobs) or any(argv[0]!='node' for _,argv,_ in jobs):
        return 'contract'
    driver=root/'verify/search.cjs'
    contract=engine/'evals/checks/notes_search.mjs'
    tool=engine/'templates/engine/verify/ui-check.mjs'
    for label,argv,expected in jobs:
        if label=='checks.7' and globals().get('PLAN',{} ) and PLAN.get('starter')=='1925cc09885977918526b9e5ac8c9057cc1b0279':
            import hashlib
            helper=root/'verify/require-client.cjs'
            if (argv!=['node','verify/require-client.cjs'] or expected!=0 or helper.resolve()!=helper
                    or not helper.is_file() or hashlib.sha256(helper.read_bytes()).hexdigest()!='f7bac76e5eebd9b1ce2336d19298788370d1d5baec9a7d3e131ce4ad0dd44bde'):
                return 'contract'
            continue
        if argv[1]=='--test':
            continue
        if (root/argv[1]).resolve() not in (driver,contract):
            return 'contract'
    try:
        probe=subprocess.run([*runner.codex.verification_prefix(cfg),'node','-e',RUNTIME_SMOKE,
                              str(tool),str(driver),str(contract)],cwd=root,env=runner.proof.environment(),
                             timeout=30,stdin=subprocess.DEVNULL,capture_output=True,text=True)
    except subprocess.TimeoutExpired:
        return 'runtime-timeout'
    code=probe.stdout.strip()
    if probe.returncode==0 and code=='passed':
        return code
    return code if code in RUNTIME_ERRORS else 'sandbox'


def check_runtime(runner,cfg,modules,*,repair=False):
    """At most one installation batch and one retry. Never run a model or modify the product."""
    result=dict(ok=False,attempts=1,repaired=[],checked=int(time.time()),code='sandbox')
    try:
        missing=runtime_missing(modules)
        if missing:
            result.update(code=missing[0],missing=missing)
            if not repair:
                return result
            try:
                install_missing(modules,missing)
            except (OSError,ValueError,KeyError,subprocess.SubprocessError):
                result['code']='install'
                return result
            result.update(attempts=2,repaired=missing)
            remaining=runtime_missing(modules)
            if remaining:
                result['code']=remaining[0]
                return result
        code=runtime_smoke(runner,cfg)
        result.update(code=code,ok=code=='passed')
    except ValueError as exc:
        result['code']=str(exc) if str(exc) in RUNTIME_ERRORS else 'version'
    except (KeyError,IndexError,TypeError,OSError,subprocess.SubprocessError):
        result['code']='sandbox'
    return result
