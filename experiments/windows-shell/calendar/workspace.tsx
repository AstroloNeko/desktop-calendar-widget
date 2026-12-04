import {lazy,Suspense,useCallback,useEffect,useMemo,useReducer,useRef,useState,type CSSProperties,type PointerEvent as ReactPointerEvent} from 'react'
import {useManagement} from './management'
import {Day,Agenda} from './calendar-components'
import {iso,today} from './dates'
import {View,equal,sameEra,type Cursor,type Row} from './model'
import {Flow,Timeline} from './schedule'
import {categoryFilter,type Item,type Mode,type Schedule,type Settings,type WorkspaceAPI} from './workspace-model'
import {useCalendarKeys} from './shortcuts'
import {CommandPanel} from './command-panel'
import {SettingsEntry} from './settings-entry'
import {useAppearance,settingsClient} from './settings-client'
import './workspace.css'

const names:Record<Mode,string>={calendar:'月历',flow:'月度排期',timeline:'时间轴'}
const empty:Row[]=[]
const api=window.bridge as WorkspaceAPI

const Chat=lazy(()=>import('./chat'))
export default function Workspace(){
  const [chat,setChat]=useState(()=>sessionStorage.getItem('global.sidebarTab')==='chat')
  const showChat=(value:boolean)=>{setChat(value);sessionStorage.setItem('global.sidebarTab',value?'chat':'day')}
  const [,refresh]=useReducer(n=>n+1,0)
  const [view]=useState(()=>new View(api,refresh))
  const [date,setDate]=useState(()=>sessionStorage.getItem('global.date')||api.fixtureDate||today())
  const [month,setMonth]=useState(()=>sessionStorage.getItem('global.month')||date.slice(0,7))
  const [settings,configure]=useState<Settings|null>(null)
  const [mode,setMode]=useState<Mode>('timeline')
  const [page,setPage]=useState(0),[filters,filter]=useState<(string|null)[]|null>(null)
  const [focus,locate]=useState('')
  const [response,setResponse]=useState<{key:string;data:Schedule;tick:number}|null>(null)
  const [selected,select]=useState(''),[input,setInput]=useState('')
  const [width,setWidth]=useState(280),[opened,open]=useState(true)
  const [message,msg]=useState(''),[retry,again]=useReducer(n=>n+1,0)
  const [pinned,pin]=useState(false)
  const [currentDay,setCurrentDay]=useState(today)
  const layout=useRef<HTMLDivElement>(null), drag=useRef<AbortController|null>(null)
  const m=view.month
  useEffect(()=>{
    view.mount()
    let timer:ReturnType<typeof setTimeout>
    function midnight(){
      setCurrentDay(today());const next=new Date();next.setHours(24,0,0,100)
      timer=setTimeout(midnight,next.getTime()-Date.now())
    }
    midnight()
    return ()=>{clearTimeout(timer);drag.current?.abort();view.dispose()}
  },[view])
  useEffect(()=>{void view.load(month+'-01')},[view,month,retry])
  const lastSession=useRef('')
  if(m)lastSession.current=m.cursor.session+'/'+m.cursor.epoch
  const session=lastSession.current
  useEffect(()=>{
    if(!session)return
    let active=true
    api.workspaceState().then(s=>{if(active){
      configure(s);setMode(Object.hasOwn(names,s.mode)?s.mode:'timeline');setWidth(s.width);open(s.opened)
    }}).catch(e=>{if(active)msg(String(e))})
    return ()=>{active=false}
  },[session,retry,view.settingsVersion])
  useEffect(()=>window.compactShell?.onLayer(s=>pin(s.pinned)),[])
  const categoryKey=JSON.stringify(filters)
  const visible=useMemo(()=>categoryFilter(filters,focus),[filters,focus])
  const filteredDeadline=useMemo(()=>{
    const cache=new WeakMap<Row[],boolean>()
    return (cell:Row[],index:number)=>{
      if(!cache.has(cell))cache.set(cell,cell.some(r=>r.deadline===index))
      return cache.get(cell)!
    }
  },[])
  const tick=view.domainTick
  const canEdit=!view.pending&&(mode==='calendar'||response?.tick===tick)
  const management=useManagement(canEdit?m?.cursor:undefined,date,msg,JSON.stringify([month,mode,page,filters]))
  const connected=Boolean(m)
  const queryKey=JSON.stringify([session,month,mode,categoryKey,page,focus])
  const schedule=connected && response?.key===queryKey?response.data:null
  useEffect(()=>{
    let active=true
    if(!connected||!settings||mode==='calendar')return
    api.workspace({date:month+'-01',mode,filter:categoryKey,page:String(page),...(focus?{focus}:{})}).then(data=>{
      if(!active || !view.month || view.domainTick!==tick)return
      const current=view.month.cursor
      if(equal(data.cursor,current) || (sameEra(data.cursor,current) && data.cursor.seq<current.seq)){
        setResponse(previous=>{
          if(data.weeks && previous?.key===queryKey && sameEra(data.cursor,previous.data.cursor)){
            const old=previous.data.weeks
            data.weeks=data.weeks.map((week,i)=>old?.[i]?.version===week.version?old[i]:week)
          }
          return {key:queryKey,data,tick}
        })
      }else void view.load(month+'-01')
    }).catch(e=>{if(active)msg(String(e))})
    return ()=>{active=false}
  },[connected,view,settings,mode,categoryKey,page,month,tick,queryKey,focus])
  const choose=useCallback((day:string)=>{
    setDate(day);sessionStorage.setItem('global.date',day);select('');setInput('')
  },[])
  const pick=useCallback((item:Item,day:string)=>{choose(day);select(item.id);open(true)},[choose])
  const navigate=(day:string)=>{
    choose(day);locate('');setMonth(day.slice(0,7));sessionStorage.setItem('global.month',day.slice(0,7));setPage(0)
  }
  const move=(n:number)=>{const d=new Date(month+'-01T12:00:00');d.setMonth(d.getMonth()+n);navigate(iso(d))}
  const changeMode=(next:Mode)=>{
    if(mode===next||!m)return
    setMode(next);setPage(0);select('');msg('')
    void api.setDisplay({mode:next,cursor:m.cursor}).catch(e=>msg(String(e)))
  }
  const saveSidebar=(size:number,show:boolean)=>{
    if(m)void api.setSidebar({width:String(size),open:show?'yes':'no',cursor:m.cursor}).catch(e=>msg(String(e)))
  }
  const clamp=(n:number)=>Math.max(200,Math.min(540,Math.round(n)))
  const finishWidth=(n:number)=>{const size=clamp(n);setWidth(size);saveSidebar(size,opened)}
  function startDrag(event:ReactPointerEvent<HTMLButtonElement>){
    if(!layout.current||event.button!==0)return
    event.preventDefault()
    drag.current?.abort()
    const controller=new AbortController(), options={signal:controller.signal,capture:true}
    drag.current=controller
    const box=layout.current,right=box.getBoundingClientRect().right,id=event.pointerId
    const cancel=()=>{controller.abort();box.style.setProperty('--side',width+'px')}
    window.addEventListener('pointermove',e=>{
      if(e.pointerId===id)box.style.setProperty('--side',clamp(right-e.clientX)+'px')
    },options)
    window.addEventListener('pointerup',e=>{
      if(e.pointerId===id){controller.abort();finishWidth(right-e.clientX)}
    },options)
    window.addEventListener('pointercancel',cancel,options)
    window.addEventListener('blur',cancel,options)
    event.currentTarget.setPointerCapture(id)
  }
  const i=m?.dates.indexOf(date)??-1,rows=visible(m?.cells[i]??empty)
  const item=schedule?.rows?.find(r=>r.id===selected) ||
    schedule?.weeks?.flatMap(w=>w.blocks).find(b=>b.item.id===selected)?.item
  const dayItem=rows.find(r=>r.id===selected)
  const startEdit=management.openRow
  const prefs=useAppearance()
  useCalendarKeys(prefs,date,navigate,move,()=>management.open('event'),management.runHistory)
  const theme=prefs?.theme||settings?.theme||'modern'
  useEffect(()=>{
    document.documentElement.dataset.theme=theme
    document.documentElement.dataset.colorMode='light'
    document.documentElement.dataset.material='solid'
  },[theme])
  return <main ref={management.root} {...management.handlers} data-color-mode="light" data-material="solid" className="workspace" data-theme={theme}><header><h1>全局工作台</h1>
    <nav><SettingsEntry date={date}/><button onClick={()=>window.compactShell?.act('switch')}>返回 Compact</button>
    <button aria-pressed={pinned} onClick={()=>void settingsClient.quick({global_pinned:!pinned}).catch(e=>msg(String(e)))}>置顶</button>
    <button onClick={()=>window.compactShell?.act('hide')}>隐藏</button></nav></header>
    {management.overlay}<div className="work-tools">{management.tools}<button aria-label="上月" onClick={()=>move(-1)}>‹</button>
    <input aria-label="月份" type="month" value={month} onChange={e=>e.target.value&&navigate(e.target.value+'-01')}/>
    <button aria-label="下月" onClick={()=>move(1)}>›</button><button onClick={()=>navigate(today())}>今天</button>
    {(Object.keys(names) as Mode[]).map(k=><button key={k} disabled={!m||!settings} aria-pressed={mode===k} onClick={()=>changeMode(k)}>{names[k]}</button>)}
    <details><summary>分类筛选</summary><fieldset><button onClick={()=>{filter(null);setPage(0)}}>全部分类</button>
    {[...(settings?.categories??[]),{id:null,name:'未分类'}].map(c=><label key={c.id??''}><input type="checkbox" checked={filters===null||filters.includes(c.id)}
      onChange={e=>{const all=filters??[...(settings?.categories??[]).map(x=>x.id),null];filter(e.target.checked?[...all,c.id]:all.filter(id=>id!==c.id));setPage(0)}}/>{c.name}</label>)}</fieldset></details>
    <CommandPanel cursor={m?.cursor} activate={r=>{
      if(r.kind==='event'||r.kind==='date'){navigate(r.date);if(r.kind==='event'){select(r.id);locate(r.id);open(true);management.open('event',r.id)}}
      else if(r.id==='new'||r.id==='categories')management.open(r.id==='new'?'event':'categories')
      else if(r.id==='flow'||r.id==='timeline')changeMode(r.id)
      else if(r.id==='today')navigate(today())
    }}/>
    <button aria-expanded={opened} onClick={()=>{open(!opened);saveSidebar(width,!opened)}}>{opened?'收起详情':'展开详情'}</button></div>
    <div className={'work-layout'+(opened?' with-side':'')} ref={layout} style={{'--side':width+'px'} as CSSProperties}>
    <section className="work-center">
    {mode==='calendar'&&<div className="grid">{['一','二','三','四','五','六','日'].map(x=><label key={x}>{x}</label>)}
      {m?.dates.map((d,n)=>{const cell=visible(m.cells[n]);return <Day key={d} date={d} state={m.dayStates[n]} showHolidays={prefs?.show_holidays} selected={date===d} current={d===currentDay} outside={!d.startsWith(month)}
        rows={cell} deadline={filters?filteredDeadline(cell,n):m.deadlines[n]} onSelect={choose}/>})}</div>}
    {mode!=='calendar'&&!schedule&&<p>{view.error||message||'正在读取排期…'}</p>}
    {mode==='flow'&&schedule?.weeks&&<Flow data={schedule} selected={selected} date={date} choose={choose} pick={pick}/>}
    {mode==='timeline'&&schedule?.rows&&<><Timeline data={schedule} selected={selected} date={date} choose={choose} pick={pick}/>
      <footer><button disabled={!schedule.page} onClick={()=>{locate('');setPage((schedule.page??0)-1)}}>上一页</button>
      {(schedule.page??0)+1} / {Math.max(1,Math.ceil(schedule.total/32))} · {schedule.total} 项
      <button disabled={((schedule.page??0)+1)*32>=schedule.total} onClick={()=>{locate('');setPage((schedule.page??0)+1)}}>下一页</button></footer></>}
    </section>{opened&&<aside><button className="splitter" role="separator" aria-label="调整详情栏宽度" aria-orientation="vertical"
      aria-valuemin={200} aria-valuemax={540} aria-valuenow={width}
      onPointerDown={startDrag}
      onKeyDown={e=>{if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();finishWidth(width+(e.key==='ArrowLeft'?10:-10))}}}/>
      <nav aria-label="侧栏视图"><button aria-pressed={!chat} onClick={()=>showChat(false)}>日程详情</button>
        <button aria-pressed={chat} onClick={()=>showChat(true)}>AI 助理</button></nav>
      {chat?<Suspense fallback={<p>正在打开助理…</p>}><Chat/></Suspense>:<>{item&&<section className="selected-item" style={{borderColor:item.color}}><h2>{item.title}</h2><p>{item.start} — {item.end}</p>
        <small>{item.category||'未分类'} · {item.done?'已完成':'未完成'} {item.ddl&&' · DDL '+item.ddl}</small>
        {item.notes&&<p>{item.notes}</p>}<button onClick={()=>startEdit(item)}>编辑事项</button></section>}
      {!item&&dayItem&&<section className="selected-item" style={{borderColor:dayItem.color}}><h2>{dayItem.title}</h2>
        <p>{date} · {dayItem.done.includes(i)?'已完成':'未完成'}{dayItem.span?' · 跨日':''}{dayItem.deadline===i?' · DDL':''}</p></section>}
      <Agenda key={date} date={date} rows={rows} i={i} edit={startEdit} remove={management.removeRow} inspect={r=>select(r.id)}/>
      <form onSubmit={e=>{e.preventDefault();void management.addQuick(input).then(ok=>{if(ok)setInput('')})}}><input value={input} maxLength={200} aria-label="事项标题"
        onChange={e=>setInput(e.target.value)} placeholder="事项标题"/><button disabled={!m||!input.trim()}>快速添加</button>
      </form></>}
    </aside>}</div>{(view.error||message)&&<footer role="status">{view.error||message}<button onClick={()=>{msg('');again()}}>刷新 / 重连</button></footer>}</main>
}
