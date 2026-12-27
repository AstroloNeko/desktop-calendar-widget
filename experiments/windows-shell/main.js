const { app, BrowserWindow, globalShortcut, ipcMain, Menu, nativeImage, nativeTheme,
  powerMonitor, screen, Tray } = require('electron')
const fs = require('node:fs')
const path = require('node:path')
const { execFile } = require('node:child_process')

const product = app.isPackaged && require('./package.json').main === 'product-main.js'
const entrySmoke = product && require('./package.json').phase5EntrySmoke === true
const fixture = !product && process.argv.find(s => /^--fixture=(100|300|1000|10000)$/.test(s))
const compactClient = app.isPackaged || process.argv.includes('--compact')
// Source-only, disposable profile. No experiment module in the packaged runtime.
const materialLab = !app.isPackaged && compactClient && process.argv.includes('--m33c')
  ? require('./frosted/client.cjs') : null
const agentFixture=entrySmoke || (!product && (app.isPackaged || process.argv.includes('--agent-fixture')))
const name = product ? 'DesktopCalendar' : (app.isPackaged?'DesktopCalendarPhase5QA':'DesktopCalendarShellLab') + (agentFixture?'-Agent':'') + (fixture ? '-Render-'+fixture.split('=')[1] : '')
// Only the local launchers opt in. Disposable tests must never inherit developer credentials.
const devProfile = !app.isPackaged && !fixture && !agentFixture && process.argv.includes('--dev-profile')
const root = materialLab ? materialLab.root : devProfile ? path.join(process.env.LOCALAPPDATA, 'DesktopCalendarDev') :
  entrySmoke ? path.join(process.env.DESKTOP_CALENDAR_QA_ROOT,'electron') :
  product ? path.join(process.env.APPDATA || app.getPath('appData'),'DesktopCalendar-Web') : path.join(app.getPath('temp'), name)
fs.mkdirSync(root, { recursive: true })
app.setName(name)
app.setPath('userData', root)
app.setPath('sessionData', root)
const logFile = path.join(root, 'shell.jsonl')
const key = 'Control+Shift+Alt+F11'
const command = (!product || entrySmoke) && process.argv.includes('--lab-quit') ? 'quit' : 'show'
const wins = new Map()
let mode = 'compact'
let autoLower = true, edgeMode=false, edge
const pinned = new Set()
let tray, lowerTimer, recoveryTimer, delayedSample
let ready = false
let closing = false
let pending = Promise.resolve()
let activeHelper
let backendPanel, releaseGuard, draining = false
let appearance
let nativeThemeListening = false
const WINDOW_BACKGROUNDS = {
  modern: { light: '#f3f1ec', dark: '#1e1d1a' },
  slate: { light: '#f1f5f9', dark: '#141c2b' },
}
function normTheme(value) {
  return value === 'slate' || value === 'gemini_reviewing' ? 'slate' : 'modern'
}
function normAppearanceMode(value) {
  return value === 'dark' || value === 'system' ? value : 'light'
}
function readSystemColorMode() {
  return nativeTheme?.shouldUseDarkColors ? 'dark' : 'light'
}
let lastSystemColorMode = readSystemColorMode()
let applyingThemeSource = false
let material
const formalLab = materialLab && process.argv.includes('--formal-material')
const windowBgCache = new WeakMap()

function resolveWindowAppearance(prefs = appearance) {
  const theme = normTheme(prefs?.theme)
  const appearanceMode = normAppearanceMode(prefs?.appearance_mode)
  const systemColorMode = appearanceMode === 'system' ? readSystemColorMode() : lastSystemColorMode
  const colorMode = appearanceMode === 'system' ? systemColorMode : appearanceMode
  const compactDensity = normCompactDensity(prefs?.compact_density)
  return { theme, appearanceMode, colorMode, systemColorMode, compactDensity, backgroundColor: WINDOW_BACKGROUNDS[theme][colorMode] }
}

function setWindowBgIfChanged(win, bg) {
  if (!win || win.isDestroyed() || typeof win.setBackgroundColor !== 'function') return
  if (windowBgCache.get(win) === bg) return
  win.setBackgroundColor(bg)
  windowBgCache.set(win, bg)
}

function layerPayload(target) {
  const g = wins.get('global')
  return {
    pinned: pinned.has(target),
    autoLower,...(target==='compact'&&edgeMode?{edgeMode:true}:{}),
    maximized: target === 'global' && Boolean(g && !g.isDestroyed() && g.isMaximized?.()),
  }
}

function setManagedBg(win, bg) {
  if (win === wins.get('compact') || win === wins.get('global')) {
    setWindowBgIfChanged(win, bg)
  } else {
    backendPanel?.setChildBackground?.(win, bg)
  }
}

function syncWindowBackgrounds(state = resolveWindowAppearance()) {
  if (appearance && (formalLab || !materialLab) && (appearance.material==='frosted'||(material && material.state!=='solid'))) {
    material ??= require('./window-material').createMaterialController({
      theme:nativeTheme,
      windows:{values:()=>[...wins.values(), ...(backendPanel?.auxiliaryWindows?.()??[])]},
      background:setManagedBg,
      opacityFor:(win,opacity)=>win===wins.get('compact')||win===wins.get('global')?opacity:1,
      log,
      verify:win=>sample(win,'material','acrylic'),
      publish:value=>{
        log('material',{value})
        backendPanel?.publishMaterial?.(value)
      }
    })
    material.apply(appearance,state.backgroundColor)
  } else {
    for (const win of wins.values()) setWindowBgIfChanged(win, state.backgroundColor)
    backendPanel?.syncWindowBackgrounds?.(state.backgroundColor)
  }
}

function syncNativeThemeSource(mode, { broadcastSystem = true, prevMode } = {}) {
  const target = normAppearanceMode(mode)
  if (nativeTheme && nativeTheme.themeSource !== target) {
    applyingThemeSource = true
    try { nativeTheme.themeSource = target }
    finally { applyingThemeSource = false }
  }
  if (target === 'system') {
    const live = readSystemColorMode()
    const changed = live !== lastSystemColorMode
    lastSystemColorMode = live
    if (broadcastSystem && (changed || (prevMode && prevMode !== 'system'))) {
      backendPanel?.publishSystemColorMode?.(live)
    }
  }
}

function onSystemThemeUpdated() {
  if (closing || applyingThemeSource) return
  if (appearance?.material==='frosted') syncWindowBackgrounds()
  if (normAppearanceMode(appearance?.appearance_mode) !== 'system') return
  const next = readSystemColorMode()
  if (next === lastSystemColorMode) return
  lastSystemColorMode = next
  const state = resolveWindowAppearance()
  syncWindowBackgrounds(state)
  backendPanel?.publishSystemColorMode?.(next)
}
const bindings=require('./shortcut-bindings').shortcutBindings(materialLab ? materialLab.noKeys : globalShortcut,action=>{
  if(!ready||closing)return
  if(action==='global')show('global',true)
  if(action==='assistant'){
    if(!wins.get(mode).isVisible()||wins.get(mode).isMinimized())show(mode,true)
    backendPanel?.openChat()
  }
})
const COMPACT_WIDTHS = { compact: 372, standard: 420, spacious: 460 }
const LEGACY_COMPACT_DENSITY = 'compact'
const COMPACT_COLLAPSED_HEIGHT = 560
const COMPACT_EXPANDED_HEIGHT = 756
function normCompactDensity(value) {
  return Object.hasOwn(COMPACT_WIDTHS, value) ? value : LEGACY_COMPACT_DENSITY
}
function compactWidthFor(prefs = appearance) {
  return COMPACT_WIDTHS[normCompactDensity(prefs?.compact_density)]
}
let agendaMotion
function animateAgenda(win,from,to){
  const prefs=require('electron').systemPreferences?.getAnimationSettings?.()
  if(!prefs?.shouldRenderRichAnimation||prefs.prefersReducedMotion||!win.isVisible()||win.isMinimized())return false
  // Waiting a full 16 ms *after* setBounds cost ~31 ms per step on
  // Windows. Budget the work inside each tick, never replay missed frames.
  const interval=require('./edge-panel').frameBudget(screen,from)
  const start=Date.now(),duration=320
  let timer
  const state={
    cancel(){clearTimeout(timer);agendaMotion=undefined},
    finish(){
      state.cancel()
      if(win.isDestroyed())return
      setCompactBounds(win,to)
      if(!closing)edge?.align(true)
    }
  }
  const tick=()=>{
    if(win.isDestroyed()){state.cancel();return}
    const now=Date.now()
    const t=Math.max(0,(now-start)/duration)
    if(t>=1||closing||!win.isVisible()){state.finish();return}
    // Always interpolate from the same DIP endpoints, never a rounded frame.
    const ease=1-(1-t)**3
    const lerp=(a,b)=>Math.round(a+(b-a)*ease)
    const height=lerp(from.height,to.height)
    const y=lerp(from.y,to.y)
    if(height===to.height&&y===to.y){state.finish();return}
    setCompactBounds(win,{...to,height,y})
    timer=setTimeout(tick,Math.max(1,Math.floor(interval-(Date.now()-now))))
  }
  agendaMotion=state
  timer=setTimeout(tick,Math.floor(interval))
  return true
}
function resizeCompact(win, expanded, position, densityOverride, animate=false) {
  if (!win || win.isDestroyed()) return
  const current = win.getBounds()
  const baseX = position ? position.x : current.x
  const baseY = position ? position.y : current.y
  const baseW = position
    ? (Number.isInteger(position.width) && position.width > 0 ? position.width : compactWidthFor())
    : current.width
  const area = (position
    ? screen.getDisplayNearestPoint({ x: baseX, y: baseY })
    : screen.getDisplayMatching(current)).workArea
  const targetW = COMPACT_WIDTHS[normCompactDensity(densityOverride ?? appearance?.compact_density)]
  const targetH = Math.min(expanded ? COMPACT_EXPANDED_HEIGHT : COMPACT_COLLAPSED_HEIGHT, area.height)
  let nextX = baseX
  if (Number.isInteger(baseW) && baseW > 0 && baseW !== targetW) {
    const distLeft = baseX - area.x
    const distRight = (area.x + area.width) - (baseX + baseW)
    if (distRight < distLeft) {
      nextX = (baseX + baseW) - targetW
    }
  }
  const left = Math.max(area.x, Math.min(nextX, area.x + area.width - targetW))
  const top = Math.max(area.y, Math.min(baseY, area.y + area.height - targetH))
  const canonical={x:left,y:top,width:targetW,height:targetH}
  agendaMotion?.cancel()
  if(animate&&current.width===targetW&&current.x===left&&current.height!==targetH&&
      animateAgenda(win,current,canonical))return canonical
  if (current.width === targetW && current.height === targetH &&
      current.x === left && current.y === top) return canonical
  setCompactBounds(win,canonical)
  return canonical
}
function setCompactBounds(win,canonical){
  // setPosition feeds rounded fixed-window bounds back into sizing at high DPI.
  // Restore the origin and canonical size together while resizing is unlocked.
  win.setResizable(true)
  try {
    win.setBounds(canonical)
  } finally { win.setResizable(false) }
}
function startUpdate(){
        const child=require('node:child_process').spawn(path.join(path.dirname(process.execPath),'DesktopCalendarRepair.exe'),[],{detached:true,stdio:'ignore'})
        child.once('error',error=>require('electron').dialog.showErrorBox('无法打开修复工具',error.message))
        child.once('spawn',()=>{child.unref();app.quit()})
}
function installUpdate({updater,archive}){
  return new Promise((resolve,reject)=>{
    const child=require('node:child_process').spawn(updater,[
      '--archive',archive,
      '--install-dir',path.dirname(process.execPath),
      '--pid',String(process.pid),
      '--executable',path.basename(process.execPath)
    ],{cwd:path.dirname(updater),detached:true,stdio:'ignore',windowsHide:true})
    child.once('error',error=>reject(new Error('无法启动更新器：'+error.message)))
    child.once('spawn',()=>{child.unref();resolve(true);setImmediate(()=>app.quit())})
  })
}
function appIconPath() {
  return product && !entrySmoke ? path.join(process.resourcesPath,'app','calendar.ico') :
    path.join(__dirname,'../../assets/calendar.ico')
}
const trayBadge = require('./tray-badge').createTrayBadgeController({
  nativeImage,
  iconPath: appIconPath(),
  fallbackImage: () => nativeImage.createFromPath(process.execPath),
})
const shellSettings={
  applyInteractionDefaults,
  windowControls,
  startUpdate,
  installUpdate,
  isClosing:()=>closing,
  materialState:()=>material?.state??'solid',
  syncAuxiliaryMaterial:()=>{if(appearance)syncWindowBackgrounds()},
  windowAppearance:()=>resolveWindowAppearance(),
  seedAppearance(prefs){
    appearance=prefs
    syncNativeThemeSource(prefs?.appearance_mode,{broadcastSystem:false})
  },
  revealGlobal:()=>show('global',true),
  prepare:bindings.prepare,
  registered:bindings.current,
  remoteStatus(status,badge){trayBadge.update(tray,name,status,badge)},
  restore(bounds){
    for(const [target,win] of wins){
      const b=bounds[target]
      if(!b||!Number.isInteger(b.x)||!Number.isInteger(b.y))continue
      if(screen.getAllDisplays().some(({workArea:a})=>b.x>=a.x&&b.x<a.x+a.width-60&&b.y>=a.y&&b.y<a.y+a.height-28)){
        if(target==='compact'&&compactClient){
          resizeCompact(win,appearance?.agenda_open !== false,b)
        }else{
          win.setBounds({x:b.x,y:b.y,width:storedSize(b.width,win.getSize()[0],320,6000),height:storedSize(b.height,win.getSize()[1],315,4000)})
        }
      }
    }
  },
  start(prefs){
    const partial={global_view_hotkey:'',assistant_hotkey:''}
    for(const field of Object.keys(partial)){
      partial[field]=prefs[field]
      try{this.prepare(partial).commit()}catch(error){partial[field]='';log('shortcut-unavailable',{message:String(error)})}
    }
  },
  apply(prefs){
    const fold=ready&&mode==='compact'&&appearance&&appearance.agenda_open!==prefs.agenda_open&&
      appearance.compact_density===prefs.compact_density&&appearance.window_mode===prefs.window_mode
    const realign=edge&&(prefs.window_mode!==appearance?.window_mode||
      prefs.compact_density!==appearance?.compact_density||prefs.agenda_open!==appearance?.agenda_open)
    edge?.settle()
    const prevMode=appearance?normAppearanceMode(appearance.appearance_mode):undefined
    appearance=prefs
    syncNativeThemeSource(prefs?.appearance_mode,{broadcastSystem:true,prevMode})
    syncWindowBackgrounds()
    for(const [target,win] of wins){
      if(win.isDestroyed())continue
      const pin=target==='compact'?prefs.window_mode==='pinned':prefs.global_pinned
      if(pin)pinned.add(target);else pinned.delete(target)
      if((target!=='compact'||!edge||realign)&&win.isAlwaysOnTop()!==pin)win.setAlwaysOnTop(pin)
      if(target==='compact'&&pin)pending=pending.then(()=>{
        if(!closing&&!win.isDestroyed()&&pinned.has(target)&&!win.isAlwaysOnTop())win.setAlwaysOnTop(true)
      })
      if(materialLab&&!formalLab)materialLab.sync(win,prefs.opacity,resolveWindowAppearance().backgroundColor)
      else if(material?.state!=='frosted'&&Math.abs(win.getOpacity()-prefs.opacity)>.005)win.setOpacity(prefs.opacity)
      if(target==='compact'&&compactClient){
        resizeCompact(win,Boolean(prefs.agenda_open),undefined,undefined,fold)
        if(realign&&!agendaMotion)edge?.align(true)
      }
      win.webContents.send('lab-layer',layerPayload(target))
    }
  }
}
const compactSettings = path.join(root,'compact-window.json')
let geometry = {}, readableGeometry=true
if (compactClient) {
  try {
    const saved = JSON.parse(fs.readFileSync(compactSettings,'utf8'))
    if (saved && typeof saved==='object'&&!Array.isArray(saved)) geometry=saved
    else readableGeometry=false
  } catch (error) { readableGeometry=error.code==='ENOENT' }
  if (geometry.pinned === true) pinned.add('compact')
  if (geometry.global?.pinned===true) pinned.add('global')
  edgeMode=geometry.edgeMode===true
  autoLower=!edgeMode&&geometry.autoLower !== false
}
// One device-local rollout, never repeated by a reconnect, restore or patch.
async function applyInteractionDefaults(prefs,save){
  if(!product||entrySmoke||geometry.interaction017===true)return prefs
  if(!readableGeometry){
    log('interaction-defaults-skipped',{reason:'unreadable-window-preferences'})
    return prefs
  }
  const defaults={theme:'slate',compact_density:'compact',appearance_mode:'light',material:'frosted'}
  const matches=p=>Object.entries(defaults).every(([key,value])=>p[key]===value)
  const next={...geometry,edgeMode:true,autoLower:false,interaction017:true}
  // Stage first. Publish the marker only after the normal settings transaction.
  const staged=compactSettings+'.tmp'
  try{
    fs.writeFileSync(staged,JSON.stringify(next))
    if(!matches(prefs))prefs=await save(defaults)
    if(!matches(prefs))throw Error('appearance_mismatch')
    fs.renameSync(staged,compactSettings)
  }catch{
    throw Error('interaction_defaults_failed')
  }
  geometry=next
  edgeMode=true
  autoLower=false
  return prefs
}
function storedSize(value, fallback, min, max) {
  return Number.isInteger(value) && value>=min && value<=max ? value : fallback
}

function log(event, details = {}) {
  fs.appendFileSync(logFile, JSON.stringify({ time: new Date().toISOString(),
    pid: process.pid, event, mode, ...details }) + '\n')
}

function sample(win, action, reason) {
  const requestedAt = new Date().toISOString()
  pending = pending.then(() => probe(win, action, reason, requestedAt)).catch(error => {
    log('probe-error', { reason, error: error.message })
    return { error: error.message }
  })
  return pending
}

async function probe(win, action, reason, requestedAt) {
  if (closing || !win || win.isDestroyed()) return
  if ((!autoLower && ['desktop','raise'].includes(action)) ||
      (pinned.has('compact') && ['raise', 'desktop'].includes(action)))
    action = 'snapshot'
  if (['desktop', 'raise'].includes(action) && (win !== wins.get(mode) ||
      !win.isVisible() || win.isMinimized() || (action === 'raise') !== win.isFocused()))
    action = 'snapshot'
  const raw = win.getNativeWindowHandle()
  const address = raw.length === 8 ? raw.readBigUInt64LE() : BigInt(raw.readUInt32LE())
  const hwnd = '0x' + address.toString(16)
  // User32 can synchronously message the owning UI thread during SetWindowPos.
  const native = await new Promise(resolve => {
    const executable = app.isPackaged
      ? path.join(process.resourcesPath,'helpers','CalendarWindowProbe','CalendarWindowProbe.exe')
      : process.env.SHELL_LAB_PYTHON || 'python.exe'
    const entryArgs = app.isPackaged ? [] : ['-I', '-B', path.join(__dirname, 'window_probe.py')]
    activeHelper = execFile(executable, [...entryArgs, action, hwnd],
      { windowsHide: true, encoding: 'utf8', timeout: 3000 }, (error, stdout, stderr) => {
        activeHelper = undefined
        try { resolve(JSON.parse(stdout)) } catch {
          resolve({ error: error?.message || stderr || 'Empty helper response' })
        }
      })
  })
  if (closing || win.isDestroyed()) return
  const bounds = win.getBounds()
  const display = screen.getDisplayMatching(bounds)
  const state = { requestedAt, reason, action, window: win === wins.get('compact') ? 'compact' : win === wins.get('global') ? 'global' : backendPanel?.windowRole?.(win) || 'auxiliary',
    hwnd, focused: win.isFocused(), visible: win.isVisible(), minimized: win.isMinimized(),
    boundsDIP: bounds, positionPx: screen.dipToScreenPoint({ x: bounds.x, y: bounds.y }),
    display: display.id, scale: display.scaleFactor, alwaysOnTop: win.isAlwaysOnTop(), autoLower, native }
  log('probe', state)
  if (win === wins.get(mode)) {
    win.webContents.send('lab-state', JSON.stringify(state, null, 2))
  }
  return native
}

function initEdge(win){
  if(!edgeMode||edge||!compactClient||!win)return
  edge=require('./edge-panel').edgePanel({
    win,screen,
    active:()=>edgeMode&&ready&&!closing&&!draining&&!!tray&&mode==='compact',
    motion:()=>{
      const prefs=require('electron').systemPreferences.getAnimationSettings()
      return prefs.shouldRenderRichAnimation&&!prefs.prefersReducedMotion
    },
    pinned:()=>pinned.has('compact'),
    // At fractional pixel origins Windows may report 561 DIP for a locked 560.
    place:bounds=>resizeCompact(win,appearance?.agenda_open!==false,bounds),
    allowed:async()=>Boolean((await sample(win,'edge-safe','edge-hover'))?.allowed),
    report:error=>log('edge-error',{error})
  })
  if(ready&&win.isVisible())edge.align()
}
function show(target, interactive = false) {
  if (!ready || closing) return
  clearTimeout(lowerTimer)
  edge?.reset()
  const previous = wins.get(mode)
  const win = wins.get(target)
  mode = target
  if (previous !== win) previous.hide()
  if (interactive) { win.show(); win.focus() }
  else win.showInactive()
  sample(win, target === 'compact' && !win.isFocused() ? 'desktop' : 'snapshot', 'show')
  if(target==='compact')edge?.align()
  log('mode-show', { interactive })
}

function changeLayer(action) {
  const target = mode
  const win = wins.get(target)
  if (action === 'pin') {
    if (pinned.has(target)) pinned.delete(target)
    else pinned.add(target)
  } else if (target === 'compact') return windowControls('behavior',autoLower?'normal':'desktop').catch(()=>log('compact-settings-error',{}))
  clearTimeout(lowerTimer)
  // Finish any in-flight HWND_NOTOPMOST before applying the user's choice.
  pending = pending.then(() => {
    if (closing || win.isDestroyed()) return
    win.setAlwaysOnTop(pinned.has(target))
    if (mode === target && win.isVisible() && win.isFocused()) win.moveTop()
    win.webContents.send('lab-layer', layerPayload(target))
  })
  sample(win, target === 'compact' && !win.isFocused() ? 'desktop' : 'snapshot', action)
}

let positionLocked = geometry.positionLocked === true
let startupEnabled, startupQueue=Promise.resolve(), controlRevision=0
function controlsState(){
  return {behavior:edgeMode?'edge':autoLower?'desktop':'normal',locked:positionLocked,
    startup:product&&!entrySmoke ? startupEnabled??null : undefined, revision:controlRevision}
}
function broadcastControls(){
  controlRevision++
  backendPanel?.publishControls?.(controlsState())
}
function setBehavior(behavior,locked){
  const win=wins.get('compact')
  if(!win||win.isDestroyed()||closing||draining)throw Error('window_unavailable')
  const next={...geometry,autoLower:behavior==='desktop',positionLocked:locked,edgeMode:behavior==='edge'}
  const staged=compactSettings+'.tmp'
  fs.writeFileSync(staged,JSON.stringify(next))
  fs.renameSync(staged,compactSettings)
  geometry=next
  positionLocked=locked
  const changed=edgeMode!==next.edgeMode
  edgeMode=next.edgeMode
  if(changed){
    edge?.reset(true)
    edge?.dispose()
    edge=null
    if(edgeMode)initEdge(win)
  }
  autoLower=next.autoLower
  clearTimeout(lowerTimer)
  win.webContents.send('lab-layer',layerPayload('compact'))
  broadcastControls()
  if(mode==='compact'&&win.isVisible()&&!win.isMinimized()&&!pinned.has('compact')){
    if(autoLower&&!win.isFocused())sample(win,'desktop','behavior')
    else if(!autoLower)pending=pending.then(()=>{
      if(!closing&&!autoLower&&mode==='compact'&&!win.isDestroyed()&&win.isVisible()&&!win.isMinimized())win.moveTop()
    })
  }
}
async function windowControls(action,value){
  if(closing||draining)throw Error('window_unavailable')
  if(action==='behavior'&&['desktop','normal','edge'].includes(value))setBehavior(value,positionLocked)
  else if(action==='lock'&&typeof value==='boolean')setBehavior(controlsState().behavior,value)
  else if(action==='startup'&&product&&!entrySmoke&&typeof value==='boolean'){
    if(typeof startupEnabled!=='boolean')throw Error('startup_unavailable')
    if(!await startupSetting(value?'enable':'disable'))throw Error('startup_failed')
  }else if(action==='read'&&value===undefined){
    if(product&&!entrySmoke)await startupSetting('status')
  }else throw Error('invalid_arguments')
  return controlsState()
}
function startupSetting(action){
  if(!product||entrySmoke)return Promise.resolve(false)
  const task=startupQueue.then(()=>closing?false:runStartup(action))
  startupQueue=task.catch(()=>{})
  return task
}
async function runStartup(action) {
  const before=startupEnabled
  const executable=path.join(process.resourcesPath,'helpers','CalendarWindowProbe','CalendarWindowProbe.exe')
  const read=async command=>{
    const {stdout}=await require('node:util').promisify(execFile)(executable,['--startup-'+command],{windowsHide:true,timeout:10000})
    const enabled=JSON.parse(stdout).enabled
    if(typeof enabled!=='boolean')throw Error('invalid_status')
    return enabled
  }
  let ok=true
  try {
    if(action!=='status')await read(action)
    startupEnabled=await read('status')
    if(action!=='status' && startupEnabled!==(action==='enable'))throw Error('startup_mismatch')
  } catch(error) {
    ok=false
    startupEnabled=action==='status'?undefined:await read('status').catch(()=>undefined)
    log('startup-setting-error',{action})
    if(action!=='status')require('electron').dialog.showErrorBox('自启设置失败','请核对当前安装和已有自启脚本。')
  }
  if(ready&&!closing){if(action!=='status'||before!==startupEnabled)makeTray();broadcastControls()}
  return ok
}
function makeTray() {
  if (tray) tray.destroy()
  tray = null
  try {
    tray = new Tray(trayBadge.initialIcon())
    trayBadge.attachTray(tray, name)
    tray.setContextMenu(Menu.buildFromTemplate([
      { label: '显示 Compact', click: () => show('compact') },
      { label: '将 Compact 带到前台', click: () => show('compact', true) },
      { label: '打开 Global', click: () => show('global', true) },
      ...(compactClient?[{label:'AI 私人助理',click:()=>backendPanel?.openChat()}]:[]),
      { label: '隐藏', click: () => {edge?.reset();wins.get(mode).hide()} },
      ...(product&&!entrySmoke?[{label:'开机自动启动',type:'checkbox',enabled:typeof startupEnabled==='boolean',
        checked:startupEnabled===true,click:item=>void startupSetting(item.checked?'enable':'disable')}]:[]),
      ...(product&&!entrySmoke?[{label:'退出并检查更新或修复',click:()=>{
        startUpdate()
      }}]:[]),
      { label: product?'退出桌面月历':'退出实验', click: () => app.quit() }
    ]))
    tray.on('double-click', () => show(mode, true))
    log('tray-created')
  } catch (error) { tray=null;edge?.reset(true);log('tray-error', { error: error.message }) }
}

function recover(reason) {
  clearTimeout(recoveryTimer)
  recoveryTimer = setTimeout(() => {
    if (!ready || closing) return
    if(edge&&mode==='compact'){
      const win=wins.get('compact')
      edge.reset(true)
      resizeCompact(win,appearance?.agenda_open!==false)
      if(win.isVisible())edge.align()
    }
    if(appearance?.material==='frosted')material?.apply(appearance,resolveWindowAppearance().backgroundColor,true)
    const win = wins.get(mode)
    sample(win, mode === 'compact' && win.isVisible() && !win.isMinimized() &&
      !win.isFocused() ? 'desktop' : 'snapshot', reason)
  }, 350)
}

async function start() {
  if (product) {
    const guard = path.join(process.resourcesPath,'helpers','CalendarWindowProbe','CalendarWindowProbe.exe')
    releaseGuard = await require('./instance-guard').reserveApplication(guard,()=>app.quit())
    app.once('will-quit',()=>{const r=releaseGuard;releaseGuard=null;r?.()})
    if(!entrySmoke){
      backendPanel = require('./bridge-panel').bridgePanel(root,undefined,false,shellSettings)
      try { await backendPanel.prepareProduct() }
      catch(error) {
        if(error.message==='migration_cancelled'){app.quit();return}
        const reason={
          interaction_defaults_failed:'未能保存新版窗口偏好，请检查应用配置目录的写入权限和磁盘空间后重试。',
          directory_busy:'档案正在使用，请先退出其他实例。',
          source_changed:'档案来源已变化，请重新核对。',
          conversion_changed:'确认后原档案发生了变化。请保留快照并重新核对。',
          conversion_space:'磁盘空间不足，无法安全创建时间档案。请保留原件和快照，腾出空间后重试。',
          timezone_data_unavailable:'无法确认本机时区或日历时区数据。请核对系统时区和安装文件后重试。',
          invalid_time_installation:'日历程序与时间档案升级声明不一致，请核对安装文件。',
          storage_transition_invalid:'此安装包的时间档案升级声明无效，请使用完整安装包。',
          recovery_required:'上次档案操作尚未完成，请保留现有文件和保护快照。',
          invalid_source:'旧 JSON 未通过校验，请保留原件并核对数据。'
        }[error.message]
        throw new Error(reason || '无法安全打开日历档案。请保留原件、快照及存储状态文件，核对磁盘空间和档案完整性。')
      }
      if(draining||closing)return
      void startupSetting('status')
    }
  } else if (compactClient && !fixture) {
    backendPanel = require('./bridge-panel').bridgePanel(root,undefined,agentFixture,shellSettings)
    try { await backendPanel.prepareStartup() }
    catch(error) { log('startup-appearance-preload-error', { error: error.message }) }
    if (draining || closing) return
  }
  if (!nativeThemeListening && typeof nativeTheme?.on === 'function') {
    nativeTheme.on('updated', onSystemThemeUpdated)
    nativeThemeListening = true
  }
  app.setAppUserModelId(product?'AstroloNeko.DesktopCalendar':'DesktopCalendar.WindowsShellLab')
  log('start', { electron: process.versions.electron, windows: require('node:os').release() })
  const initialAppearance = resolveWindowAppearance()
  for (const target of ['compact', 'global']) {
    const compact = target === 'compact'
    const calendar = compactClient
    const bounds=compact?geometry:(geometry.global||{})
    const savedPosition = calendar && Number.isInteger(bounds.x) && Number.isInteger(bounds.y) &&
      screen.getAllDisplays().some(({workArea:a})=>bounds.x>=a.x && bounds.x<a.x+a.width-60 &&
        bounds.y>=a.y && bounds.y<a.y+a.height-28)
    const iconFile = appIconPath()
    const winBg = calendar ? initialAppearance.backgroundColor : '#f5f4ef'
    const compactW = compactWidthFor(appearance)
    const initialArgs = calendar ? [
      product && !entrySmoke ? '--calendar-product' : '--calendar-lab',
      '--' + target + '-client',
      '--initial-theme=' + initialAppearance.theme,
      '--initial-appearance-mode=' + initialAppearance.appearanceMode,
      '--initial-color-mode=' + initialAppearance.colorMode,
      '--initial-system-mode=' + initialAppearance.systemColorMode,
      '--initial-compact-density=' + initialAppearance.compactDensity,
      ...(fixture ? ['--render-fixture'] : [])
    ] : []
    const win = new BrowserWindow({ title: product && !entrySmoke ? (compact ? '桌面月历' : '桌面月历 · 全局工作台') : name + ' ' + target,
      icon: fs.existsSync(iconFile) ? iconFile : undefined,
      show: false, frame: false,
      ...(savedPosition?{x:bounds.x,y:bounds.y}:{}),
      width: calendar ? (compact ? compactW : storedSize(bounds.width, 1100, 320, 6000)) : compact ? 400 : 720,
      height: calendar ? (compact ? (appearance?.agenda_open === false ? COMPACT_COLLAPSED_HEIGHT : COMPACT_EXPANDED_HEIGHT) : storedSize(bounds.height, 720, 315, 4000)) : compact ? 370 : 520,
      minWidth: calendar ? (compact ? COMPACT_WIDTHS.compact : 320) : undefined,
      minHeight: calendar ? 315 : undefined,
      resizable: !compact, skipTaskbar: compact, backgroundColor: winBg,
      webPreferences: { preload: path.join(__dirname, calendar ? 'bridge-preload.js' : 'preload.js'),
        additionalArguments: initialArgs,
        sandbox: true, contextIsolation: true, nodeIntegration: false } })
    if (calendar) windowBgCache.set(win, winBg)
    wins.set(target, win)
    if(calendar)win.webContents.on('did-finish-load',()=>{
      if(material)win.webContents.send('calendar-material',material.state)
    })
    win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
    win.webContents.on('will-navigate', event => event.preventDefault())
    win.on('close', event => {
      if (!closing) { event.preventDefault(); win.hide() }
    })
    if(calendar&&compact){
      win.on('hide',()=>agendaMotion?.finish())
      win.on('minimize',()=>agendaMotion?.finish())
      win.on('will-move',event=>{
        agendaMotion?.finish()
        if(positionLocked)event.preventDefault()
        else edge?.startDrag()
      })
      win.on('moved',()=>edge?.moved())
      win.on('hide',()=>edge?.manualHide())
      win.on('minimize',()=>edge?.reset())
      win.on('restore',()=>edge?.align())
      win.on('blur',()=>edge?.leave())
    }
    let geometryTimer
    win.once('closed',()=>clearTimeout(geometryTimer))
    for (const event of ['focus', 'blur', 'hide', 'show', 'minimize', 'restore', 'moved', 'resized']) {
      win.on(event, () => {
        if (!ready || closing) return
        if (calendar && ['show','hide','minimize','restore'].includes(event))
          win.webContents.send('lab-active',win.isVisible()&&!win.isMinimized())
        if (calendar && (event==='moved'||event==='resized')) {
          if (!compact && win.isMaximized?.()) return
          clearTimeout(geometryTimer)
          geometryTimer=setTimeout(()=>sample(win,'snapshot','geometry-settled'),200)
          return
        }
        log('window-event', { eventName: event, window: target, focused: win.isFocused() })
        // Hidden edge windows need no Z-order snapshot. Keep the native queue
        // free for the next foreground check, including repeated blur events.
        if (compact && edgeMode && (event === 'hide' || (event === 'blur' && !win.isVisible()))) return
        sample(win, event === 'focus' && compact ? 'raise' : 'snapshot', event)
        if (event === 'focus' && compact) clearTimeout(lowerTimer)
        if (event === 'blur' && compact && autoLower && !pinned.has(target)) {
          clearTimeout(lowerTimer)
          lowerTimer = setTimeout(() => {
            if (mode === target && win.isVisible() && !win.isMinimized() && !win.isFocused())
              sample(win, 'desktop', 'blur+700ms')
          }, 700)
        }
      })
    }
    if (!compact && calendar) {
      for (const event of ['maximize', 'unmaximize']) {
        win.on(event, () => {
          if (!ready || closing || win.isDestroyed()) return
          win.webContents.send('lab-layer', layerPayload('global'))
          log('window-event', { eventName: event, window: target, focused: win.isFocused() })
        })
      }
    }
    if (calendar) {
      backendPanel ??= require('./bridge-panel').bridgePanel(root,undefined,agentFixture,shellSettings)
      if(compact)backendPanel.attachCompact(win)
      else backendPanel.attachGlobal(win)
      await win.loadFile(path.join(__dirname,'calendar','dist','index.html'))
      win.setAlwaysOnTop(pinned.has(target))
      if(appearance)shellSettings.apply(appearance)
      else if(compact)win.setOpacity(geometry.opacity===0.8?0.8:1)
    } else await win.loadFile(path.join(__dirname, 'index.html'), { query: { mode: target } })
    const data = await sample(win, compact ? 'compact-style' : 'snapshot', 'created')
    if (closing) return
    if (data.error || data.calls?.some(call => !call.ok))
      throw new Error('Native initialization failed: ' + JSON.stringify(data))
    if (compact && data.taskbarCreated)
      win.hookWindowMessage(data.taskbarCreated, () => {
        setImmediate(() => {
          if (closing) return
          makeTray()
          recover('explorer')
        })
      })
  }
  makeTray()
  powerMonitor.on('resume', () => recover('resume'))
  screen.on('display-metrics-changed', () => recover('display-metrics'))
  if (compactClient) resizeCompact(wins.get('compact'), appearance?.agenda_open !== false)
  screen.on('display-removed',()=>recover('display-removed'))
  screen.on('display-added',()=>recover('display-added'))
  initEdge(wins.get('compact'))
  ready = true
  if (compactClient) wins.get('compact').webContents.send('lab-layer',layerPayload('compact'))
  show('compact')
  if(formalLab)require('./frosted/formal.cjs')({wins,show,tray,backendPanel,root,resizeCompact})
  else if(materialLab)materialLab.run({wins,show,tray,backendPanel,sample,resizeCompact})
  if (!product && process.argv.includes('--calendar')) openCalendar()
}

function openCalendar() {
  backendPanel ??= require('./bridge-panel').bridgePanel(root,undefined,agentFixture,shellSettings)
  backendPanel.openCalendar()
}

if (process.platform !== 'win32' || !app.requestSingleInstanceLock({ command })) {
  app.quit()
} else if (command === 'quit') {
  app.quit()
} else {
  app.on('second-instance', (_event, argv, _dir, data) => {
    if (data.command === 'quit') app.quit()
    else if (!product && argv.includes('--calendar')) openCalendar()
    else show(mode, true)
  })
  ipcMain.handle('lab-active',event=>{
    const win=[...wins.values()].find(w=>w.webContents===event.sender)
    return Boolean(win && event.senderFrame===win.webContents.mainFrame && win.isVisible()&&!win.isMinimized())
  })
  ipcMain.on('compact-edge-input',(event,type)=>{
    const win=wins.get('compact')
    if(!edge||!win||win.isDestroyed()||event.sender!==win.webContents||
       event.senderFrame!==win.webContents.mainFrame)return
    if(type==='enter')edge.enter()
    if(type==='leave')edge.leave()
    if(type==='hold'||type==='free')edge.protect(type==='hold')
  })
  ipcMain.on('lab-action', (event, action) => {
    const win = wins.get(mode)
    if (!ready || closing || event.sender !== win.webContents ||
        event.senderFrame !== win.webContents.mainFrame) return
    if(product && ['calendar','backend','snapshot','hotkey'].includes(action))return
    switch (action) {
      case 'layer-state':
        win.webContents.send('lab-layer',layerPayload(mode));break
      case 'maximize': {
        if (mode !== 'global' || !win || win.isDestroyed()) break
        if (win.isMaximized?.()) win.unmaximize?.()
        else win.maximize?.()
        break
      }
      case 'expand-agenda':
      case 'collapse-agenda': {
        if (!compactClient || mode!=='compact')break
        edge?.settle()
        resizeCompact(win, action==='expand-agenda')
        edge?.align(true)
        break
      }
      case 'chat': backendPanel?.openChat(); break
      case 'calendar': openCalendar(); break
      case 'backend':
        backendPanel ??= require('./bridge-panel').bridgePanel(root,undefined,agentFixture,shellSettings)
        backendPanel.open()
        break
      case 'switch': show(mode === 'compact' ? 'global' : 'compact', true); break
      case 'click':
        win.focus()
        win.moveTop()
        sample(win, mode === 'compact' ? 'raise' : 'snapshot', 'click')
        break
      case 'pin':
      case 'auto-lower': changeLayer(action); break
      case 'snapshot':
        clearTimeout(delayedSample)
        delayedSample = setTimeout(() => sample(wins.get(mode), 'snapshot', 'manual+5s'), 5000)
        break
      case 'opacity': if(material?.state!=='frosted')win.setOpacity(win.getOpacity() < 0.95 ? 1 : 0.8); break
      case 'hide': win.hide(); break
      case 'hotkey': {
        if (globalShortcut.isRegistered(key)) globalShortcut.unregister(key)
        else globalShortcut.register(key, () => show('global', true))
        log('hotkey', { registered: globalShortcut.isRegistered(key) })
        win.webContents.send('lab-state', 'Ctrl+Alt+Shift+F11: ' + globalShortcut.isRegistered(key))
        break
      }
      case 'quit': app.quit(); break
    }
  })
  app.on('before-quit', event => {
    if (backendPanel?.running || releaseGuard) {
      event.preventDefault()
      if (!draining) {
        draining = true
        edge?.dispose()
        const release = releaseGuard
        releaseGuard = null
        const stopBackend = backendPanel?.running
          ? backendPanel.stop(compactClient&&wins.size===2?Object.fromEntries([...wins].map(([k,w])=>[k,w.getNormalBounds()])):null).catch(error => log('backend-stop-error', { error:error.message }))
          : Promise.resolve()
        stopBackend.then(() => release?.()).finally(() => app.quit())
      }
      return
    }
    closing = true
    edge?.dispose()
    // Behavior preferences are saved atomically when changed.
    activeHelper?.kill()
    for (const timer of [lowerTimer, recoveryTimer, delayedSample]) clearTimeout(timer)
    if (nativeThemeListening && typeof nativeTheme?.removeListener === 'function') {
      nativeTheme.removeListener('updated', onSystemThemeUpdated)
      nativeThemeListening = false
    }
    if (app.isReady()) globalShortcut.unregisterAll()
    tray?.destroy()
    log('quit')
  })
  app.whenReady().then(start).catch(error => {
    log('startup-error', { error: error.message })
    console.error(error.message, logFile)
    if(product)require('electron').dialog.showErrorBox('桌面月历启动失败', error.message)
    app.quit()
  })
}
