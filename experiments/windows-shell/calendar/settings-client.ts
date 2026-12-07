import {useEffect,useState} from 'react'

export interface Appearance {
  keyboard_hotkeys:Record<string,string>;theme:string;opacity:number;agenda_open:boolean;show_holidays:boolean;window_mode:string;global_pinned:boolean
  global_view_hotkey:string;assistant_hotkey:string
}
export type Fields=Record<string,string|boolean|number>
export interface SettingsState {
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
  standalone?:boolean
  onNotification?(fn:(action:{kind:'event';date:string;id:string}|{kind:'batch';key:string})=>void):()=>void
  initialDate?:string
  onDate?(fn:(date:string)=>void):()=>void
  openWindow?(date:string):Promise<boolean>
}
interface Write {version:string;payload:string}
declare global {interface Window{calendarSettings:SettingsAPI}}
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
  preview:(slot:string,brief:Fields,privacy:boolean)=>window.calendarSettings.briefPreview({slot,payload:JSON.stringify({brief,private:privacy})}),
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

export function useAppearance(){
  const [prefs,set]=useState<Appearance>()
  useEffect(()=>{
    const api=window.calendarSettings
    if(!api)return
    let active=true,changed=false
    const off=api.onAppearance(value=>{changed=true;set(value)})
    window.bridge.connect().then(()=>api.appearanceState()).then(value=>{if(active&&!changed)set(value)}).catch(()=>{})
    return ()=>{active=false;off()}
  },[])
  return prefs
}
