import {useEffect,useRef,useState} from 'react'
import {equal,type Cursor} from './model'
import {correction,submit,needsConversion,type Clock,type Draft,type Placement,type EditorAPI} from './time-editor-client'
import './time-editor.css'

function Zone({zone,change,label='时区'}:{zone:string;label?:string;change:(s:string)=>void}){
  return <label>{label}<input required list="te-zones" value={zone} onChange={e=>change(e.target.value)}/></label>
}
function Fold({fold,change}:{fold?:number;change:(value:string)=>void}){
  return <label>重复时刻<select value={fold??''} onChange={e=>change(e.target.value)}>
    <option value="">自动</option><option value="0">第一次</option><option value="1">第二次</option>
  </select></label>
}
function occurrence(value:string):{fold?:0|1}{
  return value===''?{}:{fold:value==='1'?1:0}
}
type Props={api:EditorAPI;cursor:Cursor;eventId:string|null;initial:Draft;zone:string;legacy?:boolean
  close:()=>void;saved:(cursor:Cursor,eventId:string,operation:string|null)=>void}
export function TimeEditor({api,cursor,eventId,initial,zone,legacy=false,close,saved}:Props){
  const [title,name]=useState(initial.title)
  const [priority,setPriority]=useState(initial.priority)
  const p=initial.placement
  const start=p.kind==='timed'?p.start:p.kind==='point'?p.at:p.kind==='date'?p.startAt:undefined
  const end=p.kind==='timed'?p.end:undefined
  const [first,setFirst]=useState('startDate' in p?p.startDate:start!.local.slice(0,10))
  const [last,setLast]=useState('endDate' in p?p.endDate:(end??start)!.local.slice(0,10))
  const [a,setA]=useState(start?.local.slice(11)??'')
  const [b,setB]=useState(end?.local.slice(11)??'')
  const [az,setAz]=useState(start?.zone??zone)
  const [bz,setBz]=useState(end?.zone??zone)
  const [af,setAf]=useState(String(start?.fold??''))
  const [bf,setBf]=useState(String(end?.fold??''))
  const [choice,setChoice]=useState<'busy'|'free'|undefined>('availability' in p?p.availability:undefined)
  const availability=a&&!b?'free':choice??(a&&b?'busy':'free')
  const all=!a&&!b&&(availability==='busy'||p.kind==='allDay'&&p.availability==='free')
  const [estimate,minutes]=useState(String(initial.estimateMinutes??''))
  const d=initial.deadline
  const [ddl,setDdl]=useState(d.mode!=='none')
  const [fixed,keepFixed]=useState(d.mode==='fixed')
  const [clock,time]=useState(d.mode==='none'?'':d.time??'')
  const [custom,setCustom]=useState(d.mode==='linked_end'&&!!d.time)
  const [tz,setZone]=useState(d.mode==='none'?zone:d.zone??zone)
  const [fold,setFold]=useState(d.mode==='none'?'':String(d.fold??''))
  const timed=!all&&!!a&&!!b
  const point=!all&&!!a&&!b&&first===last
  const invalid=!all&&!!b&&!a
  const cutoff=custom?clock:point?a:''
  const [message,report]=useState('')
  const [busy,pending]=useState(false)
  const [locked,lock]=useState(false)
  const sending=useRef(false)
  function values():Draft{
    const at:Clock={local:first+'T'+a,zone:az,...occurrence(af)}
    const placement:Placement=all?{kind:'allDay',startDate:first,endDate:last,availability}:
      timed?{kind:'timed',start:at,end:{local:last+'T'+b,zone:bz,...occurrence(bf)},availability}:
      point?{kind:'point',at}:{kind:'date',startDate:first,endDate:last,...(a?{startAt:at}:{})}
    const stamp=cutoff?{time:cutoff,zone:custom?tz:az,...occurrence(custom?fold:af)}:{}
    const deadline:Draft['deadline']=!ddl?{mode:'none'}:fixed&&d.mode==='fixed'?d:
      timed?{mode:'linked_end',source:'blockEnd'}:
      point?{mode:'fixed',date:first,...stamp}:{mode:'linked_end',...stamp}
    return {title,priority,placement,deadline,estimateMinutes:estimate?Number(estimate):null}
  }
  const [notice,show]=useState('')
  const timing=JSON.stringify({...values(),title:'',priority:'general'})
  useEffect(()=>{
    show('')
    if(!api.preview||invalid||busy||locked)return
    let live=true
    const timer=setTimeout(async()=>{
      try{
        const r=await api.preview!({cursor,eventId,draft:JSON.parse(timing)})
        if(!live||!equal(cursor,r.cursor))return
        show([r.late?'超出原定截止时间。':'',r.incomplete?'未能完整核对冲突。':'',
          r.conflicts.length?'与「'+r.conflicts.join('」「')+'」'+((r.count??0)>5?'等 '+r.count+' 项':'')+'重叠，可继续保存。':''].join(''))
      }catch(err){if(live)show(correction(err)??'暂时无法核对冲突。')}
    },180)
    return ()=>{live=false;clearTimeout(timer)}
  },[timing,cursor,eventId,invalid,busy,locked,api])
  const convert=legacy&&needsConversion(initial,values())
  async function save(){
    if(sending.current||locked)return
    sending.current=true
    pending(true)
    report('')
    const draft=values()
    const operation=crypto.randomUUID()
    const reply=await submit(api,cursor,eventId,draft,operation,convert)
    if(reply.result){saved(reply.result.cursor,reply.result.eventId,reply.result.cursor.seq===cursor.seq?null:operation);return}
    report(reply.message);lock(reply.locked);pending(false);sending.current=false
  }
  return <form className="te-editor" onSubmit={e=>{e.preventDefault();void save()}}
    onKeyDown={e=>{if(e.key==='Escape'&&!busy)close()}}>
    <h2>{eventId?'编辑事项':'新增事项'}</h2>
    {legacy&&<small data-legacy>{convert?'保存将转换为新时间格式，原提醒按对应时间重新计算，可撤销。':'旧版事项 · 仅改标题保留原格式'}</small>}
    <datalist id="te-zones">{[zone,'UTC','Asia/Shanghai','Asia/Tokyo','Europe/London','America/New_York']
      .filter((v,i,a)=>a.indexOf(v)===i).map(v=><option key={v} value={v}/>)}</datalist>
    <fieldset disabled={busy||locked}>
      <label>事项标题<input required autoFocus maxLength={500} value={title} onChange={e=>name(e.target.value)}/></label>
      <div className="te-options">
        <div className="te-kinds">{(['general','urgent'] as const).map(k=>
          <button key={k} data-priority={k} type="button" aria-pressed={priority===k} onClick={()=>setPriority(k)}>
            {k==='general'?'普通':'! 紧急'}</button>)}</div>
        <label><input name="ddl" type="checkbox" checked={ddl} onChange={e=>setDdl(e.target.checked)}/>◆ DDL</label>
      </div>
      <div className="te-pair">
        <label>开始日期<input type="date" required value={first} onChange={e=>{
          const next=e.target.value
          if(first===last){setLast(next);setBf('');setFold('')}
          setFirst(next);setAf('')
        }}/></label>
        <label>{timed?'结束日期':'结束日期（含）'}<input type="date" required value={last}
          onChange={e=>{setLast(e.target.value);setBf('');setFold('')}}/></label>
      </div>
      <div className="te-pair">
        <label>开始时间（可选）<input name="start" type="time" value={a} onChange={e=>{setA(e.target.value);setAf('')}}/></label>
        <label>结束时间（可选）<input name="end" type="time" value={b} onChange={e=>{setB(e.target.value);setBf('')}}/></label>
      </div>
      <small>{invalid?'请补充开始时间。只想设置截止时刻可勾选 DDL。':all?(availability==='busy'?'全天忙碌，占用所选日期':'全天安排，保留原有空闲状态'):
        timed?(first===last?'精确时段':'跨日连续时段，包含夜间'):
        point?'时间点，不占用时段':a?'首日标记开始时间，中间自由安排':'日期事项，不占用时段'}</small>
      {!all&&a&&<details open={az!==zone||!!af||timed&&(bz!==zone||!!bf)||/重复|夏令时|时区/.test(message)}>
        <summary>时区与夏令时 · {az}{timed&&az!==bz?' → '+bz:''}</summary>
        <div className="te-pair"><Zone label="开始时区" zone={az} change={v=>{setAz(v);setAf('')}}/>
          <Fold fold={occurrence(af).fold} change={setAf}/></div>
        {timed&&<div className="te-pair"><Zone label="结束时区" zone={bz} change={v=>{setBz(v);setBf('')}}/>
          <Fold fold={occurrence(bf).fold} change={setBf}/></div>}
      </details>}
      <div className="te-pair">
        <label>预计耗时（分钟）<input type="number" min={1} max={2147483647} placeholder="可选" value={estimate} onChange={e=>minutes(e.target.value)}/></label>
        <label>忙闲状态<select name="availability" disabled={!!a&&!b} value={availability}
          onChange={e=>setChoice(e.target.value==='busy'?'busy':'free')}>
          <option value="busy">忙碌</option><option value="free">空闲</option></select></label>
      </div>
      {ddl&&<section className="te-deadline">
        {fixed&&d.mode==='fixed'?<>
          <strong>独立截止 · {d.date} {d.time??'24:00'} {d.zone}</strong>
          <small>保留原截止，不随安排移动。</small>
          <button type="button" onClick={()=>{keepFixed(false);time('');setFold('');setZone(zone)}}>重新设置截止</button>
        </>:timed?<strong>随结束时间截止 · {last} {b} {bz}</strong>:<>
          <strong>{point?'当日截止':'关联末日'} · {last} {cutoff||'24:00'} {cutoff?(custom?tz:az):''}</strong>
          <label className="te-toggle"><input type="checkbox" checked={custom} onChange={e=>{
            setCustom(e.target.checked)
            if(e.target.checked&&!clock){time(point?a:'');setZone(point?az:zone);setFold(point?af:'')}
          }}/>指定截止时刻</label>
          {custom&&<div className="te-clock">
            <label>截止时间<input required name="cutoff" type="time" value={clock} onChange={e=>{time(e.target.value);setFold('')}}/></label>
            <Zone zone={tz} change={s=>{setZone(s);setFold('')}}/><Fold fold={occurrence(fold).fold} change={setFold}/>
          </div>}
        </>}
      </section>}
    </fieldset>
    {notice&&<small className="te-notice" role="status">{notice}</small>}
    {message&&<p role="alert">{message}</p>}
    <footer><button type="button" disabled={busy} onClick={close}>取消</button>
      <button type="submit" disabled={busy||locked||invalid||!title.trim()}>{busy?'正在核对…':convert?'转换并保存':'保存'}</button></footer>
  </form>
}
