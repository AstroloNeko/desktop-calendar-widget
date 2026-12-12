const test = require('node:test')
const assert = require('node:assert/strict')
const {EventEmitter} = require('node:events')
const {readFileSync} = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')

// Run the actual Main script without Electron, native handles, file writes or child processes.
function shell() {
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
    'node:path':path,'node:fs':{mkdirSync(){},readFileSync:()=>'{}',appendFileSync(){}},
    'node:child_process':{spawn:(file,args)=>{
      calls.push({file,args})
      child=Object.assign(new EventEmitter(),{unref(){}})
      return child
    }},
    './shortcut-bindings':require('./shortcut-bindings'),
    './tray-badge':{createTrayBadgeController:()=>({initialIcon(){},attachTray(){}})},
    './instance-guard':{reserveApplication:async()=>{throw Error('installer active')}}
  }
  const ctx=vm.createContext({require:id=>{assert.ok(Object.hasOwn(modules,id),id);return modules[id]},
    process:{platform:'win32',pid:123,execPath:path.resolve('DesktopCalendar.exe'),
      resourcesPath:'resources',argv:[],env:{APPDATA:'synthetic'}},clearTimeout,setImmediate})
  vm.runInContext(readFileSync(path.join(process.env.RC_BRIDGE_TEST_DIR || __dirname,'main.js'),'utf8'),ctx)
  const run=source=>vm.runInContext(source,ctx)
  return {ctx,app,calls,run,child:()=>child}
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
  ctx.win={isDestroyed:()=>false,getBounds:()=>({}),getSize:()=>[372,498],getPosition:()=>[-200,300],
    setResizable:b=>sizes.push(b),setBounds:b=>sizes.push({...b})}
  run('resizeCompact(win,true)')
  assert.deepEqual(sizes,[true,{x:-372,y:0,width:372,height:620},false])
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
