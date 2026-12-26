import {equal,type Cursor} from './model'

export type Clock={local:string;zone:string;fold?:0|1}
type Status='busy'|'free'
export type Placement=
  |{kind:'date';startDate:string;endDate:string;startAt?:Clock}
  |{kind:'date';startDate:string;workdayCount:number;startAt?:Clock}
  |{kind:'point';at:Clock}
  |{kind:'allDay';startDate:string;endDate:string;availability:Status}
  |{kind:'timed';start:Clock;end:Clock;availability:Status}
export type Deadline=({mode:'fixed';date:string}|{mode:'linked_end';source?:'blockEnd'}) &
  {time?:string;zone?:string;fold?:0|1}
export type Details={categoryId:string|null;colorMode:'inherit'|'override';color:string;notes:string}
export type Reminder={mode:'off'}|{mode:'zoned';anchor:'absolute';at:Clock}|
  ({mode:'zoned';anchor:'start'|'deadline'}&({minutes:number}|{days:number;time?:string;zone?:string;fold?:0|1}))
export type EditorOptions={categories:{id:string;name:string;color:string}[];details?:Details;remindersEnabled:boolean
  reminder:Reminder|{mode:'legacy';label:string;custom:boolean}}
export type Draft={title:string;priority:'general'|'urgent';placement:Placement;deadline:Deadline|{mode:'none'};estimateMinutes:number|null
  details?:Details;reminder?:Reminder}
export interface EditorAPI {
  preview?(p:{cursor:Cursor;eventId:string|null;draft:Draft}):Promise<{
    cursor:Cursor;incomplete:boolean;conflicts:string[];count?:number;late:boolean;workdays?:{first:string;last:string}}>
  read(p:{cursor:Cursor;eventId:string}):Promise<{cursor:Cursor;eventId:string;draft:Draft;legacy?:boolean}&Partial<EditorOptions>>
  save(p:{cursor:Cursor;eventId:string|null;operation:string;draft:Draft;convertLegacy?:true}):
    Promise<{cursor:Cursor;eventId:string;committedRevision:number;changed:boolean;replayed:boolean}>
}
export function initialDraft(day:string,_zone:string):Draft{
  return {title:'',priority:'general',placement:{kind:'date',startDate:day,endDate:day},deadline:{mode:'none'},estimateMinutes:null}
}

const reasons:Record<string,string>={
  reminder_review_required:'原提醒无法自动转换。请在「事项提醒」中重新选择规则，或保留原安排。',
  invalid_workday_count:'请填写 1–365 个工作日。',
  workday_clock_unsupported:'请先清空原开始时刻，或取消跳过非工作日。原安排已保留。',
  invalid_color:'请选择有效的事项颜色。',invalid_notes:'备注最多 8000 个字符，不能含有空字符。',
  missing_category:'分类已不存在，请重新选择。',category_color:'分类颜色已变更，请重新读取事项。',
  invalid_color_mode:'请先选择分类再继承颜色。',
  invalid_reminder_minutes:'按分钟提醒需要明确的时刻，请填写 0–10080 分钟。',
  invalid_reminder_days:'请填写 0–365 天。',invalid_reminder_clock:'请检查提醒时刻。',
  invalid_reminder_anchor:'请选择有效的提醒基准。',invalid_reminder_mode:'请选择有效的提醒规则。',
  reminder_invalid_local:'请填写完整的提醒日期和时刻。',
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
  const part=code.startsWith('start_')?'开始':code.startsWith('end_')?'结束':code.startsWith('reminder_')?'提醒':'截止'
  switch(code.replace(/^(start|end|reminder)_/,'')){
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
      const {details,reminder,...core}=draft
      if(equal(c,result.cursor)&&saved.eventId===result.eventId&&same(result.draft,core)&&
         (!details||same(result.details,details))&&(!reminder||same(result.reminder,reminder))&&
         (!convert||!result.legacy))return {result}
    }
  }catch{/* Require review below. */}
  return {message:'保存结果待核对，请先查阅日程和回执，勿重复提交。操作号 '+operation,locked:true}
}

export function needsConversion(initial:Draft,next:Draft){
  const {details,...core}=next
  return !same({...initial,title:next.title},core)
}

function same(a:unknown,b:unknown):boolean{
  if(a===b)return true
  if(!a||!b||typeof a!=='object'||typeof b!=='object')return false
  return Object.keys(a).length===Object.keys(b).length&&Object.entries(a).every(([k,v])=>
    Object.hasOwn(b,k)&&same(v,(b as Record<string,unknown>)[k]))
}
