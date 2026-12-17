import {test} from 'node:test'
import assert from 'node:assert/strict'
import {browserBatch} from '../../evals/checks/browser-batch.mjs'

test('fails before starting duplicate, unisolated, empty or excessive batches', async () => {
  let opened = false
  const browser = {newContext: () => { opened = true }}
  const row = {id:'a',run:async()=>true}
  for(const [cases,workers] of [[[],1],[[row,row],1],[[row],2],[[row],4]]) {
    await assert.rejects(browserBatch(browser,cases,{workers}))
  }
  assert.equal(opened,false)
})

test('independent probes overlap, retain order and drain after failures and missing results', async () => {
  let active=0,peak=0
  const closed=[]
  const browser={async newContext({id}){
    active++
    peak=Math.max(active,peak)
    return {id,async close(){closed.push(id);active--}}
  }}
  const cases=['a','b','c','d'].map(id=>({id,isolated:true,options:{id},
    async run(ctx){
      assert.equal(ctx.id,id)
      if(id==='b')throw Error('rejected')
      if(id==='c')return
      return true
    }}))
  await assert.rejects(browserBatch(browser,cases,{workers:2}),error=>{
    assert.deepEqual(error.results.map(row=>[row.id,row.passed]),[['a',true],['b',false],['c',false],['d',true]])
    return error.errors.length===2
  })
  assert.deepEqual(closed.sort(),['a','b','c','d'])
  assert.equal(peak,2)
  assert.equal(active,0)
})
