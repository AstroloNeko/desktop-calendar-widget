const {contextBridge, ipcRenderer} = require('electron')
const lab = process.argv.includes('--calendar-lab') && !process.argv.includes('--calendar-product')
const api = {}
let timeSession=null
if((process.argv.includes('--calendar-product') || (lab && process.argv.includes('--te8-isolated'))) &&
   process.argv.some(arg=>arg==='--compact-client'||arg==='--global-client')){
  const editor={session:()=>timeSession}
  const methods=['read','save','preview','remove']
  if(process.argv.includes('--global-client'))methods.push('grid')
  for(const method of methods)
    editor[method]=p=>ipcRenderer.invoke('bridge-timeEditor',method,p).then(reply=>{
      if(reply.error)throw Error(reply.error)
      return reply.result
    })
  ipcRenderer.on('bridge-offline',()=>{timeSession=null})
  contextBridge.exposeInMainWorld('timeDesktop',editor)
}
if(process.argv.some(arg=>['--compact-client','--global-client','--settings-client'].includes(arg))){
  const weather={
    weatherState:()=>ipcRenderer.invoke('bridge-weatherState',{}),
    weatherRefresh:params=>ipcRenderer.invoke('bridge-weatherRefresh',params),
    onChanged:callback=>{
      const listener=()=>callback()
      ipcRenderer.on('weather-change',listener)
      return ()=>ipcRenderer.removeListener('weather-change',listener)
    }
  }
  if(process.argv.includes('--settings-client')){
    const tools={}
    for(const name of ['toolsState','toolsAgent','toolsGrant','toolsRevoke'])
      tools[name]=p=>ipcRenderer.invoke('bridge-'+name,p)
    contextBridge.exposeInMainWorld('calendarTools',tools)
    weather.weatherSearch=params=>ipcRenderer.invoke('bridge-weatherSearch',params)
    weather.saveWeather=params=>ipcRenderer.invoke('bridge-saveWeather',params)
  }
  contextBridge.exposeInMainWorld('calendarWeather',weather)
}
if(process.argv.includes('--global-client')){
  api.timeRange=params=>ipcRenderer.invoke('bridge-timeRange',params)
  api.timeViews=params=>ipcRenderer.invoke('bridge-timeViews',params)
  api.timeSearch=params=>ipcRenderer.invoke('bridge-timeSearch',params)
  const memos={onExternalCreate:callback=>{
    const listener=()=>callback()
    ipcRenderer.on('memo-change',listener)
    return ()=>ipcRenderer.removeListener('memo-change',listener)
  }}
  for(const method of ['memoState','memoReceipt','memoCreate','memoUpdate','memoDelete'])
    memos[method]=(params={})=>ipcRenderer.invoke('bridge-'+method,params)
  contextBridge.exposeInMainWorld('calendarMemos',memos)
}
if (lab) {
  api.fixtureDate = process.argv.includes('--render-fixture') ? '2026-08-01' : null
  for (const method of ['disconnect','resources','day','month','edit','delete'])
    api[method] = params => ipcRenderer.invoke('bridge-' + method, params)
}
const agent={}
for(const method of ['agentState','agentResult','agentNew','agentClear','agentSend','agentSelect','agentConfirm','agentCancel'])
  agent[method]=params=>ipcRenderer.invoke('bridge-'+method,params)
agent.changed=callback=>{
  const listener=()=>callback()
  ipcRenderer.on('agent-change',listener)
  return ()=>ipcRenderer.removeListener('agent-change',listener)
}
agent.standalone=process.argv.includes('--agent-client')
agent.open=sid=>ipcRenderer.invoke('bridge-agentWindow',{sid})
if(agent.standalone){
  let target=process.argv.find(arg=>arg.startsWith('--agent-session='))?.slice('--agent-session='.length)
  let listener
  ipcRenderer.on('agent-session',(_e,sid)=>{target=sid;listener?.(sid)})
  agent.onSession=f=>{listener=f;if(target)f(target);return ()=>{listener=undefined}}
}
contextBridge.exposeInMainWorld('calendarAgent',agent)
const isCompactClient = process.argv.includes('--compact-client')
if(isCompactClient){
  let stop
  ipcRenderer.on('lab-layer',(_,layer)=>{
    if(!layer.edgeMode){stop?.();stop=undefined;return}
    if(stop)return
    const ctl=new AbortController()
    const opts={signal:ctl.signal,capture:true}
    let pressed=false,held
    const send=value=>ipcRenderer.send('compact-edge-input',value)
    const sync=()=>{
      const field=document.activeElement
      const hold=pressed||!!document.querySelector('dialog[open],details.window-menu[open],.record-menu,[role="dialog"],:popover-open')||
        (document.hasFocus()&&!!field?.matches('textarea,input,select,[contenteditable="true"]'))
      if(hold!==held){held=hold;send(hold?'hold':'free')}
    }
    const check=()=>queueMicrotask(sync)
    const release=()=>{pressed=false;check()}
    const on=(type,fn)=>window.addEventListener(type,fn,opts)
    on('pointerdown',()=>{pressed=true;sync()})
    for(const key of ['pointerup','pointercancel','blur','dragend'])on(key,release)
    for(const key of ['focusin','focusout','toggle','close','click','keyup'])on(key,check)
    on('mouseout',e=>{if(!e.relatedTarget)send('leave')})
    on('mouseover',e=>{if(!e.relatedTarget)send('enter')})
    const overlays=new MutationObserver(()=>{if(!pressed)sync()})
    overlays.observe(document,{childList:true,subtree:true,attributes:true,attributeFilter:['open']})
    stop=()=>{ctl.abort();overlays.disconnect()}
    sync()
  })
}
const readArg=(prefix)=>process.argv.find(arg=>arg.startsWith(prefix))?.slice(prefix.length)
const normTheme=v=>v==='slate'||v==='gemini_reviewing'?'slate':'modern'
const normMode=v=>v==='dark'||v==='system'?v:'light'
const normColor=v=>v==='dark'?'dark':'light'
const normDensity=v=>(v==='compact'||v==='standard'||v==='spacious')?v:'compact'
const normMaterial=v=>['solid','frosted','unsupported','failed'].includes(v)?v:'solid'
const frostedSurface=isCompactClient||process.argv.includes('--global-client')||process.argv.includes('--settings-client')||process.argv.includes('--agent-client')
let materialState=normMaterial(readArg('--initial-material='))
const materialListeners=new Set()
ipcRenderer.on('calendar-material',(_event,value)=>{
  if(!['solid','frosted','unsupported','failed'].includes(value)||value===materialState)return
  materialState=value
  applyHintToRoot()
  for(const notify of materialListeners)notify()
})
let currentSystemColor=normColor(readArg('--initial-system-mode='))
const hasAppearanceHint=process.argv.some(arg=>arg.startsWith('--initial-theme='))
let liveHint=hasAppearanceHint?{
  theme:normTheme(readArg('--initial-theme=')),
  appearance_mode:normMode(readArg('--initial-appearance-mode=')),
  color_mode:normColor(readArg('--initial-color-mode=')),
  compact_density:normDensity(readArg('--initial-compact-density='))
}:null
function applyHintToRoot(){
  if(!liveHint||typeof document==='undefined')return
  const apply=()=>{
    const root=document.documentElement
    if(!root)return
    root.dataset.theme=liveHint.theme
    root.dataset.colorMode=liveHint.color_mode
    root.dataset.material=frostedSurface&&materialState==='frosted'?'frosted':'solid'
    if(isCompactClient)root.dataset.density=liveHint.compact_density
  }
  if(document.documentElement)apply()
  else if(typeof window!=='undefined')window.addEventListener('DOMContentLoaded',apply,{once:true})
}
applyHintToRoot()
const systemColorListeners=new Set()
ipcRenderer.on('system-color-mode',(_event,mode)=>{
  const next=normColor(mode)
  currentSystemColor=next
  if(liveHint&&liveHint.appearance_mode==='system'){
    liveHint={...liveHint,color_mode:next}
    applyHintToRoot()
  }
  for(const fn of Array.from(systemColorListeners))fn(next)
})
ipcRenderer.on('appearance-change',(_event,prefs)=>{
  if(!prefs||typeof prefs!=='object')return
  const mode=normMode(prefs.appearance_mode)
  liveHint={
    theme:normTheme(prefs.theme),
    appearance_mode:mode,
    color_mode:mode==='system'?currentSystemColor:mode,
    compact_density:normDensity(prefs.compact_density)
  }
  applyHintToRoot()
})
const settings={}
if(process.argv.includes('--calendar-product')){
  settings.productUpdate=()=>ipcRenderer.invoke('bridge-productUpdate')
  settings.installUpdate=tag=>ipcRenderer.invoke('bridge-installUpdate',{tag})
  settings.projectHome=()=>ipcRenderer.invoke('bridge-projectHome')
}
if(process.argv.includes('--settings-client')||process.argv.includes('--global-client')){
  const batch=process.argv.find(arg=>arg.startsWith('--reminder-batch='))?.slice('--reminder-batch='.length)
  let pending=batch?{kind:'batch',key:batch}:undefined, listener
  ipcRenderer.on('notification-target',(_event,value)=>{
    if(listener)listener(value)
    else pending=value
  })
  settings.onNotification=callback=>{
    listener=callback
    if(pending){const value=pending;pending=undefined;callback(value)}
    return ()=>{if(listener===callback)listener=undefined}
  }
}
for(const method of ['checkUpdate','releaseHistory','dayStatus','setDayStatus','appearanceState','settingsState','holidayLabels','reminderStatus','cancelSnooze','remoteHistory','remoteHealth','briefPreview','testDelivery','deliveryTests','copyLocalToken','clearProvider','providerCheck','remoteCheck','saveAppearance',
    'saveReminders','saveProvider','saveRemote','remoteBind','retryRemoteSave','remoteUnbind','manageFile'])
  settings[method]=(params={})=>ipcRenderer.invoke('bridge-'+method,params)
for(const [key,channel] of [['onAppearance','appearance-change'],['onRemote','remote-change'],['onUpdateProgress','update-progress']]){
  settings[key]=callback=>{
    const fn=(_event,data)=>callback(data)
    ipcRenderer.on(channel,fn)
    return ()=>ipcRenderer.removeListener(channel,fn)
  }
}
settings.currentAppearanceHint=()=>liveHint?{...liveHint}:null
settings.materialState=()=>materialState
settings.onMaterial=callback=>{
  materialListeners.add(callback)
  return ()=>materialListeners.delete(callback)
}
settings.systemColorMode=()=>currentSystemColor
settings.onSystemColorMode=callback=>{
  systemColorListeners.add(callback)
  return ()=>systemColorListeners.delete(callback)
}
settings.standalone=process.argv.includes('--settings-client')
settings.openWindow=date=>ipcRenderer.invoke('bridge-settingsWindow',{date})
if(settings.standalone){
  settings.windowControls=(action,value)=>ipcRenderer.invoke('bridge-windowControls',action,value)
  settings.onWindowControls=fn=>{
    const listener=(_,state)=>fn(state)
    ipcRenderer.on('window-controls',listener)
    return ()=>ipcRenderer.removeListener('window-controls',listener)
  }
  let currentDate=process.argv.find(arg=>arg.startsWith('--settings-date='))?.slice('--settings-date='.length)||''
  let dateListener
  ipcRenderer.on('settings-date',(_e,date)=>{currentDate=date;dateListener?.(date)})
  settings.initialDate=currentDate
  settings.onDate=fn=>{dateListener=fn;if(currentDate)fn(currentDate);return ()=>{dateListener=undefined}}
}
contextBridge.exposeInMainWorld('calendarSettings',settings)
api.setSidebar=params=>ipcRenderer.invoke('bridge-setSidebar',params)
api.commandSearch=params=>ipcRenderer.invoke('bridge-commandSearch',params)
api.workspaceSearch=params=>ipcRenderer.invoke('bridge-workspaceSearch',params)
api.connect=async params=>{
  const h=await ipcRenderer.invoke('bridge-connect',params)
  timeSession=h?.contract===2 && typeof h.readOnly==='boolean' && typeof h.zone==='string' && h.cursor
    ? {session:h.cursor.session,epoch:h.cursor.epoch,zone:h.zone,readOnly:h.readOnly} : null
  return h
}
for (const method of ['health','renderMonth','renderEvent','compactInfo','create','undo','redo','editorRead','previewSchedule','saveEvent','saveCategory','saveRoutine','completeRoutine','deleteCategory','deleteRoutine','bulkEvents','commitSchedule','receipt','workspace','workspaceState','setDisplay'])
  api[method] = params => ipcRenderer.invoke('bridge-' + method, params)
for (const [name,channel] of [['changed','bridge-change'],['offline','bridge-offline']]) {
  api[name] = callback => {
    const listener = (_event, data) => callback(data)
    ipcRenderer.on(channel, listener)
    return () => ipcRenderer.removeListener(channel, listener)
  }
}
contextBridge.exposeInMainWorld('bridge', api)
if (process.argv.some(arg=>arg==='--compact-client'||arg==='--global-client')) {
  contextBridge.exposeInMainWorld('calendarHost',{
    mode:process.argv.includes('--global-client')?'global':'compact',
    active:()=>ipcRenderer.invoke('lab-active'),
    onActive(callback){
      const fn=(_event,value)=>callback(value)
      ipcRenderer.on('lab-active',fn)
      return ()=>ipcRenderer.removeListener('lab-active',fn)
    }
  })
  const isGlobalClient = process.argv.includes('--global-client')
  contextBridge.exposeInMainWorld('compactShell', {
    act(action) {
      if (['chat','switch','pin','auto-lower','opacity','hide',...(isGlobalClient?['maximize']:[]),...(lab ? ['backend'] : []),'quit','expand-agenda','collapse-agenda'].includes(action)) ipcRenderer.send('lab-action',action)
    },
    onLayer(callback) {
      const fn=(_event,state)=>callback(state)
      ipcRenderer.on('lab-layer',fn)
      ipcRenderer.send('lab-action','layer-state')
      return ()=>ipcRenderer.removeListener('lab-layer',fn)
    }
  })
}
