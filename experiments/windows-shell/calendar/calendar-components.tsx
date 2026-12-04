import {memo,useLayoutEffect,useState} from 'react'
import type {DayState,Row} from './model'
import {commits} from './metrics'
const fmt=new Intl.DateTimeFormat('zh-CN',{weekday:'long'})
function isRoutine(row:Row){return row.kind==='habit'||row.kind==='todo'}
export const Day=memo(function Day({date,state,showHolidays,deadline,rows,selected,current,outside,onSelect}:{date:string;state?:DayState;showHolidays?:boolean;deadline:boolean;rows:Row[];selected:boolean;current:boolean;outside:boolean;onSelect:(s:string)=>void}){
  useLayoutEffect(()=>{commits.cells++})
  const customLabel=state?.custom==='leave'?'请假':state?.custom==='holiday'?'放假':''
  const holiday=(showHolidays&&state?.holidayLabel)||customLabel
  return <button data-date-status={state?.custom} data-weekend={state?.weekend} data-holiday-kind={showHolidays?state?.holidayKind:undefined} className={'day'+(outside?' outside':'')} aria-label={date+'，'+rows.length+' 项'+(deadline?'，截止日':'')} aria-pressed={selected} aria-current={current?'date':undefined} onClick={()=>onSelect(date)}>
    <strong>{Number(date.slice(-2))}</strong>{current&&<small>今天</small>}
    {holiday&&<small>{holiday}</small>}{deadline&&<small className="ddl">截止</small>}
    {rows.slice(0,2).map(r=><span className="summary" title={r.title} key={Number(isRoutine(r))+r.id} style={{borderColor:r.color}}>{r.span?'↔ ':''}{r.title}</span>)}
    {rows.length>2&&<small>另有 {rows.length-2} 项</small>}</button>
})
export const Agenda=memo(function Agenda({date,rows,i,edit,remove,inspect}:{date:string;rows:Row[];i:number;edit:(r:Row)=>void;remove:(r:Row)=>void;inspect?:(r:Row)=>void}){
  useLayoutEffect(()=>{commits.agenda++})
  const [page,setPage]=useState(0)
  const last=Math.max(0,Math.ceil(rows.length/16)-1),p=Math.min(page,last)
  return <section className="agenda"><h2>{date} <small>{fmt.format(new Date(date+'T12:00:00'))} · {rows.length} 项</small></h2>
    {!rows.length&&<p>当天没有安排</p>}{rows.slice(p*16,p*16+16).map(r=><article data-done={r.done.includes(i)} data-record={r.id} data-entity={isRoutine(r)?'routine':'event'} data-kind={r.kind} key={Number(isRoutine(r))+r.id} style={{borderColor:r.color}}>
      <div><small>{r.done.includes(i)?'已完成 · ':''}{r.deadline===i?'截止日':({habit:'习惯',todo:'待办',ddl:'DDL',urgent:'紧急'}[r.kind]??'事项')}{r.span?' · 跨日':''}</small>{inspect?<button onClick={()=>inspect(r)}>{r.title}</button>:<div>{r.title}</div>}</div>
      <div><button onClick={()=>edit(r)}>编辑</button>{!isRoutine(r)&&<button onClick={()=>remove(r)}>删除</button>}</div></article>)}
    {last>0&&<footer><button disabled={!p} onClick={()=>setPage(p-1)}>上一页</button>{p+1} / {last+1}<button disabled={p===last} onClick={()=>setPage(p+1)}>下一页</button></footer>}</section>
})
