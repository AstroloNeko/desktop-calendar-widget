import {equal,type Cursor} from './model'

export type Clock={local:string;zone:string;fold?:0|1}
type Status='busy'|'free'
export type Placement=
  |{kind:'date';startDate:string;endDate:string;startAt?:Clock}
  |{kind:'point';at:Clock}
  |{kind:'allDay';startDate:string;endDate:string;availability:Status}
  |{kind:'timed';start:Clock;end:Clock;availability:Status}
export type Deadline=({mode:'fixed';date:string}|{mode:'linked_end';source?:'blockEnd'}) &
  {time?:string;zone?:string;fold?:0|1}
export type Draft={title:string;priority:'general'|'urgent';placement:Placement;deadline:Deadline|{mode:'none'};estimateMinutes:number|null}
export interface EditorAPI {
  preview?(p:{cursor:Cursor;eventId:string|null;draft:Draft}):Promise<{
    cursor:Cursor;incomplete:boolean;conflicts:string[];count?:number;late:boolean}>
  read(p:{cursor:Cursor;eventId:string}):Promise<{cursor:Cursor;eventId:string;draft:Draft;legacy?:boolean}>
  save(p:{cursor:Cursor;eventId:string|null;operation:string;draft:Draft;convertLegacy?:true}):
    Promise<{cursor:Cursor;eventId:string;committedRevision:number;changed:boolean;replayed:boolean}>
}
export function initialDraft(day:string,_zone:string):Draft{
  return {title:'',priority:'general',placement:{kind:'date',startDate:day,endDate:day},deadline:{mode:'none'},estimateMinutes:null}
}

const reasons:Record<string,string>={
  reminder_review_required:'无法确定原提醒的对应时间，请先核对提醒规则。原事项已保留。',
  explicit_conversion_required:'请确认要将原事项转换为新时间格式。',
  invalid_start_marker:'请核对开始时间与首日。',invalid_local:'请检查时刻，精确到分钟。',
  invalid_range:'结束必须晚于开始，跨午夜请将结束日期移到次日。',
  invalid_date:'请检查日期范围（1900–2200 年）。',invalid_estimate:'预计耗时请填写正整数。',
  invalid_title:'请填写事项标题。',missing_date_span:'精确时段请使用固定截止日期。',
  missing_reminder_anchor:'原提醒依赖当前时间或截止点，请保留对应时间。',
  snooze_review_required:'这条事项有稍后提醒，请先处理提醒。'
}
export function correction(error:unknown){
  const code=error instanceof Error?error.message:''
  if(Object.hasOwn(reasons,code))return reasons[code]
  const part=code.startsWith('start_')?'开始':code.startsWith('end_')?'结束':'截止'
  switch(code.replace(/^(start|end)_/,'')){
    case 'ambiguous_time':return part+'时间重复出现，请选择第一次或第二次。'
    case 'nonexistent_time':return part+'时间因夏令时跳过，请换一个时间。'
    case 'invalid_fold':return part+'时间没有第二次，请改回自动。'
    case 'unknown_zone':return part+'时区无效，请使用 IANA 名称。'
  }
}

// A missing reply is not proof of failure. Never replay the save on read-back failure.
export async function submit(api:EditorAPI,cursor:Cursor,eventId:string|null,draft:Draft,operation:string,convert=false){
  let saved
  try{saved=await api.save({cursor,eventId,draft,operation,...(convert?{convertLegacy:true as const}:{})})}
  catch(error){
    const message=correction(error)
    if(message)return {message,locked:false}
    if(error instanceof Error&&error.message==='stale_cursor')
      return {message:'日程已更新，请关闭编辑器并重新读取。',locked:true}
  }
  if(saved)try{
    const c=saved.cursor
    if(saved.eventId&&(!eventId||eventId===saved.eventId)&&!saved.replayed&&
       c.session===cursor.session&&c.epoch===cursor.epoch&&c.revision.session===cursor.revision.session&&
       c.seq===cursor.seq+Number(saved.changed)&&c.revision.generation===saved.committedRevision&&
       saved.committedRevision===cursor.revision.generation+Number(saved.changed)){
      const result=await api.read({cursor:c,eventId:saved.eventId})
      if(equal(c,result.cursor)&&saved.eventId===result.eventId&&same(result.draft,draft)&&
         (!convert||!result.legacy))return {result}
    }
  }catch{/* Require review below. */}
  return {message:'保存结果待核对，请先查阅日程和回执，勿重复提交。操作号 '+operation,locked:true}
}

export function needsConversion(initial:Draft,next:Draft){
  return !same({...initial,title:next.title},next)
}

function same(a:unknown,b:unknown):boolean{
  if(a===b)return true
  if(!a||!b||typeof a!=='object'||typeof b!=='object')return false
  return Object.keys(a).length===Object.keys(b).length&&Object.entries(a).every(([k,v])=>
    Object.hasOwn(b,k)&&same(v,(b as Record<string,unknown>)[k]))
}
