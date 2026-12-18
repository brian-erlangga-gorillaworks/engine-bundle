"""North Star PDF worker qualification. No product grant or tracker authority."""
from pathlib import Path
import base64,datetime,hashlib,json,os,secrets,sqlite3,tempfile,time
from contextlib import closing
import desk_dispatch
import desk_stage_notes

DATA=Path.home()/".gwstack-runner"
ROOT=DATA/"evaluations/pdf-four"
DB=DATA/"desk/pilot.db"
WORK=ROOT/"claude-adapter"
PACKAGE=ROOT/"claude-package"
HOST="minisforum4"
PROJECT="61338758-fba1-4b8b-a7a1-ccdb324de6a1"
HEAD="5987220a522817076de498e9dfe3d5de1b284d1e"
ENGINE="405a18bf3ea4a12ab64fbe6c3eae89ff5e312c52a99ea616fd6dad0d12d3881c"
RELEASE="b716a1bad8b7ef8582f365af71eb3246f391e2477d9d9f743b3114a51b02a20b"
INSTALL="dd9a6c2c15f105cc02a86f7b071f03fb524c7253b190f6120d44e47979396859"
BINARY="f3d68863b118006062bf3862feee64d9c36468dd3627e35ea13f9f7b62168786"
SCRIPT="13e7ca25932db8ab40822b7ca6abc7a7ba4103c00a8de6c389d006db29ffb07d"
TARGET=dict(model="claude-opus-5-5",effort="high")
EXPECTED=dict(host=HOST,scope="project/"+PROJECT,profile=2,slot="primary",paused=True,**TARGET)

def need(cond):
    if not cond:raise ValueError("Recheck Claude assignment or qualified inputs.")

def assignment():
    with closing(sqlite3.connect(DB.as_uri()+"?mode=ro",uri=True)) as db:
        rev,data=db.execute("select rev,data from config where id=1").fetchone()
        need([m for m in json.loads(data) if m["host"]==HOST]==[EXPECTED])
        need(not db.execute("select 1 from manual where host=? and until>?",(HOST,time.time())).fetchone())
        return rev

def pinned(path,pin):
    data=path.read_bytes()
    need(hashlib.sha256(data).hexdigest()==pin)
    return data

def script(op,nonce):
    if op=="test-claude":
        data=base64.b64encode(pinned(WORK/"claude-worker.zip",BINARY))
        return (f"PACKET={data!r}\nNONCE={nonce!r};ZIP={BINARY!r};ENGINE={ENGINE!r};OP='test'\n"
                +pinned(WORK/"verify_route.py",SCRIPT).decode())
    need(op in ("install","check-claude","baseline"))
    pkg=PACKAGE/RELEASE
    doc=json.loads(pinned(pkg/"release.json",RELEASE))
    need(doc["head"]==HEAD and doc["engine"]==ENGINE and doc["provider"]=="claude" and not doc["rehearsal"])
    payload={name:base64.b64encode(pinned(pkg/name,pin)).decode() for name,pin in {**doc["files"],"release.json":RELEASE}.items()}
    installer=pinned(PACKAGE/"worker_install.py",INSTALL).decode()
    endpoint=pinned(ROOT.parent/"full-pdf-qualification/operator-v9/runner/desk_project_remote.py",
      "d78be0e62f2864d88bd42b2fced63e5707f8195f465355af351bb85336b289eb").decode()
    receiver=pinned(WORK/"receive_worker.py","c75fa1f2a7a12607dd7bc80a30a3524535e20f72ef83834add60eac04d817aad").decode()
    options=dict(payload=payload,installer_pin=INSTALL,release=RELEASE,checks="test" if op=="baseline" else "install",
                 feature=HEAD,nonce=nonce)
    return ("".join(f"{k}={v!r}\n" for k,v in options.items())+installer+"\n"+
            endpoint[endpoint.index("def require("):endpoint.index("def inspect(")]+
            "\nidentity=json.loads((Path.home()/'.gwstack-runner/subscriptions/claude.json').read_bytes())['identity']\n"+
            receiver)

def proof(op,reply):
    if op=="test-claude":
        need(reply["state"]=="passed" and all(reply[k] is True for k in ("sandbox","negative","login","checks"))
             and reply["verdict"]=="clean")
        turns=[reply[k]["turns"] for k in ("ship","review")]
        need(all(type(i) is int and i>0 for i in turns))
        return dict(phase="sample",builder=turns[0],reviewer=turns[1])
    need(reply["state"]=="paused" and reply["host"]==HOST and reply["feature"]==HEAD and reply["controls"] is True
         and reply["sessions"]==0 and reply["dispatch"] is False and reply["engine"]==ENGINE)
    spec=reply["execution"]
    need(spec["provider"]=="claude" and spec["project"]==PROJECT and spec["slot"]=="primary"
         and spec["host"]==HOST and spec["engine"]==ENGINE and spec["repository"]=="Gorilla-Works/FBO"
         and spec["targets"]=={p:TARGET for p in ("ship","review","sweep")}
         and spec["profile"]=="dc0cdc7e31ee1de1a5d8ea09a3ac9438416111bd80e4c3df386941ec4d2666bd")
    need(set(reply["selected"])=={"N0","MAR1104","M006","M015","M045"})
    return dict(phase="package",tickets=5,revision=HEAD[:8])

def execute(op):
    rev=assignment()
    nonce=secrets.token_hex(16)
    job=desk_dispatch.Work("claude-check-"+nonce,"Gorilla-Works/FBO",HEAD,("test-runtime",))
    claims=desk_dispatch.Claims(DB)
    src=script(op,nonce)
    compile(src,"qualification","exec")
    token=claims.acquire(HOST,job,{job},set())
    if not token:return dict(state="busy")
    uncertain=False
    try:
        need(assignment()==rev)
        uncertain=True
        reply=json.loads(desk_stage_notes.arc(src,timeout=1200 if op=="baseline" else 410,file_stdio=True,host=HOST))
        need(reply["nonce"]==nonce)
        uncertain=False
        need(assignment()==rev)
        if reply.get("error") or reply.get("state")=="held":
            if __name__=="__main__":print({k:reply.get(k) for k in ("error","lines","detail","where","reason")})
            return dict(state="held")
        result=proof(op,reply)
        path=WORK/("receipt-"+nonce+".json")
        stamp=datetime.datetime.now(datetime.timezone.utc).isoformat()
        with path.open("x") as f:json.dump(dict(op=op,observed=stamp,fleet=rev,engine=ENGINE,reply=reply),f)
        return dict(result,state="passed",checked=stamp)
    finally:
        if not uncertain:need(claims.release(job.key,token))

if __name__=="__main__":
    import sys
    print(execute(sys.argv[1]))

def latest():
    """Previous observations only. Never offer an approval or grant from a receipt."""
    out={}
    try:
        rev=assignment()
        for path in sorted(WORK.glob("receipt-*.json"),key=lambda x:x.stat().st_mtime,reverse=True)[:30]:
            record=json.loads(path.read_bytes())
            when=datetime.datetime.fromisoformat(record["observed"]).timestamp()
            if record["fleet"]!=rev or record["engine"]!=ENGINE or not 0<=time.time()-when<3600:
                continue
            op=record["op"]
            key="sample" if op=="test-claude" else "claude"
            if key in out:continue
            ev=proof(op,record["reply"])
            out[key]=dict(ev,state="passed",checked=record["observed"])
    except Exception:return {}
    return out
