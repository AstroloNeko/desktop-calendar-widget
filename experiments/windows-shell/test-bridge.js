const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs/promises')
const os = require('node:os')
const path = require('node:path')
const { spawn } = require('node:child_process')
const { once } = require('node:events')
const { Bridge } = require('./bridge')

const date = '2026-12-02'
test('storage replacement retains its lease during a slow shutdown',async t=>{
  t.mock.timers.enable({apis:['setTimeout']})
  const bridge=new Bridge('fixture')
  let killed=0,finish
  bridge.child={stdin:{end(){},write(){}},kill(){killed++}}
  bridge.closed=new Promise(resolve=>{finish=resolve})
  const request=bridge.request('storageApply')
  const stop=bridge.stop()
  t.mock.timers.tick(15001)
  assert.equal(killed,0)
  const entry=bridge.pending.get(1)
  clearTimeout(entry.timer)
  entry.resolve(true)
  finish(0)
  await Promise.all([request,stop])
})
async function fixture(t) {
  const temp = await fs.mkdtemp(path.join(os.tmpdir(),'calendar-bridge-test-'))
  const profile = path.join(temp,'profile')
  const clients = []
  t.after(async () => {
    for (const client of clients) await client.stop()
    await fs.rm(temp,{recursive:true,force:true})
  })
  return options => {
    const bridge = new Bridge(profile, {
      bundledBackend: process.env.CALENDAR_QA_BACKEND,
      ...options,
    })
    clients.push(bridge)
    return bridge
  }
}

test('timeRange uses the actual backend and pinned zone data on a fresh profile',async t=>{
  const bridge=(await fixture(t))({agentFixture:true})
  const {cursor}=await bridge.start()
  const range=await bridge.request('timeRange',{cursor,zone:'Asia/Singapore',working:[],
    fromDate:'2026-12-21',toDateExclusive:'2026-12-28'})
  const base={cursor,zone:'Asia/Singapore',page:0}
  const compact=await bridge.request('timeViews',{...base,date:'2026-12-21',mode:'compact'})
  assert.equal(compact.days.length,42)
  assert.deepEqual(compact.cursor,cursor)
  const search=await bridge.request('timeSearch',{...base,text:'synthetic'})
  assert.deepEqual(search.cursor,cursor)
  assert.deepEqual(search.rows,[])
  const preview=await bridge.request('briefPreview',{slot:'morning',payload:JSON.stringify({
    private:true,brief:{},zone:base.zone})})
  assert.deepEqual(preview.titles,[])
  assert.equal(preview.private,true)
  assert.equal(range.contract,2)
  assert.deepEqual(range.cursor,cursor)
  assert.equal(range.days.length,7)
  assert.equal(range.days[0].date,'2026-12-21')
  assert.equal(range.days[6].date,'2026-12-27')
})

test('weather stdio is opt-in, accepts only server choices and notifies independently',async t=>{
  const bridge=(await fixture(t))({agentFixture:true})
  await bridge.start()
  const {version,enabled}=await bridge.request('weatherState')
  assert.equal(enabled,false)
  assert.equal((await bridge.request('weatherRefresh',{version})).status,'disabled')
  await assert.rejects(bridge.request('saveWeather',{version,choice:'f'.repeat(32)}),/weather_invalid_choice/)
  const changed=once(bridge,'weather')
  const saved=await bridge.request('saveWeather',{version,choice:''})
  await changed
  assert.notEqual(saved.version,version)
  await assert.rejects(bridge.request('weatherRefresh',{version}),/weather_stale/)
})

test('one lease, concurrent request IDs, CRUD notifications, receipts, EOF and reconnect', async t => {
  const make = await fixture(t)
  const bridge = make()
  const changes = []
  const allChanges = new Promise(resolve => bridge.on('change', x => {
    if (x.cursor.seq === 4) resolve()
  }))
  bridge.on('change', change => changes.push(change))
  const hello = await bridge.start()
  assert.equal(hello.storage,'sqlite')
  await assert.rejects(make().start(), /directory_busy/)
  const [day,month] = await Promise.all([bridge.request('day',{date}),bridge.request('month',{date})])
  assert.deepEqual(day.items,[])
  assert.deepEqual(month.blocks,[])
  assert.deepEqual(day.cursor,month.cursor)
  await assert.rejects(bridge.request('hello',{version:2}), /incompatible_protocol/)
  await assert.rejects(bridge.request('health'), /handshake_required/)
  await bridge.request('hello',{version:1})
  await bridge.request('subscribe')
  await assert.rejects(bridge.request('other'), /unknown_method/)
  await assert.rejects(bridge.request('day',{path:'file'}))
  const create = {cursor:day.cursor, operation:'create-001', title:'合成事项',date}
  const id = (await bridge.request('create',create)).ids[0]
  await assert.rejects(bridge.request('create',create),/stale_snapshot/)
  async function write(method, operation, args={}) {
    const {cursor} = await bridge.request('health')
    return bridge.request(method,{cursor,operation,...args})
  }
  await write('edit','rename-001',{id,title:'已修改'})
  await write('delete','delete-001',{id})
  await write('undo','undo-001')
  await allChanges
  assert.deepEqual(changes.map(x=>x.cursor.seq),[1,2,3,4])
  assert.equal((await bridge.request('day',{date})).items[0].title,'已修改')
  await bridge.stop()
  const next = await bridge.start()
  assert.notEqual(hello.cursor.session,next.cursor.session)
  assert.equal((await bridge.request('receipt',{operation:create.operation})).committedRevision,1)
  await assert.rejects(write('create',create.operation,{date,title:'重复'}),/already_committed/)
  const closed = bridge.closed
  bridge.child.kill()
  await closed
  await assert.rejects(bridge.request('day',{date}), /backend_offline/)
})

// Same executable and protocol. Faults exist only in the isolated test child.
function faultLaunch(mode) {
  return (exe, args, options) => {
    const code = `
import os, runpy, sys
from pathlib import Path
entry = sys.argv[1]
sys.path.insert(0,str(Path(entry).resolve().parents[2]))
from desktop_calendar.bridge_runtime import BridgeRuntime
from desktop_calendar.storage.sqlite_calendar_repository import SqliteCalendarRepository
original = BridgeRuntime.request
def request(self, method, params):
    assert 'tkinter' not in sys.modules and 'app' not in sys.modules
    print('diagnostic only', flush=True)
    if method == 'create' and MODE == 'during':
        SqliteCalendarRepository._commit = lambda *args: os._exit(71)
    result = original(self, method, params)
    if method == 'create' and MODE == 'after':
        os._exit(72)
    return result
BridgeRuntime.request = request
sys.argv = sys.argv[1:]
runpy.run_path(entry, run_name='__main__')
`
    return spawn(exe,['-I','-B','-c','MODE='+JSON.stringify(mode)+'\n'+code,...args.slice(2)],options)
  }
}
for (const fault of ['during','after']) {
  test('lost write response '+fault+' commit', async t => {
    const make = await fixture(t)
    const bridge = make({launch:faultLaunch(fault)})
    const {cursor} = await bridge.start()
    await assert.rejects(bridge.request('create',{cursor,date,title:'故障测试',operation:'fault-001'}),
      /execution_uncertain/)
    const next = make()
    await next.start()
    const receipt = await next.request('receipt',{operation:'fault-001'})
    assert.equal(receipt.committedRevision,fault==='after' ? 1 : null)
    assert.equal((await next.request('day',{date})).items.length,fault==='after' ? 1 : 0)
  })
}

test('timeout after dispatch never replays; late response cannot complete a later request', async t => {
  const make = await fixture(t)
  const b = make()
  await b.start()
  // Pause only the test client's stdout reader after handshake. Real backend can commit.
  b.child.stdout.pause()
  b.timeout = 25
  await assert.rejects(b.request('create',{date,title:'超时',operation:'timeout-001',cursor:b.hello.cursor}),
    /execution_uncertain/)
  b.timeout = 5000
  b.child.stdout.resume()
  assert.equal((await b.request('day',{date})).items.length,1)
  assert.equal((await b.request('receipt',{operation:'timeout-001'})).committedRevision,1)
})

test('Main IPC routes reject other frames and paths; panel reload obtains current projection', async t => {
  const { EventEmitter } = require('node:events')
  const { pathToFileURL } = require('node:url')
  const vm = require('node:vm')
  const folder = await fs.mkdtemp(path.join(os.tmpdir(),'bridge-panel-test-'))
  const handlers = new Map()
  let win
  class MockWindow extends EventEmitter {
    constructor(options) {
      super()
      const {additionalArguments:[environment,...additionalArguments],...preferences}=options.webPreferences
      assert.equal(environment,'--calendar-lab')
      if (additionalArguments && options.title.includes('AI 助理')) {
        assert.equal(additionalArguments[0],'--agent-client')
        assert.match(additionalArguments[1],/^--agent-session=[a-zA-Z0-9_-]+$/)
      }else if(additionalArguments)assert.deepEqual(Array.from(additionalArguments),[])
      assert.deepEqual({...preferences, preload:null},
        {preload:null, sandbox:true,contextIsolation:true,nodeIntegration:false})
      win = this
      this.webContents = {setWindowOpenHandler(){},on(){},send(){}}
    }
    isMinimized(){return false}
    show(){}
    focus(){}
    loadFile(file) { this.webContents.mainFrame = {url:pathToFileURL(file).href} }
    isDestroyed() { return false }
  }
  const mod = {exports:{}}
  const code = await fs.readFile(path.join(__dirname,'bridge-panel.js'),'utf8')
  vm.runInNewContext(code, {module:mod,__dirname,setTimeout,clearTimeout,require:name=>name==='electron' ?
    {BrowserWindow:MockWindow,ipcMain:{handle:(name,fn)=>handlers.set(name,fn)}} : require(name)})
  const hotkeys=[]
  const panel = mod.exports.bridgePanel(folder,key=>hotkeys.push(key),true)
  t.after(async()=>{ await panel.stop(); await fs.rm(folder,{recursive:true,force:true}) })
  panel.open()
  const invoke = (method,p={}) => handlers.get('bridge-'+method)(
    {sender:win.webContents,senderFrame:win.webContents.mainFrame},p)
  await assert.rejects(handlers.get('bridge-connect')({sender:{},senderFrame:{}}), /unauthorized_frame/)
  await assert.rejects(invoke('connect',{profile:'elsewhere'}),/invalid_params/)
  for(const name of ['saveProvider','remoteHealth','testDelivery','manageFile'])
    await assert.rejects(invoke(name),/unauthorized_frame/)
  assert.equal(handlers.has('bridge-hello'), false)
  const [a,b] = await Promise.all([invoke('connect'),invoke('connect')])
  assert.equal(a.cursor.session,b.cursor.session)
  await invoke('create',{date,title:'面板事项',operation:'panel-create',cursor:a.cursor})
  const original=win
  panel.openCalendar()
  assert.equal((await invoke('renderMonth',{date,page:'0'})).rows[0].title,'面板事项')
  await assert.rejects(handlers.get('bridge-renderMonth')(
    {sender:win.webContents,senderFrame:original.webContents.mainFrame},{date,page:'0'}),/unauthorized_frame/)
  win.emit('closed')
  const compactContents={mainFrame:{url:pathToFileURL(path.join(__dirname,'calendar','dist','index.html')).href},send(){}}
  panel.attachCompact({webContents:compactContents,isDestroyed:()=>false})
  const compactInvoke=(name,p={})=>handlers.get('bridge-'+name)({sender:compactContents,senderFrame:compactContents.mainFrame},p)
  const info=await compactInvoke('compactInfo')
  assert.equal(info.cursor.session,a.cursor.session)
  assert.equal(info.theme,'slate')
  assert.ok(Array.isArray(info.categories))
  const args={date,title:'DDL 选项',operation:'compact-quick',cursor:info.cursor,kind:'ddl',color:'#114477'}
  await assert.rejects(compactInvoke('create',{...args,color:'invalid'}),/选项/)
  await assert.rejects(compactInvoke('create',{...args,unexpectedKey:1}),/invalid_params/)
  await compactInvoke('create',args)
  const groups=await compactInvoke('compactInfo')
  assert.ok([...groups.pinned.rows,...groups.regular.rows].some(r=>r.title===args.title && r.color===args.color))
  await compactInvoke('undo',{operation:'compact-undo',cursor:groups.cursor})
  compactContents.mainFrame.url='about:blank'
  await assert.rejects(compactInvoke('compactInfo'),/unauthorized_frame/)
  const globalContents={mainFrame:{url:pathToFileURL(path.join(__dirname,'calendar','dist','index.html')).href},send(){}}
  panel.attachGlobal({webContents:globalContents,isDestroyed:()=>false})
  const globalInvoke=(name,p={})=>handlers.get('bridge-'+name)({sender:globalContents,senderFrame:globalContents.mainFrame},p)
  const schedule=await globalInvoke('workspace',{date,mode:'timeline',page:'0',filter:'null'})
  assert.equal(schedule.cursor.session,a.cursor.session)
  assert.equal(schedule.rows[0].title,'面板事项')
  const matches=await globalInvoke('workspaceSearch',{text:'面板'})
  assert.equal(matches.rows[0].id,schedule.rows[0].id)
  const revealed=await globalInvoke('workspace',{date,mode:'timeline',page:'0',filter:'[]',focus:matches.rows[0].id})
  assert.equal(revealed.total,1)
  await globalInvoke('setSidebar',{cursor:schedule.cursor,width:'312',open:'yes'})
  assert.equal((await globalInvoke('workspaceState')).width,312)
  await assert.rejects(globalInvoke('setDisplay',{mode:'flow',cursor:a.cursor}),/stale_snapshot/)
  compactContents.mainFrame.url=globalContents.mainFrame.url
  const editRequest={id:schedule.rows[0].id,date,kind:'event',page:'0'}
  const draft=await compactInvoke('editorRead',editRequest)
  const editArgs={id:editRequest.id,cursor:draft.cursor,operation:'editor-cross-window',
    payload:JSON.stringify({values:{notes:'跨窗可见'},rule:draft.rule})}
  await assert.rejects(globalInvoke('saveEvent',{...editArgs,sql:'invalid'}),/invalid_params/)
  await assert.rejects(globalInvoke('saveEvent',{...editArgs,payload:'x'.repeat(65537)}),/invalid_params/)
  await globalInvoke('saveEvent',editArgs)
  assert.equal((await compactInvoke('editorRead',editRequest)).values.notes,'跨窗可见')
  await assert.rejects(compactInvoke('saveEvent',{...editArgs,operation:'editor-stale'}),/stale_snapshot/)
  const selectedChat=await globalInvoke('agentState',{sid:'latest',page:'0'})
  await globalInvoke('agentWindow',{sid:selectedChat.sid})
  const chat=win
  panel.openChat()
  assert.equal(win,chat)
  assert.deepEqual(hotkeys,['Ctrl+Alt+J'])
  await assert.rejects(invoke('disconnect'),/unauthorized_frame/)
  const conversation=await invoke('agentState',{sid:'latest',page:'0'})
  await assert.rejects(invoke('agentSend',{sid:conversation.sid,version:conversation.version,request:'invalid-key',message:'x',api_key:'ignored'}),/invalid_params/)
  const response=await invoke('agentSend',{sid:conversation.sid,version:conversation.version,request:'panel-agent-create',message:'今天新增验收会议'})
  assert.equal(response.status,'succeeded',JSON.stringify(response))
  assert.equal(response.result.goal_satisfied,true)
  chat.emit('closed')
  assert.equal((await globalInvoke('agentState',{sid:conversation.sid,page:'0'})).version,response.version)
  original.emit('closed')
  panel.open()
  assert.equal((await invoke('connect')).cursor.session,b.cursor.session)
  assert.equal((await invoke('day',{date})).items[0].title,'面板事项')
  const latestCursor=(await compactInvoke('compactInfo')).cursor
  await compactInvoke('saveCategory',{id:'new',cursor:latestCursor,operation:'cat-quick-01',payload:JSON.stringify({name:'科研实验',color:'#228866'})})
  const catInfo=await compactInvoke('compactInfo')
  const cat=catInfo.categories.find(c=>c.name==='科研实验')
  assert.ok(cat && cat.color==='#228866')
  await compactInvoke('create',{date,title:'分类继承DDL',operation:'compact-cat-ddl',cursor:catInfo.cursor,kind:'ddl',categoryId:cat.id,colorMode:'inherit'})
  const afterCatCreate=await compactInvoke('compactInfo')
  assert.ok([...afterCatCreate.pinned.rows,...afterCatCreate.regular.rows].some(r=>r.title==='分类继承DDL' && r.color==='#228866'))
  await compactInvoke('create',{date,title:'分类自定义色',operation:'compact-cat-ovr',cursor:afterCatCreate.cursor,kind:'general',categoryId:cat.id,color:'#aa3366',colorMode:'override'})
  const afterOvrInfo=await compactInvoke('compactInfo')
  const catDay=await compactInvoke('day',{date})
  assert.ok(catDay.items.some(i=>i.title==='分类自定义色' && i.color==='#aa3366'))
  await assert.rejects(compactInvoke('create',{date,title:'空继承',operation:'compact-bad-inh',cursor:afterOvrInfo.cursor,kind:'general',colorMode:'inherit'}),/分类/)
  await compactInvoke('deleteCategory',{id:cat.id,cursor:afterOvrInfo.cursor,operation:'cat-del-01',payload:JSON.stringify({})})
  const afterCatDel=await compactInvoke('compactInfo')
  await assert.rejects(compactInvoke('create',{date,title:'失效分类',operation:'compact-stale-cat',cursor:afterCatDel.cursor,kind:'general',categoryId:cat.id,colorMode:'inherit'}),/分类/)
  await invoke('disconnect')
  assert.equal(panel.running,false)
})

test('malformed frame, denied handshake, explicit shutdown, clean protocol stdout', async t => {
  const make = await fixture(t)
  const b = make()
  const child = spawn(b.python,['-I','-B',path.join(__dirname,'backend.py'),'--profile',b.profile],
    {windowsHide:true,stdio:['pipe','pipe','pipe']})
  t.after(()=>{ if(child.exitCode===null) child.kill() })
  const done = once(child,'close')
  let stdout=''
  child.stdout.setEncoding('utf8').on('data',data=>{stdout+=data})
  child.stderr.resume()
  const req=(id,method,params={})=>JSON.stringify({jsonrpc:'2.0',id,method,params})
  child.stdin.end(['{',req(1,'day',{date}),req(2,'hello',{version:2}),req(3,'hello',{version:1}),req(4,'shutdown')].join('\n')+'\n')
  assert.equal((await done)[0],0)
  const rows=stdout.trim().split('\n').map(x=>JSON.parse(x))
  assert.deepEqual(rows.map(r=>r.id),[null,1,2,3,4])
  assert.equal(rows[0].error.code,-32700)
  assert.equal(rows[1].error.message,'handshake_required')
  assert.equal(rows[2].error.message,'incompatible_protocol')
  assert.equal(rows[4].result.stopped,true)
})
