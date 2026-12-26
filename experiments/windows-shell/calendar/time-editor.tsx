import {useEffect,useRef,useState} from 'react'
import {AlertTriangleIcon,CalendarGridIcon,ChevronRightIcon,ClockIcon,CloseIcon,InfoIcon} from './icons'
import {equal,type Cursor} from './model'
import {SelectionSlide} from './selection-slide'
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
  close:()=>void;saved:(cursor:Cursor,eventId:string,operation:string|null)=>void;onSaving?:(value:boolean)=>void}
export function TimeEditor({api,cursor,eventId,initial,zone,legacy=false,close,saved,onSaving}:Props){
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
    onSaving?.(true)
    pending(true)
    report('')
    const draft=values()
    const operation=crypto.randomUUID()
    const reply=await submit(api,cursor,eventId,draft,operation,convert)
    onSaving?.(false)
    if(reply.result){saved(reply.result.cursor,reply.result.eventId,reply.result.cursor.seq===cursor.seq?null:operation);return}
    report(reply.message);lock(reply.locked);pending(false);sending.current=false
  }
  return <form className="te-editor" onSubmit={e=>{e.preventDefault();void save()}}
    onKeyDown={e=>{
      if(e.key!=='Escape'||e.nativeEvent.isComposing)return
      e.preventDefault()
      e.stopPropagation()
      if(!sending.current)close()
    }}>
    <header className="te-header">
      <div className="te-title-wrap">
        <span className="te-title-icon" aria-hidden="true"><ClockIcon size={14}/></span>
        <h2>{eventId?'编辑事项':'新增事项'}</h2>
      </div>
      <button type="button" className="te-close-btn" disabled={busy} aria-label="关闭" title="关闭" onClick={close}>
        <CloseIcon size={13}/>
      </button>
    </header>
    <datalist id="te-zones">{[zone,'UTC','Asia/Shanghai','Asia/Tokyo','Europe/London','America/New_York']
      .filter((v,i,a)=>a.indexOf(v)===i).map(v=><option key={v} value={v}/>)}</datalist>
    <div className="te-scroll">
      <div className="te-body">
        {legacy&&<small className="te-legacy-banner" data-legacy data-convert={convert||undefined}>
          <InfoIcon size={14} className="te-banner-icon"/>
          <span>{convert?'保存将转换为新时间格式，原提醒按对应时间重新计算，可撤销。':'旧版事项 · 仅改标题保留原格式'}</span>
        </small>}
        <fieldset disabled={busy||locked} className="te-fieldset">
          <div className="te-card">
            <label className="te-field">
              <span className="te-label">事项标题</span>
              <input required autoFocus maxLength={500} className="te-input-title" value={title} onChange={e=>name(e.target.value)}/>
            </label>
            <div className="te-options">
              <div className="te-kinds" role="group" aria-label="事项优先级">
                {(['general','urgent'] as const).map(k=>
                  <button key={k} data-priority={k} type="button" aria-pressed={priority===k} onClick={()=>setPriority(k)}>
                    {k==='general'?'普通':'! 紧急'}</button>)}
                <SelectionSlide value={priority}/>
              </div>
              <label className="te-ddl-toggle" data-checked={ddl||undefined}>
                <input name="ddl" type="checkbox" checked={ddl} onChange={e=>setDdl(e.target.checked)}/>
                <span>◆ DDL</span>
              </label>
            </div>
          </div>

          <div className="te-card">
            <div className="te-card-head">
              <CalendarGridIcon size={13} className="te-card-icon"/>
              <span className="te-card-title">时间安排</span>
            </div>
            <div className="te-pair">
              <label className="te-field"><span className="te-label">开始日期</span><input type="date" required value={first} onChange={e=>{
                const next=e.target.value
                if(first===last){setLast(next);setBf('');setFold('')}
                setFirst(next);setAf('')
              }}/></label>
              <label className="te-field"><span className="te-label">{timed?'结束日期':'结束日期（含）'}</span><input type="date" required value={last}
                onChange={e=>{setLast(e.target.value);setBf('');setFold('')}}/></label>
            </div>
            <div className="te-pair">
              <label className="te-field"><span className="te-label">开始时间（可选）</span><input name="start" type="time" value={a} onChange={e=>{setA(e.target.value);setAf('')}}/></label>
              <label className="te-field"><span className="te-label">结束时间（可选）</span><input name="end" type="time" value={b} onChange={e=>{setB(e.target.value);setBf('')}}/></label>
            </div>
            <small className="te-placement-hint" data-invalid={invalid||undefined}>
              {invalid?'请补充开始时间。只想设置截止时刻可勾选 DDL。':all?(availability==='busy'?'全天忙碌，占用所选日期':'全天安排，保留原有空闲状态'):
                timed?(first===last?'精确时段':'跨日连续时段，包含夜间'):
                point?'时间点，不占用时段':a?'首日标记开始时间，中间自由安排':'日期事项，不占用时段'}
            </small>
            {!all&&a&&<details className="te-tz-details" open={az!==zone||!!af||timed&&(bz!==zone||!!bf)||/重复|夏令时|时区/.test(message)}>
              <summary className="te-tz-summary">
                <ChevronRightIcon size={12} className="te-tz-chevron"/>
                <span>时区与夏令时 · {az}{timed&&az!==bz?' → '+bz:''}</span>
              </summary>
              <div className="te-tz-body">
                <div className="te-pair"><Zone label="开始时区" zone={az} change={v=>{setAz(v);setAf('')}}/>
                  <Fold fold={occurrence(af).fold} change={setAf}/></div>
                {timed&&<div className="te-pair"><Zone label="结束时区" zone={bz} change={v=>{setBz(v);setBf('')}}/>
                  <Fold fold={occurrence(bf).fold} change={setBf}/></div>}
              </div>
            </details>}
          </div>

          <div className="te-card">
            <div className="te-pair">
              <label className="te-field"><span className="te-label">预计耗时（分钟）</span><input type="number" min={1} max={2147483647} placeholder="可选" value={estimate} onChange={e=>minutes(e.target.value)}/></label>
              <label className="te-field"><span className="te-label">忙闲状态</span><select name="availability" disabled={!!a&&!b} value={availability}
                onChange={e=>setChoice(e.target.value==='busy'?'busy':'free')}>
                <option value="busy">忙碌</option><option value="free">空闲</option></select></label>
            </div>
          </div>

          {ddl&&<section className="te-deadline">
            {fixed&&d.mode==='fixed'?<>
              <div className="te-deadline-head">
                <strong>独立截止 · {d.date} {d.time??'24:00'} {d.zone}</strong>
                <button type="button" className="te-btn-secondary te-btn-sm" onClick={()=>{keepFixed(false);time('');setFold('');setZone(zone)}}>重新设置截止</button>
              </div>
              <small>保留原截止，不随安排移动。</small>
            </>:timed?<strong>随结束时间截止 · {last} {b} {bz}</strong>:<>
              <div className="te-deadline-head">
                <strong>{point?'当日截止':'关联末日'} · {last} {cutoff||'24:00'} {cutoff?(custom?tz:az):''}</strong>
              </div>
              <label className="te-toggle"><input type="checkbox" checked={custom} onChange={e=>{
                setCustom(e.target.checked)
                if(e.target.checked&&!clock){time(point?a:'');setZone(point?az:zone);setFold(point?af:'')}
              }}/><span>指定截止时刻</span></label>
              {custom&&<div className="te-clock">
                <label className="te-field"><span className="te-label">截止时间</span><input required name="cutoff" type="time" value={clock} onChange={e=>{time(e.target.value);setFold('')}}/></label>
                <Zone zone={tz} change={s=>{setZone(s);setFold('')}}/><Fold fold={occurrence(fold).fold} change={setFold}/>
              </div>}
            </>}
          </section>}
        </fieldset>
      </div>
    </div>
    {(notice||message)&&<div className="te-feedback-stack">
      {notice&&<small className="te-notice" role="status"><AlertTriangleIcon size={14} className="te-banner-icon"/><span>{notice}</span></small>}
      {message&&<p className="te-alert" role="alert"><AlertTriangleIcon size={14} className="te-banner-icon"/><span>{message}</span></p>}
    </div>}
    <footer className="te-footer">
      <button type="button" className="te-btn-secondary" disabled={busy} onClick={close}>取消</button>
      <button type="submit" className="te-btn-primary" disabled={busy||locked||invalid||!title.trim()}>{busy?'正在核对…':convert?'转换并保存':'保存'}</button>
    </footer>
  </form>
}
