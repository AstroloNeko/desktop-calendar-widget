const {app,BrowserWindow,ipcMain}=require('electron')
const {spawn}=require('node:child_process')
const path=require('node:path'),fs=require('node:fs'),os=require('node:os')
const {pathToFileURL}=require('node:url')
const {Bridge}=require('../../experiments/windows-shell/bridge')
const smoke=process.argv.includes('--smoke')
const verify=process.argv.includes('--verify-window')
const html=path.resolve(__dirname,'../../build/te6/editor/index.html')
app.setPath('userData',fs.mkdtempSync(path.join(os.tmpdir(),'te6-shell-')))
const bridge=new Bridge(null,{launch:(exe,_,options)=>
  spawn(exe,['-I','-B',path.join(__dirname,'session.py')],options)})
let stopping=false
async function stop(code){
  if(stopping)return
  stopping=true
  try{await bridge.stop()}catch{code=1}
  app.exit(code)
}
app.on('window-all-closed',()=>stop(0))
if(smoke||verify)setTimeout(()=>stop(2),20000)
app.whenReady().then(async()=>{
  const hello=await bridge.start()
  if(hello.contract!==2||hello.readOnly!==false)throw Error('unexpected_owner')
  const narrow=smoke&&process.argv.includes('--narrow')
  const win=new BrowserWindow({show:!smoke,width:narrow?540:1210,height:850,minWidth:520,minHeight:520,
    webPreferences:{sandbox:true,contextIsolation:true,nodeIntegration:false,offscreen:smoke,
      backgroundThrottling:!smoke,preload:path.join(__dirname,'preload.cjs')}})
  win.removeMenu()
  if(smoke)win.webContents.on('paint',()=>{})
  win.webContents.setWindowOpenHandler(()=>({action:'deny'}))
  win.webContents.on('will-navigate',e=>e.preventDefault())
  ipcMain.handle('te6',async(e,method,p)=>{
    if(e.sender!==win.webContents||e.senderFrame!==e.sender.mainFrame||
       e.senderFrame?.url!==pathToFileURL(html).href||
       !['subscribe','timeRange','timeViews','timeSearch','timeBrief','timeEditorRead','timeEditorSave','timeGridDraft','timeEditorPreview','timeUndo','timeRedo','timePatch','timeDelete'].includes(method))throw Error('invalid_frame')
    try{return {result:await bridge.request(method,p)}}
    catch(err){return {error:/^[a-z_]{1,64}$/.test(err.message)?err.message:'execution_uncertain'}}
  })
  await win.loadFile(html)
  if(verify){
    await new Promise(r=>setTimeout(r,2200))
    const state=await win.webContents.executeJavaScript("({visibility:document.visibilityState,days:document.querySelectorAll('.tg-day').length})")
    console.log({visible:win.isVisible(),minimized:win.isMinimized(),...state})
    return stop(win.isVisible()&&!win.isMinimized()&&state.visibility==='visible'&&state.days===7?0:1)
  }
  if(smoke){await require('./smoke.cjs')(win,narrow);await stop(0)}
}).catch(e=>{console.error(e);stop(1)})
