import test from 'node:test'
import assert from 'node:assert/strict'
import {ChatClient} from './chat-client.ts'

const flush=()=>new Promise(resolve=>setImmediate(resolve))
const state={busy:false,sid:'chat',epoch:'profile-one',version:'1',page:0,total:0,messages:[],sessions:[],candidates:[],card:null,result:{}}
function setup(){
  const listeners=new Set(),offline=new Set(),calls=[]
  const agent={changed:f=>{listeners.add(f);return ()=>listeners.delete(f)},
    agentState:async p=>{calls.push(p);return state}}
  const connection={connect:async()=>{},offline:f=>{offline.add(f);return ()=>offline.delete(f)}}
  let paints=0
  const client=new ChatClient(agent,connection,()=>paints++)
  return {client,agent,offline,listeners,calls,get paints(){return paints}}
}

test('late snapshot and notifications cannot revive unmounted chat',async()=>{
  const f=setup()
  f.client.mount();await flush()
  assert.equal(f.listeners.size,1)
  let finish
  f.agent.agentState=()=>new Promise(resolve=>{finish=resolve})
  for(const update of f.listeners)update()
  f.client.dispose()
  const before=f.paints
  finish({...state,version:'old'});await flush()
  assert.equal(f.paints,before)
  assert.equal(f.listeners.size+f.offline.size,0)
  assert.equal(f.client.data.version,'1')
})
test('disconnect during a send preserves the reference for observation and never repeats the send',async()=>{
  const f=setup()
  let writes=0,ref
  f.agent.agentSend=async p=>{
    writes++;ref=p.request
    for(const callback of f.offline)callback('offline')
    throw Error('execution_uncertain')
  }
  f.client.mount();await flush()
  assert.equal(await f.client.send('创建事项'),false)
  assert.match(f.client.error,/结果未知/)
  f.agent.agentResult=async p=>{
    assert.deepEqual(p,{ref,kind:'request',epoch:state.epoch,sid:state.sid})
    return {known:true,status:'succeeded',message:'回执已核对'}
  }
  await f.client.connect();await f.client.inspectReceipt()
  assert.equal(f.client.error,'回执已核对')
  assert.equal(writes,1)
  f.client.dispose()
})
test('late history page cannot overwrite newer selection',async()=>{
  const f=setup()
  f.client.mount();await flush()
  let finish
  f.agent.agentState=({sid})=>sid==='older'?new Promise(resolve=>{finish=resolve}):Promise.resolve({...state,sid})
  const earlier=f.client.read('older')
  await f.client.read('newer')
  finish({...state,sid:'older'});await earlier
  assert.equal(f.client.data.sid,'newer')
  f.client.dispose()
})
