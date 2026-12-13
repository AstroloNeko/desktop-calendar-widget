const {app,BrowserWindow,screen,nativeTheme,Menu,Tray} = require('electron')
const {join} = require('node:path')
const {appendFileSync} = require('node:fs')
const {promisify} = require('node:util')
const exec = promisify(require('node:child_process').execFile)
const sleep = promisify(setTimeout)
const [mode,out] = process.argv.slice(-2)
if (!['manual','check','bench'].includes(mode)) throw Error('use run.cjs')
const manual = mode==='manual'
const {supports, accepted}=require('./policy.cjs')
const windows = {}
let active, tray, bg, theme='modern', tone='light', requested=false
const log = (event,data={})=>{
  console.log(event, data?.label??'')
  appendFileSync(join(out,'events.jsonl'),JSON.stringify({time:Date.now(),event,data})+'\n')
}
function stop(code=0) {
  tray?.destroy()
  app.exit(code)
}
function fail(e) {log('failed',String(e.stack||e));console.error(e);stop(1)}
setTimeout(()=>stop(manual?0:2),manual?180000:90000)
function hwnd(win){
  const raw=win.getNativeWindowHandle()
  return '0x'+(raw.length===8?raw.readBigUInt64LE():raw.readUInt32LE()).toString(16)
}
async function python(script,...args) {
  const {stdout}=await exec(process.env.SHELL_LAB_PYTHON||'python.exe',
    ['-I','-B',join(__dirname,script),...args],{windowsHide:true,timeout:args[0]==='bench'?16000:4000})
  return JSON.parse(stdout)
}
const probe = async (win,action)=>log(action,await python('../window_probe.py',action,hwnd(win)))
function allowed() {
  return supports(process.platform,require('node:os').release(),nativeTheme)
}
async function paint(win) {
  const seq=++win.seq
  let glass=false
  if(requested && allowed() && win.getOpacity()===1){
    try {
      win.setBackgroundMaterial('acrylic')
      const state=await python('observe.py',hwnd(win))
      log('dwm',state)
      glass=accepted(state)
    }catch(e){log('fallback',String(e))}
  }
  if(win.seq!==seq||win.isDestroyed())return
  if(!glass) {
    try {win.setBackgroundMaterial('none')}catch(e){log('none',String(e))}
  }
  const material=glass?'frosted':'solid'
  win.setBackgroundColor(glass?'#00000000':tone==='dark'?'#20232b':'#f5f4ef')
  const attrs={theme,colorMode:tone,material}
  const label=[win.kind,theme,tone,material].join(' / ')
  await win.webContents.executeJavaScript(`
    Object.assign(document.documentElement.dataset,${JSON.stringify(attrs)});
    document.querySelector('strong').textContent=${JSON.stringify(label)};
    document.querySelector('button').onclick=()=>window.close();true`)
  log('paint',{label,requested,opacity:win.getOpacity(),bounds:win.getBounds(),focus:win.isFocused()})
  return material
}
async function show(kind){
  if(active)active.hide()
  active=windows[kind]
  await paint(active)
  active.show()
  active.focus()
}
function key(k){
  if(k==='escape')return stop()
  if(!manual)return
  switch(k){
    case 'w':return show(active.kind==='global'?'compact':'global').catch(fail)
    case 'p':active.setAlwaysOnTop(!active.isAlwaysOnTop());return
    case 'h':return active.hide()
    case 'm':return active.minimize()
    case 'o':active.setOpacity(active.getOpacity()===1 ? .8 : 1);break
    case 't':theme=theme==='modern'?'slate':'modern';break
    case 'd':tone=tone==='light'?'dark':'light';break
    case 'f':requested=!requested;break
    default:return
  }
  paint(active).catch(fail)
}
async function create(kind,bounds){
  const compact=kind==='compact'
  const win=new BrowserWindow({...bounds,frame:false,show:false,resizable:!compact,
    skipTaskbar:compact,backgroundColor:'#00000000',backgroundMaterial:allowed()?'acrylic':'none',
    webPreferences:{sandbox:true,contextIsolation:true,nodeIntegration:false}})
  Object.assign(win,{kind,seq:0})
  windows[kind]=win
  await win.loadFile(join(__dirname,'view.html'))
  win.webContents.on('before-input-event',(_,input)=>{
    if(input.type==='keyDown'&&!input.isAutoRepeat)key(input.key.toLowerCase())
  })
  win.on('closed',()=>stop())
  if(compact)await probe(win,'compact-style')
  for(const event of ['focus','blur','minimize','restore','hide','show','resized','moved']){
    win.on(event,()=>{
      log(event,kind)
      if(event==='restore')paint(win).catch(fail)
      if(!compact)return
      if(event==='focus'&&!win.isAlwaysOnTop())probe(win,'raise').catch(fail)
      if(event==='blur')setTimeout(()=>{
        if(!win.isDestroyed()&&win.isVisible()&&!win.isMinimized()&&!win.isFocused()&&!win.isAlwaysOnTop())
          probe(win,'desktop').catch(fail)
      },700)
    })
  }
}
async function capture(label){
  await sleep(650)
  log('capture',{label,...await python('observe.py',hwnd(active),join(out,label+'.png'))})
}
async function run(){
  const {workArea:r,scaleFactor}=screen.getPrimaryDisplay()
  log('start',{mode,r,scaleFactor,allowed:allowed(),electron:process.versions.electron})
  const bounds={x:r.x+40,y:r.y+35,width:Math.min(800,r.width-120),height:Math.min(560,r.height-100)}
  if(!manual){
    bg=new BrowserWindow({...bounds,width:bounds.width+40,height:bounds.height+40,
      frame:false,show:false,skipTaskbar:true})
    await bg.loadURL('data:text/html,<body></body>')
    bg.showInactive()
  }
  await create('global',bounds)
  await create('compact',{...bounds,width:372,height:498})
  nativeTheme.on('updated',()=>{if(active)paint(active).catch(fail)})
  if(manual){
    tray=new Tray(await app.getFileIcon(process.execPath))
    tray.setToolTip('M1.6 Frosted Lab')
    tray.setContextMenu(Menu.buildFromTemplate(['compact','global','exit'].map(label=>({
      label,click:()=>label==='exit'?stop():show(label).catch(fail)}))))
    return show('global')
  }
  for(const kind of ['global','compact']){
    requested=false
    theme='modern';tone='light'
    await show(kind)
    const stripes=reverse=>bg.webContents.executeJavaScript(
      "document.body.style.background='repeating-linear-gradient(90deg,"+
      (reverse?'#ff4220 0 110px,#124fff 110px 220px':'#124fff 0 110px,#ff4220 110px 220px')+")'")
    await stripes(false)
    if(mode==='bench'){
      for(requested of [false,true]){
        const material=await paint(active)
        if(requested && material!=='frosted')throw Error('Acrylic unavailable, no valid A/B')
        const label=kind+'-'+material
        const target=kind==='compact'?{...bounds,width:372,height:498}:bounds
        active.setBounds(target)
        await sleep(2000)
        const geometry=active.getBounds()
        log('geometry',{label,geometry})
        log('idle-start',{label})
        const progress=setInterval(()=>console.log(label,'sampling'),4000)
        const samples=await python('observe.py','bench')
        clearInterval(progress)
        log('idle',{label,samples,focused:active.isFocused()})
        const start=active.getBounds(), steps=[]
        for(let i=0;i<24;i++){
          const offset=i<12?i*3:(23-i)*3
          const t=performance.now()
          if(kind==='compact')active.setPosition(start.x+offset,start.y)
          else active.setBounds({...start,x:start.x+offset,width:start.width+offset})
          steps.push(performance.now()-t)
          await sleep(32)
        }
        log('move',{label,steps,end:active.getBounds(),...await python('observe.py',hwnd(active))})
      }
      continue
    }
    await capture(kind+'-solid')
    requested=true
    await paint(active)
    await capture(kind+'-frosted')
    await stripes(true)
    await capture(kind+'-reverse')
    await stripes(false)
    active.setAlwaysOnTop(true)
    active.setBounds({...active.getBounds(),x:bounds.x+16,height:kind==='compact'?696:bounds.height+20})
    await sleep(350)
    await probe(active,'snapshot')
    active.setAlwaysOnTop(false)
    active.setBounds({...bounds,...(kind==='compact'?{width:372,height:498}:{})})
    active.setOpacity(.8)
    if(await paint(active)!=='solid')throw Error('opacity guard')
    active.setOpacity(1)
    theme='slate';tone='dark'
    await paint(active)
    active.minimize()
    await sleep(450)
    active.restore()
    active.focus()
    await sleep(400)
    await capture(kind+'-dark')
    for(const [style,color] of [['modern','dark'],['slate','light']]){
      theme=style
      tone=color
      await paint(active)
      await capture([kind,style,color].join('-'))
    }
    if(kind==='compact'){
      bg.focus()
      await sleep(1150)
      await probe(active,'snapshot')
    }
  }
  log('done')
  stop()
}
app.whenReady().then(run).catch(fail)
