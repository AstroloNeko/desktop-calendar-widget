import test from 'node:test'
import assert from 'node:assert/strict'
import {save,schedule} from './editor-client.ts'

const cursor={session:'session',epoch:'epoch',seq:1,revision:{session:'s',generation:1}}
const request={kind:'event',id:'a',day:'2026-12-03',cursor}
test('uncertain write checks its receipt and never replays, including across restore',async t=>{
  let calls=0,epoch='epoch',receipt=null,id,reads=0
  t.after(()=>delete globalThis.window)
  globalThis.window={bridge:{
    saveEvent:async p=>{calls++;id=p.operation;throw Error('execution_uncertain')},
    health:async()=>({cursor:{...cursor,epoch}}),
    receipt:async p=>{reads++;assert.equal(p.operation,id);return {committedRevision:receipt}}
  }}
  await assert.rejects(save('saveEvent',request,{}),/结果未知/)
  receipt=2
  assert.deepEqual(await save('saveEvent',request,{}),{changed:true})
  epoch='restored'
  await assert.rejects(save('saveEvent',request,{}),/结果未知/)
  assert.equal(calls,3);assert.equal(reads,2)
})
test('unchanged drag needs no preflight and failed preflight admits no commit',async t=>{
  let calls=0
  t.after(()=>delete globalThis.window)
  globalThis.window={bridge:{previewSchedule:async()=>{calls++;throw Error('stale_snapshot')}}}
  await schedule(request,'move',request.day,request.day)
  assert.equal(calls,0)
  await assert.rejects(schedule(request,'move',request.day,'2026-12-04'),/stale_snapshot/)
  assert.equal(calls,1)
})
