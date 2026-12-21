import {useRef,useState} from 'react'
import type {Cursor} from './model'
import {submit,type Clock,type Draft,type Placement,type EditorAPI} from './time-editor-client'
import './time-editor.css'

function Zone({zone,change}:{zone:string;change:(s:string)=>void}){
  return <label>时区<input required list="te-zones" value={zone} onChange={e=>change(e.target.value)}/></label>
}
function Fold({fold,change}:{fold?:number;change:(value:string)=>void}){
  return <label>重复时刻<select value={fold??''} onChange={e=>change(e.target.value)}>
    <option value="">自动</option><option value="0">第一次</option><option value="1">第二次</option>
  </select></label>
}
function occurrence(value:string):{fold?:0|1}{
  return value===''?{}:{fold:value==='1'?1:0}
}
function ClockRow({label,value,change}:{label:string;value:Clock;change:(c:Clock)=>void}){
  const {local,zone,fold}=value
  return <div className="te-clock">
    <label>{label}<input required type="datetime-local" value={local} onChange={e=>change({local:e.target.value,zone})}/></label>
    <Zone zone={zone} change={zone=>change({local,zone})}/>
    <Fold fold={fold} change={s=>change({local,zone,...occurrence(s)})}/>
  </div>
}

type Props={api:EditorAPI;cursor:Cursor;eventId:string|null;initial:Draft;zone:string
  close:()=>void;saved:(cursor:Cursor,eventId:string)=>void}
export function TimeEditor({api,cursor,eventId,initial,zone,close,saved}:Props){
  const [title,name]=useState(initial.title)
  const [p,place]=useState(initial.placement)
  const [estimate,minutes]=useState(String(initial.estimateMinutes??''))
  const d=initial.deadline
  const [mode,deadline]=useState(d.mode)
  const [fixed,date]=useState(d.mode==='fixed'?d.date:'')
  const [clock,time]=useState(d.mode==='none'?'':d.time??'')
  const [tz,setZone]=useState(d.mode==='none'?zone:d.zone??zone)
  const [fold,setFold]=useState(d.mode==='none'?'':String(d.fold??''))
  const [message,report]=useState('')
  const [busy,pending]=useState(false)
  const [locked,lock]=useState(false)
  const sending=useRef(false)
  const first=p.kind==='timed'?p.start.local.slice(0,10):p.startDate
  const last=p.kind==='timed'?p.end.local.slice(0,10):p.endDate
  function switchKind(kind:Placement['kind']){
    if(kind===p.kind)return
    if(kind==='timed'){
      if(mode==='linked_end')return
      place({kind,start:{local:first+'T09:00',zone},end:{local:last+'T10:00',zone},availability:'busy'})
    }else if(kind==='date')place({kind,startDate:first,endDate:last})
    else place({kind,startDate:first,endDate:last,availability:'free'})
  }
  async function save(){
    if(sending.current||locked)return
    sending.current=true
    pending(true)
    report('')
    const stamp=clock?{time:clock,zone:tz,...occurrence(fold)}:{}
    const draft:Draft={title,placement:p,estimateMinutes:estimate?Number(estimate):null,
      deadline:mode==='none'?{mode}:mode==='fixed'?{mode,date:fixed,...stamp}:{mode,...stamp}}
    const reply=await submit(api,cursor,eventId,draft,crypto.randomUUID())
    if(reply.result){saved(reply.result.cursor,reply.result.eventId);return}
    report(reply.message);lock(reply.locked);pending(false);sending.current=false
  }
  return <form className="te-editor" onSubmit={e=>{e.preventDefault();void save()}}
    onKeyDown={e=>{if(e.key==='Escape'&&!busy)close()}}>
    <h2>{eventId?'编辑事项':'新增事项'}</h2>
    <datalist id="te-zones">{[zone,'UTC','Asia/Shanghai','Asia/Tokyo','Europe/London','America/New_York']
      .filter((v,i,a)=>a.indexOf(v)===i).map(v=><option key={v} value={v}/>)}</datalist>
    <fieldset disabled={busy||locked}>
      <label>事项标题<input required autoFocus maxLength={500} value={title} onChange={e=>name(e.target.value)}/></label>
      <div className="te-kinds">{(['date','allDay','timed'] as const).map((kind,i)=>
        <button type="button" key={kind} aria-pressed={p.kind===kind} disabled={kind==='timed'&&mode==='linked_end'}
          onClick={()=>switchKind(kind)}>{['普通日期','全天','精确时段'][i]}</button>)}</div>
      {p.kind==='timed'?<>
        <ClockRow label="开始" value={p.start} change={start=>place({...p,start})}/>
        <ClockRow label="结束" value={p.end} change={end=>place({...p,end})}/>
      </>:<div className="te-pair">
        <label>开始日期<input type="date" required value={first} onChange={e=>place({...p,startDate:e.target.value})}/></label>
        <label>结束日期（含）<input type="date" required value={last} onChange={e=>place({...p,endDate:e.target.value})}/></label>
      </div>}
      <div className="te-pair">
        <label>预计耗时（分钟）<input type="number" min={1} max={2147483647} placeholder="可选" value={estimate} onChange={e=>minutes(e.target.value)}/></label>
        {p.kind!=='date'?<label>忙闲状态<select value={p.availability}
          onChange={e=>place({...p,availability:e.target.value==='busy'?'busy':'free'})}>
          <option value="busy">忙碌</option><option value="free">空闲</option></select></label>:<small>普通日期事项不占用时间</small>}
      </div>
      <div className="te-pair">
        <label>截止方式<select value={mode} onChange={e=>deadline(e.target.value as typeof mode)}>
          <option value="none">无截止</option><option value="fixed">固定日期</option>
          {p.kind!=='timed'&&<option value="linked_end">关联末日</option>}
        </select></label>
        {mode==='fixed'&&<label>截止日期<input type="date" required value={fixed} onChange={e=>{date(e.target.value);setFold('')}}/></label>}
        {mode==='linked_end'&&<small>随结束日期调整。改为精确时段前，请先更换截止方式。</small>}
      </div>
      {mode!=='none'&&<div className="te-clock">
        <label>截止时刻（可选）<input type="time" value={clock} onChange={e=>{time(e.target.value);setFold('')}}/></label>
        {clock&&<><Zone zone={tz} change={s=>{setZone(s);setFold('')}}/><Fold fold={occurrence(fold).fold} change={setFold}/></>}
      </div>}
    </fieldset>
    {message&&<p role="alert">{message}</p>}
    <footer><button type="button" disabled={busy} onClick={close}>取消</button>
      <button type="submit" disabled={busy||locked||!title.trim()}>{busy?'正在核对…':'保存'}</button></footer>
  </form>
}
