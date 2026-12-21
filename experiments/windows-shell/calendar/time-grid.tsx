import {useEffect,useLayoutEffect,useMemo,useRef,useState,type CSSProperties} from 'react'
import {equal,type Cursor} from './model'
import type {WorkspaceAPI} from './workspace-model'
import {banners,columns,key,monday,shift,type RangeData} from './time-grid-model'
import './time-grid.css'

interface Props {
  date:string;today:string;single:boolean;filters:(string|null)[]|null;focus:string
  select:(date:string,single:boolean)=>void
}
const style=(color:string)=>({'--slot':color} as CSSProperties)
const hour=(n:number)=>String(n).padStart(2,'0')+':00'
function Now({origin,minutes}:{origin:string;minutes:number}){
  const [time,setTime]=useState(Date.now)
  useEffect(()=>{
    let timer:number
    const refresh=()=>{
      clearTimeout(timer)
      if(document.hidden)return
      setTime(Date.now())
      timer=window.setTimeout(refresh,60000-Date.now()%60000)
    }
    refresh()
    document.addEventListener('visibilitychange',refresh)
    return ()=>{clearTimeout(timer);document.removeEventListener('visibilitychange',refresh)}
  },[])
  const minute=(time-Date.parse(origin))/60000
  return minute>=0&&minute<minutes?<span className="tg-now" aria-label="当前时间" style={{top:minute+'px'}}/>:null
}

export function Grid({data,date,today,single,select,filters,focus,interactive}:Props & {data:RangeData;interactive?:boolean}){
  const days=useMemo(()=>columns(data,filters,focus),[data,filters,focus])
  const visible=useMemo(()=>single?days.filter(d=>d.day.date===date):days,[single,days,date])
  const viewport=useRef<HTMLDivElement>(null)
  const [expanded,expand]=useState(false)
  const bars=useMemo(()=>banners(visible),[visible])
  const rail=Math.max(1,...bars.map(b=>b.row+1))
  const count=expanded?rail:Math.min(rail,3)
  const height=Math.max(60,...visible.map(d=>d.day.minutes))
  const widths=visible.map(d=>Math.max(single?196:120,...d.cards.map(c=>c.lanes*68)))
  const tracks='54px '+widths.map(width=>'minmax('+width+'px,1fr)').join(' ')
  useLayoutEffect(()=>{
    const host=viewport.current
    if(!host)return
    const center=()=>{
      const head=host.querySelector<HTMLElement>('[aria-current="date"]')
      if(head)host.scrollLeft=Math.max(0,head.offsetLeft+(head.offsetWidth-host.clientWidth)/2)
    }
    center()
    const resize=new ResizeObserver(center)
    resize.observe(host)
    return ()=>resize.disconnect()
  },[single,date,data.days[0]?.date,tracks])
  useLayoutEffect(()=>{
    const host=viewport.current
    if(!host)return
    const selected=visible.find(d=>d.day.date===date)
    const first=Math.min(...(selected?.cards??[]).map(c=>c.start))
    host.scrollTop=Math.max(0,Number.isFinite(first)?first-60:420)
  },[data.days[0]?.date,single,single?date:''])
  return <section className="time-grid" aria-label={single?'单日时间网格':'周时间网格'}>
    <div className="tg-tools">
      <strong>{single?date:data.days[0].date.slice(5).replace('-','/')+' – '+data.days.at(-1)!.date.slice(5).replace('-','/')}</strong>
      <small>{data.zone}</small>
      {data.incomplete&&<span role="status">范围不完整</span>}
      {!!data.warnings.length&&<span role="status">已跳过 {data.warnings.length} 个无效时刻</span>}
      <div className="tg-toggle">
        <button aria-pressed={!single} onClick={()=>select(date,false)}>周</button>
        <button aria-pressed={single} onClick={()=>select(date,true)}>日</button>
      </div>
    </div>
    <div ref={viewport} className="tg-scroll" tabIndex={0} aria-label="时间表">
      <div className="tg-sheet" style={{gridTemplateColumns:tracks,minWidth:widths.reduce((a,b)=>a+b,54)}}>
        <div className="tg-corner">日期</div>
        {visible.map(({day})=><button key={day.date} className="tg-day"
          aria-current={day.date===date?'date':undefined} data-today={day.date===today}
          title={single?'返回本周':'聚焦单日'} onClick={()=>select(day.date,!single)}>
          <span>{'日一二三四五六'[new Date(day.date).getUTCDay()]}</span>
          <b>{Number(day.date.slice(-2))}</b>
          {day.minutes!==1440&&<small>{day.minutes/60} h</small>}
        </button>)}
        <div className="tg-rail" style={{gridTemplateColumns:tracks,gridTemplateRows:'repeat('+count+',32px)'}}>
          <div className="tg-label">{rail>3?<button aria-expanded={expanded} onClick={()=>expand(!expanded)}>{expanded?'收起':'全天 ↕'}</button>:'全天'}</div>
          {bars.filter(b=>b.row<count).map(({entry:e,deadline,first,last,row,busy})=>{
            const urgent=e.eventType==='urgent'
            const hint=(urgent?'紧急 · ':'')+e.title+(busy?' · 全天忙碌':'')+(deadline>=0?' · '+visible[deadline].day.date+' 截止':'')
            return <div key={key(e)+':'+first} className="tg-chip" data-busy={busy} data-done={e.done}
              style={{...style(e.color),gridColumn:(first+2)+' / '+(last+3),gridRow:row+1}} title={hint} aria-label={hint}>
              {urgent&&<span className="tg-urgent" aria-label="紧急">!</span>}
              <span className="tg-name">{e.floatingTime&&visible.some((d,i)=>i>=first&&i<=last&&d.day.date===e.floatingDate)?e.floatingTime+' ':''}{e.title}</span>
              {deadline>=0&&<span className="tg-deadline">◆{first!==last&&' '+visible[deadline].day.date.slice(5)+' 截止'}</span>}
            </div>
          })}
          {!expanded&&rail>count&&visible.map(({day},i)=>{
            const hidden=bars.filter(b=>b.row>=count&&b.first<=i&&i<=b.last).length
            return hidden>0&&<button className="tg-more" key={day.date} style={{gridColumn:i+2,gridRow:count+1}}
              onClick={()=>expand(true)}>另 {hidden} 项</button>
          })}
        </div>
        <div className="tg-axis" style={{height}}>{Array.from({length:Math.ceil(height/60)},(_,i)=>
          <span key={i} style={{top:i*60}}>{single?visible[0]?.day.ticks[i]:hour(i)}</span>)}</div>
        {visible.map(({day,cards,rail})=><div key={day.date} className="tg-track"
          data-date={interactive?day.date:undefined} data-selected={day.date===date} style={{height:day.minutes}}>
          {rail.some(r=>r.busy)&&<div className="tg-stripes" aria-label="全天忙碌" style={style(rail.find(r=>r.busy)!.entry.color)}/>}
          {!single&&day.ticks.map((tick,i)=>tick!==hour(i)&&<small className="tg-offset" key={i} style={{top:i*60}}>{tick}</small>)}
          {cards.map(c=>{
            const e=c.entry
            const hint=(e.eventType==='urgent'?'紧急 · ':'')+c.label+' '+(c.kind==='ddl'?'截止 ':c.free?'空闲 ':'')+e.title
            const movable=interactive&&c.kind==='block'&&!e.occurrenceId&&!e.anchorKind&&e.blocks.length===1
            return <article data-event={movable?e.eventId:undefined} tabIndex={movable?0:undefined} key={c.id} title={hint} aria-label={hint} data-kind={c.kind}
              data-done={e.done} data-free={c.free} data-short={c.bottom-c.start<62} data-tall={c.bottom-c.start>=42} className="tg-card"
              style={{...style(e.color),top:c.start,height:c.bottom-c.start-1,
                left:c.lane/c.lanes*100+'%',width:'calc('+100/c.lanes+'% - 3px)'}}>
              {movable&&!c.before&&<span data-grip="start"/>}
              {movable&&!c.after&&<span data-grip="end"/>}
              <time>{c.kind==='ddl'?'◆ ':''}{c.lanes>1&&!single?c.label.split('–')[0]:c.label}</time> <b>{e.eventType==='urgent'&&<span className="tg-urgent">!</span>}{e.title}</b>
            </article>
          })}
          {day.date===today&&<Now origin={day.origin} minutes={day.minutes}/>}
        </div>)}
      </div>
    </div>
  </section>
}

export function TimeGrid({api,cursor,...props}:Props & {api:WorkspaceAPI;cursor:Cursor}){
  const first=monday(props.date)
  const zone=Intl.DateTimeFormat().resolvedOptions().timeZone
  const id=JSON.stringify([first,zone,cursor])
  const [result,setResult]=useState<{id:string;data?:RangeData;message?:string}>()
  const [retry,again]=useState(0)
  useEffect(()=>{
    let active=true
    const stop=shift(first,7)
    api.timeRange({cursor,zone,fromDate:first,toDateExclusive:stop}).then(data=>{
      if(!active)return
      if(data.contract!==2||!equal(cursor,data.cursor)||data.zone!==zone||data.days.length!==7||
         data.days.some((day,i)=>day.date!==shift(first,i)))throw Error()
      setResult({id,data})
    }).catch(error=>{
      if(!active)return
      const message=/timezone_data_(unavailable|version)\b/.test(String(error))
        ? '时区数据缺失或版本不匹配，请检查运行环境后重启日历' : undefined
      setResult({id,message})
    })
    return ()=>{active=false}
  },[id,retry,api])
  if(result?.id!==id)return <div role="status" className="work-loading">正在读取时间表…</div>
  if(!result.data)return <div role="alert" className="work-loading">{result.message??'时间表暂不可用'}
    <button className="btn-quiet-sm" onClick={()=>{setResult(undefined);again(n=>n+1)}}>重试</button></div>
  return <Grid {...props} data={result.data}/>
}
