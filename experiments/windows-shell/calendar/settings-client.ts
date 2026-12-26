import {useEffect,useLayoutEffect,useState,useSyncExternalStore} from 'react'

export type AppearanceMode='light'|'dark'|'system'
export type ColorMode='light'|'dark'
export type CompactDensity='compact'|'standard'|'spacious'
export interface AppearanceHint {
  theme:'modern'|'slate'
  appearance_mode:AppearanceMode
  color_mode:ColorMode
  compact_density?:CompactDensity
}
type MaterialState='solid'|'frosted'|'unsupported'|'failed'
const subscribeMaterial=(notify:()=>void)=>window.calendarSettings?.onMaterial?.(notify)??(()=>{})
const readMaterial=()=>window.calendarSettings?.materialState?.()??'solid'
export function useMaterial(){
  return useSyncExternalStore(subscribeMaterial,readMaterial,()=> 'solid' as const)
}

export interface Appearance {
  material?:'solid'|'frosted'
  keyboard_hotkeys:Record<string,string>;theme:string;appearance_mode:AppearanceMode;compact_density:CompactDensity;opacity:number;agenda_open:boolean;show_holidays:boolean;window_mode:string;global_pinned:boolean
  global_view_hotkey:string;assistant_hotkey:string
}
export type Fields=Record<string,string|boolean|number>
export interface SettingsState {
  isolatedTimeZone?:string
  productVersion?:string;registered?:Record<string,string>;version:string;appearance:Appearance;provider:Fields;remote:Fields;reminders:Fields&{brief:Fields};storage:string
}
export interface UpdateCheckResult {
  current:string;latest:string;tag:string;name:string;notes:string;releaseUrl:string;newer:boolean
}
type ReminderPage={rows:{id:string;plan:string;snoozed:boolean;title:string;when:string;status:string;detail:string;qq:string;windows:string}[];total:number;cursor:import('./model').Cursor}
interface SettingsAPI {
  checkUpdate?():Promise<UpdateCheckResult>;installUpdate?(tag:string):Promise<boolean>
  productUpdate?():Promise<void>;projectHome?():Promise<void>
  onUpdateProgress?(fn:(data:{percent:number})=>void):()=>void
  testDelivery(p:{slot:string;payload:string;channel:string;version:string}):Promise<boolean>
  deliveryTests():Promise<{channel:string;status:string;detail:string}[]>
  releaseHistory(p:{version:string}):Promise<{current:string;versions:string[];notes:string}>
  dayStatus(p:{date:string}):Promise<{cursor:ReminderPage['cursor'];status:string}>
  setDayStatus(p:{date:string;end:string;status:string;cursor:ReminderPage['cursor']}):Promise<boolean>
  remoteHealth(p:{url:string}):Promise<boolean>
  clearProvider(p:{version:string}):Promise<SettingsState>;copyLocalToken():Promise<boolean>
  cancelSnooze(p:{id:string;plan:string;cursor:ReminderPage['cursor']}):Promise<boolean>
  remoteHistory():Promise<{result:string;channel:string;upload:string;notification:string}[]>
  briefPreview(p:{slot:string;payload:string}):Promise<{at:string;count:number;titles:string[];progress:string}>
  settingsState():Promise<SettingsState>;appearanceState():Promise<Appearance>
  saveAppearance(p:Write):Promise<SettingsState>;saveReminders(p:Write):Promise<SettingsState>
  saveProvider(p:Write):Promise<SettingsState>;saveRemote(p:Write):Promise<SettingsState>
  retryRemoteSave(p:{ticket:string}):Promise<SettingsState>
  remoteUnbind(p:{version:string}):Promise<SettingsState>
  remoteBind(p:{version:string;url:string;code:string}):Promise<SettingsState>
  reminderStatus(p:{page:string;batch?:string}):Promise<ReminderPage>
  remoteCheck():Promise<boolean>;providerCheck():Promise<boolean>;manageFile(p:{action:string}):Promise<boolean>
  holidayLabels(p:{date:string}):Promise<Record<string,string>>
  onAppearance(fn:(prefs:Appearance)=>void):()=>void;onRemote(fn:(data:{status:string})=>void):()=>void
  materialState?():MaterialState
  onMaterial?(notify:()=>void):()=>void
  currentAppearanceHint?():AppearanceHint|null
  systemColorMode?():ColorMode
  onSystemColorMode?(fn:(mode:ColorMode)=>void):()=>void
  windowControls?:(action:string,value?:string|boolean)=>Promise<ControlState>
  onWindowControls?:(fn:(s:ControlState)=>void)=>()=>void
  standalone?:boolean
  onNotification?(fn:(action:{kind:'event';date:string;id:string}|{kind:'batch';key:string})=>void):()=>void
  initialDate?:string
  onDate?(fn:(date:string)=>void):()=>void
  openWindow?(date:string):Promise<boolean>
}
interface Write {version:string;payload:string}
declare global {interface Window{calendarSettings:SettingsAPI}}
interface ControlState {behavior:string;locked:boolean;startup?:boolean|null;revision:number}
export function useWindowControls(){
  const [state,set]=useState<ControlState>()
  const [busy,wait]=useState(false)
  const [failed,fail]=useState(false)
  const accept=(next:ControlState)=>set(old=>old&&old.revision>next.revision?old:next)
  useEffect(()=>{
    const api=window.calendarSettings
    let live=true
    const off=api.onWindowControls?.(accept)
    api.windowControls?.('read').then(s=>{if(live)accept(s)},()=>{if(live)fail(true)})
    return ()=>{live=false;off?.()}
  },[])
  async function change(action:string,value?:string|boolean){
    if(busy)return
    wait(true);fail(false)
    try{accept(await window.calendarSettings.windowControls!(action,value))}
    catch{fail(true)}
    finally{wait(false)}
  }
  return {state,busy,failed,change}
}
export const settingsClient={
  delivery:(slot:string,channel:string,version:string,brief:Fields,privacy:boolean)=>window.calendarSettings.testDelivery({slot,channel,version,payload:JSON.stringify({brief,private:privacy})}),
  checkUpdate:()=>window.calendarSettings.checkUpdate?.(),
  installUpdate:(tag:string)=>window.calendarSettings.installUpdate?.(tag),
  update:()=>window.calendarSettings.productUpdate?.(),
  home:()=>window.calendarSettings.projectHome?.(),
  releases:(version:string)=>window.calendarSettings.releaseHistory({version}),
  deliveries:()=>window.calendarSettings.deliveryTests(),
  day:(date:string)=>window.calendarSettings.dayStatus({date}),
  setDay:(date:string,end:string,status:string,cursor:ReminderPage['cursor'])=>window.calendarSettings.setDayStatus({date,end,status,cursor}),
  holidays:(date:string)=>window.calendarSettings.holidayLabels({date}),
  read:()=>window.calendarSettings.settingsState(),
  save:(method:'saveAppearance'|'saveReminders'|'saveProvider'|'saveRemote',version:string,patch:object)=>
    window.calendarSettings[method]({version,payload:JSON.stringify(patch)}),
  async quick(patch:Partial<Appearance>){
    const current=await this.read()
    return this.save('saveAppearance',current.version,patch)
  },
  reminders:(page=0,batch='')=>window.calendarSettings.reminderStatus({page:String(page),...(batch?{batch}:{})}),
  clearProvider:(version:string)=>window.calendarSettings.clearProvider({version}),
  copyToken:()=>window.calendarSettings.copyLocalToken(),
  remoteHistory:()=>window.calendarSettings.remoteHistory(),
  preview:(slot:string,brief:Fields,privacy:boolean)=>window.calendarSettings.briefPreview({slot,payload:JSON.stringify({brief,private:privacy,zone:Intl.DateTimeFormat().resolvedOptions().timeZone})}),
  cancelSnooze:(id:string,plan:string,cursor:ReminderPage['cursor'])=>window.calendarSettings.cancelSnooze({id,plan,cursor}),
  checkProvider:()=>window.calendarSettings.providerCheck(),
  health:(url:string)=>window.calendarSettings.remoteHealth({url}),
  checkRemote:()=>window.calendarSettings.remoteCheck(),
  bind:(version:string,url:string,code:string)=>window.calendarSettings.remoteBind({version,url,code}),
  retryBinding:(ticket:string)=>window.calendarSettings.retryRemoteSave({ticket}),
  unbind:(version:string)=>window.calendarSettings.remoteUnbind({version}),
  file:(action:string)=>window.calendarSettings.manageFile({action})
}
export function normalizeTheme(id?:string):'modern'|'slate'{
  return id==='slate'||id==='gemini_reviewing'?'slate':'modern'
}

export function normalizeAppearanceMode(mode?:string):AppearanceMode{
  return mode==='dark'||mode==='system'?mode:'light'
}

export function normalizeCompactDensity(value?:string):CompactDensity{
  return value==='compact'||value==='standard'||value==='spacious'?value:'compact'
}

export function resolveColorMode(mode:AppearanceMode,systemDark:boolean):ColorMode{
  return mode==='system'?(systemDark?'dark':'light'):mode
}

export function applyRootAppearance(theme:'modern'|'slate',colorMode:ColorMode){
  if(typeof document==='undefined')return
  const root=document.documentElement
  root.dataset.theme=theme
  root.dataset.colorMode=colorMode
  root.dataset.material??='solid'
}

export function applyInitialRootAppearance(){
  if(typeof window==='undefined')return
  const hint=window.calendarSettings?.currentAppearanceHint?.()
  if(!hint)return
  const theme=normalizeTheme(hint.theme)
  const mode=normalizeAppearanceMode(hint.appearance_mode)
  const sysDark=window.calendarSettings?.systemColorMode?.()==='dark'
  const colorMode=mode==='system'?(window.calendarSettings?.systemColorMode? (sysDark?'dark':'light') : hint.color_mode):mode
  applyRootAppearance(theme,colorMode)
}

export function subscribeAppearance(
  api:Pick<SettingsAPI,'appearanceState'|'onAppearance'>,
  connect:()=>Promise<unknown>,
  onValue:(prefs:Appearance)=>void
){
  let active=true,seq=0
  const off=api.onAppearance(value=>{
    seq++
    if(active)onValue(value)
  })
  const seen=seq
  void connect().then(()=>api.appearanceState()).then(value=>{
    if(active&&seq===seen)onValue(value)
  }).catch(()=>{})
  return ()=>{active=false;off()}
}

export function useAppearance(){
  const [prefs,set]=useState<Appearance>()
  useEffect(()=>{
    const api=window.calendarSettings
    if(!api)return
    return subscribeAppearance(api,()=>window.bridge.connect(),set)
  },[])
  return prefs
}

export function useSystemDark():boolean{
  const [dark,setDark]=useState<boolean>(()=>{
    if(typeof window==='undefined')return false
    const api=window.calendarSettings
    if(api?.systemColorMode)return api.systemColorMode()==='dark'
    return typeof window.matchMedia==='function'
      ? window.matchMedia('(prefers-color-scheme: dark)').matches
      : false
  })
  useEffect(()=>{
    const api=window.calendarSettings
    if(api?.onSystemColorMode){
      if(api.systemColorMode)setDark(api.systemColorMode()==='dark')
      return api.onSystemColorMode(mode=>setDark(mode==='dark'))
    }
    if(typeof window.matchMedia!=='function')return
    const media=window.matchMedia('(prefers-color-scheme: dark)')
    setDark(media.matches)
    const onChange=(e:MediaQueryListEvent)=>setDark(e.matches)
    media.addEventListener('change',onChange)
    return ()=>media.removeEventListener('change',onChange)
  },[])
  return dark
}

export function useResolvedAppearance(fallbackTheme?:string){
  const prefs=useAppearance()
  const systemDark=useSystemDark()
  const hint=typeof window!=='undefined'?window.calendarSettings?.currentAppearanceHint?.():null
  const theme=normalizeTheme(prefs?.theme??hint?.theme??fallbackTheme)
  const appearanceMode=normalizeAppearanceMode(prefs?.appearance_mode??hint?.appearance_mode)
  const compactDensity=normalizeCompactDensity(prefs?.compact_density??hint?.compact_density)
  const hasSystemBridge=typeof window!=='undefined'&&Boolean(window.calendarSettings?.systemColorMode||(typeof window.matchMedia==='function'))
  const colorMode=prefs
    ? resolveColorMode(appearanceMode,systemDark)
    : hint
      ? (appearanceMode==='system'?(hasSystemBridge?(systemDark?'dark':'light'):hint.color_mode):appearanceMode)
      : resolveColorMode(appearanceMode,systemDark)
  useLayoutEffect(()=>{
    applyRootAppearance(theme,colorMode)
  },[theme,colorMode])
  return {prefs,theme,appearanceMode,colorMode,systemDark,compactDensity}
}
