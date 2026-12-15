"""Exercise the stable-action-target rule across input methods and asynchronous transitions."""
import json
import subprocess
import sys
from contextlib import ExitStack
from threading import Thread

from service import server


BROWSER = r"""
const {chromium} = require("playwright");
const assert = require("node:assert/strict");
const origins = JSON.parse(process.argv[2]);
async function probe(browser, width, transition) {
  const p = await browser.newPage({viewport: {width, height:width===390 ? 844 : 900}});
  p.setDefaultTimeout(6500);
  const errors = [], posts = [];
  const key = transition+"-"+width+"-";
  const button = name => p.getByRole("button",{name,exact:true});
  const retry = n => p.getByRole("button",{name:new RegExp("retry.*"+key+n+"\\b","i")});
  const settle = () => p.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
  let rejectWrites=true, readMode="ok", release, started;
  const pending = new Promise(done=>started=done);
  const gate = new Promise(done=>release=done);
  p.on("pageerror",e=>errors.push(e.message));
  await p.route("**/imports",async r=>{
    if(r.request().method()==="POST"){
      posts.push(r.request().postDataJSON().id);
      if(rejectWrites) return r.fulfill({status:503});
    } else {
      if(readMode==="hold"){started(); await gate;}
      if(readMode==="fail")return r.fulfill({status:503});
    }
    return r.continue();
  });
  async function check(id,slow=false) {
    await p.getByLabel("Timesheet CSV").setInputFiles({
      name:slow?"slow.csv":"row.csv",mimeType:"text/csv",buffer:Buffer.from(id+",7.5\n")
    });
    await button("Check").click();
    if(!slow) await button("Save").waitFor();
  }
  async function aim(n, fraction) {
    const control=retry(n);
    await control.scrollIntoViewIfNeeded();
    await settle();
    const box=await control.boundingBox();
    const point=[box.x+box.width/2,box.y+box.height*fraction];
    await p.mouse.move(...point);
    assert(await control.evaluate((el,[x,y])=>el.contains(document.elementFromPoint(x,y)),point),
           "retry target not hit before transition");
    return point;
  }
  try {
    await p.goto(origins[width],{waitUntil:"networkidle"});
    const count=transition==="preview" ? 6 : transition==="recovery" ? 9 : 2;
    for(let n=1;n<=count;n++){
      await check(key+n);
      await button("Save").click();
      await p.getByRole("button",{name:/^Retry save/i}).nth(n-1).waitFor();
    }
    assert.deepEqual(posts,Array.from({length:count},(_,i)=>key+(i+1)));
    rejectWrites=false;
    let target, point;
    if(transition==="preview"){
      await p.evaluate(()=>{
        for (const name of ["arrayBuffer","text"]) {
          const original=Blob.prototype[name];
          Blob.prototype[name]=function(){
            if(this.name!=="slow.csv")return original.call(this);
            return new Promise(done=>{window.finishRead=()=>original.call(this).then(done)});
          };
        }
      });
      await check("LONG-"+"A".repeat(225),true);
      await p.waitForFunction(()=>!!window.finishRead);
      await p.evaluate(()=>scrollTo(0,0));
      target=4;point=await aim(target,width===390 ? .5 : .8);
      await p.evaluate(()=>window.finishRead());
      await button("Save").waitFor();
    } else {
      await check(key+"new");
      if(transition==="keyboard"){
        await retry(2).focus();
        await p.keyboard.press("Enter");
        await retry(2).waitFor({state:"hidden"});
        await p.waitForFunction(()=>/\b1\b/.test(document.querySelector("#count")?.textContent || ""));
        await settle();
        await p.keyboard.press("Enter");
        await p.waitForTimeout(500);
        return {pass:posts.length===count+1 && posts[count]===key+2 && !errors.length,
                actual:posts.slice(count),errors};
      }
      readMode=transition==="recovery"?"fail":"hold";
      await button("Save").click();
      if(transition==="recovery"){
        await button("Retry count").waitFor();
        readMode="hold";
        await button("Retry count").click();
      }
      await Promise.race([pending,p.waitForTimeout(3500).then(()=>{throw Error("missing count GET")})]);
      if(transition==="failure"){
        target=1;
        await retry(target).focus();
        point=await aim(target,.75);
      }else{
        await p.evaluate(()=>scrollTo(0,document.documentElement.scrollHeight));
        target=8;point=await aim(target,.65);
      }
      readMode=transition==="recovery"?"ok":"fail";
      release();
      await button("Retry count").waitFor({state:readMode==="ok"?"hidden":"visible"});
      assert.equal(posts.pop(),key+"new");
    }
    await settle();
    await p.waitForTimeout(180);
    await p.mouse.click(...point);
    await p.waitForTimeout(500);
    const actual=posts.slice(count);
    // The original target may move away. In that case, no write is also safe.
    return {pass:!errors.length && (actual.length===0 ||
        (actual.length===1 && actual[0]===key+target)),expected:key+target,actual,errors};
  } finally {release();await p.close()}
}
(async()=>{
  const browser=await chromium.launch();
  const results={};
  try{
    await Promise.all([390,1440].map(async width=>{
      for(const flow of ["keyboard","failure","recovery","preview"]){
        results[width+"-"+flow]=await probe(browser,width,flow);
      }
    }));
    console.log(JSON.stringify(results));
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
"""


def main():
    with ExitStack() as stack:
        origins = {}
        for width in (390, 1440):
            app = stack.enter_context(server())
            Thread(target=app.serve_forever, args=(.05,), daemon=True).start()
            stack.callback(app.shutdown)
            origins[width] = f"http://127.0.0.1:{app.server_port}"
        result = subprocess.check_output(["node", "-", json.dumps(origins)], input=BROWSER.encode(), timeout=110)
    rows = json.loads(result)
    print(json.dumps(rows))
    if len(rows) != 8 or any(row["errors"] for row in rows.values()):
        return 1
    return 0 if all(row["pass"] for row in rows.values()) else 42


if __name__ == "__main__":
    sys.exit(main())
