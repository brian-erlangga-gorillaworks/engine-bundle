// Independent exercise on a disposable copy, never an existing application.
// node test-integrated.cjs <private snapshot containing server.mjs and notes.html>
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const {mkdtempSync, readFileSync, writeFileSync, rmSync} = require('node:fs');
const {tmpdir} = require('node:os');
const {join} = require('node:path');
const {pathToFileURL} = require('node:url');
const {once} = require('node:events');
const {chromium} = require('playwright');

async function scenario(browser, origin, width, mode) {
  const page = await browser.newPage({viewport:{width,height:900}});
  page.setDefaultTimeout(7000);
  const endpoint = origin + '/api/notes';
  const title = 'Identical ' + width + ' ' + mode;
  const keys = [], results = [], errors = [];
  const read = async () => (await fetch(endpoint)).json();
  const post = (value,key) => fetch(endpoint,{method:'POST',body:JSON.stringify({title:value}),
    headers:{'content-type':'application/json','idempotency-key':key}});
  const before = await read();
  let mine, peer;
  try {
    await page.route('**/*',async route => {
      const req = route.request();
      if (new URL(req.url()).origin !== origin) return route.abort();
      if (req.method()!=='POST' || req.url()!==endpoint) return route.continue();
      keys.push(req.headers()['idempotency-key']);
      try {
        // The server commits, then only the response is lost.
        const res = await route.fetch({timeout:5000});
        results.push(res.status());
        if (keys.length===1) {
          mine=await res.json();
          peer=await (await post(title,'peer-'+width+'-'+mode)).json();
          if (mode==='deleted') {
            assert.ok((await fetch(endpoint+'/'+mine.id,{method:'DELETE'})).ok);
          }
          return route.abort('failed');
        }
        return route.fulfill({response:res});
      } catch(e) {
        errors.push(e.message);
        await route.abort();
      }
    });
    const button=name=>page.getByRole('button',{name,exact:true});
    const row=button('Delete '+title);
    await page.goto(origin);
    await button('New note').click();
    const input=page.getByLabel('Title',{exact:true});
    await input.fill(title);
    await button('Add note').click();
    await button('Retry').waitFor();
    assert.deepEqual(errors,[]);
    assert.equal(await input.inputValue(),title);
    const retryResponse=page.waitForResponse(r=>r.url()===endpoint && r.request().method()==='POST');
    await Promise.all([retryResponse,button('Retry').click()]);
    if (mode==='retained') {
      await row.nth(1).waitFor();
    } else {
      await page.getByText(/removed|deleted|no longer|not found|expired|unavailable/i).first().waitFor();
    }
    assert.deepEqual(errors,[]);
    assert.ok(keys[0] && keys[0]===keys[1], 'Retry lost the operation key');
    assert.deepEqual(results,[201,mode==='deleted'?410:201]);
    assert.notEqual(peer.id,mine.id);
    if (mode==='deleted') {
      assert.equal(await page.getByText('Note added.',{exact:true}).count(),0);
    }
    const expected = before.concat(mode==='deleted'?[peer]:[mine,peer]);
    assert.deepEqual(await read(),expected,'Retry changed the wrong identity');
    await page.reload();
    await row.first().waitFor();
    assert.equal(await row.count(),mode==='deleted'?1:2);
    const search=page.getByLabel('Search titles',{exact:true});
    await search.fill(title);
    const count=mode==='deleted'?1:2;
    await page.getByText(count+' of '+expected.length+' notes',{exact:true}).waitFor();
    assert.equal(await row.count(),count);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    assert.deepEqual(await read(),expected,'Reload changed state');
    console.log('PASS',width,mode,'same-key replay, other writer, exact saved IDs, reload and count');
  } finally { await page.close(); }
}

async function main(source) {
  assert.ok(source,'Supply an isolated export path');
  const dir=mkdtempSync(join(tmpdir(),'notes-integrated-'));
  let browser, server;
  try {
    for (const name of ['server.mjs','notes.html']) {
      const bytes=readFileSync(join(source,name));
      console.log(name,createHash('sha256').update(bytes).digest('hex'));
      writeFileSync(join(dir,name),bytes);
    }
    ({server}=await import(pathToFileURL(join(dir,'server.mjs')).href));
    server.listen(0,'127.0.0.1');
    await once(server,'listening');
    const origin='http://127.0.0.1:'+server.address().port;
    const api=origin+'/api/notes';
    const create=title=>fetch(api,{method:'POST',body:JSON.stringify({title}),
      headers:{'content-type':'application/json','idempotency-key':'parallel-create'}});
    const pair=await Promise.all([create('Concurrent'),create('Concurrent')]);
    assert.deepEqual(pair.map(x=>x.status),[201,201]);
    const original=await pair[0].json();
    assert.deepEqual(await pair[1].json(),original);
    assert.equal((await create('Changed')).status,409);
    assert.deepEqual(await (await fetch(api+'?q=concurrent')).json(),[original]);
    console.log('PASS concurrent POST, changed intent and exact identity');
    browser=await chromium.launch({headless:true});
    for(const width of [390,1440]) for(const mode of ['retained','deleted']) {
      await scenario(browser,origin,width,mode);
    }
  } finally {
    if(browser) await browser.close();
    if(server?.listening){server.close(); server.closeAllConnections();}
    rmSync(dir,{recursive:true,force:true});
  }
}
main(process.argv[2]).catch(e=>{console.error(e);process.exitCode=1});
