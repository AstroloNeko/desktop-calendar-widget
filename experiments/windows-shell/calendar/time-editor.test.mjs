import test from 'node:test'
import assert from 'node:assert/strict'
import {createServer} from 'vite'
import {createElement} from 'react'
import {renderToStaticMarkup} from 'react-dom/server'

const server=await createServer({root:import.meta.dirname,server:{middlewareMode:true,hmr:false},
  optimizeDeps:{noDiscovery:true,include:[]},appType:'custom'})
const {submit,initialDraft,correction,needsConversion}=await server.ssrLoadModule('/time-editor-client.ts')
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

const details={categoryId:'lab',colorMode:'inherit',color:'#123456',notes:'第一行\n第二行'}
const reminder={mode:'zoned',anchor:'start',days:1,time:'09:15',zone:'Asia/Shanghai'}
test('edited details and reminder have to match the committed readback without resubmitting',async()=>{
  for(const wrong of [null,{details:{...details,notes:''}},{details:undefined},
    {reminder:{...reminder,days:0}},{reminder:undefined},{legacy:true}]){
    let writes=0
    const api={save:async p=>{writes++;assert.equal(p.convertLegacy,true);return saved},
      read:async()=>({...await read(),details,reminder,legacy:false,...wrong})}
    const reply=await submit(api,token(0),'item',{...draft,details,reminder},'op',true)
    assert.equal(writes,1)
    if(wrong)assert.equal(reply.locked,true)
    else assert.equal(reply.result.eventId,'item')
  }
})
test('legacy workdays retain count, wall clock and rule on metadata changes',()=>{
  const initial={...draft,title:'old',placement:{kind:'date',startDate:'2027-01-01',workdayCount:3,
    startAt:{local:'2027-01-01T10:30',zone:'Asia/Shanghai'}}}
  assert.equal(needsConversion(initial,{...initial,title:'edited',details}),false)
  assert.equal(needsConversion(initial,{...initial,reminder:{mode:'off'}}),true)
  const options={categories:[{id:'lab',name:'实验室',color:'#123456'}],details,
    remindersEnabled:true,reminder:{mode:'legacy',label:'提前 5 分钟',custom:true}}
  const html=renderToStaticMarkup(createElement(TimeEditor,{eventId:'item',initial,legacy:true,options,zone:'Asia/Shanghai'}))
  assert.match(html,/name="workdayCount"[^>]*value="3"/)
  assert.match(html,/移除开始时刻/)
  assert.match(html,/保留旧版/)
  assert.match(html,/实验室/)
  assert.doesNotMatch(html,/转换并保存/)
})
test('removing the reminder anchor requires correction before submission',()=>{
  const options={categories:[],remindersEnabled:true,reminder:{...reminder,anchor:'deadline'}}
  const html=renderToStaticMarkup(createElement(TimeEditor,{initial:{...draft,title:'test'},options,zone:'Asia/Shanghai'}))
  assert.match(html,/提醒基准已失效/)
  assert.match(html,/type="submit"[^>]*disabled/)
})
