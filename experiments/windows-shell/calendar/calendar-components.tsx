import {memo,useLayoutEffect,useState,type CSSProperties} from 'react'
import type {DayState,Row} from './model'
import {commits} from './metrics'
import {CheckIcon,EditIcon,TrashIcon} from './icons'

const fmt=new Intl.DateTimeFormat('zh-CN',{weekday:'long'})
function isRoutine(row:Row){return row.kind==='habit'||row.kind==='todo'}

export const Day=memo(function Day({date,state,showHolidays,deadline,rows,dots,dayIndex,compact,selected,current,outside,onSelect}:{
  date:string
  state?:DayState
  showHolidays?:boolean
  deadline:boolean
  rows:Row[]
  dots?:string[]
  dayIndex?:number
  compact?:boolean
  selected:boolean
  current:boolean
  outside:boolean
  onSelect:(s:string)=>void
}){
  useLayoutEffect(()=>{commits.cells++})
  const customLabel=state?.custom==='leave'?'请假':state?.custom==='holiday'?'放假':''
  const holiday=(showHolidays&&state?.holidayLabel)||customLabel

  if(compact){
    const dotItems=dots
      ? dots.slice(0,3).map(id=>{
          const row=rows.find(r=>r.id===id&&!isRoutine(r))
          return row?{id,color:row.color,done:dayIndex!==undefined&&row.done.includes(dayIndex)}:null
        }).filter((x):x is {id:string;color:string;done:boolean}=>x!==null)
      : rows.filter(r=>!isRoutine(r)).slice(0,3).map(r=>({id:r.id,color:r.color,done:dayIndex!==undefined&&r.done.includes(dayIndex)}))

    return <button
      type="button"
      data-date-status={state?.custom}
      data-weekend={state?.weekend?'true':undefined}
      data-holiday-kind={showHolidays?state?.holidayKind:undefined}
      data-deadline={deadline?'true':undefined}
      className={'day'+(outside?' outside':'')}
      aria-label={date+'，'+rows.length+' 项'+(deadline?'，截止日':'')+(holiday?'，'+holiday:'')}
      aria-pressed={selected}
      aria-current={current?'date':undefined}
      onClick={()=>onSelect(date)}
    >
      {deadline&&<span className="ddl-dot" aria-hidden="true"/>}
      <span className="day-num"><strong>{Number(date.slice(-2))}</strong></span>
      <span className="day-meta">
        {holiday
          ? <small className="day-label">{holiday}</small>
          : dotItems.length>0 && <span className="day-dots" aria-hidden="true">
              {dotItems.map(d=><i key={d.id} className="day-dot" data-done={d.done?'true':undefined} style={{'--item-color':d.color} as CSSProperties}/>)}
            </span>}
      </span>
    </button>
  }

  return <button
    data-date-status={state?.custom}
    data-weekend={state?.weekend}
    data-holiday-kind={showHolidays?state?.holidayKind:undefined}
    className={'day'+(outside?' outside':'')}
    aria-label={date+'，'+rows.length+' 项'+(deadline?'，截止日':'')}
    aria-pressed={selected}
    aria-current={current?'date':undefined}
    onClick={()=>onSelect(date)}
  >
    <strong>{Number(date.slice(-2))}</strong>{current&&<small>今天</small>}
    {holiday&&<small>{holiday}</small>}{deadline&&<small className="ddl">截止</small>}
    {rows.slice(0,2).map(r=><span className="summary" title={r.title} key={Number(isRoutine(r))+r.id} style={{borderColor:r.color}}>{r.span?'↔ ':''}{r.title}</span>)}
    {rows.length>2&&<small>另有 {rows.length-2} 项</small>}
  </button>
})

export const Agenda=memo(function Agenda({date,rows,i,compact,edit,remove,toggle,inspect}:{
  date:string
  rows:Row[]
  i:number
  compact?:boolean
  edit:(r:Row)=>void
  remove:(r:Row)=>void
  toggle?:(r:Row,dayIndex:number)=>void
  inspect?:(r:Row)=>void
}){
  useLayoutEffect(()=>{commits.agenda++})
  const [page,setPage]=useState(0)
  const last=Math.max(0,Math.ceil(rows.length/16)-1),p=Math.min(page,last)

  if(compact){
    return <section className="agenda" aria-label={date+' 日程列表'}>
      <h2>{date} <small>{fmt.format(new Date(date+'T12:00:00'))} · {rows.length} 项</small></h2>
      {!rows.length && <div className="agenda-empty"><p>当天暂无安排</p><small>在上方输入标题并回车可快速添加</small></div>}
      {rows.slice(p*16,p*16+16).map(r=>{
        const done=r.done.includes(i)
        const routine=isRoutine(r)
        const badge=r.kind==='ddl'||r.deadline===i
          ? {cls:'ddl',text:'DDL'}
          : r.kind==='urgent'
            ? {cls:'urgent',text:'紧急'}
            : r.kind==='habit'
              ? {cls:'habit',text:'习惯'}
              : r.kind==='todo'
                ? {cls:'todo',text:'待办'}
                : null
        const metaParts=[
          done?'已完成':'',
          r.span?'跨日事项':'',
          r.deadline===i&&r.kind!=='ddl'?'末日截止':''
        ].filter(Boolean)

        return <article
          data-done={done}
          data-record={r.id}
          data-entity={routine?'routine':'event'}
          data-kind={r.kind}
          key={Number(routine)+r.id}
          style={{'--item-color':r.color} as CSSProperties}
          onDoubleClick={()=>edit(r)}
        >
          <button
            type="button"
            className="agenda-check"
            role="checkbox"
            aria-checked={done}
            aria-label={(done?'取消完成 ':'标为完成 ')+r.title}
            onClick={e=>{e.stopPropagation();toggle?.(r,i)}}
          >
            {done&&<CheckIcon size={10}/>}
          </button>
          <div className="agenda-main">
            <div className="agenda-title" title={r.title}>{r.title}</div>
            {metaParts.length>0&&<small className="agenda-sub">{metaParts.join(' · ')}</small>}
          </div>
          <div className="agenda-side">
            {badge&&<span className={'kind-badge kind-'+badge.cls}>{badge.text}</span>}
            <div className="agenda-actions">
              <button type="button" className="icon-act" title="编辑" aria-label={'编辑 '+r.title} onClick={()=>edit(r)}><EditIcon size={12}/></button>
              {!routine&&<button type="button" className="icon-act danger" title="删除" aria-label={'删除 '+r.title} onClick={()=>remove(r)}><TrashIcon size={12}/></button>}
            </div>
          </div>
        </article>
      })}
      {last>0&&<footer className="agenda-pager">
        <button type="button" disabled={!p} onClick={()=>setPage(p-1)}>上一页</button>
        <span className="tabular-nums">{p+1} / {last+1}</span>
        <button type="button" disabled={p===last} onClick={()=>setPage(p+1)}>下一页</button>
      </footer>}
    </section>
  }

  return <section className="agenda"><h2>{date} <small>{fmt.format(new Date(date+'T12:00:00'))} · {rows.length} 项</small></h2>
    {!rows.length&&<p>当天没有安排</p>}{rows.slice(p*16,p*16+16).map(r=><article data-done={r.done.includes(i)} data-record={r.id} data-entity={isRoutine(r)?'routine':'event'} data-kind={r.kind} key={Number(isRoutine(r))+r.id} style={{borderColor:r.color}}>
      <div><small>{r.done.includes(i)?'已完成 · ':''}{r.deadline===i?'截止日':({habit:'习惯',todo:'待办',ddl:'DDL',urgent:'紧急'}[r.kind]??'事项')}{r.span?' · 跨日':''}</small>{inspect?<button onClick={()=>inspect(r)}>{r.title}</button>:<div>{r.title}</div>}</div>
      <div><button onClick={()=>edit(r)}>编辑</button>{!isRoutine(r)&&<button onClick={()=>remove(r)}>删除</button>}</div></article>)}
    {last>0&&<footer><button disabled={!p} onClick={()=>setPage(p-1)}>上一页</button>{p+1} / {last+1}<button disabled={p===last} onClick={()=>setPage(p+1)}>下一页</button></footer>}</section>
})
