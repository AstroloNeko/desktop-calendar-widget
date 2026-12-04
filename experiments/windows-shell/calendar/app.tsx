import {lazy,Profiler,Suspense,useCallback,useEffect,useLayoutEffect,useReducer,useRef,useState} from 'react'
import {createRoot} from 'react-dom/client'
import {View,type API,type Row} from './model'
import {settingsClient,useAppearance,useHolidayLabels} from './settings-client'
import {useCalendarKeys} from './shortcuts'
import {CommandPanel} from './command-panel'
import {SettingsEntry} from './settings-entry'
import './modern.css'
import './compact.css'
import {Deadlines,IconButton,WindowMenu,useCompactInfo} from './compact'

declare global {interface Window {bridge:API}}
import {useManagement} from './management'
import {Day,Agenda} from './calendar-components'
import {iso,today} from './dates'
import {commits} from './metrics'
const empty:Row[]=[]
let compactDate='',compactMonth=''
function App(){
  const [,refresh]=useReducer(n=>n+1,0)
  const [view]=useState(()=>new View(window.bridge,refresh))
  const [now,setNow]=useState(today),[selected,select]=useState(()=>compactDate||window.bridge.fixtureDate||today())
  const [title,setTitle]=useState(''),[message,msg]=useState('')
  const [kind,setKind]=useState('general'),[color,setColor]=useState('#6687f2')
  const [report,setReport]=useState(''),[measuring,measure]=useState(false)
  const firstCommit=useRef(0), alive=useRef(false)
  const lastWheel=useRef(-Infinity)
  const cold=useRef<Promise<unknown>|null>(null)
  const m=view.month
  const management=useManagement(view.pending?undefined:m?.cursor,selected,msg)
  const compact=Boolean(window.compactShell)
  const {info,error:infoError}=useCompactInfo(view.ddlVersion,Boolean(m))
  const prefs=useAppearance()
  const theme=prefs?.theme??info?.theme??'modern'
  const agendaOpen=!compact||(prefs?.agenda_open??info?.agendaOpen??true)
  const holidays=useHolidayLabels(m?.dates[0],prefs?.show_holidays??false,view.settingsVersion)
  const quick=(patch:Parameters<typeof settingsClient.quick>[0])=>settingsClient.quick(patch).catch(e=>msg(String(e)))
  function toggleAgenda(){
    void settingsClient.quick({agenda_open:!agendaOpen}).then(()=>window.compactShell?.act(agendaOpen?'collapse-agenda':'expand-agenda')).catch(e=>msg(String(e)))
  }
  const choose=useCallback((date:string)=>{compactDate=date;select(date);setTitle('')},[])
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
  useCalendarKeys(prefs,selected,go,move,()=>{if(!agendaOpen)toggleAgenda();requestAnimationFrame(()=>document.querySelector('.agenda')?.scrollIntoView({block:'nearest'}))},management.runHistory)
  const edit=management.openRow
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
  return <main ref={management.root} {...management.handlers} data-color-mode="light" data-material="solid" className={compact?'compact':''} data-theme={theme} onKeyDown={e=>{
    if(!window.calendarSettings && compact && !(e.target instanceof Element && e.target.closest('dialog,input,textarea,select')) && ['PageUp','PageDown'].includes(e.key)){
      e.preventDefault();move(e.key==='PageUp'?-1:1)
    }
  }}><header><div>{!compact&&<small>桌面月历</small>}<h1>{(view.date||now).slice(0,7).replace('-',' 年 ')} 月</h1></div>
    <nav><IconButton label="上个月" onClick={()=>move(-1)}>‹</IconButton><IconButton label="回到今天" onClick={()=>go(now)}>今</IconButton><IconButton label="下个月" onClick={()=>move(1)}>›</IconButton>
    {compact?<><WindowMenu theme={theme} changeTheme={()=>void quick({theme:theme==='modern'?'slate':'modern'})} pin={()=>void quick({window_mode:prefs?.window_mode==='pinned'?'desktop':'pinned'})} opacity={()=>void quick({opacity:prefs?.opacity===.92?1:.92})}/>
      <IconButton label="隐藏到托盘" onClick={()=>window.compactShell?.act('hide')}>−</IconButton></>:
    <input type="month" aria-label="跳转月份" value={(view.date||now).slice(0,7)} onChange={e=>e.target.value&&go(e.target.value+'-01')}/>}</nav></header>
    <div className="layout"><section className="grid" onWheel={e=>{
      if(!compact || !e.deltaY || e.ctrlKey || performance.now()-lastWheel.current<300)return
      lastWheel.current=performance.now();move(Math.sign(e.deltaY))
    }}>{['一','二','三','四','五','六','日'].map(x=><label key={x}>{compact?'':'周'}{x}</label>)}
    {m?.dates.map((d,i)=><Day key={d} date={d} holiday={holidays[d]} deadline={m.deadlines[i]} rows={m.cells[i]} current={d===now} outside={d.slice(0,7)!==view.date.slice(0,7)} selected={d===selected} onSelect={choose}/>)}</section>
    <aside>{compact&&<Deadlines edit={management.openRow} title="临近截止" group={info?.pinned}/>}
    <form onSubmit={e=>{e.preventDefault();void management.addQuick(title,compact?{kind,color}:undefined).then(ok=>{if(ok)setTitle('')})}}>
    <input aria-label="事项标题" placeholder="事项标题" maxLength={200} value={title} onChange={e=>setTitle(e.target.value)}/>
    {compact&&<details className="quick-options"><summary>选项</summary><div>
      <select aria-label="事项类型" value={kind} onChange={e=>setKind(e.target.value)}>
        <option value="general">一般</option><option value="urgent">紧急</option><option value="ddl">DDL</option>
      </select><input type="color" aria-label="事项颜色" value={color} onChange={e=>setColor(e.target.value)}/>
    </div></details>}
    <button disabled={!m||!title.trim()}>新增事项</button></form>
     {compact&&<><SettingsEntry date={selected}/><CommandPanel cursor={m?.cursor} activate={r=>{
      if(r.kind==='event'||r.kind==='date'){go(r.date);if(r.kind==='event')management.open('event',r.id)}
      else if(r.id==='new'||r.id==='categories')management.open(r.id==='new'?'event':'categories')
      else if(r.id==='today')go(now)
      else if((r.id==='flow'||r.id==='timeline')&&m){
        const api=window.bridge as import('./workspace-model').WorkspaceAPI
        void api.setDisplay({mode:r.id,cursor:m.cursor}).then(()=>window.compactShell?.act('switch')).catch(e=>msg(String(e)))
      }
    }}/></>}{management.tools}{management.overlay}
    {compact&&<button className="agenda-toggle" aria-expanded={agendaOpen} onClick={toggleAgenda}>{agendaOpen?'▴':'▾'}　{selected} 日程 · {m?.cells[i]?.length??0} 项</button>}
    {agendaOpen&&m&&<Agenda key={selected} date={selected} i={i} rows={m.cells[i]??empty} edit={edit} remove={management.removeRow}/>}
    {compact&&agendaOpen&&<Deadlines edit={management.openRow} title="后续截止" group={info?.regular}/>}</aside></div>
    <footer>{(!compact||view.error||infoError||!m)&&<button onClick={()=>void view.load(view.date||now)}>刷新 / 重连</button>}
    {(!compact||window.bridge.fixtureDate)&&<button disabled={!m||measuring} onClick={()=>void run()}>{measuring?'测量中…':'测量切日与空闲资源'}</button>}
    <output role="status">{view.error||message||infoError||(view.pending?'正在读取…':compact?'':'合成档案')}</output></footer>{report&&<pre>{report}</pre>}</main>
}
declare global {interface Window {calendarHost?:{mode:'compact'|'global';active():Promise<boolean>;onActive(f:(v:boolean)=>void):()=>void}}}
const Chat=lazy(()=>import('./chat'))
const Workspace=lazy(()=>import('./workspace'))
function StandaloneChat(){
  const appearance=useAppearance()
  return <main className="workspace" data-theme={appearance?.theme??'modern'} data-color-mode="light" data-material="solid"><Suspense fallback={null}><Chat/></Suspense></main>
}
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
  if(window.calendarAgent?.standalone)return <StandaloneChat/>
  if(!active)return null
  return host?.mode==='global'?<Suspense fallback={<p>正在打开工作台…</p>}><Workspace/></Suspense>:<App/>
}
createRoot(document.getElementById('root')!).render(<Profiler id="calendar" onRender={(_id,_phase,ms)=>{commits.reactMs+=ms}}><Host/></Profiler>)

