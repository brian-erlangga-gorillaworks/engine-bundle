// End-to-end sweep of project control against the sandbox (scripts/desk_sandbox.py). Never the live port.
//   python -B scripts/desk_sandbox.py --port 8798 &
//   node scripts/tests/desk-control.e2e.cjs http://127.0.0.1:8798 <screenshot folder>
const assert=require('assert');
const fs=require('fs');
const path=require('path');
const {chromium}=require('playwright');
const base=process.argv[2]||'http://127.0.0.1:8798';
const shots=process.argv[3]||path.join(require('os').tmpdir(),'north-star-control');
if(/:(8794|8797)\b/.test(base))throw Error('Refusing to drive the live North Star port.');
fs.mkdirSync(shots,{recursive:true});

async function open(page){
 await page.goto(base+'/');
 await page.getByRole('button',{name:'Add project'}).click();
 await page.getByRole('button',{name:/Sandbox Alpha/}).first().click();
 await page.keyboard.press('Escape');
 await page.getByRole('button',{name:'Build & tests'}).click();
 await page.locator('#projectControl h2').first().waitFor();
}
const shot=(page,name)=>page.screenshot({path:path.join(shots,name+'.png'),fullPage:true});
const box=page=>page.locator('#projectControl');

(async()=>{
 const browser=await chromium.launch();
 const errors=[];
 for(const [label,viewport] of [['1440',{width:1440,height:1000}],['390',{width:390,height:844}]]){
  // Projects are picked from the desktop sidebar; phones get the same view after a resize.
  const page=await browser.newPage({viewport:{width:1440,height:1000}});
  page.on('pageerror',e=>errors.push(label+': '+e.message));
  page.on('console',m=>{if(m.type()==='error')errors.push(label+': '+m.text())});
  await open(page);
  await page.setViewportSize(viewport);
  await page.waitForFunction(()=>document.querySelector('#projectControl')?.textContent.includes('Machine readiness'));
  await page.waitForFunction(()=>!document.querySelector('#projectControl')?.textContent.includes('Checking minisforum1…'));
  const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-document.documentElement.clientWidth);
  assert.ok(overflow<=1,label+': page scrolls sideways by '+overflow+'px');
  await shot(page,'01-blocked-'+label);
  if(label==='390'){await page.close();continue}

  // Start stays disabled while a required check fails, and says why.
  const start=box(page).getByRole('button',{name:'Start'});
  assert.ok(await start.isDisabled(),'Start must be disabled while GitHub is signed out');
  assert.match(await box(page).locator('#ctlBlocked').textContent(),/Clear the blocker/);

  // Device-code sign-in from the blocker list.
  await box(page).locator('.ctlList').first().getByRole('button',{name:'Sign in'}).click();
  await page.getByText('ABCD-1234').waitFor();
  await shot(page,'02-device-code');
  await page.getByText('Signed in on minisforum1').waitFor({timeout:20000});
  await page.getByRole('button',{name:'Close'}).last().click();
  await page.waitForFunction(()=>!document.querySelector('#projectControl')?.textContent.includes('GitHub CLI signed in: Sign in'),null,{timeout:20000});

  // Clear the review hold.
  page.once('dialog',d=>d.accept());
  await box(page).getByRole('button',{name:'Mark reviewed'}).click();
  await page.waitForFunction(()=>!document.querySelector('#projectControl')?.textContent.includes('waiting for owner review'),null,{timeout:20000});

  // Answer a parked plan ticket and a Linear needs-owner ticket.
  await page.fill('#ans-M0-03','Round half hours up.');
  await box(page).locator('[data-ticket="M0-03"] button').click();
  await page.waitForFunction(()=>document.querySelector('#ctlFeedback')?.textContent.includes('Written to the plan'),null,{timeout:20000});
  await page.fill('#ans-SBX-7','Use quarter-hour rounding.');
  await box(page).locator('[data-ticket="SBX-7"] button').click();
  await page.waitForFunction(()=>document.querySelector('#ctlFeedback')?.textContent.includes('Comment added in Linear'),null,{timeout:20000});
  await shot(page,'03-cleared');

  // Start, watch it run, change concurrency, pause.
  await page.waitForFunction(()=>{const b=[...document.querySelectorAll('#projectControl [data-ctl="start"]')][0];return b&&!b.disabled},null,{timeout:20000});
  await box(page).locator('.ctlTop [data-ctl="start"]').click();
  await page.getByRole('button',{name:'Start',exact:true}).last().click();
  await page.waitForFunction(()=>document.querySelector('#projectControl h2')?.textContent==='Running',null,{timeout:30000});
  await page.waitForFunction(()=>document.querySelector('.ctlAgents tbody tr'),null,{timeout:30000});
  await page.locator('#ctlConcurrency').fill('2');
  await box(page).getByRole('button',{name:'Apply'}).click();
  await page.waitForFunction(()=>document.querySelector('#ctlFeedback')?.textContent.includes('Set to 2'),null,{timeout:20000});
  await page.waitForFunction(()=>Number(document.querySelector('.ctlFacts div:nth-child(4) strong')?.textContent)>0,null,{timeout:40000});
  await shot(page,'04-running');
  await box(page).getByRole('button',{name:'Pause after current step'}).click();
  await page.waitForFunction(()=>['Paused','Ready to start'].includes(document.querySelector('#projectControl h2')?.textContent),null,{timeout:40000});
  await shot(page,'05-paused');

  // An unconfigured project offers setup, and saving it validates the folder.
  await page.getByRole('button',{name:'Add project'}).click();
  await page.getByRole('button',{name:/Sandbox Beta/}).first().click();
  await page.keyboard.press('Escape');
  await page.locator('#projectControl').getByText('Set up this project').waitFor({timeout:20000});
  await box(page).getByRole('button',{name:'Set up project'}).click();
  await page.fill('#cfgHome','not-a-home');
  await page.fill('#cfgBrief','Build Beta.');
  await page.click('#cfgSave');
  assert.match(await page.textContent('#cfgStatus'),/folder under ~\//);
  await page.fill('#cfgHome','~/beta-run');
  await page.selectOption('#cfgHost','minisforum3');
  await page.click('#cfgSave');
  await page.waitForFunction(()=>document.querySelector('#projectControl h2')?.textContent==='Machine unreachable',null,{timeout:30000});
  await shot(page,'06-unreachable');
  await page.close();
 }
 await browser.close();
 assert.deepStrictEqual(errors,[],'Browser errors:\n'+errors.join('\n'));
 console.log('Project control sweep passed. Screenshots in '+shots);
})().catch(e=>{console.error(e);process.exit(1)});
