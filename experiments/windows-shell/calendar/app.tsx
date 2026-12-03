import {memo,Profiler,useCallback,useEffect,useLayoutEffect,useReducer,useRef,useState} from 'react'
import {createRoot} from 'react-dom/client'
import {View,type API,type Row} from './model'
import './modern.css'

declare global {interface Window {bridge:API}}
const iso=(d:Date)=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')
const today=()=>iso(new Date())
const fmt=new Intl.DateTimeFormat('zh-CN',{weekday:'long'})
const commits={cells:0,agenda:0,mutations:0,reactMs:0}
const paint=()=>new Promise<void>(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())))
const empty:Row[]=[]
function isRoutine(row:Row){return row.kind==='habit'||row.kind==='todo'}
const Day=memo(function Day({date,deadline,rows,selected,current,outside,onSelect}:{date:string;deadline:boolean;rows:Row[];selected:boolean;current:boolean;outside:boolean;onSelect:(s:string)=>void}){
  useLayoutEffect(()=>{commits.cells++})
  return <button className={'day'+(outside?' outside':'')} aria-pressed={selected} aria-current={current?'date':undefined} onClick={()=>onSelect(date)}>
    <strong>{Number(date.slice(-2))}</strong>{current&&<small>今天</small>}
    {deadline&&<small className="ddl">截止</small>}
    {rows.slice(0,2).map(r=><span className="summary" key={Number(isRoutine(r))+r.id} style={{borderColor:r.color}}>{r.span?'↔ ':''}{r.title}</span>)}
    {rows.length>2&&<small>另有 {rows.length-2} 项</small>}</button>
})
const Agenda=memo(function Agenda({date,rows,i,edit,remove}:{date:string;rows:Row[];i:number;edit:(r:Row)=>void;remove:(r:Row)=>void}){
  useLayoutEffect(()=>{commits.agenda++})
  const [page,setPage]=useState(0)
  const last=Math.max(0,Math.ceil(rows.length/16)-1),p=Math.min(page,last)
  return <section className="agenda"><h2>{date} <small>{fmt.format(new Date(date+'T12:00:00'))} · {rows.length} 项</small></h2>
    {!rows.length&&<p>当天没有安排</p>}{rows.slice(p*16,p*16+16).map(r=><article key={Number(isRoutine(r))+r.id} style={{borderColor:r.color}}>
      <div><small>{r.done.includes(i)?'已完成 · ':''}{r.deadline===i?'截止日':({habit:'习惯',todo:'待办',ddl:'DDL',urgent:'紧急'}[r.kind]??'事项')}{r.span?' · 跨日':''}</small><div>{r.title}</div></div>
      {!isRoutine(r)&&<div><button onClick={()=>edit(r)}>编辑</button><button onClick={()=>remove(r)}>删除</button></div>}</article>)}
    {last>0&&<footer><button disabled={!p} onClick={()=>setPage(p-1)}>上一页</button>{p+1} / {last+1}<button disabled={p===last} onClick={()=>setPage(p+1)}>下一页</button></footer>}</section>
})
function App(){
  const [,refresh]=useReducer(n=>n+1,0)
  const [view]=useState(()=>new View(window.bridge,refresh))
  const [now,setNow]=useState(today),[selected,select]=useState(()=>window.bridge.fixtureDate||today())
  const [title,setTitle]=useState(''),[editing,setEditing]=useState(''),[message,msg]=useState('')
  const [report,setReport]=useState(''),[measuring,measure]=useState(false)
  const firstCommit=useRef(0), alive=useRef(false)
  const cold=useRef<Promise<unknown>|null>(null)
  const m=view.month
  const choose=useCallback((date:string)=>{select(date);setEditing('');setTitle('')},[])
  useEffect(()=>{
    alive.current=true;view.mount();void view.load(window.bridge.fixtureDate||today())
    const observer=new MutationObserver(records=>{commits.mutations+=records.length})
    observer.observe(document.getElementById('root')!,{subtree:true,attributes:true,childList:true,characterData:true})
    let timer:ReturnType<typeof setTimeout>
    function midnight(){setNow(today());const d=new Date();d.setHours(24,0,0,50);timer=setTimeout(midnight,d.getTime()-Date.now())}
    midnight()
    return ()=>{alive.current=false;clearTimeout(timer);observer.disconnect();view.dispose()}
  },[view])
  useLayoutEffect(()=>{if(m&&!firstCommit.current){
    firstCommit.current=performance.now();cold.current=window.bridge.resources().catch(String)
  }},[m])
  const go=(date:string)=>{
    choose(date)
    if(!view.month || view.date.slice(0,7)!==date.slice(0,7))void view.load(date)
  }
  const move=(n:number)=>{const d=new Date((view.date||now).slice(0,7)+'-01T12:00:00');d.setMonth(d.getMonth()+n);go(iso(d))}
  const edit=useCallback((r:Row)=>{setEditing(r.id);setTitle(r.title)},[])
  const write=useCallback(async(method:'create'|'edit'|'delete'|'undo',id='',value='',date='')=>{
    if(!view.month||view.pending)return
    const p={operation:crypto.randomUUID(),cursor:view.month.cursor}
    try{
      if(method==='create')await window.bridge.create({...p,date,title:value})
      if(method==='edit')await window.bridge.edit({...p,id,title:value})
      if(method==='delete')await window.bridge.delete({...p,id})
      if(method==='undo')await window.bridge.undo(p)
      setEditing('');setTitle('');msg('')
    }catch(e){msg(String(e)+' · 可刷新核对结果');void view.load(view.date)}
  },[view])
  const remove=useCallback((r:Row)=>{void write('delete',r.id)},[write])
  async function run(){
    if(!m || measuring)return
    measure(true);setReport('')
    try{
      const initial=await window.bridge.resources()
      await paint()
      const samples:number[]=[], base={...commits}, prev={...view.metrics}
      for(let n=0;n<30 && alive.current;n++){
        const start=performance.now();choose(m.dates[8+n%12]);await paint();samples.push(performance.now()-start)
      }
      samples.sort((a,b)=>a-b)
      const delta=Object.fromEntries(Object.entries(commits).map(([k,v])=>[k,v-base[k as keyof typeof base]]))
      const after=await window.bridge.resources()
      const selectionQueries=view.metrics.requests-prev.requests
      const date=view.date, adjacent=new Date(date.slice(0,7)+'-01T12:00:00')
      adjacent.setMonth(adjacent.getMonth()+1)
      const months:number[]=[], edits:number[]=[]
      const beforeMonths={...view.metrics}
      const queryDelta=(before:typeof view.metrics)=>Object.fromEntries(Object.entries(view.metrics)
        .map(([k,v])=>[k,v-before[k as keyof typeof before]]))
      const summary=(values:number[])=>{
        const sorted=[...values].sort((a,b)=>a-b)
        return {n:sorted.length,p50:sorted[Math.ceil(sorted.length*.5)-1],p95:sorted[Math.ceil(sorted.length*.95)-1]}
      }
      for(let n=0;n<6;n++){
        const target=n%2===0?iso(adjacent):date,start=performance.now()
        choose(target);await view.load(target);await paint()
        if(!view.month)throw Error(view.error||'月份读取失败')
        months.push(performance.now()-start)
      }
      const monthQueries=queryDelta(beforeMonths)
      const waitChange=async(seq:number)=>{
        const end=performance.now()+30000
        while(alive.current && (!view.month || view.month.cursor.seq<=seq || view.pending)){
          if(performance.now()>end)throw Error('等待提交通知超时')
          await paint()
        }
        await paint()
      }
      const targetDate=m.dates[10]
      choose(targetDate);await paint()
      const writeParams=()=>({cursor:view.month!.cursor,operation:crypto.randomUUID()})
      const create=writeParams()
      const created=await window.bridge.create({...create,date:targetDate,title:'性能实验临时事项'}) as {ids:string[]}
      const id=created.ids[0]
      let editDelta, editWire, editQueries
      try{
        await waitChange(create.cursor.seq)
        const baseEdit={...commits}, beforeEdit=await window.bridge.resources(), beforeQueries={...view.metrics}
        for(let n=0;n<6;n++){
          const args=writeParams(),start=performance.now()
          await window.bridge.edit({...args,id,title:'性能实验 '+n});await waitChange(args.cursor.seq)
          edits.push(performance.now()-start)
        }
        editDelta={cells:commits.cells-baseEdit.cells,agenda:commits.agenda-baseEdit.agenda,mutations:commits.mutations-baseEdit.mutations}
        editWire={before:beforeEdit.wire,after:(await window.bridge.resources()).wire}
        editQueries=queryDelta(beforeQueries)
      }finally{
        const args=writeParams()
        await window.bridge.delete({...args,id});await waitChange(args.cursor.seq)
      }
      const beforeIdle=await window.bridge.resources()
      const idleStart=performance.now()
      await new Promise(r=>setTimeout(r,3000))
      if(!alive.current)return
      const idle=await window.bridge.resources()
      setReport(JSON.stringify({selection:{count:samples.length,p50:samples[14],p95:samples[28],...delta,
        projectionRequests:selectionQueries},month:summary(months),monthQueries,edit:summary(edits),editDelta,editWire,editQueries,
        dom:document.querySelectorAll('*').length,rendererFirstCalendarCommitMs:firstCommit.current,
        firstCommitResources:await cold.current, initial, afterSelection:after, idle, pythonIdlePercent:
        (idle.python.cpuSeconds-beforeIdle.python.cpuSeconds)*100000/(performance.now()-idleStart),
        viewQueries:view.metrics},null,2))
    }catch(e){msg(String(e))}finally{if(alive.current)measure(false)}
  }
  const i=m?.dates.indexOf(selected)??-1
  return <main><header><div><small>桌面月历</small><h1>{(view.date||now).slice(0,7).replace('-',' 年 ')} 月</h1></div>
    <nav><button onClick={()=>move(-1)}>上月</button><button onClick={()=>go(now)}>今天</button><button onClick={()=>move(1)}>下月</button>
    <input type="month" aria-label="跳转月份" value={(view.date||now).slice(0,7)} onChange={e=>e.target.value&&go(e.target.value+'-01')}/></nav></header>
    <div className="layout"><section className="grid">{['一','二','三','四','五','六','日'].map(x=><label key={x}>周{x}</label>)}
    {m?.dates.map((d,i)=><Day key={d} date={d} deadline={m.deadlines[i]} rows={m.cells[i]} current={d===now} outside={d.slice(0,7)!==view.date.slice(0,7)} selected={d===selected} onSelect={choose}/>)}</section>
    <aside>{m&&<Agenda key={selected} date={selected} i={i} rows={m.cells[i]??empty} edit={edit} remove={remove}/>}
    <form onSubmit={e=>{e.preventDefault();void write(editing?'edit':'create',editing,title,selected)}}>
    <input aria-label="事项标题" placeholder="事项标题" maxLength={200} value={title} onChange={e=>setTitle(e.target.value)}/>
    <button disabled={!m||!title.trim()}>{editing?'保存修改':'新增事项'}</button>{editing&&<button type="button" onClick={()=>{setEditing('');setTitle('')}}>取消</button>}</form>
    <button disabled={!m} onClick={()=>void write('undo')}>撤销</button></aside></div>
    <footer><button onClick={()=>void view.load(view.date||now)}>刷新 / 重连</button><button disabled={!m||measuring} onClick={()=>void run()}>{measuring?'测量中…':'测量切日与空闲资源'}</button>
    <output>{view.error||message||(view.pending?'正在读取合成档案':'合成档案')}</output></footer>{report&&<pre>{report}</pre>}</main>
}
createRoot(document.getElementById('root')!).render(<Profiler id="calendar" onRender={(_id,_phase,ms)=>{commits.reactMs+=ms}}><App/></Profiler>)

