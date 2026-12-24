import type {API,Cursor,Row,Month} from './model'

export type Mode='calendar'|'flow'|'timeline'
export const globalViews=['week','flow','timeline'] as const
export type ViewMode=typeof globalViews[number]

// Translate the legacy preference on read only. Compact still has its own calendar.
export function globalView(saved:Mode|'week'):ViewMode {
  if(saved==='week')return 'week'
  return saved==='calendar'||saved==='flow'?'flow':'timeline'
}

export function flowLabels(labels:Record<string,string>,month:Pick<Month,'dates'|'dayStates'>,showHolidays:boolean){
  const result={...labels}
  month.dates.forEach((day,i)=>{
    const state=month.dayStates[i]
    if(!state)return
    const manual=state.custom==='leave'?'请假':state.custom==='holiday'?'放假':''
    if(manual)result[day]=manual
    else if(state.holidayLabel)result[day]=showHolidays?state.holidayLabel:''
  })
  return result
}
export interface Item {
  id:string;title:string;color:string;kind:string;done:boolean;start:string;end:string;
  before?:boolean;after?:boolean;
  effectiveDays:number;category:string|null;ddl:string|null;notes:string;segments:[string,string][]
}
interface Block {item:Item;left:number;right:number;lane:number;start:string;before:boolean;after:boolean;ddl:string|null}
export interface Week {index:number;version:number;days:string[];hidden:number[];risk:string[];blocks:Block[]}
export interface Schedule {cursor:Cursor;days:string[];dayLabels:Record<string,string>;total:number;unfinished:number;deadlines:number;page?:number;rows?:Item[];weeks?:Week[]}
export interface Settings {mode:Mode;theme:string;width:number;opened:boolean;categories:{id:string;name:string;color:string}[]}
export interface WorkspaceAPI extends API {
  timeRange(p:{fromDate:string;toDateExclusive:string;zone:string;cursor:Cursor}):Promise<import('./time-grid-model').RangeData>
  workspace(p:{date:string;mode:Mode;page:string;filter:string;focus?:string}):Promise<Schedule>
  workspaceSearch(p:{text:string}):Promise<{cursor:Cursor;rows:{id:string;title:string;date:string}[]}>
  workspaceState():Promise<Settings>
  setDisplay(p:{mode:Mode|'week';cursor:Cursor}):Promise<unknown>
  setSidebar(p:{open:string;width:string;cursor:Cursor}):Promise<unknown>
}

// Month.apply gives changed dates new arrays. Filter just those dates after a patch.
export function categoryFilter(ids:(string|null)[]|null,reveal:string){
  const cache=new WeakMap<Row[],Row[]>()
  return (rows:Row[])=>{
    if(!ids)return rows
    let result=cache.get(rows)
    if(!result){
      result=rows.filter(r=>r.id===reveal||ids.includes(('category' in r?r.category:null) as string|null))
      cache.set(rows,result)
    }
    return result
  }
}
