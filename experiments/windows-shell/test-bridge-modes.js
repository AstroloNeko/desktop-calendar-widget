const {test} = require('node:test')
const assert = require('node:assert/strict')
const {readFileSync} = require('node:fs')
const {EventEmitter} = require('node:events')
const path = require('node:path')
const vm = require('node:vm')
const dir = process.env.RC_BRIDGE_TEST_DIR || __dirname
const read = file => readFileSync(path.join(dir,file),'utf8')
const diagnostics = ['disconnect','resources','day','month','edit','delete']

for(const scenario of ['json-allow','json-deny','time-allow','time-deny','both-allow','both-deny',
                       'time-missing','time-repeat','time-invalid']) test('product startup before hello: '+scenario,async()=>{
  const {Bridge}=require(path.join(dir,'bridge.js'))
  const source=path.resolve('fixture','calendar_data.json')
  const database=path.resolve('fixture','calendar-'+'1'.repeat(32)+'.sqlite3')
  const child=new EventEmitter(), frames=[]
  const reply=data=>child.stdout.emit('data',Buffer.from(JSON.stringify({jsonrpc:'2.0',...data})+'\n'))
  child.stdout=new EventEmitter()
  child.stderr=new EventEmitter()
  child.stdin=Object.assign(new EventEmitter(),{
    write(line){
      frames.push(line)
      if(line.startsWith('{')){
        const req=JSON.parse(line)
        reply({id:req.id,result:req.method==='hello'?{version:1,cursor:{session:'qa'}}:true})
      }
    },
    end(){child.emit('close',0)}
  })
  const client=new Bridge(null,{product:true,bundledBackend:'fixture',
    launch:(_file,args)=>{assert.deepEqual(args,['--desktop-stdio']);return child},
    confirmUpgrade:path=>{assert.equal(path,source);return scenario!=='json-deny'},
    confirmTimeUpgrade:scenario==='time-missing'?undefined:(path,revision)=>{
      assert.equal(path,database)
      assert.equal(revision,17)
      return !scenario.endsWith('-deny')
    }})
  const start=client.start()
  assert.deepEqual(frames,[])
  const expected=[]
  if(!scenario.startsWith('time-')){
    reply({method:'storage.review',params:{source}})
    expected.push(scenario==='json-deny'?'cancel\n':'upgrade-sqlite\n')
  }
  if(!scenario.startsWith('json-')){
    const prompt={method:'storage.timeReview',params:{source:database,revision:17}}
    if(scenario==='time-invalid'){
      reply({...prompt,params:{source,revision:-1}})
      await assert.rejects(start,/invalid_protocol/)
      assert.deepEqual(frames,[])
      return
    }
    reply(prompt)
    expected.push(scenario.endsWith('-deny')||scenario==='time-missing'?'cancel\n':'upgrade-time-v2\n')
    if(scenario==='time-repeat'){
      reply(prompt)
      await assert.rejects(start,/invalid_protocol/)
      assert.deepEqual(frames,expected)
      return
    }
  }
  assert.deepEqual(frames,expected)
  if(expected.at(-1)==='cancel\n'){
    reply({id:0,error:{message:'migration_cancelled'}})
    await assert.rejects(start,/migration_cancelled/)
    assert.deepEqual(frames,expected)
  }else{
    assert.equal(client.storageReplacementChild,child)
    reply({id:0,result:true})
    await start
    assert.deepEqual(frames.slice(expected.length).map(line=>JSON.parse(line).method),['hello','subscribe'])
    assert.equal(client.storageReplacementChild,null)
    await client.stop()
  }
  assert.equal(client.pending.size,0)
  assert.equal(client.child,null)
})

for (const product of [true,false]) test(product ? 'production bridge' : 'laboratory bridge', () => {
  const handlers = new Map(), worlds = {}
  const electron = {
    app:{isPackaged:product}, ipcMain:{handle:(name,handler)=>handlers.set(name,handler)},
    ipcRenderer:new EventEmitter(), contextBridge:{exposeInMainWorld:(name,value)=>{worlds[name]=value}}
  }
  const manifest = product && process.env.RC_BRIDGE_TEST_DIR ? JSON.parse(read('package.json')) :
    {main:product?'product-main.js':'main.js'}
  const mod = {exports:{}}
  const context = {module:mod,__dirname:dir,process:{resourcesPath:dir,argv:product?
    ['--calendar-product','--calendar-lab','--compact-client']:['--calendar-lab','--compact-client']},
    require:name=>name==='electron'?electron:name==='./package.json'?manifest:
      name==='./bridge'?{Bridge:EventEmitter}:require(name)}
  vm.runInNewContext(read('bridge-panel.js'),context)
  mod.exports.bridgePanel(dir)
  vm.runInNewContext(read('bridge-preload.js'),context)
  assert.equal(worlds.calendarMemos,undefined)
  for (const method of diagnostics) {
    assert.equal(handlers.has('bridge-'+method),!product,method)
    assert.equal(method in worlds.bridge,!product,method)
  }
  assert.equal('fixtureDate' in worlds.bridge,!product)
  for (const method of ['connect','health','receipt','saveEvent']) {
    assert.ok(handlers.has('bridge-'+method),method)
    assert.equal(typeof worlds.bridge[method],'function',method)
  }
})

test('private reviews cannot overlap and cancel only on matching ticket, invalidation or disconnect',async()=>{
  let bridge, choice
  const calls=[], handlers=new Map()
  class Bridge extends EventEmitter {
    constructor(){super();bridge=this}
    async request(method,p){calls.push([method,p.ticket,p.approve])}
  }
  const electron={app:{isPackaged:true},ipcMain:{handle:(key,fn)=>handlers.set(key,fn)}}
  const panel={openReview:(_,review)=>({
    ticket:review.ticket,result:new Promise(resolve=>{choice=resolve}),cancel:()=>choice(false)
  })}
  const mod={exports:{}}
  vm.runInNewContext(read('bridge-panel.js'),{module:mod,__dirname:dir,process:{resourcesPath:dir},
    require:id=>id==='electron'?electron:id==='./approval-window'?panel:id==='./bridge'?{Bridge}:id==='./package.json'?{main:'product-main.js'}:require(id)})
  mod.exports.bridgePanel(dir)
  const [review]=bridge.listeners('tool-review')
  const pending=review({ticket:'A',summary:{}})
  await review({ticket:'B',summary:{}})
  bridge.emit('tool-review-closed',{ticket:'B'})
  choice(true)
  await pending
  for(const event of ['tool-review-closed','offline','change']){
    const waiting=review({ticket:event,summary:{}})
    bridge.emit(event,{ticket:event})
    choice(true)
    await waiting
    assert.deepEqual(calls.at(-1),['toolsDecision',event,false])
  }
  assert.deepEqual(calls.slice(0,2),[['toolsDecision','B',false],['toolsDecision','A',true]])
  assert.equal(handlers.has('bridge-toolsDecision'),false)
  assert.equal(handlers.has('review-choice'),false)
})

test('external approval comes only from Main and defaults to rejection',async()=>{
  let bridge, answer=0
  const calls=[], handlers=new Map()
  class Bridge extends EventEmitter {
    constructor(){super();bridge=this}
    async request(method,p){calls.push([method,p.ticket,p.approve])}
  }
  const electron={app:{isPackaged:true},ipcMain:{handle:(key,fn)=>handlers.set(key,fn)},
    dialog:{showMessageBox:async options=>{
      assert.equal(options.defaultId,0)
      assert.equal(options.cancelId,0)
      return {response:answer}
    }}}
  const mod={exports:{}}
  vm.runInNewContext(read('bridge-panel.js'),{module:mod,__dirname:dir,process:{resourcesPath:dir},
    require:id=>id==='electron'?electron:id==='./bridge'?{Bridge}:id==='./package.json'?{main:'product-main.js'}:require(id)})
  mod.exports.bridgePanel(dir)
  const [review]=bridge.listeners('tool-review')
  await review({ticket:'a'})
  answer=1
  await review({ticket:'b'})
  await review({ticket:'c',label:'\u202e'})
  assert.deepEqual(calls,[['toolsDecision','a',false],['toolsDecision','b',true],['toolsDecision','c',false]])
  assert.equal(handlers.has('bridge-toolsDecision'),false)
  assert.throws(()=>handlers.get('bridge-windowControls')({},'startup',true),/unauthorized_frame/)
  for(const method of ['toolsState','toolsGrant','toolsRevoke','toolsAgent'])
    await assert.rejects(handlers.get('bridge-'+method)({},{}),/unauthorized_frame/)
})

test('memo IPC restricted to Global main frame, exact requests and five named methods', async()=>{
  const handlers=new Map(), worlds={}, calls=[]
  const electron={app:{isPackaged:true},ipcMain:{handle:(key,fn)=>handlers.set(key,fn)},
    ipcRenderer:new EventEmitter(),contextBridge:{exposeInMainWorld:(key,value)=>{worlds[key]=value}}}
  class Bridge extends EventEmitter {
    online=true
    hello={contract:2}
    async request(method,p){
      calls.push(method)
      if(method==='setDayStatus'){
        assert.match(p.operation,/^[a-f0-9-]{36}$/)
        return {changed:false}
      }
      return true
    }
  }
  const mod={exports:{}}
  const context={module:mod,__dirname:dir,process:{resourcesPath:dir,argv:['--calendar-product','--global-client']},
    require:id=>id==='electron'?electron:id==='./bridge'?{Bridge}:id==='./package.json'?{main:'product-main.js'}:require(id)}
  vm.runInNewContext(read('bridge-panel.js'),context)
  vm.runInNewContext(read('bridge-preload.js'),context)
  const panel=mod.exports.bridgePanel(dir)
  const url=require('node:url').pathToFileURL(path.join(dir,'calendar','dist','index.html')).href
  const win=()=>({isDestroyed:()=>false,webContents:{mainFrame:{url}}})
  const owner=win(), compact=win()
  panel.attachCompact(compact)
  panel.attachGlobal(owner)
  const invoke=(method,p,w=owner,frame=w.webContents.mainFrame)=>
    handlers.get('bridge-'+method)({sender:w.webContents,senderFrame:frame},p)
  const id='a'.repeat(32), base={session:id,epoch:id,operation:id}, create={...base,expectedRevision:0,content:'你好'}
  assert.deepEqual(Object.keys(worlds.calendarMemos).sort(),['memoCreate','memoDelete','memoReceipt','memoState','memoUpdate','onExternalCreate'])
  const notices=[]
  const off=worlds.calendarMemos.onExternalCreate((...args)=>notices.push(args))
  electron.ipcRenderer.emit('memo-change',{},'private')
  off()
  electron.ipcRenderer.emit('memo-change',{})
  assert.deepEqual(notices,[[]])
  assert.equal(handlers.has('bridge-toolsDecision'),false)
  await assert.rejects(invoke('memoState',{},compact),/unauthorized_frame/)
  await assert.rejects(invoke('memoState',{},owner,{url}),/unauthorized_frame/)
  for(const extra of [{cursor:{}},{expectedRevision:-1},{content:'x'.repeat(2001)},{operation:'bad'}])
    await assert.rejects(invoke('memoCreate',{...create,...extra}),/invalid_params/)
  await invoke('memoState',{})
  await invoke('memoCreate',create)
  await invoke('memoUpdate',{...create,id})
  await invoke('memoDelete',{...base,id,expectedRevision:1})
  await invoke('memoReceipt',base)
  assert.deepEqual(calls.sort(),['memoCreate','memoDelete','memoReceipt','memoState','memoUpdate'])
  assert.equal(typeof worlds.bridge.timeRange,'function')
  const range={fromDate:'2027-01-04',toDateExclusive:'2027-01-11',zone:'Asia/Shanghai',
    cursor:{session:id,epoch:id,seq:0,revision:{session:'calendar',generation:1}}}
  await assert.rejects(invoke('timeRange',range,compact),/unauthorized_frame/)
  await assert.rejects(invoke('timeRange',range,owner,{url}),/unauthorized_frame/)
  await assert.rejects(invoke('timeRange',{...range,working:[]}),/invalid_params/)
  await assert.rejects(invoke('timeRange',{...range,toDateExclusive:'2027-01-12'}),/invalid_range/)
  await invoke('timeRange',range)
  Object.assign(range.cursor.revision,{epoch:id,handle:id})
  await invoke('timeRange',range)
  for(const [method,args] of [['timeViews',{date:range.fromDate,mode:'flow'}],['timeSearch',{text:'sample'}]]){
    const request={...args,page:0,zone:range.zone,cursor:range.cursor}
    assert.equal(typeof worlds.bridge[method],'function')
    await assert.rejects(invoke(method,request,compact),/unauthorized_frame/)
    await assert.rejects(invoke(method,{...request,page:-1}),/invalid_page/)
    await invoke(method,request)
    assert.ok(calls.includes(method))
  }
  const day={date:range.fromDate,end:range.fromDate,status:'leave',cursor:range.cursor}
  assert.equal(await invoke('setDayStatus',day),false)
  await assert.rejects(invoke('setDayStatus',{...day,operation:'injected'}),/invalid_params/)
  range.cursor.revision.handle='bad'
  await assert.rejects(invoke('setDayStatus',day),/invalid_cursor/)
  await assert.rejects(invoke('timeRange',range),/invalid_cursor/)
  assert.equal(calls.filter(m=>m==='timeRange').length,2)
})

test('product time editor requires the live writable owner and only accepts named main-frame calls', async()=>{
  const handlers=new Map(),calls=[]
  let backend
  class Bridge extends EventEmitter {
    constructor(){super();backend=this}
    online=true
    hello={version:1}
    async request(name,p){
      calls.push(name)
      if(name==='timeEditorSave')throw Error('execution_uncertain')
      return p.eventId
    }
  }
  const mod={exports:{}}
  const main={app:{isPackaged:true},ipcMain:{handle:(name,fn)=>handlers.set(name,fn)}}
  vm.runInNewContext(read('bridge-panel.js'),{module:mod,__dirname:dir,Buffer,process:{resourcesPath:dir},
    require:id=>id==='electron'?main:id==='./bridge'?{Bridge}:id==='./package.json'?{main:'product-main.js'}:require(id)})
  const panel=mod.exports.bridgePanel(dir)
  const url=require('node:url').pathToFileURL(path.join(dir,'calendar','dist','index.html')).href
  function client(role){
    const world={},ipc=new EventEmitter(),frame={url},sender={mainFrame:frame}
    const win={isDestroyed:()=>false,webContents:sender}
    const event={sender,senderFrame:frame}
    ipc.invoke=(key,...args)=>handlers.get(key)(event,...args)
    const electron={ipcRenderer:ipc,contextBridge:{exposeInMainWorld:(key,value)=>{world[key]=value}}}
    vm.runInNewContext(read('bridge-preload.js'),{process:{argv:['--calendar-product','--'+role+'-client']},
      require:id=>id==='electron'?electron:require(id)})
    return {win,event,ipc,...world}
  }
  const global=client('global'),compact=client('compact')
  panel.attachGlobal(global.win)
  panel.attachCompact(compact.win)
  assert.equal(client('settings').timeDesktop,undefined)
  assert.equal(compact.timeDesktop.grid,undefined)
  const session='a'.repeat(32), epoch='b'.repeat(32)
  const cursor={session,epoch,seq:0,revision:{session:'calendar',generation:2,epoch,handle:session}}
  const p={cursor,eventId:'old'}, api=global.timeDesktop
  await global.bridge.connect()
  assert.equal(api.session(),null)
  await assert.rejects(api.read(p),/time_edit_unavailable/)
  backend.hello={contract:2,readOnly:true,zone:'Asia/Shanghai',cursor}
  await global.bridge.connect()
  assert.equal(api.session().readOnly,true)
  await assert.rejects(api.save({...p,operation:'save',draft:{}}),/time_edit_unavailable/)
  backend.hello.readOnly=false
  await global.bridge.connect()
  assert.equal(api.session().session,session)
  const editor=handlers.get('bridge-timeEditor')
  await assert.rejects(editor({...global.event,senderFrame:{url}},'read',p),/unauthorized_frame/)
  await assert.rejects(editor(compact.event,'grid',{}),/unauthorized_frame/)
  await assert.rejects(editor(global.event,'storageApply',{}),/invalid_params/)
  await assert.rejects(api.read({...p,extra:1}),/invalid_params/)
  await assert.rejects(api.remove({...p,operation:'remove',confirm:false}),/invalid_params/)
  await assert.rejects(api.read({...p,cursor:{...cursor,revision:{session:'calendar',generation:2}}}),/invalid_cursor/)
  const other='c'.repeat(32)
  await assert.rejects(api.read({...p,cursor:{...cursor,epoch:other,revision:{...cursor.revision,epoch:other}}}),/invalid_cursor/)
  assert.deepEqual(calls,[])
  assert.equal(await compact.timeDesktop.read(p),'old')
  await api.grid({cursor,target:'old',start:0,end:1})
  await assert.rejects(api.save({...p,draft:{},operation:'save'}),/execution_uncertain/)
  backend.online=false
  global.ipc.emit('bridge-offline')
  assert.equal(api.session(),null)
  await assert.rejects(api.read(p),/time_edit_unavailable/)
  assert.deepEqual(calls,['timeEditorRead','timeGridDraft','timeEditorSave'])
})

test('file operations require native consent, reviewed identity and a single apply',async()=>{
  const calls=[]
  const handlers=new Map()
  const profile=path.resolve('synthetic-profile'), source=path.resolve('backup.dcalbackup')
  let cancel=true, answer=0, reviewedSource=source, failure='', timeSchema
  const owner={isDestroyed:()=>false,webContents:{
    mainFrame:{url:require('node:url').pathToFileURL(path.join(dir,'calendar','dist','index.html')).href},
    reload:()=>calls.push('reload')
  }}
  class Bridge extends EventEmitter {
    async request(method,p){
      calls.push(method)
      if(method==='storageReview')return {profile,source:reviewedSource,storage:'SQLite',timeSchema}
      if(method==='storageApply'&&failure)throw Error(failure)
      if(method==='backupTo')assert.equal(p.path,source)
      return true
    }
    async stop(){calls.push('stop')}
  }
  const dialog={
    showSaveDialog:async()=>({canceled:cancel,filePath:source}),
    showOpenDialog:async()=>({canceled:cancel,filePaths:[source]}),
    async showMessageBox(parent,options){
      assert.equal(parent,owner)
      calls.push(options.type)
      if(options.type==='warning'){
        assert.equal(options.cancelId,0)
        assert.equal(options.defaultId,0)
        for(const text of [profile,source,'SQLite','保护副本','待确认'])assert.ok(options.detail.includes(text))
        assert.equal(options.detail.includes('重新配对'),timeSchema===2)
      }
      return {response:answer}
    }
  }
  const electron={app:{isPackaged:true},dialog,BrowserWindow:{fromWebContents:()=>owner},
    ipcMain:{handle:(name,handler)=>handlers.set(name,handler)}}
  const mod={exports:{}}
  vm.runInNewContext(read('bridge-panel.js'),{module:mod,__dirname:dir,process:{resourcesPath:dir},
    require:id=>id==='electron'?electron:id==='./bridge'?{Bridge}:id==='./package.json'?{main:'product-main.js'}:require(id)})
  mod.exports.bridgePanel(dir).attachCompact(owner)
  const invoke=action=>handlers.get('bridge-manageFile')({sender:owner.webContents,senderFrame:owner.webContents.mainFrame},{action})
  for(const action of ['restore','backup','import'])assert.equal(await invoke(action),false)
  assert.deepEqual(calls,[])
  cancel=false
  assert.equal(await invoke('backup'),true)
  assert.deepEqual(calls.splice(0),['backupTo'])
  assert.equal(await invoke('restore'),false)
  assert.deepEqual(calls.splice(0),['storageReview','warning'])
  for(const value of ['',path.resolve('other.dcalbackup')]){
    reviewedSource=value
    await assert.rejects(invoke('restore'),/无法核实/)
    assert.deepEqual(calls.splice(0),['storageReview'])
  }
  reviewedSource=source
  timeSchema=2
  answer=1
  assert.equal(await invoke('restore'),true)
  assert.deepEqual(calls.splice(0),['storageReview','warning','storageApply','stop','reload'])
  for(const [reason,expected] of [['unknown result',/unknown result/],
    ['profile_changed_since_review',/档案有新变动/],['execution_uncertain',/不要重复提交/]]){
    failure=reason
    await assert.rejects(invoke('restore'),expected)
    assert.deepEqual(calls.splice(0),['storageReview','warning','storageApply','error','stop','reload'])
  }
})

test('preload live appearance mirror survives unmounted React and cleans system listeners',()=>{
  const electron={
    app:{isPackaged:true},
    ipcRenderer:new EventEmitter(),
    contextBridge:{exposeInMainWorld:(name,value)=>{worlds[name]=value}}
  }
  const worlds={}
  const doc={documentElement:{dataset:{}}}
  const ctx={
    document:doc,
    process:{argv:['--calendar-product','--compact-client','--initial-theme=modern','--initial-appearance-mode=system','--initial-color-mode=light','--initial-system-mode=light','--initial-compact-density=standard']},
    require:id=>id==='electron'?electron:require(id)
  }
  vm.runInNewContext(read('bridge-preload.js'),ctx)
  assert.deepEqual(JSON.parse(JSON.stringify(worlds.calendarSettings.currentAppearanceHint())),{
    theme:'modern',appearance_mode:'system',color_mode:'light',compact_density:'standard'
  })
  assert.equal(doc.documentElement.dataset.density,'standard')
  assert.equal(worlds.calendarSettings.systemColorMode(),'light')

  // Simulate hidden window (0 React subscribers) receiving OS & theme/density updates
  electron.ipcRenderer.emit('system-color-mode',{},'dark')
  electron.ipcRenderer.emit('appearance-change',{}, {theme:'slate',appearance_mode:'system',compact_density:'spacious'})
  assert.deepEqual(JSON.parse(JSON.stringify(worlds.calendarSettings.currentAppearanceHint())),{
    theme:'slate',appearance_mode:'system',color_mode:'dark',compact_density:'spacious'
  })
  assert.equal(doc.documentElement.dataset.density,'spacious')
  assert.equal(worlds.calendarSettings.systemColorMode(),'dark')

  // Global client must NOT attach data-density to root documentElement; Settings and Agent DO apply data-material
  const globalDoc={documentElement:{dataset:{}}}
  vm.runInNewContext(read('bridge-preload.js'),{
    document:globalDoc,
    process:{argv:['--calendar-product','--global-client','--initial-theme=modern','--initial-appearance-mode=light','--initial-color-mode=light','--initial-system-mode=light','--initial-compact-density=spacious']},
    require:id=>id==='electron'?({app:{isPackaged:true},ipcRenderer:new EventEmitter(),contextBridge:{exposeInMainWorld(){}}}):require(id)
  })
  assert.equal(globalDoc.documentElement.dataset.density,undefined)

  for(const clientFlag of ['--settings-client','--agent-client']){
    const cElectron={app:{isPackaged:true},ipcRenderer:new EventEmitter(),contextBridge:{exposeInMainWorld(){}}}
    const cDoc={documentElement:{dataset:{}}}
    vm.runInNewContext(read('bridge-preload.js'),{
      document:cDoc,
      process:{argv:['--calendar-product',clientFlag,'--initial-theme=slate','--initial-appearance-mode=light','--initial-color-mode=light','--initial-system-mode=light','--initial-material=frosted']},
      require:id=>id==='electron'?cElectron:require(id)
    })
    assert.equal(cDoc.documentElement.dataset.material,'frosted',clientFlag+' should start frosted')
    cElectron.ipcRenderer.emit('calendar-material',{},'unsupported')
    assert.equal(cDoc.documentElement.dataset.material,'solid',clientFlag+' must fall back to solid')
    cElectron.ipcRenderer.emit('calendar-material',{},'frosted')
    assert.equal(cDoc.documentElement.dataset.material,'frosted',clientFlag+' recovers frosted')
  }

  // Subscribe & unsubscribe verifies cleanup drops callbacks cleanly
  const seen=[]
  const off=worlds.calendarSettings.onSystemColorMode(mode=>seen.push(mode))
  electron.ipcRenderer.emit('system-color-mode',{},'light')
  assert.deepEqual(seen,['light'])
  off()
  electron.ipcRenderer.emit('system-color-mode',{},'dark')
  assert.deepEqual(seen,['light'])
})

test('weather preload limits management to settings and removes listener',()=>{
  for(const mode of ['compact','global','settings','agent']){
    const worlds={},ipcRenderer=new EventEmitter()
    const electron={ipcRenderer,contextBridge:{exposeInMainWorld:(key,value)=>{worlds[key]=value}}}
    vm.runInNewContext(read('bridge-preload.js'),{process:{argv:['--calendar-product','--'+mode+'-client']},
      require:id=>id==='electron'?electron:require(id)})
    assert.deepEqual(Object.keys(worlds.calendarTools??{}).sort(),mode==='settings'
      ? ['toolsAgent','toolsGrant','toolsRevoke','toolsState'] : [])
    const api=worlds.calendarWeather
    if(mode==='agent'){assert.equal(api,undefined);continue}
    assert.equal('saveWeather' in api,mode==='settings')
    assert.equal('weatherSearch' in api,mode==='settings')
    let calls=0
    const off=api.onChanged(()=>calls++)
    ipcRenderer.emit('weather-change')
    off()
    ipcRenderer.emit('weather-change')
    assert.equal(calls,1)
    assert.equal(ipcRenderer.listenerCount('weather-change'),0)
  }
})

test('independent settings and chat windows defer show until ready-to-show and respect early close or hide',async t=>{
  const created=[]
  class MockWindow extends EventEmitter{
    constructor(opts){
      super()
      this.opts=opts
      this.shown=0
      this.focused=0
      this.bgCalls=[]
      this.sent=[]
      this.destroyed=false
      this.menuRemoved=false
      this.webContents=Object.assign(new EventEmitter(),{setWindowOpenHandler(){},send:(ch,v)=>this.sent.push([ch,v])})
      created.push(this)
    }
    isDestroyed(){return this.destroyed}
    isMinimized(){return false}
    show(){this.shown++}
    focus(){this.focused++}
    setBackgroundColor(bg){this.bgCalls.push(bg)}
    removeMenu(){this.menuRemoved=true}
    loadFile(){}
  }
  const handlers=new Map()
  const electron={app:{isPackaged:false},BrowserWindow:MockWindow,ipcMain:{handle:(n,h)=>handlers.set(n,h)}}
  let appState={theme:'slate',appearanceMode:'dark',colorMode:'dark',systemColorMode:'light',backgroundColor:'#141c2b'}
  let closing=false, matState='frosted', auxSyncs=0
  const mod={exports:{}}
  class MockBridge extends EventEmitter{online=true;async request(method){return method} async stop(){}}
  vm.runInNewContext(read('bridge-panel.js'),{
    module:mod,__dirname:dir,process:{resourcesPath:dir,env:{LOCALAPPDATA:dir}},setTimeout,clearTimeout,
    require:id=>id==='electron'?electron:id==='./bridge'?{Bridge:MockBridge}:id==='./package.json'?{main:'main.js'}:require(id)
  })
  const panel=mod.exports.bridgePanel(path.join(dir,'DesktopCalendarDev'),undefined,true,{
    windowAppearance:()=>appState,
    materialState:()=>matState,
    syncAuxiliaryMaterial:()=>{auxSyncs++},
    isClosing:()=>closing
  })
  t.after(()=>panel.stop())

  panel.openSettings('2026-12-14')
  const sWin=created[0]
  const sender=sWin.webContents
  sender.mainFrame={url:require('node:url').pathToFileURL(path.join(dir,'calendar','dist','index.html')).href}
  const grant=handlers.get('bridge-toolsGrant')
  const pair={kind:'cli',label:'QA',scopes:['events.read']}
  const frame={sender,senderFrame:sender.mainFrame}
  assert.throws(()=>handlers.get('bridge-windowControls')({...frame,senderFrame:{...sender.mainFrame}},'read'),/unauthorized_frame/)
  assert.equal(await grant(frame,pair),'toolsGrant')
  assert.equal((await handlers.get('bridge-toolsState')(frame,{})).development,true)
  await assert.rejects(grant({...frame,senderFrame:{...sender.mainFrame}},pair),/unauthorized_frame/)
  for(const invalid of [{...pair,ticket:'x'},{...pair,scopes:['events.update']},{...pair,scopes:['admin']}])
    await assert.rejects(grant(frame,invalid),/invalid_arguments/)
  const save=handlers.get('bridge-saveWeather')
  const disable={version:'a'.repeat(32),choice:''}
  assert.equal(await save({sender,senderFrame:sender.mainFrame},disable),'saveWeather')
  await assert.rejects(save({sender,senderFrame:sender.mainFrame},{...disable,latitude:23}),/invalid_params/)
  await assert.rejects(save({sender,senderFrame:{...sender.mainFrame}},disable),/unauthorized_frame/)
  assert.equal(sWin.opts.show,false)
  assert.equal(sWin.opts.backgroundColor,'#141c2b')
  assert.ok(sWin.opts.webPreferences.additionalArguments.includes('--initial-color-mode=dark'))
  assert.ok(sWin.opts.webPreferences.additionalArguments.includes('--initial-material=frosted'))
  assert.equal(auxSyncs,1)
  assert.equal(panel.auxiliaryWindows().length,1)
  assert.equal(panel.auxiliaryWindows()[0],sWin)
  sWin.webContents.emit('did-finish-load')
  assert.deepEqual(sWin.sent,[['calendar-material','frosted']])
  assert.equal(sWin.shown,0)
  sWin.emit('ready-to-show')
  assert.equal(sWin.shown,1)
  assert.equal(sWin.focused,1)

  panel.syncWindowBackgrounds('#1e1d1a')
  panel.syncWindowBackgrounds('#1e1d1a')
  assert.deepEqual(sWin.bgCalls,['#1e1d1a'])

  // Recreate after close picks up updated appearance background
  sWin.destroyed=true
  sWin.emit('closed')
  assert.equal(auxSyncs,2)
  assert.equal(panel.auxiliaryWindows().length,0)
  appState={theme:'modern',appearanceMode:'light',colorMode:'light',systemColorMode:'light',backgroundColor:'#f3f1ec'}
  matState='solid'
  panel.openSettings('2026-12-14')
  assert.equal(created[1].opts.backgroundColor,'#f3f1ec')
  assert.ok(created[1].opts.webPreferences.additionalArguments.includes('--initial-material=solid'))
  created[1].emit('ready-to-show')

  // Early hide before ready-to-show suppresses delayed show
  matState='frosted'
  panel.openChat('session_1234567890abcdef')
  const cWin=created[2]
  assert.equal(cWin.opts.title,'日历 AI 助理 · 桌面月历')
  assert.equal(cWin.opts.frame,false)
  assert.equal(cWin.opts.minWidth,400)
  assert.equal(cWin.opts.minHeight,480)
  assert.equal(cWin.opts.autoHideMenuBar,true)
  assert.equal(cWin.menuRemoved,true)
  assert.ok(cWin.opts.webPreferences.additionalArguments.includes('--initial-material=frosted'))
  cWin.webContents.emit('did-finish-load')
  assert.deepEqual(cWin.sent,[['calendar-material','frosted']])
  assert.equal(panel.auxiliaryWindows().length,2)
  cWin.emit('hide')
  cWin.emit('ready-to-show')
  assert.equal(cWin.shown,0)
})

test('preload compactShell allows maximize only for --global-client',()=>{
  for(const flag of ['--compact-client','--global-client']){
    const sent=[], worlds={}
    const electron={
      app:{isPackaged:true},
      ipcRenderer:Object.assign(new EventEmitter(),{send:(ch,a)=>sent.push([ch,a])}),
      contextBridge:{exposeInMainWorld:(name,value)=>{worlds[name]=value}}
    }
    vm.runInNewContext(read('bridge-preload.js'),{
      process:{argv:['--calendar-product',flag]},
      require:id=>id==='electron'?electron:require(id)
    })
    worlds.compactShell.act('maximize')
    worlds.compactShell.act('hide')
    if(flag==='--global-client'){
      assert.deepEqual(sent,[['lab-action','maximize'],['lab-action','hide']])
    }else{
      assert.deepEqual(sent,[['lab-action','hide']])
    }
  }
})
