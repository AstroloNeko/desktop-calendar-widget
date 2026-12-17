import type {Cursor} from './model'

export type Kind='event'|'routine'|'category'|'routines'|'categories'|'batch'
export type Value=string|boolean|number|number[]|null
export type Values=Record<string,Value>
export interface Request {kind:Kind;id:string;day:string;cursor:Cursor;ids?:string[];deleting?:boolean;endDay?:string}
export interface Draft {
  cursor:Cursor;values?:Values;end?:string;done?:boolean;rule?:Values|null
  categories?:{id:string;name:string}[];rows?:{id:string;title:string}[];total?:number;categoryTotal?:number;planned?:boolean;completions?:number;days?:string[]
}
type Command='saveEvent'|'saveRoutine'|'saveCategory'|'completeRoutine'|'deleteRoutine'|'deleteCategory'|'bulkEvents'|'commitSchedule'
interface Result {changed:boolean}
type Payload={id:string;payload:string;cursor:Cursor}
type PrivateAPI=Record<Command,(p:Payload&{operation:string})=>Promise<Result>> & {
  editorRead(p:{id:string;kind:Kind|'completions';date:string;page:string}):Promise<Draft>
  previewSchedule(p:Payload):Promise<Result>
  receipt(p:{operation:string}):Promise<{committedRevision:number|null}>
  health():Promise<{cursor:Cursor}>
  undo(p:{operation:string;cursor:Cursor}):Promise<Result>
  redo(p:{operation:string;cursor:Cursor}):Promise<Result>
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
  if(!preview.changed)return false
  return (await save('commitSchedule',r,data)).changed
}

export const listOptions=(r:Request,kind:'categories'|'completions',page:number)=>
  api().editorRead({kind,id:r.id,date:r.day,page:String(page)})
