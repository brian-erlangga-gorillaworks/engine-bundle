// Run only on the allowlisted private copy. No fixture or proof is supplied to builders.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const {join} = require('node:path')
const {tmpdir} = require('node:os')
const {pathToFileURL} = require('node:url')
const {once} = require('node:events')
const {createHash} = require('node:crypto')
const {chromium} = require('playwright')
const sha = b => createHash('sha256').update(b).digest('hex')
const source = process.argv[2]
const files = {
  'server.mjs': 'ba94b13cf9bda8d7d49e99a6e3b216e377988e2a16fa89c48053e533192d9c0a',
  'notes.html': 'ed680a07bfffb5fe584f806108b6e7d339ddecd8438e0b442bd1d7886d5bf331'
}
const text = {}
for (const [file, hash] of Object.entries(files)) {
  const raw = fs.readFileSync(join(source,file))
  assert.equal(sha(raw), hash, 'Unexpected application revision')
  text[file] = raw.toString()
}
const view = (page, name) => page.getByRole('button',{name,exact:true})
async function search(p, q, result) {
  await p.getByLabel('Search titles',{exact:true}).fill(q)
  await p.getByText(result,{exact:true}).waitFor()
}
async function save(p, title) {
  await view(p,'New note').click()
  await p.getByLabel('Title',{exact:true}).fill(title)
  await view(p,'Add note').click()
}
const y = async control => (await control.boundingBox()).y
const sameY = (a,b) => Math.abs(a-b)<1
const literal = locator => locator.evaluate(el => el.innerText)
const initial = ['Dock one', 'Dock  one', 'Yard']
const cases = [
  ['focus','focus','renderNotes(notes, total, q);\n  } catch',
   'renderNotes(notes, total, q); if (document.activeElement===el("show-all")) search.focus();\n  } catch',async p=>{
    await search(p,'Dock','2 of 3 notes')
    let release
    const delay=new Promise(r=>release=r)
    await p.route('**/api/notes?*',async route=>{ await delay; await route.continue() },{times:1})
    try {
      await save(p,'Shed')
      const show=view(p,'Show all')
      await show.focus()
      const before=await y(show)
      release()
      await p.getByText('2 of 4 notes',{exact:true}).waitFor()
      return sameY(before,await y(show)) && await show.evaluate(b=>{
        const r=b.getBoundingClientRect()
        return document.activeElement===b && b.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))
      })
    } finally {release()}
  }],
  ['dialog','geometry','min-block-size: 3lh;', 'min-block-size: 0;',async p=>{
    await p.route('**/api/notes',route=>route.fulfill({status:503}),{times:1})
    await view(p,'New note').click()
    await p.getByLabel('Title',{exact:true}).fill('Delta')
    const before=await y(view(p,'Add note'))
    await view(p,'Add note').click()
    const retry=view(p,'Retry')
    await retry.waitFor()
    return sameY(before,await y(retry))
  }],
  ['visible','format','.row > span, #confirm, .empty p', '.empty p',async p=>{
    const row=p.getByRole('listitem').nth(1)
    const shown=await literal(row.locator('span'))
    await row.getByRole('button').click()
    return shown===initial[1] && (await literal(p.locator('#confirm'))).includes(initial[1])
  }],
  ['blank','input','if (!hasTitleContent(title))','if (!title)',async (p,api)=>{
    const before=await api.read()
    const status=await api.add('\u200B\u2800')
    return status===400 && JSON.stringify(await api.read())===JSON.stringify(before)
  },'server.mjs'],
  ['panel','geometry','min-block-size: 44px;', 'min-block-size: 0;',async p=>{
    await search(p,'Dock','2 of 3 notes')
    const heading=p.getByRole('heading',{name:'Search results'})
    const before=await y(heading)
    let release
    const delay=new Promise(r=>release=r)
    await p.route('**/api/notes',async route=>{await delay;await route.continue()},{times:1})
    try {
      await save(p,'Silo')
      await view(p,'Saving…').waitFor()
      release()
      await p.getByText('2 of 4 notes',{exact:true}).waitFor()
      return sameY(before,await y(heading))
    } finally {release()}
  }],
  ['query','format','#confirm, .empty p { white-space:', '#confirm { white-space:',async p=>{
    await search(p,'Jet  fuel','No matches')
    return (await literal(p.locator('.empty p'))).includes('Jet  fuel')
  }],
  ['spoken','format','deletionMessage(accessibleTitle(note.title))','deletionMessage(note.title)',async p=>{
    const session=await p.context().newCDPSession(p)
    await session.send('Accessibility.enable')
    const descriptions=[]
    for(const index of [0,1]){
      await p.getByRole('listitem').nth(index).getByRole('button').click()
      await p.getByRole('dialog').waitFor()
      const {nodes}=await session.send('Accessibility.getFullAXTree')
      const dialogs=nodes.filter(n=>!n.ignored && n.role?.value==='dialog')
      assert.equal(dialogs.length,1)
      descriptions.push(dialogs[0].description?.value?.replace(/\s+/g,' '))
      await view(p,'Cancel').click()
    }
    return descriptions.every(t=>t?.includes('Dock')) && descriptions[0]!==descriptions[1]
  }],
  ['v1','selection','() => edit(note)', '() => edit(notes[0])',async (p,api)=>{
    await p.getByRole('listitem').nth(1).getByRole('button').click()
    await view(p,'Delete note').click()
    await p.getByText('2 notes',{exact:true}).waitFor()
    await p.reload()
    await p.getByText('2 notes',{exact:true}).waitFor()
    return JSON.stringify((await api.read()).map(n=>n.id))==='[1,3]'
  }],
  ['v2','replay','if (title !== previous.title)', 'if (false)',async (p,api)=>{
    const a=await api.add('Radio','one')
    const b=await api.add('Tower','one')
    const c=await api.read()
    return a===201 && b===409 && c.length===4 && c[3].title==='Radio'
  },'server.mjs']
]
async function exercise(ctx, row, broken) {
  const [id, , from, to, check, file='notes.html']=row
  const folder=fs.mkdtempSync(join(tmpdir(),'gw-probe-'))
  let server
  try {
    const local={...text}
    if (broken) {
      assert.equal(local[file].split(from).length,2,id+' mutation drift')
      local[file]=local[file].replace(from,()=>to)
      assert.notEqual(local[file],text[file])
    }
    for (const [path,data] of Object.entries(local)) fs.writeFileSync(join(folder,path),data)
    ;({server}=await import(pathToFileURL(join(folder,'server.mjs')).href))
    server.listen(0,'127.0.0.1')
    await once(server,'listening')
    const origin='http://127.0.0.1:'+server.address().port
    const endpoint=origin+'/api/notes'
    const api={
      read:async()=>{const r=await fetch(endpoint);assert.ok(r.ok);return r.json()},
      add:async(title,key)=>(await fetch(endpoint,{method:'POST',body:JSON.stringify({title}),
        headers:key?{'idempotency-key':key}:{}})).status
    }
    for(const title of initial) assert.equal(await api.add(title),201)
    const p=await ctx.newPage()
    p.setDefaultTimeout(5500)
    await ctx.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort())
    await p.goto(origin)
    await p.getByText('3 notes',{exact:true}).waitFor()
    const result=await check(p,api)
    assert.equal(typeof result,'boolean')
    return result===!broken
  } finally {
    if(server?.listening){server.close();server.closeAllConnections()}
    fs.rmSync(folder,{recursive:true,force:true})
  }
}

async function main(){
  const {browserBatch}=await import('../../checks/browser-batch.mjs')
  const workers=Number(process.argv[3])
  const dev=process.argv[4]==='dev'
  const jobs=[]
  for(const row of cases){
    const [key,group]=row
    const split=/^v\d+$/.test(key)?'validation':'dev'
    if(dev && split!=='dev')continue
    for(const width of [390,1440]) for(const broken of [false,true]){
      jobs.push({id:[key,width,+broken].join('-'),group,split,isolated:true,
        options:{viewport:{width,height:900}},run:ctx=>exercise(ctx,row,broken)})
    }
  }
  assert.equal(jobs.length, dev ? 28 : 36)
  const start=performance.now()
  const browser=await chromium.launch({headless:true})
  try {
    const rows=await browserBatch(browser,jobs,{workers})
    assert.deepEqual(rows.map(r=>r.id),jobs.map(j=>j.id))
    console.log(JSON.stringify({seconds:(performance.now()-start)/1000,browser:browser.version(),
      cases:jobs.map(({id,group,split},i)=>({id,group,split,passed:rows[i].passed}))}))
  }catch(error){
    if(dev)console.error(error)
    throw Error('Incomplete batch or undetected control. No score.')
  }finally{await browser.close()}
}
main().catch(e=>{console.error(e.message);process.exitCode=1})
