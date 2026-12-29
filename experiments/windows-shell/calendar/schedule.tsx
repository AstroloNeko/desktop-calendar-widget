import {memo,useEffect,useLayoutEffect,useRef} from 'react'
import type {CSSProperties} from 'react'
import {slotStyle} from './slot-palette'
import type {Item,Schedule,Week} from './workspace-model'
import './schedule.css'

const WEEKDAYS=['周一','周二','周三','周四','周五','周六','周日']
const WEEKDAY_BY_DOW=['周日','周一','周二','周三','周四','周五','周六']

function contrastInk(hex:string):'light'|'dark'{
  const clean=hex.trim().replace(/^#/,'')
  const full=clean.length===3?clean.split('').map(c=>c+c).join(''):clean
  if(!/^[0-9a-fA-F]{6}$/.test(full))return 'light'
  const [r,g,b]=[0,2,4].map(o=>{
    const c=parseInt(full.slice(o,o+2),16)/255
    return c<=0.03928?c/12.92:((c+0.055)/1.055)**2.4
  })
  const luminance=0.2126*r+0.7152*g+0.0722*b
  return luminance>0.21?'dark':'light'
}

function dayWeekday(isoDate:string){
  const dt=new Date(isoDate+'T12:00:00')
  const dow=dt.getDay()
  return {dow,label:WEEKDAY_BY_DOW[dow]??'',weekend:dow===0||dow===6}
}

function itemMetaLine(item:Item){
  const parts:string[]=[]
  if(item.kind==='urgent')parts.push('紧急')
  else if(item.kind==='ddl')parts.push('DDL')
  else parts.push('一般')
  if(item.ddl&&item.kind!=='ddl')parts.push('DDL')
  if(item.done)parts.push('已完成')
  if(item.effectiveDays>0)parts.push(`${item.effectiveDays}天`)
  return parts.join(' · ')
}

interface Props {
  data:Schedule
  month?:string
  today?:string
  selected:string
  date:string
  refreshing?:boolean
  choose:(day:string)=>void
  pick:(item:Item,date:string)=>void
}

const FlowWeek=memo(function FlowWeek({week,dayLabels,month,today,selected,date,refreshing=false,choose,pick}:Omit<Props,'data'>&{week:Week;dayLabels:Record<string,string>}){
  const ddlDays=new Set(week.risk)
  for(const b of week.blocks)if(b.ddl&&!b.item.done)ddlDays.add(b.ddl)

  return <div className="flow-week">
    {week.days.map((day,i)=>{
      const outside=Boolean(month&&day.slice(0,7)!==month)
      const isToday=Boolean(today&&day===today)
      const weekend=i>=5
      const rawLabel=dayLabels[day]??''
      const specialLabel=rawLabel&&rawLabel!=='工作日'&&rawLabel!=='休息日'?rawLabel:''
      const isRest=!weekend&&(rawLabel==='休息日'||rawLabel==='请假'||rawLabel==='放假')
      const dayText=(i===0&&outside)||day.endsWith('-01')?`${Number(day.slice(5,7))}/${Number(day.slice(-2))}`:String(Number(day.slice(-2)))
      const hasDdl=ddlDays.has(day)
      const hiddenCount=week.hidden[i]
      const isRisk=week.risk.includes(day)

      return <button
        type="button"
        key={day}
        data-day={day}
        data-axis-day={refreshing?undefined:day}
        data-weekend={weekend?'true':undefined}
        data-outside={outside?'true':undefined}
        data-today={isToday?'true':undefined}
        data-rest={isRest?'true':undefined}
        data-ddl-day={hasDdl?'true':undefined}
        className="flow-date"
        tabIndex={refreshing?-1:undefined}
        aria-disabled={refreshing||undefined}
        aria-pressed={date===day}
        aria-current={isToday?'date':undefined}
        title={day+(rawLabel?' · '+rawLabel:'')}
        style={{gridColumn:i+1,gridRow:'1 / -1'}}
        onClick={()=>{if(!refreshing)choose(day)}}
      >
        <span className="flow-date-head">
          <span className="flow-date-left">
            {isToday
              ? <span className="flow-today-pill"><span className="flow-day-num">{dayText}</span><span className="flow-today-tag">今天</span></span>
              : <span className="flow-day-num">{dayText}</span>}
          </span>
          {specialLabel&&<span className="flow-day-tag">{specialLabel}</span>}
        </span>
        {hiddenCount>0&&<small className={'flow-hidden-badge'+(isRisk?' risk':'')}>+{hiddenCount} 更多</small>}
      </button>
    })}
    {week.blocks.map(b=>{
      const spanCols=b.right-b.left+1
      const isStart=b.start===b.item.start&&!b.before
      const isEnd=week.days[b.right]===b.item.end&&!b.after
      const urgent=b.item.kind==='urgent'
      return <button
        type="button"
        key={b.item.id+b.start}
        data-done={b.item.done}
        data-urgent={urgent?'true':undefined}
        data-record={refreshing?undefined:b.item.id}
        data-entity={refreshing?undefined:'event'}
        data-schedule={refreshing?undefined:'flow'}
        data-start={isStart}
        data-end={isEnd}
        data-before={b.before?'true':undefined}
        data-after={b.after?'true':undefined}
        className="flow-block"
        tabIndex={refreshing?-1:undefined}
        aria-disabled={refreshing||undefined}
        aria-pressed={b.item.id===selected}
        style={{...slotStyle(b.item.color,'--item-color'),gridColumn:(b.left+1)+' / '+(b.right+2),gridRow:b.lane+2} as CSSProperties}
        title={(urgent?'紧急 · ':'')+b.item.title+(b.ddl?' · DDL '+b.ddl:'')}
        onClick={()=>{if(!refreshing)pick(b.item,b.start)}}
      >
        {isStart&&<span className="flow-resize-edge is-start" aria-hidden="true"/>}
        {b.before&&<span className="flow-cont-pill flow-cont-before" aria-label="接上周">{spanCols>=2?'↳ 接上周':'↳'}</span>}
        {urgent&&<span className="flow-urgent-mark" aria-label="紧急">!</span>}
        <span className="flow-block-title">{b.item.title}</span>
        {b.ddl&&<span className="flow-ddl-mark" aria-label="截止日">◆</span>}
        {b.after&&<span className="flow-cont-pill flow-cont-after" aria-label="跨周延续">{spanCols>=2?'跨周 ›':'续›'}</span>}
        {isEnd&&<span className="flow-resize-edge is-end" aria-hidden="true"/>}
      </button>
    })}
  </div>
})

function formatShortSpan(first:string,end:string){
  const a=first.slice(5),b=end.slice(5)
  if(first===end)return '新建 '+a
  const days=Math.round((Date.parse(end+'T00:00:00Z')-Date.parse(first+'T00:00:00Z'))/86400000)+1
  return `新建 ${a} – ${b} · ${days} 天`
}

export const Flow=memo(function Flow({data,month,today,selected,date,refreshing=false,choose,pick}:Props){
  const activeMonth=month||data.days[0]?.slice(0,7)||''
  const weeksRef=useRef<HTMLDivElement>(null)
  useEffect(()=>{
    const root=weeksRef.current
    if(!root||refreshing)return
    let dragAnchor:{week:HTMLElement;day:string}|null=null
    const clearWeek=(week:HTMLElement)=>{
      delete week.dataset.rangeLabel
      for(const cell of week.querySelectorAll<HTMLElement>('.flow-date[data-range-pick]')){
        cell.removeAttribute('data-range-pick')
        cell.removeAttribute('data-range-edge')
      }
    }
    const syncWeek=(week:HTMLElement)=>{
      const preview=week.dataset.preview
      if(!preview||preview==='移出区域'||!/^\d{4}-\d{2}-\d{2}$/.test(preview)||!dragAnchor||dragAnchor.week!==week){
        clearWeek(week)
        return
      }
      const [first,end]=[dragAnchor.day,preview].sort()
      week.dataset.rangeLabel=formatShortSpan(first,end)
      for(const cell of week.querySelectorAll<HTMLElement>('.flow-date')){
        const day=cell.dataset.day??cell.dataset.axisDay??''
        if(day&&day>=first&&day<=end){
          cell.dataset.rangePick='true'
          if(first===end)cell.dataset.rangeEdge='single'
          else if(day===first)cell.dataset.rangeEdge='start'
          else if(day===end)cell.dataset.rangeEdge='end'
          else cell.dataset.rangeEdge='mid'
        }else{
          cell.removeAttribute('data-range-pick')
          cell.removeAttribute('data-range-edge')
        }
      }
    }
    const onDown=(e:PointerEvent)=>{
      if(e.button!==0||e.ctrlKey||e.metaKey||e.shiftKey||!(e.target instanceof Element))return
      if(e.target.closest('[data-record]'))return
      const week=e.target.closest<HTMLElement>('.flow-week')
      const day=e.target.closest<HTMLElement>('[data-axis-day]')?.dataset.axisDay
      dragAnchor=week&&day?{week,day}:null
    }
    const clearAnchor=()=>{dragAnchor=null}
    const observer=new MutationObserver(records=>{
      for(const r of records){
        if(r.target instanceof HTMLElement&&r.target.classList.contains('flow-week'))syncWeek(r.target)
      }
    })
    root.addEventListener('pointerdown',onDown)
    window.addEventListener('pointerup',clearAnchor)
    window.addEventListener('pointercancel',clearAnchor)
    window.addEventListener('blur',clearAnchor)
    observer.observe(root,{attributes:true,attributeFilter:['data-preview'],subtree:true})
    return ()=>{
      root.removeEventListener('pointerdown',onDown)
      window.removeEventListener('pointerup',clearAnchor)
      window.removeEventListener('pointercancel',clearAnchor)
      window.removeEventListener('blur',clearAnchor)
      observer.disconnect()
      for(const w of root.querySelectorAll<HTMLElement>('.flow-week'))clearWeek(w)
    }
  },[refreshing])
  return <section aria-label="月度排期" className="flow">
    <div className="flow-weekdays" aria-hidden="true">
      {WEEKDAYS.map((label,i)=><span key={label} data-weekend={i>=5?'true':undefined}>{label}</span>)}
    </div>
    <div className="flow-weeks" ref={weeksRef}>
      {data.weeks?.map(week=><FlowWeek
        key={week.index}
        week={week}
        dayLabels={data.dayLabels}
        month={activeMonth}
        today={today}
        selected={week.blocks.some(b=>b.item.id===selected)?selected:''}
        date={week.days.includes(date)?date:''}
        refreshing={refreshing}
        choose={choose}
        pick={pick}
      />)}
    </div>
  </section>
})

export const Timeline=memo(function Timeline({data,today,selected,date,refreshing=false,choose,pick}:Props){
  const scrollRef=useRef<HTMLElement>(null)
  const alignedMonthRef=useRef('')
  const monthKey=data.days[0]?.slice(0,7)??''
  const dayIndex=new Map(data.days.map((d,idx)=>[d,idx]))
  const col=(d:string)=>(dayIndex.get(d)??(Number(d.slice(-2))-1))+2
  const rowCount=data.rows?.length??0
  const dayMeta=data.days.map(day=>{
    const info=dayWeekday(day)
    const rawLabel=data.dayLabels[day]??''
    const specialLabel=rawLabel&&rawLabel!=='工作日'&&rawLabel!=='休息日'?rawLabel:''
    const isRest=!info.weekend&&(rawLabel==='休息日'||rawLabel==='请假'||rawLabel==='放假')
    return {day,rawLabel,subLabel:specialLabel||info.label,weekend:info.weekend,isRest,isToday:Boolean(today&&day===today)}
  })
  useLayoutEffect(()=>{
    if(refreshing||!monthKey||alignedMonthRef.current===monthKey)return
    const host=scrollRef.current
    if(!host||host.clientWidth<=0)return
    const targetDay=(date&&data.days.includes(date))?date:(today&&data.days.includes(today))?today:data.days[0]
    if(!targetDay)return
    const targetIdx=Math.max(0,data.days.indexOf(targetDay))
    const leadIdx=Math.max(0,targetIdx-2)
    const dayEls=host.querySelectorAll<HTMLElement>('.axis-day')
    const leadEl=dayEls[leadIdx]
    if(!leadEl)return
    const railWidth=host.querySelector<HTMLElement>('.axis-corner')?.offsetWidth??200
    const maxScroll=Math.max(0,host.scrollWidth-host.clientWidth)
    host.scrollLeft=Math.max(0,Math.min(maxScroll,leadEl.offsetLeft-railWidth))
    alignedMonthRef.current=monthKey
  },[monthKey,data.days.length,refreshing])

  return <section ref={scrollRef} aria-label="时间轴" className="axis-scroll">
    <div className="axis" style={{'--days':data.days.length} as CSSProperties}>
      <div className="axis-corner axis-name">
        <strong>事项</strong>
        <small>名称固定 · 时间轴可滚动</small>
      </div>
      {dayMeta.map((d,idx)=><button
        type="button"
        key={d.day}
        data-axis-day={refreshing?undefined:d.day}
        data-weekend={d.weekend?'true':undefined}
        data-today={d.isToday?'true':undefined}
        data-rest={d.isRest?'true':undefined}
        className="axis-day"
        tabIndex={refreshing?-1:undefined}
        aria-disabled={refreshing||undefined}
        aria-pressed={d.day===date}
        aria-current={d.isToday?'date':undefined}
        style={{gridColumn:idx+2,gridRow:1}}
        onClick={()=>{if(!refreshing)choose(d.day)}}
        title={d.day+' '+d.subLabel+(d.rawLabel&&d.rawLabel!==d.subLabel?' · '+d.rawLabel:'')}
      >
        <span className="axis-day-num">{Number(d.day.slice(-2))}</span>
        <small className="axis-day-sub">{d.subLabel}</small>
      </button>)}
      {rowCount>0&&dayMeta.map((d,idx)=><span
        key={'bg-'+d.day}
        aria-hidden="true"
        className="axis-col-bg"
        data-weekend={d.weekend?'true':undefined}
        data-today={d.isToday?'true':undefined}
        data-rest={d.isRest?'true':undefined}
        data-selected={d.day===date?'true':undefined}
        style={{gridColumn:idx+2,gridRow:`2 / ${rowCount+2}`}}
      />)}
      {data.rows?.map((item,i)=>{
        const ink=contrastInk(item.color)
        return <div className="axis-row" key={item.id}>
          <button
            type="button"
            data-done={item.done}
            data-record={refreshing?undefined:item.id}
            data-entity={refreshing?undefined:'event'}
            className="axis-name"
            tabIndex={refreshing?-1:undefined}
            aria-disabled={refreshing||undefined}
            style={{...slotStyle(item.color,'--item-color'),gridRow:i+2,gridColumn:1} as CSSProperties}
            title={item.title}
            aria-pressed={selected===item.id}
            onClick={()=>{if(!refreshing)pick(item,item.segments[0]?.[0]??item.start)}}
          >
            <span className="axis-title">{item.title}</span>
            <small className="axis-meta tabular-nums">{itemMetaLine(item)}</small>
          </button>
          {item.segments.map(([start,end])=>{
            const startIdx=dayIndex.get(start)??(Number(start.slice(-2))-1)
            const endIdx=dayIndex.get(end)??(Number(end.slice(-2))-1)
            const spanDays=Math.max(1,endIdx-startIdx+1)
            const hasDdl=Boolean(item.ddl&&start<=item.ddl&&item.ddl<=end)
            const isStart=start===item.start&&!item.before
            const isEnd=end===item.end&&!item.after
            return <button
              type="button"
              data-done={item.done}
              data-record={refreshing?undefined:item.id}
              data-entity={refreshing?undefined:'event'}
              data-schedule={refreshing?undefined:'timeline'}
              data-start={isStart}
              data-end={isEnd}
              data-ink={ink}
              data-span={spanDays>=2?'wide':'single'}
              className="axis-segment"
              tabIndex={refreshing?-1:undefined}
              aria-disabled={refreshing||undefined}
              key={start}
              title={item.title+' · '+start+(end!==start?' — '+end:'')+(item.ddl?' · DDL '+item.ddl:'')}
              aria-label={item.title+' '+start}
              aria-pressed={selected===item.id}
              style={{...slotStyle(item.color,'--item-color'),gridRow:i+2,gridColumn:col(start)+' / '+(col(end)+1)} as CSSProperties}
              onClick={()=>{if(!refreshing)pick(item,start)}}
            >
              {isStart&&<span className="axis-resize-edge is-start" aria-hidden="true"/>}
              {item.kind==='urgent'&&<span className="axis-urgent" aria-label="紧急">!</span>}
              {spanDays>=2&&<span className="axis-seg-label">{item.title}</span>}
              {hasDdl&&<span className="axis-ddl" aria-label="截止日">◆</span>}
              {isEnd&&<span className="axis-resize-edge is-end" aria-hidden="true"/>}
            </button>
          })}
        </div>
      })}
    </div>
    {rowCount===0&&<div className="axis-empty"><p>当前筛选条件下暂无时间轴事项</p><small>可切换月份、调整左侧分类筛选或点击右上角新增事项</small></div>}
  </section>
})
