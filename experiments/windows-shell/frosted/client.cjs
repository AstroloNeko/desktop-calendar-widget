// Source-only M3.3-C. Uses the actual two windows, renderer, Bridge and tray.
const {app, BrowserWindow, nativeTheme, screen}=require('electron')
const fs=require('node:fs'), path=require('node:path')
const {promisify}=require('node:util')
const exec=promisify(require('node:child_process').execFile)
const wait=promisify(setTimeout)
const {accepted,supports}=require('./policy.cjs')
const base=path.resolve(__dirname,'../../../build/m33c')
fs.mkdirSync(base,{recursive:true})
const root=fs.mkdtempSync(path.join(base,'run-'))
const noKeys={isRegistered:()=>false,register:()=>true,unregister:()=>{}}
const log=(event,data={})=>{
  console.log(event,data.label||'')
  fs.appendFileSync(path.join(root,'client.jsonl'),JSON.stringify({t:Date.now(),event,...data})+'\n')
}
console.log(root)
const extended=process.argv.includes('--extended')
const perf=process.argv.includes('--gpu-test')
const watchdog=setTimeout(()=>{log('timeout');app.quit()},extended?240000:perf?160000:65000)
app.once('will-quit',()=>clearTimeout(watchdog))
const js=(w,code)=>w.webContents.executeJavaScript(code)
const handle=w=>{
  const raw=w.getNativeWindowHandle()
  return '0x'+(raw.length===8?raw.readBigUInt64LE():raw.readUInt32LE()).toString(16)
}
async function observe(w,file){
  const {stdout}=await exec(process.env.SHELL_LAB_PYTHON||'python.exe',
    ['-I','-B',path.join(__dirname,'observe.py'),handle(w),...(['stats','optical'].includes(file)?[file]:file?[path.join(root,file+'.png')]:[])],
    {windowsHide:true,timeout:4500})
  return JSON.parse(stdout)
}
const prefs=new WeakMap()
let glass=false, settings
function sync(w,opacity,bg){
  prefs.set(w,{opacity,bg})
  const value=glass?1:opacity
  if(Math.abs(w.getOpacity()-value)>.005)w.setOpacity(value)
  w.setBackgroundColor(glass?'#00000000':bg)
}
async function paint(wins,on){
  glass=on && supports(process.platform,require('node:os').release(),nativeTheme)
  for(const w of wins.values()){
    const {opacity,bg}=prefs.get(w)
    try{
      sync(w,opacity,bg)
      w.setBackgroundMaterial(glass?'acrylic':'none')
      if(glass && !accepted(await observe(w)))throw Error('DWM rejected')
    }catch(e){
      log('fallback',{reason:String(e)})
      if(glass)return paint(wins,false)
    }
    sync(w,opacity,bg)
    await js(w,`document.documentElement.toggleAttribute('data-m33c',${glass});true`)
  }
  if(settings&&!settings.isDestroyed())await js(settings,`window.lockOpacity(${glass})`)
  log('paint',{glass,on})
}
async function exercise({wins,show,tray,backendPanel,sample,resizeCompact}){
  const c=wins.get('compact'),g=wins.get('global')
  const {workArea:a,scaleFactor}=screen.getPrimaryDisplay()
  log('start',{a,scaleFactor,extended,perf,electron:process.versions.electron})
  const pos={x:a.x+25,y:a.y+20}
  const formal=process.argv.includes("--formal-material")
  if(!formal)for(const w of wins.values()){
    await w.webContents.insertCSS(`
      html[data-m33c],html[data-m33c] body,html[data-m33c] #root{background:transparent!important}
      html[data-m33c] :is(.workspace,.compact){background:color-mix(in srgb,var(--bg-window) 42%,transparent)!important}
      html[data-m33c] .workspace{
        --surface-header:transparent;--surface-panel:transparent;--surface-sidebar:transparent;
        --surface-canvas:transparent;--surface-canvas-dim:transparent;
      }
    `)
  }
  const save=p=>js(g,`(async()=>{const s=window.calendarSettings;const {version}=await s.settingsState()
    await s.saveAppearance({version,payload:JSON.stringify(${JSON.stringify(p)})});return true})()`)
  const snap=async(w,label,file=false)=>{
    await wait(550)
    const dom=await js(w,`(()=>{const m=document.querySelector('.workspace,.compact')
      return {ready:!!m,material:m?.dataset.material,cards:[...document.querySelectorAll('.agenda article')].map(el=>[el.clientHeight,el.scrollHeight,el.clientWidth,el.scrollWidth]),theme:m?.dataset.theme,tone:m?.dataset.colorMode,density:m?.dataset.density,
       expanded:document.querySelector('.agenda-toggle')?.getAttribute('aria-expanded'),
       width:innerWidth,height:innerHeight,overflow:m?m.scrollWidth-m.clientWidth:null,
       bg:m&&getComputedStyle(m).backgroundColor}})()`)
    const data={label,dom,bounds:w.getBounds(),visible:w.isVisible(),focused:w.isFocused(),
      pinned:w.isAlwaysOnTop(),opacity:w.getOpacity(),...await observe(w)}
    log('state',data)
    if(file)try{await observe(w,label)}catch{log('capture-skipped',{label})}
    return data
  }
  await wait(1300)
  await save({theme:'modern',appearance_mode:'light',compact_density:'compact',opacity:1})
  g.setBounds({...pos,width:Math.min(a.width-80,1080),height:Math.min(a.height-60,720)})
  resizeCompact(c,true,pos)
  if(formal){
    await js(c,`(async()=>{
      const date=new Date().toLocaleDateString('sv-SE')
      for(let i=0;i<3;i++){
        const {cursor}=await window.bridge.health({})
        await window.bridge.create({cursor,date,operation:'joint-card-'+i,title:'验收'+i+'长标题'.repeat(i*8)})
      }
      return true
    })()`)
    const apply=async(_,on)=>{
      await save({material:on?'frosted':'solid'})
      await wait(900)
    }
    // Normalize Electron's initial DWM default via the actual fallback path.
    await apply(wins,true)
    await require('./gpu-run.cjs')({wins,show,paint:apply,log,snap,wait,resizeCompact})
    show('compact',true)
    for(const [theme,appearance_mode,compact_density] of [['modern','dark','compact'],['slate','light','standard'],['slate','dark','spacious'],['modern','light','standard']]){
      await save({theme,appearance_mode,compact_density,material:'frosted',agenda_open:false})
      await snap(c,theme+appearance_mode+'-closed')
      await save({agenda_open:true})
      await snap(c,theme+appearance_mode+'-open')
    }
    return
  }
  if(perf)return require('./gpu-run.cjs')({wins,show,paint,root,log,snap,wait,resizeCompact})
  if(process.argv.includes('--optics')){
    const bg=new BrowserWindow({...pos,width:a.width-30,height:a.height-30,frame:false,show:false,skipTaskbar:true})
    await bg.loadURL('data:text/html,<body></body>')
    bg.show()
    await save({window_mode:'pinned',global_pinned:true})
    const resume=process.argv.includes('--global-only')
    for(const previous of resume?[.92]:[1,.92]){
      await paint(wins,false)
      await save({opacity:previous})
      await paint(wins,true)
      for(const [kind,w] of wins){
        if(resume&&kind!=='global')continue
        show(kind,true)
        await wait(700)
        for(const focus of [true,false]){
          if(!focus)bg.focus()
          await wait(950)
          for(const color of ['red','blue']){
            await js(bg,`document.body.style.background='${color}'`)
            await wait(680)
            log('optical',{label:[previous,kind,focus,color].join('-'),focus:w.isFocused(),
              pinned:w.isAlwaysOnTop(),opacity:w.getOpacity(),...await observe(w,'optical')})
          }
        }
      }
    }
    bg.destroy()
    return
  }
  if(!extended){
    const bg=new BrowserWindow({frame:false,show:false,skipTaskbar:true,...pos,
      width:a.width-30,height:a.height-30})
    await bg.loadURL('data:text/html,<body></body>')
    for(const [kind,w] of wins){
      if(process.argv.includes('--global-only')&&kind!=='global')continue
      bg.show();bg.focus()
      await wait(250)
      show(kind,true)
      for(const active of [false,true]){
        await paint(wins,active)
        for(const [suffix,color] of [['red','#ff2610'],['blue','#003cff']]){
          await js(bg,`document.body.style.background='${color}'`)
          await snap(w,kind+'-'+(active?'glass-':'solid-')+suffix,true)
        }
      }
    }
    bg.destroy()
    return
  }
  await save({opacity:.92})
  await paint(wins,true)
  if(!glass)throw Error('material unavailable')
  backendPanel.openSettings()
  await wait(1400)
  settings=BrowserWindow.getAllWindows().find(w=>w!==g&&w!==c)
  await js(settings,`(()=>{
    let lock=false
    window.lockOpacity=value=>{
      lock=value
      const el=document.querySelector('select[name=opacity]')
      if(el)el.disabled=value
      return [el?.disabled,el?.value]
    }
    new MutationObserver(()=>window.lockOpacity(lock)).observe(document.body,{childList:true,subtree:true})
    return true})()`)
  const verify=async label=>log('opacity',{label,controls:await js(settings,`window.lockOpacity(${glass})`),
    saved:await js(g,'window.calendarSettings.settingsState().then(s=>s.appearance.opacity)'),
    actual:[c.getOpacity(),g.getOpacity()]})
  await verify('acrylic')
  await paint(wins,false)
  await verify('solid')
  await paint(wins,true)
  settings.setBounds({x:a.x+a.width-690,y:a.y+10,width:680,height:560})
  settings.show()
  show('compact',true)
  await snap(c,'raised')
  settings.focus()
  await wait(1700)
  for(let i=0;i<=6;i++){
    if(i)await wait(19000)
    await snap(c,'inactive-'+i)
    log('desktopPixels',{i,...await observe(c,'stats')})
    await sample(c,'snapshot','inactive-'+i)
  }
  // Controlled backdrop while inactive. Pin only for this optical control:
  // a normally lowered widget cannot have a lab window behind it.
  await save({window_mode:'pinned'})
  const bg=new BrowserWindow({...pos,width:400,height:770,show:false,frame:false,skipTaskbar:true})
  await bg.loadURL('data:text/html,<body></body>')
  bg.show()
  for(const [label,color] of [['inactive-red','#ff2610'],['inactive-blue','#003cff']]){
    await js(bg,`document.body.style.background='${color}'`)
    await wait(2200)
    log('pixels',{label,focused:c.isFocused(),...await observe(c,'stats')})
  }
  bg.destroy()
  settings.close()
  await save({window_mode:'desktop'})
  for(const [density,theme,tone] of [['compact','modern','light'],['standard','slate','dark'],['spacious','modern','dark']]){
    await save({theme,appearance_mode:tone,compact_density:density})
    show('compact',true)
    await snap(c,density+'-open',true)
    await js(c,"document.querySelector('.agenda-toggle').click()")
    await snap(c,density+'-short')
    await js(c,"document.querySelector('.agenda-toggle').click()")
    await wait(450)
    show('global',true)
    await snap(g,density+'-global',true)
    g.minimize();await wait(420);g.restore()
    await snap(g,density+'-restore')
    g.hide();await wait(300);tray.emit('double-click')
    await snap(g,density+'-tray')
  }
  await save({window_mode:'pinned',theme:'slate',appearance_mode:'light'})
  show('compact',true)
  await snap(c,'pinned',true)
  c.hide();await wait(350);tray.emit('double-click')
  await snap(c,'compact-tray')
  await save({window_mode:'desktop'})
  await paint(wins,false)
  await snap(c,'solid-again')
}
function run(ctx){
  const task=exercise(ctx)
  task.then(()=>log('complete')).catch(e=>log('failure',{reason:String(e.stack)})).finally(()=>app.quit())
}
module.exports={root,noKeys,run,sync}
