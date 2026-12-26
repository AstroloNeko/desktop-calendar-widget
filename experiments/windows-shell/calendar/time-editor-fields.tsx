import {ChevronRightIcon} from './icons'
import type {Details,EditorOptions} from './time-editor-client'

export function Zone({zone,change,label='时区'}:{zone:string;label?:string;change:(s:string)=>void}){
  return <label>{label}<input required list="te-zones" value={zone} onChange={e=>change(e.target.value)}/></label>
}
export function Fold({fold,change}:{fold?:number;change:(value:string)=>void}){
  return <label>重复时刻<select value={fold??''} onChange={e=>change(e.target.value)}>
    <option value="">自动</option><option value="0">第一次</option><option value="1">第二次</option>
  </select></label>
}
export function occurrence(value:string):{fold?:0|1}{
  return value===''?{}:{fold:value==='1'?1:0}
}

export function DetailsFields({categories,value,change,newItem}:{categories:EditorOptions['categories'];value:Details;change:(d:Details)=>void;newItem:boolean}){
  const category=categories.find(c=>c.id===value.categoryId)
  const inherit=value.colorMode==='inherit'
  return <details className="te-tz-details te-extras">
    <summary className="te-tz-summary">
      <ChevronRightIcon size={12} className="te-tz-chevron"/>
      <span className="te-swatch" style={{backgroundColor:value.color}}/>
      <span>分类、颜色与备注</span>
      <span className="te-extra-value">{category?.name??'未分类'}{value.notes?' · 有备注':''}</span>
    </summary>
    <div className="te-tz-body">
      <div className="te-pair">
        <label>分类<select name="category" value={value.categoryId??''} onChange={e=>{
          const next=categories.find(c=>c.id===e.target.value)
          const follow=next&&(inherit||newItem&&!category&&value.color==='#6687F2')
          change({...value,categoryId:next?.id??null,colorMode:follow?'inherit':'override',
            color:follow?next.color:value.color})
        }}>
          <option value="">未分类</option>
          {categories.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}
        </select></label>
        <div className="te-colors">
          <label>事项颜色<input name="color" type="color" value={value.color} disabled={inherit}
            onChange={e=>change({...value,color:e.target.value})}/></label>
          <label className="te-toggle"><input name="inherit" type="checkbox" disabled={!category}
            checked={inherit} onChange={e=>change({...value,colorMode:e.target.checked?'inherit':'override',
              color:e.target.checked&&category?category.color:value.color})}/>跟随分类</label>
        </div>
      </div>
      <label>备注<textarea name="notes" rows={3} maxLength={8000} placeholder="可选"
        value={value.notes} onChange={e=>change({...value,notes:e.target.value})}/></label>
    </div>
  </details>
}

type RuleProps={value:EditorOptions['reminder'];original:EditorOptions['reminder'];enabled:boolean
  zone:string;first:string;deadline:boolean;startTime:boolean;deadlineTime:boolean;invalid:boolean
  change:(value:EditorOptions['reminder'])=>void}

export function ReminderFields({value,original,enabled,zone,first,deadline,startTime,deadlineTime,invalid,change}:RuleProps){
  const relative=value.mode==='zoned'&&value.anchor!=='absolute'?value:null
  const absolute=value.mode==='zoned'&&value.anchor==='absolute'?value.at:null
  const kind=relative?'minutes' in relative?'minutes':relative.time===undefined?'same':'days':absolute?'absolute':value.mode
  const exact=kind==='minutes'||kind==='same'
  function choose(mode:string){
    const anchor=deadline&&(!startTime||deadlineTime||mode==='days')?'deadline':'start'
    if(mode==='legacy')change(original)
    else if(mode==='minutes')change({mode:'zoned',anchor,minutes:15})
    else if(mode==='days')change({mode:'zoned',anchor,days:0,time:'09:00',zone})
    else if(mode==='same')change({mode:'zoned',anchor,days:1})
    else if(mode==='absolute')change({mode:'zoned',anchor:'absolute',at:{local:first+'T09:00',zone}})
    else change({mode:'off'})
  }
  const setAbsolute=(local:string,zone:string,fold='')=>change({mode:'zoned',anchor:'absolute',
    at:{local,zone,...occurrence(fold)}})
  return <div className="te-card te-rule">
    <div className="te-pair">
      <label>事项提醒<select name="reminder" value={kind} onChange={e=>choose(e.target.value)}>
        {original.mode==='legacy'&&<option value="legacy">保留旧版 · {original.label}</option>}
        <option value="off">关闭</option>
        <option value="minutes" disabled={!startTime&&!deadlineTime}>提前几分钟</option>
        <option value="days">提前几天，指定时刻</option>
        <option value="same" disabled={!startTime&&!deadlineTime}>提前几天，同一时刻</option>
        <option value="absolute">固定日期和时间</option>
      </select></label>
      {relative&&<label>提醒基准<select name="reminderAnchor" value={relative.anchor}
        onChange={e=>change({...relative,anchor:e.target.value==='deadline'?'deadline':'start'})}>
        <option value="start" disabled={exact&&!startTime}>开始</option>
        <option value="deadline" disabled={!deadline||exact&&!deadlineTime}>截止</option>
      </select></label>}
      {absolute&&<label>提醒日期时间<input type="datetime-local" required name="reminderAt" value={absolute.local}
        onChange={e=>setAbsolute(e.target.value,absolute.zone)}/></label>}
    </div>
    {relative&&'minutes' in relative&&<label>提前分钟<input name="reminderMinutes" type="number" required
      min={0} max={10080} value={Number.isNaN(relative.minutes)?'':relative.minutes}
      onChange={e=>change({...relative,minutes:e.target.valueAsNumber})}/></label>}
    {absolute&&<div className="te-pair">
      <Zone label="提醒时区" zone={absolute.zone} change={v=>setAbsolute(absolute.local,v)}/>
      <Fold fold={absolute.fold} change={v=>setAbsolute(absolute.local,absolute.zone,v)}/>
    </div>}
    {relative&&'days' in relative&&<DayReminder rule={relative} change={change} zone={zone}/>}
    {invalid&&<small role="alert" className="te-alert">提醒基准已失效，请重新选择提醒规则或补全对应时刻。</small>}
    {value.mode==='zoned'&&<small className="te-placement-hint">
      {enabled?'新设的提醒若已过时，将不再补发。':'全局提醒已关闭。此处仅保存规则，不会开启通知。'}
    </small>}
    {value.mode==='legacy'&&value.custom&&<small className="te-placement-hint">如需转换时间格式，请重新选择提醒规则。</small>}
  </div>
}

function DayReminder({rule,zone,change}:{rule:Extract<EditorOptions['reminder'],{days:number}>;zone:string;change:RuleProps['change']}){
  const {fold,...rest}=rule
  return <>
    <div className="te-pair">
      <label>提前天数<input name="reminderDays" type="number" required min={0} max={365}
        value={Number.isNaN(rule.days)?'':rule.days}
        onChange={e=>change({...rest,days:e.target.valueAsNumber})}/></label>
      {rule.time!==undefined&&<label>提醒时刻<input name="reminderTime" type="time" required value={rule.time}
        onChange={e=>change({...rest,time:e.target.value})}/></label>}
    </div>
    {(rule.time!==undefined||rule.days>0)&&<div className="te-pair">
      {rule.time!==undefined&&<Zone label="提醒时区" zone={rule.zone??zone} change={v=>change({...rest,zone:v})}/>}
      <Fold fold={fold} change={v=>change({...rest,...occurrence(v)})}/>
    </div>}
  </>
}
