import test from 'node:test'
import assert from 'node:assert/strict'
import {EventEmitter} from 'node:events'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'
import {View,formatErrorText} from './model.ts'
import {normalizeAppearanceMode,normalizeTheme,resolveColorMode,subscribeAppearance} from './settings-client.ts'
const cursor=(seq,session='a')=>({seq,session,epoch:'e',revision:{session,generation:seq}})
const metrics={backendMs:0,scans:0,expansions:0,projections:0}
const row={id:'a',order:0,title:'a',rank:2,kind:'general',days:[0,1],done:[],deadline:-1}
function fixture(){
  const handlers=new Map();let pages=0,seq=1
  const page=()=>({cursor:cursor(seq),rows:[row],days:['d0','d1','d2'],next:null,metrics})
  const api={connect:async()=>{},renderMonth:async()=>{pages++;return page()},
    renderEvent:async()=>({cursor:cursor(seq),row:{...row,days:[1]},positions:{1:0},metrics}),
    changed:f=>{handlers.set('change',f);return ()=>handlers.delete('change')},
    offline:f=>{handlers.set('offline',f);return ()=>handlers.delete('offline')}}
  const view=new View(api,()=>{})
  view.mount()
  return {api,view,handlers,get pages(){return pages},setSeq:n=>seq=n,page}
}
test('duplicate, bounded patch, unrelated cell identity, gaps and release',async()=>{
  const f=fixture(),v=f.view
  await v.load('first')
  const original=v.month.cells[2]
  f.setSeq(2)
  const c={cursor:cursor(2),ids:['a'],type:'events'}
  await v.change(c);await v.change(c)
  assert.equal(v.month.cells[2],original);assert.equal(v.month.cells[0].length,0)
  assert.equal(f.pages,1)
  f.setSeq(4);await v.change({...c,cursor:cursor(4)})
  assert.equal(f.pages,2)
  f.handlers.get('offline')('offline');assert.equal(v.month,null)
  v.dispose();assert.equal(f.handlers.size,0)
})
test('late month response cannot overwrite navigation or revive disposed view',async()=>{
  const f=fixture(),v=f.view
  let finish
  f.api.renderMonth=({date})=>date==='old'?new Promise(r=>finish=r):Promise.resolve(f.page())
  const old=v.load('old');await Promise.resolve()
  await v.load('new');const fresh=v.month;finish({...f.page(),rows:[]});await old
  assert.equal(v.month,fresh)
  const late=v.load('old');await Promise.resolve();v.dispose();finish(f.page());await late
  assert.equal(v.month,null)
})

test('a consecutive presentation commit advances the cursor without reprojecting; a gap reloads',async()=>{
  const f=fixture(),v=f.view
  await v.load('current')
  const month=v.month,tick=v.domainTick
  await v.change({type:'presentation',ids:[],cursor:cursor(2)})
  assert.equal(v.month,month)
  assert.equal(v.month.cursor.seq,2)
  assert.equal(v.domainTick,tick)
  assert.equal(f.pages,1)
  f.setSeq(4)
  await v.change({type:'presentation',ids:[],cursor:cursor(4)})
  assert.equal(f.pages,2)
  v.dispose()
})
test('mixed revisions across pages and changed era trigger current-view reload',async()=>{
  const f=fixture(),v=f.view
  let calls=0
  f.api.renderMonth=async()=>({...f.page(),cursor:cursor(++calls===1?1:2),next:calls===1?'128':null})
  await v.load('current')
  for(let i=0;i<8;i++)await Promise.resolve()
  assert.equal(v.month.cursor.seq,2);assert.equal(calls,3)
  await v.change({type:'events',ids:['a'],cursor:cursor(0,'restart')})
  assert.equal(calls,4)
})

test('rebuilding calendar releases actual preload listeners and current month',async()=>{
  const emitter=new EventEmitter()
  const f=fixture()
  let api
  vm.runInNewContext(readFileSync(new URL('../bridge-preload.js',import.meta.url),'utf8'),{
    process:{argv:[]},require:()=>({ipcRenderer:emitter,contextBridge:{exposeInMainWorld:(_name,value)=>{api=value}}})
  })
  for(let n=0;n<20;n++){
    const view=new View({...f.api,changed:api.changed,offline:api.offline},()=>{})
    view.mount()
    await view.load('first');await view.load('next')
    assert.equal(emitter.listenerCount('bridge-change'),1)
    view.dispose()
    assert.equal(view.month,null)
    assert.equal(emitter.listenerCount('bridge-change'),0)
    assert.equal(emitter.listenerCount('bridge-offline'),0)
  }
  f.view.dispose()
})

test('same-month reload preserves mounted month without blank flash while errors still clear it',async()=>{
  const f=fixture(),v=f.view
  await v.load('2026-12-01')
  const prev=v.month
  let resolveReload
  f.api.renderMonth=()=>new Promise(r=>{resolveReload=r})
  const reloading=v.load('2026-12-01')
  assert.equal(v.pending,true)
  assert.equal(v.month,prev)
  await Promise.resolve()
  f.setSeq(2)
  resolveReload(f.page())
  await reloading
  assert.equal(v.pending,false)
  assert.equal(v.month.cursor.seq,2)
  f.api.renderMonth=async()=>{throw Error('boom')}
  await v.load('2026-12-01')
  assert.equal(v.month,null)
  assert.match(v.error,/boom/)
  v.dispose()
})

test('normalizeTheme resolves archived historical theme aliases without reviving archived styles',()=>{
  for(const legacy of ['modern','aero','win7_aero','paper','frutiger','',undefined])assert.equal(normalizeTheme(legacy),'modern')
  for(const slateId of ['slate','gemini_reviewing'])assert.equal(normalizeTheme(slateId),'slate')
})

test('normalizeAppearanceMode and resolveColorMode handle explicit and system modes',()=>{
  for(const valid of ['light','dark','system'])assert.equal(normalizeAppearanceMode(valid),valid)
  for(const invalid of ['auto','DARK','',undefined])assert.equal(normalizeAppearanceMode(invalid),'light')
  assert.equal(resolveColorMode('light',true),'light')
  assert.equal(resolveColorMode('dark',false),'dark')
  assert.equal(resolveColorMode('system',false),'light')
  assert.equal(resolveColorMode('system',true),'dark')
})

test('subscribeAppearance prevents stale appearanceState response from overwriting live push',async()=>{
  const listeners=new Set()
  let resolveInitial
  const api={
    onAppearance(fn){listeners.add(fn);return ()=>listeners.delete(fn)},
    appearanceState:()=>new Promise(resolve=>{resolveInitial=resolve})
  }
  const base={keyboard_hotkeys:{},theme:'modern',appearance_mode:'light',opacity:1,agenda_open:true,show_holidays:true,window_mode:'desktop',global_pinned:false,global_view_hotkey:'',assistant_hotkey:''}
  const seen=[]
  const off=subscribeAppearance(api,async()=>{},v=>seen.push(v))
  await Promise.resolve()
  const pushed={...base,appearance_mode:'dark',theme:'slate'}
  for(const fn of listeners)fn(pushed)
  resolveInitial({...base,appearance_mode:'light',theme:'modern'})
  await Promise.resolve();await Promise.resolve()
  assert.deepEqual(seen,[pushed])
  off()
  assert.equal(listeners.size,0)
})

test('formatErrorText strips IPC and Error prefixes with a clean fallback',()=>{
  assert.equal(formatErrorText(new Error('后端同步暂不可用')),'后端同步暂不可用')
  assert.equal(formatErrorText("Error invoking remote method 'bridge': ValueError: range_unavailable"),'range_unavailable')
  assert.equal(formatErrorText(new Error('')),'操作未能完成，请重试')
  assert.equal(formatErrorText(null),'操作未能完成，请重试')
})

