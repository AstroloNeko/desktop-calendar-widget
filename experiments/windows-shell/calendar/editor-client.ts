import type {Cursor} from './model'

const sameCursor=(a:Cursor,b:Cursor)=>
  a.session===b.session&&a.epoch===b.epoch&&a.revision.session===b.revision.session&&a.seq===b.seq&&a.revision.generation===b.revision.generation

export type Kind='event'|'routine'|'category'|'routines'|'categories'|'batch'
export type Value=string|boolean|number|number[]|null
export type Values=Record<string,Value>
export interface Request {kind:Kind;id:string;day:string;cursor:Cursor;ids?:string[];deleting?:boolean;endDay?:string}
export interface Draft {
  cursor:Cursor;values?:Values;end?:string;done?:boolean;rule?:Values|null
  categories?:{id:string;name:string}[];rows?:{id:string;title:string}[];total?:number;categoryTotal?:number;planned?:boolean;completions?:number;days?:string[]
}
export interface SchedulePreview {
  changed:boolean
  cursor?:Cursor
  ids?:string[]
  startDate?:string
  endDate?:string
  deadlineDate?:string|null
  effectiveDays?:string[]
}
type Command='saveEvent'|'saveRoutine'|'saveCategory'|'completeRoutine'|'deleteRoutine'|'deleteCategory'|'bulkEvents'|'commitSchedule'
interface Result {changed:boolean}
type Payload={id:string;payload:string;cursor:Cursor}
type PrivateAPI=Record<Command,(p:Payload&{operation:string})=>Promise<Result>> & {
  editorRead(p:{id:string;kind:Kind|'completions';date:string;page:string}):Promise<Draft>
  previewSchedule(p:Payload):Promise<SchedulePreview>
  receipt(p:{operation:string}):Promise<{committedRevision:number|null}>
  health():Promise<{cursor:Cursor}>
  undo(p:{operation:string;cursor:Cursor}):Promise<Result>
  redo(p:{operation:string;cursor:Cursor}):Promise<Result>
}
const SCHEDULE_ERRORS:[RegExp,string][]=[
  [/\b(?:stale_cursor|stale_snapshot)\b/,'日程数据已更新，当前拖动已取消，请刷新后重新拖动。'],
  [/\bambiguous_schedule\b/,'该事项包含多个时间块或混合排期，请双击打开编辑器调整。'],
  [/\b(?:fixed_)?deadline_only\b/,'仅含固定截止日期的事项不支持直接拖动，请双击编辑截止时间。'],
  [/\binvalid_schedule_anchor\b/,'当前抓取位置不是有效排期日期（如非工作日、空洞或独立截止标记），已恢复原位。'],
  [/\bclipped_schedule_edge\b/,'该端点跨月被截断，暂不支持在此直接拉边调整，请切换月份或双击编辑。'],
  [/\bpoint_move_only\b/,'单一时间点事项仅支持整体拖动改期，不支持拉伸跨度。'],
  [/\bsnooze_review_required\b/,'该事项存在暂缓提醒，请双击打开编辑器确认后再调整时间。'],
  [/\bdisplay_day_mismatch\b/,'目标日期涉及时区偏移变化，会导致显示日期错位，请双击打开编辑器调整。'],
  [/\b(?:(?:start|end|deadline)_)?ambiguous_time\b/,'目标日期遇到夏令时重复时刻，请双击打开编辑器选择具体时段。'],
  [/\b(?:(?:start|end|deadline)_)?nonexistent_time\b/,'目标日期遇到夏令时跳过时刻，请双击打开编辑器调整具体时间。'],
  [/\b(?:invalid_range|invalid_duration|invalid_workday_count)\b/,'调整后的起止日期范围无效，已恢复原位。'],
  [/\b(?:invalid_date|invalid_edge)\b/,'目标日期或操作边界无效，已恢复原位。'],
  [/\bmissing_event\b/,'该事项不存在或已被删除，请刷新后核对。'],
  [/\bseries_read_only\b/,'循环系列事项暂不支持直接拖动修改。'],
  [/\balready_committed\b/,'该排期变更已提交，无需重复操作。'],
]
export function scheduleErrorMessage(error:unknown):string{
  const raw=String(error??'').trim()
  if(raw.includes('提交结果未知'))return raw.replace(/^(?:Error:\s*)+/,'')
  const cleaned=raw
    .replace(/^Error:\s*Error invoking remote method '[^']+':\s*/i,'')
    .replace(/^(?:[A-Za-z_.]+Error:\s*)+/,'')
    .trim()
  for(const [pattern,message] of SCHEDULE_ERRORS){
    if(pattern.test(cleaned))return message
  }
  return cleaned?'排期调整未生效：'+cleaned:'排期调整失败，已恢复原位。'
}
const api=()=>window.bridge as unknown as PrivateAPI
export const loadDraft=(r:Request,page:number)=>api().editorRead({id:r.id,kind:r.kind==='batch'?'event':r.kind,date:r.day,page:String(page)})
async function execute(cursor:Cursor,call:(operation:string)=>Promise<Result>){
  const operation=crypto.randomUUID()
  try{return await call(operation)}catch(e){
    if(!String(e).includes('execution_uncertain'))throw e
    try{
      const before=await api().health()
      if(cursor.epoch&&before.cursor.epoch===cursor.epoch){
        const receipt=await api().receipt({operation})
        const after=await api().health()
        if(after.cursor.epoch===cursor.epoch&&after.cursor.session===before.cursor.session&&receipt.committedRevision!==null)return {changed:true}
      }
    }catch{/* Reconciliation can be unavailable while the runtime is offline. */}
    // A receipt from another storage epoch cannot establish this outcome.
    throw new Error('提交结果未知，请刷新核对。操作号 '+operation+'，档案 '+cursor.epoch)
  }
}
export interface QuickAddOptions {
  kind?: string
  color?: string
  categoryId?: string
  colorMode?: 'inherit' | 'override'
}
export const quickAdd=(cursor:Cursor,date:string,title:string,options?:QuickAddOptions)=>
  execute(cursor,async operation=>{await window.bridge.create({operation,cursor,date,title,...options});return {changed:true}})
export const save=(method:Command,r:Request,data:unknown)=>execute(r.cursor,operation=>
  api()[method]({id:r.id,cursor:r.cursor,payload:JSON.stringify(data),operation}))
export const history=(method:'undo'|'redo',cursor:Cursor)=>execute(cursor,operation=>api()[method]({cursor,operation}))
export async function schedule(r:Request,edge:string,anchor:string,target:string){
  if(anchor===target)return
  const data={edge,anchor,target}
  const preview=await api().previewSchedule({id:r.id,cursor:r.cursor,payload:JSON.stringify(data)})
  if(preview.cursor&&!sameCursor(preview.cursor,r.cursor))throw new Error('stale_cursor')
  if(!preview.changed)return false
  return (await save('commitSchedule',r,data)).changed
}

export const listOptions=(r:Request,kind:'categories'|'completions',page:number)=>
  api().editorRead({kind,id:r.id,date:r.day,page:String(page)})
