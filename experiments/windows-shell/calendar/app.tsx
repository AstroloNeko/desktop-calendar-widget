import {lazy,Profiler,Suspense,useCallback,useEffect,useLayoutEffect,useReducer,useRef,useState} from 'react'
import {createRoot} from 'react-dom/client'
import {View,type API,type Row} from './model'
import './modern.css'
import './compact.css'
import {Deadlines,IconButton,WindowMenu,useCompactInfo} from './compact'

declare global {interface Window {bridge:API}}
import {Day,Agenda} from './calendar-components'
import {iso,today} from './dates'
import {commits} from './metrics'
const empty:Row[]=[]
let compactDate='',compactMonth=''
function App(){
  const [,refresh]=useReducer(n=>n+1,0)
  const [view]=useState(()=>new View(window.bridge,refresh))
  const [now,setNow]=useState(today),[selected,select]=useState(()=>compactDate||window.bridge.fixtureDate||today())
  const [title,setTitle]=useState(''),[editing,setEditing]=useState(''),[message,msg]=useState('')
  const [kind,setKind]=useState('general'),[color,setColor]=useState('#6687f2')
  const [report,setReport]=useState(''),[measuring,measure]=useState(false)
  const firstCommit=useRef(0), alive=useRef(false)
  const lastWheel=useRef(-Infinity)
  const cold=useRef<Promise<unknown>|null>(null)
  const m=view.month
  const compact=Boolean(window.compactShell)
  const {info,error:infoError}=useCompactInfo(view.ddlVersion,Boolean(m))
  const [themeChoice,setTheme]=useState(()=>localStorage.getItem('compact.theme'))
  const theme=themeChoice==='slate'||themeChoice==='modern'?themeChoice:(info?.theme??'modern')
  const [openChoice,setOpen]=useState(()=>localStorage.getItem('compact.agenda'))
  const agendaOpen=!compact || (openChoice===null?(info?.agendaOpen??true):openChoice==='open')
  function toggleAgenda(){
    const choice=agendaOpen?'closed':'open'
    setOpen(choice);localStorage.setItem('compact.agenda',choice)
    window.compactShell?.act(agendaOpen?'collapse-agenda':'expand-agenda')
  }
  const choose=useCallback((date:string)=>{compactDate=date;select(date);setEditing('');setTitle('')},[])
  useEffect(()=>{
    alive.current=true;view.mount();void view.load(compactMonth||window.bridge.fixtureDate||today())
    const observer=new MutationObserver(records=>{commits.mutations+=records.length})
    if(!compact || window.bridge.fixtureDate)observer.observe(document.getElementById('root')!,{subtree:true,attributes:true,childList:true,characterData:true})
    let timer:ReturnType<typeof setTimeout>
    function midnight(){setNow(today());const d=new Date();d.setHours(24,0,0,50);timer=setTimeout(midnight,d.getTime()-Date.now())}
    midnight()
    return ()=>{alive.current=false;clearTimeout(timer);observer.disconnect();view.dispose()}
  },[view])
  useLayoutEffect(()=>{if(m&&!firstCommit.current){
    firstCommit.current=performance.now();if(!compact || window.bridge.fixtureDate)cold.current=window.bridge.resources().catch(String)
  }},[m])
  const go=(date:string)=>{
    compactMonth=date
    choose(date)
    if(!view.month || view.date.slice(0,7)!==date.slice(0,7))void view.load(date)
  }
  const move=(n:number)=>{const d=new Date((view.date||now).slice(0,7)+'-01T12:00:00');d.setMonth(d.getMonth()+n);go(iso(d))}
  const edit=useCallback((r:Row)=>{setEditing(r.id);setTitle(r.title)},[])
  const write=useCallback(async(method:'create'|'edit'|'delete'|'undo',id='',value='',date='')=>{
    if(!view.month||view.pending)return
    const p={operation:crypto.randomUUID(),cursor:view.month.cursor}
    try{
      if(method==='create')await window.bridge.create({...p,date,title:value,...(compact?{kind,color}:{})})
      if(method==='edit')await window.bridge.edit({...p,id,title:value})
      if(method==='delete')await window.bridge.delete({...p,id})
      if(method==='undo')await window.bridge.undo(p)
      setEditing('');setTitle('');msg('')
    }catch(e){msg(String(e)+' · 可刷新核对结果');void view.load(view.date)}
  },[view,compact,kind,color])
  const remove=useCallback((r:Row)=>{void write('delete',r.id)},[write])
  async function run(){
    if(!m || measuring)return
    measure(true);setReport('')
    try{
      const {measureCalendar}=await import('./measure')
      const result=await measureCalendar(view,m,choose,alive,firstCommit,cold)
      if(alive.current && result)setReport(result)
    }catch(e){msg(String(e))}finally{if(alive.current)measure(false)}
  }
  const i=m?.dates.indexOf(selected)??-1
  return <main className={compact?'compact':''} data-theme={theme} onKeyDown={e=>{
    if(compact && !(e.target instanceof HTMLInputElement) && ['PageUp','PageDown'].includes(e.key)){
      e.preventDefault();move(e.key==='PageUp'?-1:1)
    }
  }}><header><div>{!compact&&<small>桌面月历</small>}<h1>{(view.date||now).slice(0,7).replace('-',' 年 ')} 月</h1></div>
    <nav><IconButton label="上个月" onClick={()=>move(-1)}>‹</IconButton><IconButton label="回到今天" onClick={()=>go(now)}>今</IconButton><IconButton label="下个月" onClick={()=>move(1)}>›</IconButton>
    {compact?<><WindowMenu theme={theme} changeTheme={()=>{const next=theme==='modern'?'slate':'modern';setTheme(next);localStorage.setItem('compact.theme',next)}}/>
      <IconButton label="隐藏到托盘" onClick={()=>window.compactShell?.act('hide')}>−</IconButton></>:
    <input type="month" aria-label="跳转月份" value={(view.date||now).slice(0,7)} onChange={e=>e.target.value&&go(e.target.value+'-01')}/>}</nav></header>
    <div className="layout"><section className="grid" onWheel={e=>{
      if(!compact || !e.deltaY || e.ctrlKey || performance.now()-lastWheel.current<300)return
      lastWheel.current=performance.now();move(Math.sign(e.deltaY))
    }}>{['一','二','三','四','五','六','日'].map(x=><label key={x}>{compact?'':'周'}{x}</label>)}
    {m?.dates.map((d,i)=><Day key={d} date={d} deadline={m.deadlines[i]} rows={m.cells[i]} current={d===now} outside={d.slice(0,7)!==view.date.slice(0,7)} selected={d===selected} onSelect={choose}/>)}</section>
    <aside>{compact&&<Deadlines title="临近截止" group={info?.pinned}/>}
    <form onSubmit={e=>{e.preventDefault();void write(editing?'edit':'create',editing,title,selected)}}>
    <input aria-label="事项标题" placeholder="事项标题" maxLength={200} value={title} onChange={e=>setTitle(e.target.value)}/>
    {compact&&!editing&&<details className="quick-options"><summary>选项</summary><div>
      <select aria-label="事项类型" value={kind} onChange={e=>setKind(e.target.value)}>
        <option value="general">一般</option><option value="urgent">紧急</option><option value="ddl">DDL</option>
      </select><input type="color" aria-label="事项颜色" value={color} onChange={e=>setColor(e.target.value)}/>
    </div></details>}
    <button disabled={!m||!title.trim()}>{editing?'保存修改':'新增事项'}</button>{editing&&<button type="button" onClick={()=>{setEditing('');setTitle('')}}>取消</button>}</form>
    <button disabled={!m||view.pending} onClick={()=>void write('undo')}>撤销</button>
    {compact&&<button className="agenda-toggle" aria-expanded={agendaOpen} onClick={toggleAgenda}>{agendaOpen?'▴':'▾'}　{selected} 日程 · {m?.cells[i]?.length??0} 项</button>}
    {agendaOpen&&m&&<Agenda key={selected} date={selected} i={i} rows={m.cells[i]??empty} edit={edit} remove={remove}/>}
    {compact&&agendaOpen&&<Deadlines title="后续截止" group={info?.regular}/>}</aside></div>
    <footer>{(!compact||view.error||infoError||!m)&&<button onClick={()=>void view.load(view.date||now)}>刷新 / 重连</button>}
    {(!compact||window.bridge.fixtureDate)&&<button disabled={!m||measuring} onClick={()=>void run()}>{measuring?'测量中…':'测量切日与空闲资源'}</button>}
    <output role="status">{view.error||message||infoError||(view.pending?'正在读取…':compact?'':'合成档案')}</output></footer>{report&&<pre>{report}</pre>}</main>
}
declare global {interface Window {calendarHost?:{mode:'compact'|'global';active():Promise<boolean>;onActive(f:(v:boolean)=>void):()=>void}}}
const Workspace=lazy(()=>import('./workspace'))
function Host(){
  const host=window.calendarHost
  const [active,show]=useState(!host)
  useEffect(()=>{
    if(!host)return
    let changed=false
    const off=host.onActive(v=>{changed=true;show(v)})
    void host.active().then(v=>{if(!changed)show(v)})
    return ()=>{changed=true;off()}
  },[host])
  if(!active)return null
  return host?.mode==='global'?<Suspense fallback={<p>正在打开工作台…</p>}><Workspace/></Suspense>:<App/>
}
createRoot(document.getElementById('root')!).render(<Profiler id="calendar" onRender={(_id,_phase,ms)=>{commits.reactMs+=ms}}><Host/></Profiler>)

