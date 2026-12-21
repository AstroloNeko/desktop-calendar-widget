import test from 'node:test'
import assert from 'node:assert/strict'
import {createServer} from 'vite'
import {createElement} from 'react'
import {renderToStaticMarkup} from 'react-dom/server'

const server=await createServer({root:import.meta.dirname,server:{middlewareMode:true,hmr:false},
  optimizeDeps:{noDiscovery:true,include:[]},appType:'custom'})
const {submit,initialDraft,correction}=await server.ssrLoadModule('/time-editor-client.ts')
const {TimeEditor}=await server.ssrLoadModule('/time-editor.tsx')
const {propose}=await server.ssrLoadModule('/time-gesture.ts')
await server.close()

test('grid uses displacement, supports reverse creation and never inverts a block',()=>{
  const m=60000,old={start:7*m,end:84*m}
  assert.deepEqual(propose('move',old,0,15*m),{start:22*m,end:99*m})
  assert.deepEqual(propose('create',old,75*m,15*m),{start:15*m,end:75*m})
  assert.deepEqual(propose('start',old,0,15*m),{start:22*m,end:84*m})
  assert.deepEqual(propose('end',old,15*m,0),{start:7*m,end:69*m})
  assert.equal(propose('end',old,90*m,0),null)
})
const token=n=>({session:'s',epoch:'e',seq:n,revision:{session:'r',generation:n}})
const draft=initialDraft('2027-01-01','Asia/Shanghai')
const saved={cursor:token(1),changed:true,replayed:false,committedRevision:1,eventId:'item'}
const read=async()=>({cursor:token(1),eventId:'item',draft})

test('editor requires matching identity, generation, cursor and content',async()=>{
  const api={save:async()=>saved,read}
  const send=patch=>submit({...api,...patch},token(0),null,draft,'op')
  assert.deepEqual((await send({})).result,await read())
  for(const patch of [{eventId:'other'},{cursor:token(2)},{draft:{...draft,title:'other'}}]){
    const reply=await send({read:async()=>({...await read(),...patch})})
    assert.equal(reply.locked,true)
  }
  for(const patch of [{replayed:true},{committedRevision:9},{cursor:{...token(1),epoch:'new'}}])
    assert.equal((await send({save:async()=>({...saved,...patch})})).locked,true)
})
test('no second save on timeout, revoked cursor or lost readback',async()=>{
  for(const code of ['execution_uncertain','stale_cursor','lost_read']){
    let writes=0
    const api={save:async()=>{writes++;if(code!=='lost_read')throw Error(code);return saved},
      read:async()=>{throw Error('offline')}}
    const reply=await submit(api,token(0),'item',draft,'op')
    assert.equal(writes,1)
    assert.equal(reply.locked,true)
  }
})
test('correctable validation errors distinguish start, end and deadline',()=>{
  assert.match(correction(Error('start_nonexistent_time')),/开始/)
  assert.match(correction(Error('end_ambiguous_time')),/结束/)
  assert.match(correction(Error('ambiguous_time')),/截止/)
})
test('new item starts untimed and unoccupied, existing fixed cutoff remains explicit',()=>{
  assert.deepEqual(draft.placement,{kind:'date',startDate:'2027-01-01',endDate:'2027-01-01'})
  const initial={...draft,deadline:{mode:'fixed',date:'2027-01-05'}}
  const html=renderToStaticMarkup(createElement(TimeEditor,{initial,zone:'Asia/Shanghai'}))
  assert.match(html,/独立截止/)
  assert.match(html,/2027-01-05 24:00/)
})
test('date-linked deadline has no editable date cache',()=>{
  const initial={...draft,placement:{kind:'date',startDate:'2027-01-01',endDate:'2027-01-04'},
    deadline:{mode:'linked_end',time:'17:30',zone:'Asia/Shanghai'}}
  const html=renderToStaticMarkup(createElement(TimeEditor,{initial,zone:'Asia/Shanghai'}))
  assert.equal(html.match(/type="date"/g).length,2)
  assert.match(html,/17:30/)
  assert.match(html,/关联末日/)
})
