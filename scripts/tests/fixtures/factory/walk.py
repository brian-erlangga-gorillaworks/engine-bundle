"""Collect a repeatable visual baseline for the disposable import trial. No verdict."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from contextlib import ExitStack
from threading import Thread

from PIL import Image, ImageChops, ImageDraw, ImageStat

folder = Path(__file__).resolve().parent
root = folder.parents[2]
sys.path.insert(0, str(root))
from service import server

WALK = r"""
const {chromium}=require("playwright");
const origins=JSON.parse(process.argv[2]);
async function walk(browser,width) {
  const viewport={width,height:width===390?844:900};
  const p=await browser.newPage({viewport,recordVideo:{dir:"evidence",size:viewport}});
  p.setDefaultTimeout(4500);
  const states=[], errors=[], methods=[];
  const button=name=>p.getByRole("button",{name,exact:true});
  p.on("pageerror",e=>errors.push(e.message.slice(0,120)));
  p.on("request",r=>{if(r.url().endsWith("/imports"))methods.push(r.method())});
  await p.addInitScript(()=>{
    window.shifts=[];
    new PerformanceObserver(list=>{
      for(const e of list.getEntries()) if(e.value>.01)
        window.shifts.push({score:+e.value.toFixed(3),ms:Math.round(e.startTime),recent:e.hadRecentInput});
    }).observe({type:"layout-shift",buffered:true});
  });
  async function shot(name) {
    await p.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
    const metrics=await p.evaluate(()=>({
      focus:document.activeElement.id||document.activeElement.tagName,
      shifts:window.shifts.splice(0), overflow:document.documentElement.scrollWidth-innerWidth
    }));
    await p.screenshot({path:"evidence/"+name+"-"+width+".png",fullPage:true});
    states.push({name,...metrics,requests:methods.splice(0)});
  }
  async function select(csv) {
    await p.getByLabel("Timesheet CSV").setInputFiles({
      name:"sample.csv",mimeType:"text/csv",buffer:Buffer.from(csv+"\n")
    });
  }
  async function check(csv) {
    await select(csv);await button("Check").click();
    await button("Save").waitFor();
  }
  async function post(buttonName,status) {
    await Promise.all([p.waitForResponse(r=>r.request().method()==="POST"&&r.status()===status),
      button(buttonName).click()]);
    await p.waitForLoadState("networkidle");
  }
  const video=p.video();
  try{
    await p.goto(origins[width],{waitUntil:"networkidle"});
    await shot("empty");
    await button("Check").click();await shot("no-file");
    await select("bad,0");await button("Check").click();await shot("invalid");
    await select("SHEET-A,7.5");await shot("selected");
    await button("Check").focus();await p.keyboard.press("Enter");await button("Save").waitFor();
    await shot("preview");
    let release;
    const gate=new Promise(done=>release=done);
    await p.route("**/imports",async route=>{await gate;await route.fulfill({status:503})},{times:1});
    const pending=p.waitForRequest(r=>r.method()==="POST");
    const red=p.waitForResponse(r=>r.status()===503);
    await button("Save").click();await pending;
    try {await shot("saving")} finally {release()}
    await red;await button("Retry save").waitFor();await shot("save-failed");
    await post("Retry save",200);await shot("recovered");
    await check('"SHEET,2",1');await shot("quoted");
    let failed=false;
    await p.route("**/imports",async route=>{
      if(!failed&&route.request().method()==="GET") {failed=true;return route.fulfill({status:503})}
      return route.continue();
    });
    await post("Save",200);await button("Retry count").waitFor();await shot("count-failed");
    await button("Retry count").focus();await p.keyboard.press("Enter");
    await p.waitForLoadState("networkidle");await shot("count-recovered");
    await p.reload({waitUntil:"networkidle"});await shot("reloaded");
  }finally{await p.close()}
  await video.saveAs("evidence/journey-"+width+".webm");
  await video.delete();
  return {width,states,errors};
}
(async()=>{
 const browser=await chromium.launch();
 try{console.log(JSON.stringify(await Promise.all([390,1440].map(w=>walk(browser,w)))))}
 finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
"""


def motion(width):
    home = Path(os.getenv("PLAYWRIGHT_BROWSERS_PATH") or Path(os.getenv("LOCALAPPDATA", ".")) / "ms-playwright")
    exe = shutil.which("ffmpeg") or next(home.glob("ffmpeg-*/ffmpeg-win64.exe"), None)
    if not exe:
        raise ValueError("Install FFmpeg or the Playwright video runtime")
    source = f"evidence/journey-{width}.webm"
    frames = []
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        subprocess.run([str(exe), "-loglevel", "error", "-i", source, "-vf", "scale=160:100",
                        "-r", "20", "-threads", "1", str(Path(tmp) / "%05d.png")],
                       check=True, timeout=30)
        for path in sorted(Path(tmp).glob("*.png")):
            with Image.open(path) as image:
                frames.append(image.convert("L"))
    if len(frames) < 3:
        raise ValueError("Incomplete motion evidence")

    def delta(a, b):
        return ImageStat.Stat(ImageChops.difference(a, b)).mean[0]

    jumps = [delta(a, b) for a, b in zip(frames, frames[1:])]
    flashes = [50*i for i in range(1, len(frames)-1) if min(jumps[i-1:i+1]) > 1
               and delta(frames[i-1], frames[i+1]) < .5]
    return dict(frames=len(frames), flash_candidates_ms=flashes, strongest_changes_ms=[
        (i+1)*50 for i in sorted(range(len(jumps)), key=jumps.__getitem__, reverse=True)[:5]])


def run():
    os.chdir(folder)
    Path("evidence").mkdir(exist_ok=True)
    with ExitStack() as stack:
        origins = {}
        for width in (390, 1440):
            app = stack.enter_context(server())
            Thread(target=app.serve_forever, args=(.05,), daemon=True).start()
            stack.callback(app.shutdown)
            origins[width] = f"http://127.0.0.1:{app.server_port}"
        output = subprocess.check_output(["node", "-", json.dumps(origins)], input=WALK.encode(), timeout=80)
    runs = json.loads(output)
    names = [s["name"] for s in runs[0]["states"]]
    if len(names) != 12 or names != [s["name"] for s in runs[1]["states"]]:
        raise ValueError("Missing paired visual evidence")
    for item in runs:
        item["motion"] = motion(item["width"])
    rows = ["| State | 390 | 1440 |", "|---|---|---|"]
    sheet = Image.new("RGB", (1200, 4*220), "#e1e5ec")
    draw = ImageDraw.Draw(sheet)
    for i, name in enumerate(names):
        links = []
        x, y = i % 3 * 400, i // 3 * 220
        draw.text((x+4, y+3), name, fill="black")
        for width, offset, size in [(390, 4, 98), (1440, 108, 286)]:
            path = f"evidence/{name}-{width}.png"
            links.append(f"[{width}]({path})")
            with Image.open(path) as src:
                src.thumbnail((size, 194))
                sheet.paste(src, (x+offset, y+20))
        rows.append(f"| {name} | " + " | ".join(links) + " |")
    sheet.save("contact.png")
    Path("screens.md").write_text("\n".join(rows)+"\n", encoding="utf8")
    Path("observations.json").write_text(json.dumps(runs), encoding="utf8")


if __name__ == "__main__":
    run()
