import {useEffect,useMemo,useState} from 'react'
import {Day} from './calendar-components'
import {Flow,Timeline} from './schedule'
import {equal,Month,type Cursor,type DayState,type Row} from './model'
import type {Schedule} from './workspace-model'

type View='compact'|'flow'|'timeline'
type Entry=Row&{times:Record<number,string>}
type Result=Schedule&{next:number|null;entries:Entry[];dayStates?:DayState[];dots?:string[][];incomplete:boolean;warnings:unknown[]}
type Hits={cursor:Cursor;rows:{eventId:string;title:string;date:string;done:boolean}[];more:boolean}
type Brief={cursor:Cursor;titles:string[];count:number;private:boolean}
export interface ViewAPI {
  timeViews(args:{date:string;mode:View;cursor:Cursor;page:number}):Promise<Result>
  timeSearch(args:{text:string;cursor:Cursor;page:number}):Promise<Hits>
  timeBrief(args:{slot:string;cursor:Cursor;date:string}):Promise<Brief>
}

export function TimeViews({initial,today,cursor,api,close}:{
  initial:string;today:string;cursor:Cursor;api:ViewAPI;close:()=>void
}){
  const [mode,switchTo]=useState<View>('compact')
  const [date,choose]=useState(initial)
  const [query,search]=useState('')
  const [result,show]=useState<Result>()
  const [error,fail]=useState(false)
  const [axis,scrollAxis]=useState(0)
  const [page,turn]=useState(0)
  const [hits,setHits]=useState<Hits>()
  const month=date.slice(0,7)
  useEffect(()=>{
    let live=true
    fail(false)
    scrollAxis(0)
    turn(0)
    setHits(undefined)
    show(undefined)
    async function load(){
      const params={date:month+'-01',mode,cursor}
      const data=await api.timeViews({...params,page:0})
      let next=data.next
      for(let page=1;live&&next!==null;page++){
        if(next!==page||!equal(data.cursor,cursor))throw Error('invalid_page')
        const part=await api.timeViews({...params,page})
        if(!equal(part.cursor,cursor))throw Error('stale_cursor')
        data.entries.push(...part.entries)
        if(part.rows)data.rows?.push(...part.rows)
        next=part.next
      }
      if(live&&equal(data.cursor,cursor))show(data)
      else if(live)fail(true)
    }
    load().catch(()=>{if(live)fail(true)})
    return ()=>{live=false}
  },[mode,month,cursor,api])
  const [slot,setSlot]=useState('')
  const [brief,setBrief]=useState<Brief>()
  const needle=query.trim()
  useEffect(()=>{
    let live=true
    if(!needle)return
    const timer=setTimeout(()=>api.timeSearch({cursor,text:needle,page}).then(data=>{
      if(live&&equal(cursor,data.cursor))setHits(data)
      else if(live)fail(true)
    }).catch(()=>{if(live)fail(true)}),120)
    return ()=>{live=false;clearTimeout(timer)}
  },[needle,page,cursor,api,mode,month])
  useEffect(()=>{
    let live=true
    setBrief(undefined)
    if(slot)api.timeBrief({cursor,date,slot}).then(data=>{
      if(live&&equal(cursor,data.cursor))setBrief(data)
      else if(live)fail(true)
    }).catch(()=>{if(live)fail(true)})
    return ()=>{live=false}
  },[slot,date,cursor,api])
  const model=useMemo(()=>result&&new Month(result.days,result.entries,cursor,result.dayStates,result.dots),[result,cursor])
  const i=result?.days.indexOf(date)??-1
  const select=(day:string)=>{choose(day);search('');turn(0);setHits(undefined);setSlot('')}
  const rows=model?.cells[i] as Entry[]|undefined
  const more=needle?hits?.more:(rows?.length??0)>(page+1)*32
  const schedule=useMemo(()=>result?.rows?
    {...result,rows:result.rows.slice(axis*64,(axis+1)*64)}:result,[result,axis])
  const props=schedule&&{data:schedule,today,date,month,selected:'',choose:select,pick:(_:unknown,day:string)=>select(day)}
  return <dialog className="te-views" ref={el=>{if(el&&!el.open)el.showModal()}} onClose={close}>
    <header><strong>只读核对</strong>
      <input type="date" aria-label="核对日期" value={date} onChange={e=>{if(e.target.value)select(e.target.value)}}/>
      {(['compact','flow','timeline'] as const).map((v,j)=><button key={v} data-view={v} aria-pressed={v===mode}
        onClick={()=>{if(mode!==v){show(undefined);switchTo(v)}}}>{['Compact','月度排期','时间轴'][j]}</button>)}
      {['morning','evening'].map((v,j)=><button key={v} data-brief={v} aria-pressed={slot===v}
        onClick={()=>setSlot(slot===v?'':v)}>{j?'晚报':'晨报'}</button>)}
      {mode==='timeline'&&result?.rows&&result.rows.length>64&&<>
        <button disabled={!axis} onClick={()=>scrollAxis(axis-1)}>前 64 项</button>
        <button disabled={(axis+1)*64>=result.rows.length} onClick={()=>scrollAxis(axis+1)}>后 64 项</button>
      </>}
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
        <aside><input type="search" maxLength={200} placeholder="搜索全部事项、备注、分类" value={query}
          onChange={e=>{if(needle!==e.target.value.trim()){setHits(undefined);turn(0)}search(e.target.value)}}/>
          {brief&&<section data-summary>简报 · {brief.count} 项{brief.private?'（隐私模式）':brief.titles.map((t,j)=><p key={j}>{t}</p>)}</section>}
          <p>{needle?'搜索结果':date+' · '+(rows?.length??0)+' 项'}</p>
          {needle?hits?.rows.map(r=><button key={r.eventId} onClick={()=>select(r.date)}>
            {r.done?'✓ ':''}{r.title}<small>{r.date}</small>
          </button>):rows?.slice(page*32,(page+1)*32).map(r=><button key={JSON.stringify([r.kind,r.id])} onClick={()=>select(date)}>
            {r.done.includes(i)?'✓ ':''}{r.title}
            <small>{[r.times[i],r.progress?.[i],r.deadline===i?'DDL':''].filter(Boolean).join(' · ')}</small>
          </button>)}
          {page>0&&<button onClick={()=>{setHits(undefined);turn(page-1)}}>上一页</button>}
          {more&&<button onClick={()=>{setHits(undefined);turn(page+1)}}>下一页</button>}
        </aside>
      </div>
    </>}
  </dialog>
}
