import {useEffect,useMemo,useState} from 'react'
import {Day} from './calendar-components'
import {Flow,Timeline} from './schedule'
import {equal,Month,type Cursor,type DayState,type Row} from './model'
import type {Schedule} from './workspace-model'

type View='compact'|'flow'|'timeline'
type Entry=Row&{times:Record<number,string>}
type Result=Schedule&{entries:Entry[];dayStates?:DayState[];dots?:string[][];incomplete:boolean;warnings:unknown[]}
export type ViewReader=(args:{date:string;mode:View;cursor:Cursor})=>Promise<Result>

export function TimeViews({initial,today,cursor,read,close}:{
  initial:string;today:string;cursor:Cursor;read:ViewReader;close:()=>void
}){
  const [mode,switchTo]=useState<View>('compact')
  const [date,choose]=useState(initial)
  const [query,search]=useState('')
  const [result,show]=useState<Result>()
  const [error,fail]=useState(false)
  const month=date.slice(0,7)
  useEffect(()=>{
    let live=true
    fail(false)
    show(undefined)
    read({date:month+'-01',mode,cursor}).then(data=>{
      if(!live)return
      if(equal(data.cursor,cursor))show(data)
      else fail(true)
    }).catch(()=>{if(live)fail(true)})
    return ()=>{live=false}
  },[mode,month,cursor,read])
  const model=useMemo(()=>result&&new Month(result.days,result.entries,cursor,result.dayStates,result.dots),[result,cursor])
  const i=result?.days.indexOf(date)??-1
  const select=(day:string)=>{choose(day);search('')}
  const needle=query.trim().toLowerCase()
  const rows=needle?result?.entries.filter(r=>r.title.toLowerCase().includes(needle)):
    model?.cells[i] as Entry[]|undefined
  const props=result&&{data:result,today,date,month,selected:'',choose:select,pick:(_:unknown,day:string)=>select(day)}
  return <dialog className="te-views" ref={el=>{if(el&&!el.open)el.showModal()}} onClose={close}>
    <header><strong>只读核对</strong>
      <input type="date" aria-label="核对日期" value={date} onChange={e=>{if(e.target.value)select(e.target.value)}}/>
      {(['compact','flow','timeline'] as const).map((v,j)=><button key={v} data-view={v} aria-pressed={v===mode}
        onClick={()=>{if(mode!==v){show(undefined);switchTo(v)}}}>{['Compact','月度排期','时间轴'][j]}</button>)}
      <button data-close onClick={close}>关闭</button>
    </header>
    {error?'无法读取，请关闭后重试。':!result||!model||!props?'正在读取…':<>
      <p>{mode==='compact'?'六周':'本月'} · {result.total} 项 · 未完成 {result.unfinished} · 待截止 {result.deadlines}
        {(result.incomplete||result.warnings.length>0)&&' · 数据可能不完整，请核对'}</p>
      <div className="te-read">
        {mode==='compact'?<div className="te-days">
          {Array.from('一二三四五六日',v=><strong key={v}>{v}</strong>)}
          {model.dates.map((day,j)=><Day key={day} date={day} compact state={model.dayStates[j]} dayIndex={j}
            rows={model.cells[j]} deadline={model.deadlines[j]} dots={model.dots[j]} selected={date===day}
            current={today===day} outside={!day.startsWith(month)} onSelect={select}/>)}
        </div>:mode==='flow'?<Flow {...props}/>:<Timeline {...props}/>}
        <aside><input type="search" placeholder="在当前范围搜索标题" value={query} onChange={e=>search(e.target.value)}/>
          <p>{needle?'搜索结果':date} · {rows?.length??0} 项</p>
          {rows?.slice(0,64).map(r=><button key={JSON.stringify([r.kind,r.id])} onClick={()=>select(model.dates[needle?r.days[0]:i])}>
            {r.done.includes(needle?r.days[0]:i)?'✓ ':''}{r.title}
            <small>{needle?model.dates[r.days[0]]:[r.times[i],r.progress?.[i],r.deadline===i?'DDL':''].filter(Boolean).join(' · ')}</small>
          </button>)}
          {(rows?.length??0)>64&&<small>仅显示前 64 项，请缩小搜索范围。</small>}
        </aside>
      </div>
    </>}
  </dialog>
}
