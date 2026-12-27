const {app,BrowserWindow,ipcMain}=require('electron')
const {spawn}=require('node:child_process')
const path=require('node:path'),fs=require('node:fs'),os=require('node:os')
const {pathToFileURL}=require('node:url')
const shell=path.resolve(__dirname,'../../experiments/windows-shell')
const host=process.argv.includes('--host-smoke')
const upgrade=host||process.argv.includes('--upgrade-smoke')
const smoke=upgrade||process.argv.includes('--smoke')
const root=fs.mkdtempSync(path.join(os.tmpdir(),'te8-shell-'))
const html=path.resolve(__dirname,'../../build/te8/client/index.html')
app.setPath('userData',root)
app.setPath('sessionData',root)
const {Bridge}=require(path.join(shell,'bridge'))
let reviewed=false
const review=upgrade?{
  product:true,
  bundledBackend:process.env.SHELL_LAB_PYTHON||path.resolve(__dirname,'../../build/v011-rc-env/Scripts/python.exe'),
  confirmTimeUpgrade(source,revision){
    const dir=path.dirname(source)
    if(app.isPackaged||reviewed||revision<=0||path.basename(dir)!=='synthetic'||
      !path.basename(path.dirname(dir)).startsWith('calendar-editor-')||
      path.dirname(path.dirname(dir))!==root)return false
    reviewed=true
    return true
  }
}:{}
const bridge=new Bridge(null,{...review,launch:(exe,_,options)=>
  spawn(exe,['-I','-B',path.resolve(__dirname,'../te6/session.py'),...(host?['--host-smoke']:upgrade?['--upgrade-smoke']:[])],
    {...options,env:{...options.env,APPDATA:root,LOCALAPPDATA:root,...(upgrade?{TMP:root,TEMP:root,TMPDIR:root}:{})}})})
const methods=new Set(['connect','health','timeEditor','renderMonth','renderEvent','compactInfo','appearanceState','weatherState',
  'workspace','workspaceState','workspaceSearch','commandSearch','setSidebar','setDisplay','dayStatus','setDayStatus',
  'holidayLabels','settingsState','saveAppearance','saveReminders','briefPreview','reminderStatus','cancelSnooze','settingsWindow',
  'previewSchedule','commitSchedule','editorRead','saveRoutine','deleteRoutine','completeRoutine','saveCategory','deleteCategory',
  'create','bulkEvents','receipt','undo','redo','timeViews','timeRange','timeSearch',
  'memoState','memoCreate','memoUpdate','memoDelete','memoReceipt'])
if(host){
  // Limit the development-only sender check to this Electron process's fresh temp directory.
  process.env.LOCALAPPDATA=root
  for(const key of ['testDelivery','deliveryTests','remoteHistory','releaseHistory'])methods.add(key)
}
const windows=[]
let stopping=false
async function stop(code){
  if(stopping)return
  stopping=true
  try{await bridge.stop()}catch{code=1}
  app.exit(code)
}
if(smoke)setTimeout(()=>stop(2),25000)
function owner(e){
  const win=windows.find(w=>!w.isDestroyed()&&w.webContents===e.sender)
  if(!win||e.senderFrame!==e.sender.mainFrame||e.senderFrame?.url!==pathToFileURL(html).href)
    throw Error('invalid_frame')
  return win
}
app.whenReady().then(async()=>{
  const shellRoot=host?path.join(root,'DesktopCalendarDev'):root
  const controls=host?{
    windowControls(action){
      if(action!=='read')throw Error('offline_read_only')
      return {behavior:'edge',locked:false,startup:false,revision:1}
    },
    registered:()=>({}),apply:()=>{},remoteStatus:()=>{},
  }:null
  const panel=require(path.join(shell,'bridge-panel')).bridgePanel(shellRoot,null,false,controls,{bridge,html,methods,offscreen:smoke})
  const hello=await bridge.start()
  if(hello.contract!==2||hello.readOnly!==false)throw Error('unexpected_owner')
  if(upgrade&&!reviewed)throw Error('missing_upgrade_review')
  ipcMain.handle('lab-active',e=>owner(e).isVisible()||smoke)
  ipcMain.on('lab-action',(e,action)=>{
    const win=owner(e)
    if(action==='layer-state')return e.sender.send('lab-layer',{pinned:false,autoLower:false})
    if(smoke)return
    if(action==='quit')return stop(0)
    if(action==='hide')win.minimize()
    if(action==='maximize')win.isMaximized()?win.unmaximize():win.maximize()
    if(action==='switch'){
      windows.find(w=>w!==win).show()
      win.hide()
    }
  })
  for(const mode of ['global','compact']){
    const global=mode==='global'
    const win=new BrowserWindow({show:false,width:global?1280:440,height:850,
      title:'TE-8C · 隔离合成档案 · 关闭后清空',webPreferences:{sandbox:true,contextIsolation:true,
        nodeIntegration:false,offscreen:smoke,backgroundThrottling:!smoke,
        preload:path.join(shell,'bridge-preload.js'),additionalArguments:['--calendar-lab','--te8-isolated','--'+mode+'-client']}})
    windows.push(win)
    if(global)panel.attachGlobal(win)
    else panel.attachCompact(win)
    win.removeMenu()
    win.on('page-title-updated',e=>e.preventDefault())
    win.on('close',()=>stop(0))
    for(const event of ['show','hide','minimize','restore'])
      win.on(event,()=>win.webContents.send('lab-active',win.isVisible()&&!win.isMinimized()))
    win.webContents.setWindowOpenHandler(()=>({action:'deny'}))
    win.webContents.on('will-navigate',e=>e.preventDefault())
    if(smoke)win.webContents.on('paint',()=>{})
  }
  await Promise.all(windows.map(w=>w.loadFile(html)))
  if(smoke){await require('./smoke.cjs')(windows,panel,upgrade,host);await stop(0)}
  else windows[0].show()
}).catch(err=>{console.error(err);stop(1)})
