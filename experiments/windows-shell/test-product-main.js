const test = require('node:test')
const assert = require('node:assert/strict')
const {EventEmitter} = require('node:events')
const {readFileSync} = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')

// Run the actual Main script without Electron, native handles, file writes or child processes.
function shell(savedGeometry='{}') {
  const calls = []
  const app = Object.assign(new EventEmitter(), {
    isPackaged:true, setName(){}, setPath(){}, requestSingleInstanceLock:()=>true,
    isReady:()=>true, whenReady:()=>new Promise(()=>{}), quit:()=>calls.push('quit')
  })
  class Tray extends EventEmitter {
    setContextMenu(menu){this.menu=menu}
    destroy(){calls.push('destroy')}
  }
  const electron = {app, Tray, Menu:{buildFromTemplate:items=>items},
    globalShortcut:{unregisterAll:()=>calls.push('unregister')},
    ipcMain:{on(){},handle(){}},screen:{getDisplayMatching:()=>({workArea:{x:-1600,y:0,width:1600,height:620}})}}
  let child
  const modules = {
    electron, './package.json':{main:'product-main.js'},
    'node:path':path,'node:fs':{mkdirSync(){},readFileSync:()=>savedGeometry,appendFileSync(){}},
    'node:child_process':{spawn:(file,args)=>{
      calls.push({file,args})
      child=Object.assign(new EventEmitter(),{unref(){}})
      return child
    }},
    './edge-panel':require('./edge-panel'),
    './shortcut-bindings':require('./shortcut-bindings'),
    './tray-badge':{createTrayBadgeController:()=>({initialIcon(){},attachTray(){}})},
    './instance-guard':{reserveApplication:async()=>{throw Error('installer active')}}
  }
  const ctx=vm.createContext({require:id=>{assert.ok(Object.hasOwn(modules,id),id);return modules[id]},
    process:{platform:'win32',pid:123,execPath:path.resolve('DesktopCalendar.exe'),
      resourcesPath:'resources',argv:[],env:{APPDATA:'synthetic'}},clearTimeout,setImmediate})
  vm.runInContext(readFileSync(path.join(process.env.RC_BRIDGE_TEST_DIR || __dirname,'main.js'),'utf8'),ctx)
  const run=source=>vm.runInContext(source,ctx)
  return {ctx,app,calls,run,modules,child:()=>child}
}

test('installer exclusion precedes creation of windows and Runtime',async()=>{
  const {run}=shell()
  await assert.rejects(run('start()'),/installer active/)
  assert.equal(run('wins.size'),0)
  assert.equal(run('backendPanel'),undefined)
})

test('tray visibility, inactive restore, global focus and shutdown order',async()=>{
  const {ctx,app,calls,run}=shell()
  ctx.record=v=>calls.push(v)
  run(`sample=()=>{}
    for(const key of ['compact','global'])wins.set(key,{
      hide:()=>record(key+' hide'), showInactive:()=>record(key+' inactive'),
      show:()=>record(key+' show'),focus:()=>record(key+' focus'),isFocused:()=>false,
      isDestroyed:()=>false,getNormalBounds:()=>({x:1,y:2})
    })
    ready=true
    makeTray()`)
  const tray=run('tray')
  const click=label=>tray.menu.find(i=>i.label===label).click()
  click('隐藏')
  click('显示 Compact')
  click('打开 Global')
  tray.emit('double-click')
  assert.deepEqual(calls,['compact hide','compact inactive','compact hide','global show','global focus','global show','global focus'])
  calls.length=0
  run(`backendPanel={running:true,stop:async bounds=>{record(Object.keys(bounds).join(','));backendPanel.running=false}}
       releaseGuard=()=>record('release')`)
  app.emit('before-quit',{preventDefault:()=>calls.push('prevent')})
  await new Promise(setImmediate)
  app.emit('before-quit',{})
  assert.deepEqual(calls,['prevent','compact,global','release','quit','unregister','destroy'])
})

test('Compact clamps to a small negative-coordinate display and re-locks the size',()=>{
  const {ctx,run}=shell()
  const sizes=[]
  ctx.win={isDestroyed:()=>false,getBounds:()=>({x:-200,y:300,width:372,height:560}),getSize:()=>[372,560],getPosition:()=>[-200,300],
    setResizable:b=>sizes.push(b),setBounds:b=>sizes.push({...b})}
  run('resizeCompact(win,true)')
  assert.deepEqual(sizes,[true,{x:-372,y:0,width:372,height:620},false])
  sizes.length=0
  run('resizeCompact(win,false)')
  assert.deepEqual(sizes,[true,{x:-372,y:60,width:372,height:560},false])
})

test('only successful staged updater spawn requests exit',async()=>{
  const {run,child,calls}=shell()
  const launch=()=>run("installUpdate({updater:'staged.exe',archive:'verified.zip'})")
  const failed=launch()
  child().emit('error',Error('refused'))
  await assert.rejects(failed,/refused/)
  assert.equal(calls.length,1)
  const ok=launch()
  child().emit('spawn')
  await ok
  await new Promise(setImmediate)
  assert.equal(calls[1].file,'staged.exe')
  assert.deepEqual([...calls[1].args],['--archive','verified.zip','--install-dir',process.cwd(),'--pid','123','--executable','DesktopCalendar.exe'])
  assert.equal(calls[2],'quit')
})

test('Main syncs nativeTheme, Solid window backgrounds, system mode, and cleans listener on quit',async()=>{
  const calls=[]
  const created=[]
  let osDark=false,themeSource='system'
  const nativeTheme=new (class extends EventEmitter{
    get themeSource(){return themeSource}
    set themeSource(v){themeSource=v}
    get shouldUseDarkColors(){return themeSource==='system'?osDark:themeSource==='dark'}
  })()
  const app=Object.assign(new EventEmitter(),{
    isPackaged:true,setName(){},setPath(){},setAppUserModelId(){},requestSingleInstanceLock:()=>true,
    isReady:()=>true,whenReady:()=>new Promise(()=>{}),quit:()=>calls.push('quit')
  })
  class Tray extends EventEmitter{
    setContextMenu(menu){this.menu=menu}
    destroy(){calls.push('tray-destroy')}
  }
  class MockWindow extends EventEmitter{
    constructor(opts){
      super()
      this.opts=opts
      this.bgCalls=[]
      this.boundsCalls=[]
      this.topCalls=[]
      this.opacityCalls=[]
      this.destroyed=false
      this.alwaysOnTop=false
      this.opacity=1
      this.webContents={setWindowOpenHandler(){},on(){},send:(ch,data)=>calls.push({send:ch,data})}
      created.push(this)
    }
    loadFile(){return Promise.resolve()}
    setAlwaysOnTop(v){this.alwaysOnTop=v;this.topCalls.push(v)}
    isAlwaysOnTop(){return this.alwaysOnTop}
    setOpacity(v){this.opacity=v;this.opacityCalls.push(v)}
    getOpacity(){return this.opacity}
    setBackgroundColor(bg){this.bgCalls.push(bg)}
    setResizable(){}
    setBounds(b){this.boundsCalls.push(b)}
    getBounds(){return {x:0,y:0,width:460,height:756}}
    getSize(){return [460,756]}
    isVisible(){return true}
    isMinimized(){return false}
    isFocused(){return false}
    show(){}
    showInactive(){}
    focus(){}
    hide(){}
    hookWindowMessage(){}
    getNativeWindowHandle(){return Buffer.alloc(8,1)}
    isDestroyed(){return this.destroyed}
  }
  const initialPrefs={
    theme:'modern',appearance_mode:'dark',window_mode:'desktop',opacity:1,
    agenda_open:true,show_holidays:true,global_pinned:false,
    assistant_hotkey:'',global_view_hotkey:'',keyboard_hotkeys:{}
  }
  const childBgs=[],systemPushes=[]
  const mockPanel={
    prepareProduct:async()=>{shellRef.seedAppearance(initialPrefs);return initialPrefs},
    attachCompact(){},attachGlobal(){},
    syncWindowBackgrounds:bg=>childBgs.push(bg),
    publishSystemColorMode:m=>systemPushes.push(m),
    running:false
  }
  let shellRef
  const electron={app,BrowserWindow:MockWindow,Tray,Menu:{buildFromTemplate:items=>items},nativeTheme,
    nativeImage:{createFromPath:()=>({})},powerMonitor:new EventEmitter(),
    globalShortcut:{unregisterAll:()=>calls.push('unregister')},
    ipcMain:{on(){},handle(){}},
    screen:Object.assign(new EventEmitter(),{getAllDisplays:()=>[{workArea:{x:0,y:0,width:1920,height:1080}}],
      getDisplayMatching:()=>({id:1,scaleFactor:1,workArea:{x:0,y:0,width:1920,height:1080}}),
      dipToScreenPoint:p=>p})}
  const modules={
    electron,'./package.json':{main:'product-main.js'},
    'node:path':path,'node:os':{release:()=>'10.0.22631'},'node:fs':{mkdirSync(){},existsSync:()=>false,readFileSync:()=>'{}',writeFileSync(){},appendFileSync(){}},
    'node:child_process':{execFile:(_f,_a,_o,cb)=>{cb?.(null,'{}','');return {kill(){}}},spawn:()=>Object.assign(new EventEmitter(),{unref(){}})},
    './shortcut-bindings':{shortcutBindings:()=>({prepare:()=>({commit(){}}),current:()=>({})})},
    './tray-badge':{createTrayBadgeController:()=>({initialIcon(){},attachTray(){}})},
    './instance-guard':{reserveApplication:async()=>()=>{}},
    './bridge-panel':{bridgePanel:(_r,_c,_a,ss)=>{shellRef=ss;return mockPanel}}
  }
  const ctx=vm.createContext({__dirname:path.resolve(process.env.RC_BRIDGE_TEST_DIR || __dirname),
    require:id=>{assert.ok(Object.hasOwn(modules,id),id);return modules[id]},
    process:{platform:'win32',pid:123,execPath:path.resolve('DesktopCalendar.exe'),versions:{electron:'45.5.0'},
      resourcesPath:'resources',argv:['--compact'],env:{APPDATA:'synthetic'}},clearTimeout,setTimeout,setImmediate,Buffer})
  vm.runInContext(readFileSync(path.join(process.env.RC_BRIDGE_TEST_DIR || __dirname,'main.js'),'utf8'),ctx)
  const run=source=>vm.runInContext(source,ctx)
  await run('start()')
  assert.equal(created.length,2)
  for(const w of created){
    assert.equal(w.opts.backgroundColor,'#1e1d1a')
    assert.ok(w.opts.webPreferences.additionalArguments.includes('--initial-theme=modern'))
    assert.ok(w.opts.webPreferences.additionalArguments.includes('--initial-appearance-mode=dark'))
    assert.ok(w.opts.webPreferences.additionalArguments.includes('--initial-color-mode=dark'))
    assert.ok(!JSON.stringify(w.opts.webPreferences.additionalArguments).includes('hotkey'))
  }
  assert.equal(nativeTheme.listenerCount('updated'),1)

  const [compactWin,globalWin]=created
  for(const w of created){w.bgCalls.length=0;w.boundsCalls.length=0;w.topCalls.length=0;w.opacityCalls.length=0}
  childBgs.length=0;systemPushes.length=0

  // Verify 4 Solid quadrant backgrounds via shellSettings.apply
  shellRef.apply({...initialPrefs,theme:'modern',appearance_mode:'light'})
  assert.equal(compactWin.bgCalls.at(-1),'#f3f1ec')
  shellRef.apply({...initialPrefs,theme:'slate',appearance_mode:'light'})
  assert.equal(compactWin.bgCalls.at(-1),'#f1f5f9')
  shellRef.apply({...initialPrefs,theme:'slate',appearance_mode:'dark'})
  assert.equal(compactWin.bgCalls.at(-1),'#141c2b')

  // Manual dark -> system while OS is light restores themeSource & pushes 'light'
  osDark=false
  systemPushes.length=0
  shellRef.apply({...initialPrefs,theme:'modern',appearance_mode:'system'})
  assert.equal(themeSource,'system')
  assert.equal(compactWin.bgCalls.at(-1),'#f3f1ec')
  assert.deepEqual(systemPushes,['light'])

  // OS switches to dark while in system -> updates ONLY backgrounds + readonly push (no bounds/pin/opacity)
  for(const w of created){w.bgCalls.length=0;w.boundsCalls.length=0;w.topCalls.length=0;w.opacityCalls.length=0}
  childBgs.length=0;systemPushes.length=0
  osDark=true
  nativeTheme.emit('updated')
  assert.deepEqual(compactWin.bgCalls,['#1e1d1a'])
  assert.deepEqual(globalWin.bgCalls,['#1e1d1a'])
  assert.deepEqual(childBgs,['#1e1d1a'])
  assert.deepEqual(systemPushes,['dark'])
  assert.deepEqual(compactWin.boundsCalls,[])
  assert.deepEqual(compactWin.topCalls,[])
  assert.deepEqual(compactWin.opacityCalls,[])

  // Duplicate same-value OS event is deduplicated
  nativeTheme.emit('updated')
  assert.equal(compactWin.bgCalls.length,1)
  assert.equal(systemPushes.length,1)

  // Manual mode ignores OS events & destroyed windows are skipped safely
  shellRef.apply({...initialPrefs,theme:'slate',appearance_mode:'light'})
  compactWin.bgCalls.length=0;systemPushes.length=0
  osDark=false
  nativeTheme.emit('updated')
  assert.deepEqual(compactWin.bgCalls,[])
  assert.deepEqual(systemPushes,[])

  globalWin.destroyed=true
  shellRef.apply({...initialPrefs,theme:'slate',appearance_mode:'system'})
  osDark=true
  nativeTheme.emit('updated')
  assert.equal(compactWin.bgCalls.at(-1),'#141c2b')

  app.emit('before-quit',{preventDefault(){}})
  await new Promise(r=>setImmediate(r))
  app.emit('before-quit',{preventDefault(){}})
  assert.equal(nativeTheme.listenerCount('updated'),0)
})

test('Global maximize/restore toggles safely, blocks Compact/untrusted senders, and preserves normal bounds',async()=>{
  const ipcHandlers=new Map(), created=[]
  let quitBounds=null
  const app=Object.assign(new EventEmitter(),{
    isPackaged:true,setName(){},setPath(){},setAppUserModelId(){},requestSingleInstanceLock:()=>true,
    isReady:()=>true,whenReady:()=>new Promise(()=>{}),quit(){}
  })
  class Tray extends EventEmitter{setContextMenu(){}destroy(){}}
  class MockWindow extends EventEmitter{
    constructor(opts){
      super()
      this.opts=opts
      this.maximized=false
      this.layerMsgs=[]
      this.bounds={x:100,y:80,width:1100,height:720}
      this.webContents={mainFrame:{url:'app://calendar'},setWindowOpenHandler(){},on(){},
        send:(ch,d)=>{if(ch==='lab-layer')this.layerMsgs.push(d)}}
      created.push(this)
    }
    loadFile(){return Promise.resolve()}
    setAlwaysOnTop(){}
    isAlwaysOnTop(){return false}
    setOpacity(){}
    getOpacity(){return 1}
    setBackgroundColor(){}
    setResizable(){}
    setBounds(){}
    getBounds(){return this.bounds}
    getNormalBounds(){return {x:100,y:80,width:1100,height:720}}
    getSize(){return [1100,720]}
    isVisible(){return true}
    isMinimized(){return false}
    isFocused(){return true}
    isMaximized(){return this.maximized}
    maximize(){this.maximized=true;this.bounds={x:0,y:0,width:1920,height:1040};this.emit('maximize')}
    unmaximize(){this.maximized=false;this.bounds={x:100,y:80,width:1100,height:720};this.emit('unmaximize')}
    show(){}
    showInactive(){}
    focus(){}
    hide(){}
    hookWindowMessage(){}
    getNativeWindowHandle(){return Buffer.alloc(8,1)}
    isDestroyed(){return false}
  }
  const initialPrefs={theme:'modern',appearance_mode:'light',window_mode:'desktop',opacity:1,
    agenda_open:true,show_holidays:true,global_pinned:false,assistant_hotkey:'',global_view_hotkey:'',keyboard_hotkeys:{}}
  const mockPanel={prepareProduct:async()=>initialPrefs,attachCompact(){},attachGlobal(){},
    syncWindowBackgrounds(){},publishSystemColorMode(){},running:true,
    stop:async b=>{quitBounds=b;mockPanel.running=false}}
  const nativeTheme=Object.assign(new EventEmitter(),{themeSource:'light',shouldUseDarkColors:false})
  const electron={app,BrowserWindow:MockWindow,Tray,Menu:{buildFromTemplate:i=>i},nativeTheme,
    nativeImage:{createFromPath:()=>({})},powerMonitor:new EventEmitter(),
    globalShortcut:{unregisterAll(){}},
    ipcMain:{on:(ch,fn)=>ipcHandlers.set(ch,fn),handle(){}},
    screen:Object.assign(new EventEmitter(),{getAllDisplays:()=>[{workArea:{x:0,y:0,width:1920,height:1080}}],
      getDisplayMatching:()=>({id:1,scaleFactor:1,workArea:{x:0,y:0,width:1920,height:1080}}),dipToScreenPoint:p=>p})}
  const modules={
    electron,'./package.json':{main:'product-main.js'},
    'node:path':path,'node:os':{release:()=>'10.0.22631'},
    'node:fs':{mkdirSync(){},existsSync:()=>false,readFileSync:()=>'{}',writeFileSync(){},appendFileSync(){}},
    'node:child_process':{execFile:(_f,_a,_o,cb)=>{cb?.(null,'{}','');return {kill(){}}},spawn:()=>Object.assign(new EventEmitter(),{unref(){}})},
    './shortcut-bindings':{shortcutBindings:()=>({prepare:()=>({commit(){}}),current:()=>({})})},
    './tray-badge':{createTrayBadgeController:()=>({initialIcon(){},attachTray(){}})},
    './instance-guard':{reserveApplication:async()=>()=>{}},
    './bridge-panel':{bridgePanel:(_r,_c,_a,ss)=>{ss.seedAppearance(initialPrefs);return mockPanel}}
  }
  const dir=path.resolve(process.env.RC_BRIDGE_TEST_DIR || __dirname)
  const ctx=vm.createContext({__dirname:dir,require:id=>modules[id],
    process:{platform:'win32',pid:123,execPath:path.resolve('DesktopCalendar.exe'),versions:{electron:'45.5.0'},
      resourcesPath:'resources',argv:['--compact'],env:{APPDATA:'synthetic'}},clearTimeout,setTimeout,setImmediate,Buffer})
  vm.runInContext(readFileSync(path.join(dir,'main.js'),'utf8'),ctx)
  await vm.runInContext('start()',ctx)
  const [compactWin,globalWin]=created
  const onAction=ipcHandlers.get('lab-action')

  // Reject maximize in Compact mode
  onAction({sender:compactWin.webContents,senderFrame:compactWin.webContents.mainFrame},'maximize')
  assert.equal(compactWin.isMaximized(),false)

  // Switch to Global & verify authorized maximize / restore & untrusted frame rejection
  onAction({sender:compactWin.webContents,senderFrame:compactWin.webContents.mainFrame},'switch')
  onAction({sender:globalWin.webContents,senderFrame:{url:'https://evil.example'}},'maximize')
  assert.equal(globalWin.isMaximized(),false)

  onAction({sender:globalWin.webContents,senderFrame:globalWin.webContents.mainFrame},'maximize')
  assert.equal(globalWin.isMaximized(),true)
  assert.deepEqual(JSON.parse(JSON.stringify(globalWin.layerMsgs.at(-1))),{pinned:false,autoLower:true,maximized:true})

  onAction({sender:globalWin.webContents,senderFrame:globalWin.webContents.mainFrame},'maximize')
  assert.equal(globalWin.isMaximized(),false)
  assert.deepEqual(JSON.parse(JSON.stringify(globalWin.layerMsgs.at(-1))),{pinned:false,autoLower:true,maximized:false})

  onAction({sender:globalWin.webContents,senderFrame:globalWin.webContents.mainFrame},'maximize')
  assert.equal(globalWin.isMaximized(),true)

  // Saving bounds while maximized preserves normalBounds (1100x720) rather than full-screen size
  app.emit('before-quit',{preventDefault(){}})
  await new Promise(r=>setImmediate(r))
  assert.deepEqual(JSON.parse(JSON.stringify(quitBounds.global)),{x:100,y:80,width:1100,height:720})
})

test('Compact 3-tier densities update width immediately with edge anchoring, workArea clamping, and no property side effects',async()=>{
  const calls=[],created=[]
  const app=Object.assign(new EventEmitter(),{
    isPackaged:true,setName(){},setPath(){},setAppUserModelId(){},requestSingleInstanceLock:()=>true,
    isReady:()=>true,whenReady:()=>new Promise(()=>{}),quit(){}
  })
  class Tray extends EventEmitter{setContextMenu(){}destroy(){}}
  class MockWindow extends EventEmitter{
    constructor(opts){
      super()
      this.opts=opts
      this.bounds={x:opts.x??0,y:opts.y??0,width:opts.width,height:opts.height}
      this.resizableState=opts.resizable
      this.resizeLog=[]
      this.boundsLog=[]
      this.topLog=[]
      this.opacityLog=[]
      this.posCalls=[]
      this.alwaysOnTop=false
      this.opacity=1
      this.webContents={mainFrame:{url:'app://calendar'},setWindowOpenHandler(){},on(){},send(ch,d){calls.push({ch,d})}}
      created.push(this)
    }
    loadFile(){return Promise.resolve()}
    setAlwaysOnTop(v){this.alwaysOnTop=v;this.topLog.push(v)}
    isAlwaysOnTop(){return this.alwaysOnTop}
    setOpacity(v){this.opacity=v;this.opacityLog.push(v)}
    getOpacity(){return this.opacity}
    setBackgroundColor(){}
    setPosition(x,y){this.posCalls.push([x,y])}
    setResizable(v){this.resizableState=v;this.resizeLog.push(v)}
    setBounds(b){this.bounds={...b};this.boundsLog.push({...b})}
    getBounds(){return {...this.bounds}}
    getSize(){return [this.bounds.width,this.bounds.height]}
    isVisible(){return true}
    isMinimized(){return false}
    isFocused(){return false}
    show(){}
    showInactive(){}
    focus(){}
    hide(){}
    hookWindowMessage(){}
    getNativeWindowHandle(){return Buffer.alloc(8,1)}
    isDestroyed(){return false}
  }
  const initialPrefs={theme:'modern',appearance_mode:'light',compact_density:'standard',window_mode:'desktop',opacity:1,
    agenda_open:true,show_holidays:true,global_pinned:false,assistant_hotkey:'',global_view_hotkey:'',keyboard_hotkeys:{}}
  let shellRef
  const mockPanel={prepareProduct:async()=>{shellRef.seedAppearance(initialPrefs);return initialPrefs},
    attachCompact(){},attachGlobal(){},syncWindowBackgrounds(){},publishSystemColorMode(){},running:false}
  const nativeTheme=Object.assign(new EventEmitter(),{themeSource:'light',shouldUseDarkColors:false})
  let activeArea={x:0,y:0,width:1920,height:1080}
  const electron={app,BrowserWindow:MockWindow,Tray,Menu:{buildFromTemplate:i=>i},nativeTheme,
    nativeImage:{createFromPath:()=>({})},powerMonitor:new EventEmitter(),globalShortcut:{unregisterAll(){}},
    ipcMain:{on(){},handle(){}},
    screen:Object.assign(new EventEmitter(),{getAllDisplays:()=>[{workArea:activeArea}],
      getDisplayMatching:()=>({id:1,scaleFactor:2,workArea:activeArea}),
      getDisplayNearestPoint:()=>({id:1,scaleFactor:2,workArea:activeArea}),dipToScreenPoint:p=>p})}
  const modules={
    electron,'./package.json':{main:'product-main.js'},
    'node:path':path,'node:os':{release:()=>'10.0.22631'},
    'node:fs':{mkdirSync(){},existsSync:()=>false,readFileSync:()=>'{}',writeFileSync(){},appendFileSync(){}},
    'node:child_process':{execFile:(_f,_a,_o,cb)=>{cb?.(null,'{}','');return {kill(){}}},spawn:()=>Object.assign(new EventEmitter(),{unref(){}})},
    './shortcut-bindings':{shortcutBindings:()=>({prepare:()=>({commit(){}}),current:()=>({})})},
    './tray-badge':{createTrayBadgeController:()=>({initialIcon(){},attachTray(){}})},
    './instance-guard':{reserveApplication:async()=>()=>{}},
    './bridge-panel':{bridgePanel:(_r,_c,_a,ss)=>{shellRef=ss;return mockPanel}}
  }
  const dir=path.resolve(process.env.RC_BRIDGE_TEST_DIR || __dirname)
  const ctx=vm.createContext({__dirname:dir,require:id=>modules[id],
    process:{platform:'win32',pid:123,execPath:path.resolve('DesktopCalendar.exe'),versions:{electron:'45.5.0'},
      resourcesPath:'resources',argv:['--compact'],env:{APPDATA:'synthetic'}},clearTimeout,setTimeout,setImmediate,Buffer})
  vm.runInContext(readFileSync(path.join(dir,'main.js'),'utf8'),ctx)
  await vm.runInContext('start()',ctx)
  const [compactWin]=created
  assert.equal(compactWin.opts.width,420)
  assert.equal(compactWin.opts.minWidth,372)
  assert.equal(compactWin.opts.resizable,false)
  assert.ok(compactWin.opts.webPreferences.additionalArguments.includes('--initial-compact-density=standard'))

  // 1. Right-edge anchoring (1920px wide, 16px right margin: x=1532, width=372)
  compactWin.bounds={x:1532,y:120,width:372,height:756}
  compactWin.resizeLog.length=0;compactWin.boundsLog.length=0;compactWin.topLog.length=0;compactWin.opacityLog.length=0
  shellRef.apply({...initialPrefs,compact_density:'standard'})
  assert.deepEqual(compactWin.boundsLog,[{x:1484,y:120,width:420,height:756}])
  shellRef.apply({...initialPrefs,compact_density:'spacious'})
  assert.deepEqual(compactWin.boundsLog.at(-1),{x:1444,y:120,width:460,height:756})
  shellRef.apply({...initialPrefs,compact_density:'compact'})
  assert.deepEqual(compactWin.boundsLog.at(-1),{x:1532,y:120,width:372,height:756})
  assert.deepEqual(compactWin.resizeLog,[true,false,true,false,true,false])
  assert.equal(compactWin.resizableState,false)
  assert.deepEqual(compactWin.posCalls,[])
  assert.deepEqual(compactWin.topLog,[])
  assert.deepEqual(compactWin.opacityLog,[])

  // 2. Left-edge anchoring (x=20, width=372 keeps left edge x=20 across standard -> spacious -> compact)
  compactWin.bounds={x:20,y:80,width:372,height:756}
  compactWin.boundsLog.length=0
  shellRef.apply({...initialPrefs,compact_density:'standard'})
  assert.deepEqual(compactWin.boundsLog,[{x:20,y:80,width:420,height:756}])
  shellRef.apply({...initialPrefs,compact_density:'spacious'})
  assert.deepEqual(compactWin.boundsLog.at(-1),{x:20,y:80,width:460,height:756})
  shellRef.apply({...initialPrefs,compact_density:'compact'})
  assert.deepEqual(compactWin.boundsLog.at(-1),{x:20,y:80,width:372,height:756})

  // 3. WorkArea clamp near negative narrow display boundary (-480..0)
  activeArea={x:-480,y:0,width:480,height:620}
  compactWin.bounds={x:-80,y:40,width:372,height:560}
  compactWin.boundsLog.length=0
  shellRef.apply({...initialPrefs,compact_density:'spacious',agenda_open:false})
  assert.deepEqual(compactWin.boundsLog,[{x:-460,y:40,width:460,height:560}])
})

test('window behavior and position lock survive independently from pin and geometry',async()=>{
  const {run,modules,ctx}=shell()
  let saved
  Object.assign(modules['node:fs'],{writeFileSync:(_,s)=>saved=JSON.parse(s),renameSync(){}})
  ctx.win={isDestroyed:()=>false,isVisible:()=>false,webContents:{send(){}}}
  run("wins.set('compact',win); pinned.add('compact'); geometry={autoLower:true,openHeight:756}")
  await run("windowControls('behavior','normal')")
  await run("windowControls('lock',true)")
  assert.deepEqual(saved,{autoLower:false,positionLocked:true,openHeight:756,edgeMode:false})
  assert.equal(run("layerPayload('compact').pinned"),true)
  await assert.rejects(run("windowControls('lock','false')"),/invalid_arguments/)
  modules['node:fs'].renameSync=()=>{throw Error('locked')}
  await assert.rejects(run("windowControls('behavior','desktop')"),/locked/)
  assert.equal(run('autoLower'),false)
})

test('startup writes serialize with tray, verify status and fail closed on helper error',async()=>{
  const {run,modules}=shell()
  let enabled=false,broken=false
  const seen=[],updates=[]
  modules['node:util']={promisify:()=>async(_,args)=>{
    const action=args[0]
    seen.push(action)
    if(broken)throw Error('other installation')
    if(action!=='--startup-status')enabled=action==='--startup-enable'
    return {stdout:JSON.stringify({enabled})}
  }}
  modules.electron.dialog={showErrorBox(){}}
  run('ready=true;backendPanel={}').publishControls=s=>updates.push(s.startup)
  await assert.rejects(run("windowControls('startup',true)"),/startup_unavailable/)
  await run("windowControls('read')")
  seen.length=updates.length=0
  await Promise.all([run("windowControls('startup',true)"),run("startupSetting('disable')")])
  assert.deepEqual(seen,['--startup-enable','--startup-status','--startup-disable','--startup-status'])
  assert.deepEqual(updates,[true,false])
  broken=true
  await assert.rejects(run("windowControls('startup',true)"),/startup_failed/)
  assert.equal(updates.at(-1),null)
})

test('edge dock and settle use agenda preference, never rounded height as open flag',()=>{
  const {modules,ctx,run}=shell()
  let policy
  modules['./edge-panel']={edgePanel:p=>{policy=p;return {}}}
  modules.electron.screen.getDisplayNearestPoint=()=>({workArea:{x:0,y:0,width:1440,height:762}})
  let actual
  ctx.win={isDestroyed:()=>false,getBounds:()=>actual,setResizable(){},setBounds:b=>actual=b}
  run("edgeMode=true;appearance={agenda_open:false,compact_density:'compact'};initEdge(win)")
  for(const expanded of [false,true,false]){
    run('appearance.agenda_open='+expanded)
    for(const h of [561,757,560]){
      actual={x:1067,y:0,width:373,height:h}
      assert.deepEqual({...policy.place(actual)},{x:1068,y:0,width:372,height:expanded?756:560})
    }
  }
})

test('agenda motion interpolates canonical DIP bounds and reverses with the window locked',()=>{
  const {ctx,run,modules}=shell()
  let time=0,frame,delay,locked=true,reduce=false
  const display=modules.electron.screen.getDisplayMatching()
  modules.electron.screen.getDisplayMatching=()=>({...display,displayFrequency:120})
  let bounds={x:-500,y:60,width:372,height:560}
  modules.electron.systemPreferences={getAnimationSettings:()=>({shouldRenderRichAnimation:true,prefersReducedMotion:reduce})}
  Object.assign(ctx,{Date:{now:()=>time},setTimeout:(fn,ms)=>{frame=fn;delay=ms;return 1},clearTimeout:()=>{frame=null},
    win:{isVisible:()=>true,isMinimized:()=>false,isDestroyed:()=>false,getBounds:()=>({...bounds}),
      setResizable:b=>{locked=!b},setBounds:b=>{assert.ok(!locked);bounds={...b};time+=3}}})
  const fold=expanded=>run('resizeCompact(win,'+expanded+',undefined,undefined,true)')
  const step=ms=>{time+=ms;frame();assert.ok(locked);assert.ok(bounds.y+bounds.height<=620)}
  fold(true)
  assert.equal(delay,8)
  step(80)
  assert.equal(delay,5)
  assert.ok(bounds.height>560&&bounds.height<620)
  fold(false);step(330)
  assert.equal(bounds.height,560)
  fold(true);step(330)
  assert.deepEqual(bounds,{x:-500,y:0,width:372,height:620})
  assert.equal(frame,null)
  reduce=true;fold(false)
  assert.equal(frame,null)
  assert.equal(bounds.height,560)
  assert.ok(locked)
})

test('0.17 rollout is once per product profile, independent of subsequent preferences',async()=>{
  const old={theme:'modern',appearance_mode:'dark',compact_density:'spacious',material:'solid',
    opacity:.75,agenda_open:false,window_mode:'pinned'}
  const initial={theme:'slate',appearance_mode:'light',compact_density:'compact',material:'frosted'}
  for(const fresh of [true,false]){
    let disk=fresh?null:{autoLower:true,positionLocked:true,x:35,global:{x:83},pinned:true}
    let staged,writes=0
    function launch(){
      const env=shell(JSON.stringify(disk||{}))
      Object.assign(env.modules['node:fs'],{writeFileSync:(_,s)=>{staged=JSON.parse(s)},renameSync:()=>{disk=staged}})
      return env
    }
    const first=launch()
    const before=disk
    const seed=first.run('shellSettings.applyInteractionDefaults')
    const result=await seed(fresh?initial:old,async patch=>{
      assert.deepEqual({...patch},initial)
      assert.equal(disk,before)
      writes++
      return {...old,...patch}
    })
    assert.equal(writes,fresh?0:1)
    assert.deepEqual(result,fresh?initial:{...old,...initial})
    assert.equal(first.run('controlsState().behavior'),'edge')
    if(!fresh){
      assert.equal(first.run('controlsState().locked'),true)
      assert.equal(first.run("pinned.has('compact')"),true)
      assert.equal(disk.x,35)
      assert.deepEqual(disk.global,{x:83})
    }
    first.ctx.win={isDestroyed:()=>false,isVisible:()=>false,webContents:{send(){}}}
    first.run("wins.set('compact',win);setBehavior('normal',false)")
    const again=launch()
    assert.equal(await again.run('shellSettings.applyInteractionDefaults')(old,assert.fail),old)
    assert.equal(again.run('controlsState().behavior'),'normal')
  }
})

test('unreadable window file and failed settings transaction never publish rollout marker',async()=>{
  const bad=shell('{')
  const prefs={theme:'modern'}
  assert.equal(await bad.run('applyInteractionDefaults')(prefs,assert.fail),prefs)
  const {modules,run}=shell()
  let published=false
  Object.assign(modules['node:fs'],{writeFileSync(){},renameSync(){published=true}})
  await assert.rejects(run('applyInteractionDefaults')(prefs,async()=>{throw Error('stale')}),/interaction_defaults_failed/)
  assert.equal(published,false)
  assert.equal(run('edgeMode'),false)
})

test('pointer exit during a docked fold hides only after the rail has settled',t=>{
  t.mock.timers.enable({apis:['Date','setTimeout']})
  const {ctx,modules,run}=shell()
  const area={x:0,y:0,width:1440,height:810}
  const display={bounds:area,workArea:area,id:1,displayFrequency:120}
  let point={x:1200,y:720},bounds={x:1068,y:0,width:372,height:756}
  let visible=true,locked=true
  modules.electron.systemPreferences={getAnimationSettings:()=>({shouldRenderRichAnimation:true})}
  Object.assign(modules.electron.screen,{getDisplayMatching:()=>display,getDisplayNearestPoint:()=>display,
    getAllDisplays:()=>[display],getCursorScreenPoint:()=>point})
  Object.assign(ctx,{Date,setTimeout,clearTimeout,win:{
    isVisible:()=>visible,isMinimized:()=>false,isDestroyed:()=>false,getBounds:()=>({...bounds}),
    setResizable:b=>{locked=!b},setBounds:b=>{assert.ok(!locked);bounds={...b}},
    hide:()=>{visible=false},showInactive:()=>{visible=true}
  }})
  run("tray={};ready=true;edgeMode=true;appearance={agenda_open:true};initEdge(win)")
  t.after(()=>run('edge.dispose()'))
  run("appearance.agenda_open=false;resizeCompact(win,false,undefined,undefined,true)")
  t.mock.timers.tick(90)
  assert.ok(bounds.height<756&&bounds.height>560)
  point={x:100,y:600}
  run('edge.leave()')
  t.mock.timers.tick(260)
  assert.equal(bounds.height,560)
  assert.ok(locked&&visible)
  t.mock.timers.tick(499)
  assert.ok(visible)
  t.mock.timers.tick(1)
  t.mock.timers.tick(220)
  assert.ok(!visible&&locked)
  run('edge.reset(true)')
  assert.ok(visible)
  assert.deepEqual(bounds,{x:1068,y:0,width:372,height:560})
})
