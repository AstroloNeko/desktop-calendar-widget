import {useEffect,useLayoutEffect,useMemo,useRef,useState,type CSSProperties} from 'react'
import {AlertTriangleIcon,CheckIcon,ChevronDownIcon} from './icons'
import {equal,type Cursor} from './model'
import {SelectionSlide} from './selection-slide'
import {animateDirectionalSlide,animateModeMorph,animateRailResize,type ColumnRect} from './time-motion'
import {slotStyle} from './slot-palette'
import type {WorkspaceAPI} from './workspace-model'
import {banners,columns,key,monday,shift,type RangeData} from './time-grid-model'
import './time-grid.css'
import {lazy,Suspense} from 'react'
import {timeSession} from './time-session'
const InteractiveGrid=lazy(()=>import('./time-desktop-grid'))

type ConflictTarget={eventId:string;occurrenceId:string|null;blockId:string|null}
type ConflictItem={first:ConflictTarget;second:ConflictTarget;start:string;end:string}
type GridData=RangeData & {conflicts?:ConflictItem[]|null}

interface Props {
  date:string;today:string;single:boolean;filters:(string|null)[]|null;focus:string
  select:(date:string,single:boolean)=>void
  inspect?:(day:string,entry:RangeData['events'][number],hint:string,edit:boolean)=>void
  selected?:string
}
const style=(color:string)=>slotStyle(color,'--slot')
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

export function Grid({data,date,today,single,select,filters,focus,inspect,selected,interactive,refreshing=false}:Props & {data:RangeData;interactive?:boolean;refreshing?:boolean}){
  const days=useMemo(()=>columns(data,filters,focus),[data,filters,focus])
  const visible=useMemo(()=>single?days.filter(d=>d.day.date===date):days,[single,days,date])
  const conflicts=useMemo(()=>{
    const raw=(data as GridData).conflicts
    const blocks=new Set<string>(),anchors=new Set<string>()
    if(data.incomplete||!Array.isArray(raw)||!raw.length)return {blocks,anchors,count:0}
    const add=(t:ConflictTarget)=>{
      const itemKey=key(t)
      if(t.blockId)blocks.add(JSON.stringify([itemKey,t.blockId]))
      else anchors.add(itemKey)
    }
    // Use the owner's elapsed day length, including 23/25-hour DST days.
    const day=visible[0]?.day
    if(single&&!day)return {blocks,anchors,count:0}
    const start=day?Date.parse(day.origin):0,end=start+(day?.minutes??0)*60000
    let count=0
    for(const c of raw){
      if(single&&!(Date.parse(c.start)<end&&Date.parse(c.end)>start))continue
      add(c.first);add(c.second);count++
    }
    return {blocks,anchors,count}
  },[data,single,visible])
  const root=useRef<HTMLElement>(null)
  const viewport=useRef<HTMLDivElement>(null)
  const headViewport=useRef<HTMLDivElement>(null)
  const axisViewport=useRef<HTMLDivElement>(null)
  const sheet=useRef<HTMLDivElement>(null)
  const railRef=useRef<HTMLDivElement>(null)
  // Keep the drag handler's data-event whitelist exclusive to movable blocks.
  function inspection(entry:RangeData['events'][number],hint:string,first:number,last=first){
    const onInspect=inspect
    if(!onInspect||refreshing)return {}
    const visit=(edit:boolean,x?:number)=>{
      let i=first
      if(first!==last){
        const days=root.current?.querySelectorAll<HTMLElement>('.tg-day')
        for(let col=first;col<=last;col++){
          if(x===undefined){
            if(visible[col].day.date===date)i=col
          }else{
            const rect=days?.[col]?.getBoundingClientRect()
            if(rect&&rect.left<=x&&x<rect.right){i=col;break}
          }
        }
      }
      onInspect(visible[i].day.date,entry,hint,edit&&!!interactive)
    }
    return {
      role:'button',tabIndex:0,'data-inspect':entry.eventId,
      'data-inspected':selected===entry.eventId||undefined,
      onClick:(ev:React.MouseEvent)=>visit(ev.detail===2,ev.detail?ev.clientX:undefined),
      onKeyDown:(ev:React.KeyboardEvent)=>{
        if(ev.key!=='Enter'&&ev.key!==' ')return
        ev.preventDefault();ev.stopPropagation()
        if(!ev.repeat)visit(ev.key==='Enter')
      },
    }
  }
  const [expanded,expand]=useState(false)
  const bars=useMemo(()=>banners(visible),[visible])
  const rail=Math.max(1,...bars.map(b=>b.row+1))
  const count=expanded?rail:Math.min(rail,3)
  const height=Math.max(60,...visible.map(d=>d.day.minutes))
  // Leave room for seven ordinary columns between both sidebars. Dense
  // overlaps still expand horizontally to keep usable drag targets.
  const widths=visible.map(d=>Math.max(single?196:100,...d.cards.map(c=>c.lanes===2?132:c.lanes*72)))
  const dayTracks=widths.map(width=>'minmax('+width+'px,1fr)').join(' ')
  const trackMinWidth=widths.reduce((a,b)=>a+b,0)
  const tracks=dayTracks
  const morphAnchor=useRef<ColumnRect|null>(null)
  const railHeightRef=useRef(0)
  const scrolledInit=useRef(false)
  const prevNav=useRef<{first:string;date:string;single:boolean}|null>(null)
  const captureColumnAnchor=(targetDate?:string)=>{
    const el=root.current
    if(!el)return
    const btns=Array.from(el.querySelectorAll<HTMLElement>('.tg-day'))
    const trackEls=Array.from(el.querySelectorAll<HTMLElement>('.tg-track'))
    let idx=targetDate?visible.findIndex(v=>v.day.date===targetDate):-1
    if(idx<0)idx=btns.findIndex(b=>b.getAttribute('aria-current')==='date')
    const track=idx>=0?trackEls[idx]:trackEls[0]
    if(!track)return
    const r=track.getBoundingClientRect()
    morphAnchor.current={left:r.left,width:r.width}
  }
  const toggleRail=(next:boolean)=>{
    railHeightRef.current=railRef.current?.getBoundingClientRect().height??0
    expand(next)
  }
  useLayoutEffect(()=>{
    const host=viewport.current
    const strip=railRef.current
    const headHost=headViewport.current
    const axisHost=axisViewport.current
    const section=root.current
    if(!host||!strip)return
    // Keep the split top header/all-day rail and left time axis locked to the scroll viewport
    // so translucent headers never overlap scrolling tracks or bleed text behind them.
    let pan=-1,vScroll=-1
    const align=()=>{
      const nextPan=host.scrollLeft
      if(nextPan!==pan){
        pan=nextPan
        strip.style.setProperty('--tg-pan',pan+'px')
        if(headHost&&headHost.scrollLeft!==pan)headHost.scrollLeft=pan
      }
      const nextTop=host.scrollTop
      if(nextTop!==vScroll){
        vScroll=nextTop
        if(axisHost&&axisHost.scrollTop!==vScroll)axisHost.scrollTop=vScroll
      }
    }
    const syncGutter=()=>{
      if(!section)return
      section.style.setProperty('--tg-sb-w',Math.max(0,host.offsetWidth-host.clientWidth)+'px')
      section.style.setProperty('--tg-sb-h',Math.max(0,host.offsetHeight-host.clientHeight)+'px')
    }
    let lastWidth=host.clientWidth
    const center=()=>{
      const track=host.querySelector<HTMLElement>('.tg-track[data-selected="true"]')
      if(!track)return
      const avail=Math.max(0,host.clientWidth)
      host.scrollLeft=track.offsetWidth>=avail
        ? Math.max(0,track.offsetLeft)
        : Math.max(0,track.offsetLeft+(track.offsetWidth-avail)/2)
    }
    syncGutter()
    center()
    align()
    host.addEventListener('scroll',align,{passive:true})
    const onAxisWheel=(ev:WheelEvent)=>{
      if(ev.deltaY===0)return
      host.scrollTop+=ev.deltaY
      align()
    }
    axisHost?.addEventListener('wheel',onAxisWheel,{passive:true})
    const resize=new ResizeObserver(()=>{
      syncGutter()
      const nextWidth=host.clientWidth
      if(nextWidth===lastWidth)return
      lastWidth=nextWidth
      center()
      align()
    })
    resize.observe(host)
    return ()=>{
      resize.disconnect()
      host.removeEventListener('scroll',align)
      axisHost?.removeEventListener('wheel',onAxisWheel)
    }
  },[single,date,data.days[0]?.date,tracks])
  useLayoutEffect(()=>{
    const host=viewport.current
    if(!host||scrolledInit.current)return
    scrolledInit.current=true
    const selected=visible.find(d=>d.day.date===date)
    const first=Math.min(...(selected?.cards??[]).map(c=>c.start))
    const top=Math.max(0,Number.isFinite(first)?first-60:420)
    host.scrollTop=top
    if(axisViewport.current)axisViewport.current.scrollTop=top
  },[data.days[0]?.date,single,single?date:''])
  useLayoutEffect(()=>{
    const el=root.current
    if(!el)return
    const firstDay=data.days[0]?.date??''
    const prev=prevNav.current
    prevNav.current={first:firstDay,date,single}
    if(!prev)return
    if(prev.single!==single){
      const anchor=morphAnchor.current
      morphAnchor.current=null
      return animateModeMorph(el,single,anchor,date)
    }
    if(prev.first!==firstDay)return animateDirectionalSlide(el,firstDay>prev.first?1:-1)
    if(single&&prev.date!==date)return animateDirectionalSlide(el,date>prev.date?1:-1)
  },[data.days[0]?.date,single,single?date:''])
  useLayoutEffect(()=>{
    const el=railRef.current,prev=railHeightRef.current
    railHeightRef.current=0
    if(el&&prev>0)return animateRailResize(el,prev)
  },[expanded])
  useEffect(()=>{
    const el=sheet.current
    if(!el)return
    let hovered=''
    const mark=(item:string)=>{
      if(item===hovered)return
      if(hovered)el.querySelectorAll<HTMLElement>('[data-linked-hover="true"]')
        .forEach(n=>n.removeAttribute('data-linked-hover'))
      hovered=item
      if(item)el.querySelectorAll<HTMLElement>('.tg-card').forEach(n=>{
        if(n.dataset.item===item)n.dataset.linkedHover='true'
      })
    }
    const read=(target:EventTarget|null)=>
      target instanceof Element?target.closest<HTMLElement>('.tg-card')?.dataset.item??'':''
    const over=(e:Event)=>mark(read(e.target))
    const out=(e:MouseEvent|FocusEvent)=>{
      const cur=read(e.target),next=read(e.relatedTarget)
      if(cur&&next!==cur)mark(next)
    }
    const leave=()=>mark('')
    el.addEventListener('pointerover',over)
    el.addEventListener('pointerout',out as EventListener)
    el.addEventListener('focusin',over)
    el.addEventListener('focusout',out as EventListener)
    el.addEventListener('pointerleave',leave)
    return ()=>{
      mark('')
      el.removeEventListener('pointerover',over)
      el.removeEventListener('pointerout',out as EventListener)
      el.removeEventListener('focusin',over)
      el.removeEventListener('focusout',out as EventListener)
      el.removeEventListener('pointerleave',leave)
    }
  },[data,single])
  return <section ref={root} className="time-grid" data-mode={single?'day':'week'} data-seq={data.cursor.seq}
    data-refreshing={refreshing?'true':undefined} aria-label={single?'单日时间网格':'周时间网格'}>
    <div className="tg-tools">
      <div className="tg-tools-meta">
        <strong>{single?date:data.days[0].date.slice(5).replace('-','/')+' – '+data.days.at(-1)!.date.slice(5).replace('-','/')}</strong>
        <small className="tg-zone">{data.zone}</small>
        {conflicts.count>0&&<span role="status" className="tg-status-pill tg-conflict-summary"><AlertTriangleIcon size={12}/><span>{conflicts.count} 处时间冲突</span></span>}
        {data.incomplete&&<span role="status" className="tg-status-pill"><AlertTriangleIcon size={12}/><span>范围不完整</span></span>}
        {!!data.warnings.length&&<span role="status" className="tg-status-pill"><AlertTriangleIcon size={12}/><span>已跳过 {data.warnings.length} 个无效时刻</span></span>}
      </div>
      <div className="tg-toggle" role="group" aria-label="日周视图切换">
        <button type="button" aria-pressed={!single} onClick={()=>{captureColumnAnchor(date);select(date,false)}}>周</button>
        <button type="button" aria-pressed={single} onClick={()=>{captureColumnAnchor(date);select(date,true)}}>日</button>
        <SelectionSlide value={single}/>
      </div>
    </div>
    <div className="tg-frame">
      <div className="tg-top">
        <div className="tg-top-fixed">
          <div className="tg-corner">日期</div>
          <div className="tg-label" data-expanded={expanded?'true':undefined}>{rail>3?<button type="button" aria-expanded={expanded} onClick={()=>toggleRail(!expanded)}>
            <span className="tg-rail-btn-label">{expanded?'收起':'全天'}</span><ChevronDownIcon size={11} className="tg-rail-chevron"/></button>:'全天'}</div>
        </div>
        <div ref={headViewport} className="tg-top-scroll">
          <div className="tg-head-sheet" style={{minWidth:trackMinWidth}}>
            <div className="tg-days-row" style={{gridTemplateColumns:dayTracks}}>
              {visible.map(({day})=>{
                const dow=new Date(day.date).getUTCDay()
                const weekend=dow===0||dow===6
                return <button type="button" key={day.date} className="tg-day"
                  aria-current={day.date===date?'date':undefined} data-today={day.date===today} data-weekend={weekend?'true':undefined}
                  title={single?'返回本周':'聚焦单日'} onClick={()=>{captureColumnAnchor(day.date);select(day.date,!single)}}>
                  <span className="tg-day-main">
                    <span className="tg-weekday">{'日一二三四五六'[dow]}</span>
                    <b>{Number(day.date.slice(-2))}</b>
                  </span>
                  {day.minutes!==1440&&<small className="tg-dst">{day.minutes/60} h</small>}
                </button>
              })}
            </div>
            <div ref={railRef} className="tg-rail" data-expanded={expanded?'true':undefined} style={{gridTemplateColumns:dayTracks,gridTemplateRows:'repeat('+count+',26px)'}}>
              {bars.filter(b=>b.row<count).map(({entry:e,deadline,first,last,row,busy})=>{
                const urgent=e.eventType==='urgent'
                const conflicted=busy&&conflicts.anchors.has(key(e))
                const hint=(urgent?'紧急 · ':'')+e.title+(busy?' · 全天忙碌':'')+(deadline>=0?' · '+visible[deadline].day.date+' 截止':'')+(conflicted?' · 存在时间冲突':'')
                return <div key={key(e)+':'+first} className="tg-chip" data-busy={busy} data-done={e.done}
                  {...inspection(e,hint,first,last)}
                  data-urgent={urgent||undefined} data-ddl={deadline>=0||undefined} data-conflict={conflicted||undefined}
                  data-span={first!==last?'multi':'single'}
                  style={{...style(e.color),gridColumn:(first+1)+' / '+(last+2),gridRow:row+1,
                    '--tg-start':widths.slice(0,first).reduce((a,b)=>a+b,0)+'px'} as CSSProperties} title={hint} aria-label={hint}>
                  {e.done&&<CheckIcon size={11} className="tg-done-icon"/>}
                  {urgent&&<span className="tg-urgent" aria-label="紧急">!</span>}
                  <span className="tg-name">{e.floatingTime&&visible.some((d,i)=>i>=first&&i<=last&&d.day.date===e.floatingDate)?e.floatingTime+' ':''}{e.title}</span>
                  {conflicted&&<span className="tg-conflict" aria-label="时间冲突"><AlertTriangleIcon size={10}/></span>}
                  {deadline>=0&&<span className="tg-deadline">◆{first!==last&&' '+visible[deadline].day.date.slice(5)+' 截止'}</span>}
                </div>
              })}
              {!expanded&&rail>count&&visible.map(({day},i)=>{
                const hidden=bars.filter(b=>b.row>=count&&b.first<=i&&i<=b.last).length
                return hidden>0&&<button type="button" className="tg-more" key={day.date} style={{gridColumn:i+1,gridRow:count+1}}
                  onClick={()=>toggleRail(true)}>另 {hidden} 项</button>
              })}
            </div>
          </div>
        </div>
      </div>
      <div className="tg-body">
        <div ref={axisViewport} className="tg-axis-wrap" aria-hidden="true">
          <div className="tg-axis" style={{height}}>{Array.from({length:Math.ceil(height/60)},(_,i)=>
            <span key={i} data-zero={i===0?'true':undefined} style={{top:i*60}}>{single?visible[0]?.day.ticks[i]:hour(i)}</span>)}</div>
        </div>
        <div ref={viewport} className="tg-scroll" tabIndex={0} aria-label="时间表">
          <div ref={sheet} className="tg-sheet" style={{gridTemplateColumns:dayTracks,minWidth:trackMinWidth}}>
            {visible.map(({day,cards,rail},index)=>{
              const dow=new Date(day.date).getUTCDay()
              const weekend=dow===0||dow===6
              return <div key={day.date} className="tg-track"
                data-date={interactive?day.date:undefined} data-selected={day.date===date}
                data-today={day.date===today} data-weekend={weekend?'true':undefined} style={{height:day.minutes}}>
                {rail.some(r=>r.busy)&&<div className="tg-stripes" aria-label="全天忙碌" style={style(rail.find(r=>r.busy)!.entry.color)}/>}
                {!single&&day.ticks.map((tick,i)=>tick!==hour(i)&&<small className="tg-offset" key={i} style={{top:i*60}}>{tick}</small>)}
                {cards.map(c=>{
                  const e=c.entry
                  const itemKey=key(e)
                  const conflicted=c.kind==='block'&&conflicts.blocks.has(c.id)
                  const hint=(e.eventType==='urgent'?'紧急 · ':'')+c.label+' '+(c.kind==='ddl'?'截止 ':c.free?'空闲 ':'')+e.title+(conflicted?' · 存在时间冲突':'')
                  const movable=interactive&&c.kind==='block'&&!e.occurrenceId&&!e.anchorKind&&e.blocks.length===1
                  return <article data-event={movable?e.eventId:undefined} data-item={itemKey} tabIndex={movable?0:undefined} key={c.id} title={hint} aria-label={hint} data-kind={c.kind}
                    {...(!movable&&inspection(e,hint,index))}
                    data-done={e.done} data-free={c.free} data-short={c.bottom-c.start<62} data-tall={c.bottom-c.start>=42}
                    data-before={c.before||undefined} data-after={c.after||undefined}
                    data-urgent={e.eventType==='urgent'||undefined} data-conflict={conflicted||undefined} data-multi={c.lanes>1||undefined}
                    className="tg-card"
                    style={{...style(e.color),top:c.start,height:c.bottom-c.start-1,
                      left:c.lane/c.lanes*100+'%',width:'calc('+100/c.lanes+'% - 3px)'}}>
                    {movable&&!c.before&&<span data-grip="start"/>}
                    {movable&&!c.after&&<span data-grip="end"/>}
                    <time>{c.kind==='ddl'?'◆ ':''}{c.lanes>1&&!single?c.label.split('–')[0]:c.label}</time> <b>{e.done&&<CheckIcon size={11} className="tg-done-icon"/>}{e.eventType==='urgent'&&<span className="tg-urgent">!</span>}{e.title}</b>
                    {conflicted&&<span className="tg-conflict" aria-label="时间冲突"><AlertTriangleIcon size={10}/></span>}
                  </article>
                })}
                {day.date===today&&<Now origin={day.origin} minutes={day.minutes}/>}
              </div>
            })}
          </div>
        </div>
      </div>
    </div>
  </section>
}

export function TimeGrid({api,cursor,...props}:Props & {api:WorkspaceAPI;cursor:Cursor}){
  const first=monday(props.date)
  const owner=timeSession(cursor)
  const Interactive=owner&&!owner.readOnly?InteractiveGrid:null
  const zone=owner?.zone??Intl.DateTimeFormat().resolvedOptions().timeZone
  const id=JSON.stringify([first,zone,cursor])
  const [result,setResult]=useState<{id:string;data?:RangeData;message?:string}>()
  const [retry,again]=useState(0)
  const kept=useRef<{data:RangeData;date:string;session:Cursor['session'];epoch:Cursor['epoch']}|null>(null)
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
  const fresh=result?.id===id
  const validFresh=fresh&&!!result.data&&result.data.days[0].date===first&&
    result.data.cursor.session===cursor.session&&result.data.cursor.epoch===cursor.epoch
  if(fresh&&!result.data){
    kept.current=null
    return <div role="alert" className="work-loading">{result.message??'时间表暂不可用'}
      <button className="btn-quiet-sm" onClick={()=>{kept.current=null;setResult(undefined);again(n=>n+1)}}>重试</button></div>
  }
  if(validFresh&&result.data){
    kept.current={data:result.data,date:props.date,session:cursor.session,epoch:cursor.epoch}
    if(Interactive)return <Suspense fallback={null}><Interactive {...props} data={result.data} refreshing={false}/></Suspense>
    return <Grid {...props} data={result.data}/>
  }
  const retained=kept.current&&kept.current.session===cursor.session&&kept.current.epoch===cursor.epoch?kept.current:null
  if(retained){
    const displayDate=retained.data.days.some(d=>d.date===props.date)?props.date:retained.date
    if(Interactive)return <Suspense fallback={null}><Interactive {...props} date={displayDate} data={retained.data} refreshing={true}/></Suspense>
    return <Grid {...props} date={displayDate} data={retained.data} interactive={false} refreshing={true}/>
  }
  return <div role="status" className="work-loading">正在读取时间表…</div>
}
