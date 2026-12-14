import {lazy,Profiler,Suspense,useCallback,useEffect,useLayoutEffect,useReducer,useRef,useState,type CSSProperties} from 'react'
import {createRoot} from 'react-dom/client'
import {View,type API,type Row} from './model'
import {applyInitialRootAppearance,settingsClient,useResolvedAppearance} from './settings-client'
import {useCalendarKeys} from './shortcuts'
import {CommandPanel} from './command-panel'
import {SettingsEntry} from './settings-entry'
import './tailwind.css'
import './tokens.css'
import './modern.css'
import './compact.css'
import {Deadlines,IconButton,WindowMenu,useCompactInfo,useWindowLayer} from './compact'
import {
  BoltIcon,
  ChevronDownIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  HabitIcon,
  LayersIcon,
  MinimizeIcon,
  PinIcon,
  PlusIcon,
  SearchIcon,
  SettingsIcon,
  WorkbenchIcon,
} from './icons'

declare global {interface Window {bridge:API}}
import {useManagement} from './management'
import {Day,Agenda} from './calendar-components'
import {iso,today} from './dates'
import {commits} from './metrics'

const empty:Row[]=[]
const PRESET_COLORS=['#6687f2','#52b788','#e6a23c','#eb7c4d','#d9515d','#8b70d6']
const KIND_LABELS:{id:string;label:string}[]=[
  {id:'general',label:'一般'},
  {id:'urgent',label:'紧急'},
  {id:'ddl',label:'DDL'},
]
const WEEKDAY_SHORT=['周日','周一','周二','周三','周四','周五','周六']

function shortCnDate(d:string){
  const m=Number(d.slice(5,7)), day=Number(d.slice(8,10))
  return m && day ? `${m}月${day}日` : d
}
function weekdayCn(d:string){
  const dt=new Date(d+'T12:00:00')
  return Number.isNaN(dt.getTime()) ? '' : WEEKDAY_SHORT[dt.getDay()]
}

let compactDate='',compactMonth=''
function App(){
  const [,refresh]=useReducer(n=>n+1,0)
  const [view]=useState(()=>new View(window.bridge,refresh))
  const [now,setNow]=useState(today),[selected,select]=useState(()=>compactDate||window.bridge.fixtureDate||today())
  const [title,setTitle]=useState(''),[message,msg]=useState('')
  const [kind,setKind]=useState('general'),[color,setColor]=useState('#6687f2')
  const [report,setReport]=useState(''),[measuring,measure]=useState(false)
  const [settingsOpen,setSettingsOpen]=useState(false)
  const firstCommit=useRef(0), alive=useRef(false)
  const cold=useRef<Promise<unknown>|null>(null)
  const quickOptsRef=useRef<HTMLDetailsElement>(null)
  const scrollToPinnedRef=useRef(false)
  const m=view.month
  const management=useManagement(view.pending?undefined:m?.cursor,selected,msg)
  const compact=Boolean(window.compactShell)
  const layer=useWindowLayer()
  const {info,error:infoError}=useCompactInfo(view.ddlVersion,Boolean(m))
  const {prefs,theme,colorMode,compactDensity}=useResolvedAppearance(info?.theme)
  const agendaOpen=!compact||(prefs?.agenda_open??info?.agendaOpen??true)

  useEffect(()=>{
    if(!compact||!agendaOpen||!scrollToPinnedRef.current)return
    scrollToPinnedRef.current=false
    requestAnimationFrame(()=>document.querySelector('.deadlines-pinned')?.scrollIntoView({block:'nearest'}))
  },[compact,agendaOpen])

  useEffect(()=>{
    if(!compact)return
    const onDocClick=(e:MouseEvent)=>{
      if(quickOptsRef.current?.open && e.target instanceof Node && !quickOptsRef.current.contains(e.target)){
        quickOptsRef.current.open=false
      }
    }
    const onDocKey=(e:KeyboardEvent)=>{
      if(e.key==='Escape' && quickOptsRef.current?.open)quickOptsRef.current.open=false
    }
    document.addEventListener('click',onDocClick)
    document.addEventListener('keydown',onDocKey)
    return ()=>{document.removeEventListener('click',onDocClick);document.removeEventListener('keydown',onDocKey)}
  },[compact])

  const quick=(patch:Parameters<typeof settingsClient.quick>[0])=>settingsClient.quick(patch).catch(e=>msg(String(e)))
  function toggleAgenda(){
    void settingsClient.quick({agenda_open:!agendaOpen}).then(()=>window.compactShell?.act(agendaOpen?'collapse-agenda':'expand-agenda')).catch(e=>msg(String(e)))
  }
  const choose=useCallback((date:string)=>{compactDate=date;select(date);setTitle('')},[])
  useEffect(()=>{
    alive.current=true;view.mount();void view.load(compactMonth||window.bridge.fixtureDate||today())
    const observer=new MutationObserver(records=>{commits.mutations+=records.length})
    if(import.meta.env.MODE!=='product' && (!compact || window.bridge.fixtureDate))observer.observe(document.getElementById('root')!,{subtree:true,attributes:true,childList:true,characterData:true})
    let timer:ReturnType<typeof setTimeout>
    function midnight(){setNow(today());const d=new Date();d.setHours(24,0,0,50);timer=setTimeout(midnight,d.getTime()-Date.now())}
    midnight()
    return ()=>{alive.current=false;clearTimeout(timer);observer.disconnect();view.dispose()}
  },[view])
  useLayoutEffect(()=>{if(m&&!firstCommit.current){
    firstCommit.current=performance.now();if(import.meta.env.MODE!=='product' && (!compact || window.bridge.fixtureDate))cold.current=window.bridge.resources().catch(String)
  }},[m])
  const go=(date:string)=>{
    compactMonth=date
    choose(date)
    msg('')
    if(!view.month || view.date.slice(0,7)!==date.slice(0,7))void view.load(date)
  }
  const move=(n:number)=>{const d=new Date((view.date||now).slice(0,7)+'-01T12:00:00');d.setMonth(d.getMonth()+n);go(iso(d))}
  useCalendarKeys(prefs,selected,go,move,()=>{if(!agendaOpen)toggleAgenda();requestAnimationFrame(()=>document.querySelector('.agenda')?.scrollIntoView({block:'nearest'}))},management.runHistory)
  const edit=management.openRow
  async function run(){
    if(import.meta.env.MODE==='product' || !m || measuring)return
    measure(true);setReport('')
    try{
      const {measureCalendar}=await import('./measure')
      const result=await measureCalendar(view,m,choose,alive,firstCommit,cold)
      if(alive.current && result)setReport(result)
    }catch(e){msg(String(e))}finally{if(alive.current)measure(false)}
  }
  const i=m?.dates.indexOf(selected)??-1
  const selectedRows=m?.cells[i]??empty
  const selectedTotal=selectedRows.length
  const selectedDone=i>=0?selectedRows.filter(r=>r.done.includes(i)).length:0
  const selectedRemaining=selectedTotal-selectedDone
  const isSelectedToday=selected===now
  const heroSubtitle=selectedTotal===0
    ? '当天暂无安排'
    : `${isSelectedToday?'今日':'当日'} ${selectedTotal} 项 · ${selectedRemaining} 未完成`
  const pinnedTotal=info?.pinned.total??0
  const pinnedRows=info?.pinned.rows??[]
  const overdueCount=pinnedRows.filter(r=>r.tier==='overdue').length
  const dueSoonCount=pinnedRows.filter(r=>r.tier==='due_soon').length
  const pinnedTruncated=pinnedTotal>pinnedRows.length
  const heroDdlText=pinnedTotal===0
    ? 'DDL 列表'
    : pinnedTruncated
      ? (overdueCount>0?`逾期 ${overdueCount}+ · 共 ${pinnedTotal} 项`:`紧急 DDL ${pinnedTotal} 项`)
      : overdueCount>0 && dueSoonCount>0
        ? `逾期 ${overdueCount} · 24h ${dueSoonCount}`
        : overdueCount>0
          ? `逾期 ${overdueCount} 项`
          : dueSoonCount>0
            ? `24h 内 ${dueSoonCount} 项`
            : `紧急 DDL ${pinnedTotal} 项`
  const kindLabel=KIND_LABELS.find(x=>x.id===kind)?.label??'一般'
  const layerText=layer.pinned?'置顶':layer.autoLower?'桌面层':'普通'
  const showSystemFooter=!compact||Boolean(view.error||message||infoError||!m||window.bridge.fixtureDate)

  const openSettings=useCallback(()=>{
    if(window.calendarSettings?.openWindow){
      void window.calendarSettings.openWindow(selected).catch(e=>msg(String(e)))
      return
    }
    setSettingsOpen(true)
  },[selected])

  const handleCommandActivate=(r:{kind:string;id:string;date:string})=>{
    if(r.kind==='event'||r.kind==='date'){go(r.date);if(r.kind==='event')management.open('event',r.id)}
    else if(r.id==='new'||r.id==='categories')management.open(r.id==='new'?'event':'categories')
    else if(r.id==='today')go(now)
    else if((r.id==='flow'||r.id==='timeline')&&m){
      const api=window.bridge as import('./workspace-model').WorkspaceAPI
      void api.setDisplay({mode:r.id,cursor:m.cursor}).then(()=>window.compactShell?.act('switch')).catch(e=>msg(String(e)))
    }
  }

  const handleHeroDdlClick=()=>{
    if(pinnedTotal===0){
      window.dispatchEvent(new Event('calendar-ddl'))
      return
    }
    if(!agendaOpen){
      scrollToPinnedRef.current=true
      toggleAgenda()
      setTimeout(()=>{scrollToPinnedRef.current=false},1000)
      return
    }
    window.dispatchEvent(new Event('calendar-ddl'))
  }

  return <main ref={management.root} {...management.handlers} data-color-mode={colorMode} data-material="solid" data-density={compact?compactDensity:undefined} className={compact?'compact':''} data-theme={theme} onKeyDown={e=>{
    if(!window.calendarSettings && compact && !(e.target instanceof Element && e.target.closest('dialog,input,textarea,select')) && ['PageUp','PageDown'].includes(e.key)){
      e.preventDefault();move(e.key==='PageUp'?-1:1)
    }
  }}>
    <header>
      <div className={compact?'header-left':'header-title'}>
        {!compact&&<small>桌面月历</small>}
        <h1 className="tabular-nums">{(view.date||now).slice(0,7).replace('-',' 年 ')} 月</h1>
        {compact&&<div className="nav-cluster" role="group" aria-label="月份导航">
          <IconButton className="icon-btn" label="上个月" onClick={()=>move(-1)}><ChevronLeftIcon size={14}/></IconButton>
          <IconButton className="today-btn" label="回到今天" onClick={()=>go(now)}>今</IconButton>
          <IconButton className="icon-btn" label="下个月" onClick={()=>move(1)}><ChevronRightIcon size={14}/></IconButton>
        </div>}
      </div>
      <nav aria-label="月历操作">
        {compact ? <>
          <button
            type="button"
            className="layer-pill"
            data-pinned={layer.pinned?'true':undefined}
            title={layer.pinned?'窗口已置顶，点击取消置顶':'当前'+layerText+'模式，点击置顶'}
            aria-pressed={layer.pinned}
            onClick={()=>void quick({window_mode:layer.pinned?'desktop':'pinned'})}
          >
            {layer.pinned?<PinIcon size={12}/>:<LayersIcon size={12}/>}
            <span>{layerText}</span>
          </button>
          <IconButton className="icon-btn" label="打开 Global 工作台" onClick={()=>window.compactShell?.act('switch')}>
            <WorkbenchIcon size={14}/>
          </IconButton>
          <WindowMenu
            theme={theme}
            layer={layer}
            canEdit={Boolean(m)}
            mode="compact"
            changeTheme={()=>void quick({theme:theme==='modern'?'slate':'modern'})}
            onOpenSettings={openSettings}
            pin={()=>void quick({window_mode:prefs?.window_mode==='pinned'?'desktop':'pinned'})}
            opacity={()=>void quick({opacity:prefs?.opacity===.92?1:.92})}
            onCategories={()=>management.open('categories')}
            onUndo={()=>void management.runHistory('undo')}
            onRedo={()=>void management.runHistory('redo')}
          />
          <IconButton className="icon-btn" label="隐藏到托盘" onClick={()=>window.compactShell?.act('hide')}>
            <MinimizeIcon size={14}/>
          </IconButton>
        </> : <>
          <IconButton label="上个月" onClick={()=>move(-1)}>‹</IconButton>
          <IconButton label="回到今天" onClick={()=>go(now)}>今</IconButton>
          <IconButton label="下个月" onClick={()=>move(1)}>›</IconButton>
          <input type="month" aria-label="跳转月份" value={(view.date||now).slice(0,7)} onChange={e=>e.target.value&&go(e.target.value+'-01')}/>
        </>}
      </nav>
    </header>

    <div className="layout">
      {compact ? <>
        <section className="compact-hero" aria-label="日期概览与截止提醒">
          <div className="hero-main">
            <div className="hero-date-row">
              <strong className="hero-date tabular-nums">{shortCnDate(selected)}</strong>
              <span className="hero-weekday">{weekdayCn(selected)}</span>
              {isSelectedToday
                ? <span className="hero-today-tag">今天</span>
                : <button type="button" className="hero-today-btn" title="跳转到今天" onClick={()=>go(now)}>回到今天</button>}
            </div>
            <span className="hero-summary tabular-nums">{heroSubtitle}</span>
          </div>
          <button
            type="button"
            className="hero-ddl-pill"
            data-urgent={pinnedTotal>0?'true':undefined}
            title={pinnedTotal===0?'打开 DDL 列表':agendaOpen?'打开 DDL 列表':'展开日程并定位紧急 DDL'}
            onClick={handleHeroDdlClick}
          >
            {pinnedTotal>0&&<span className="hero-ddl-dot" aria-hidden="true"/>}
            <span className="hero-ddl-text tabular-nums">{heroDdlText}</span>
            <ChevronRightIcon size={12} className="hero-ddl-arrow"/>
          </button>
        </section>

        <section className="compact-calendar-card" aria-label="月度视图">
          <div className="compact-weekdays" aria-hidden="true">
            {['一','二','三','四','五','六','日'].map((x,idx)=>(
              <span key={x} data-weekend={idx>=5?'true':undefined}>{x}</span>
            ))}
          </div>
          <div className="grid">
            {m?.dates.map((d,idx)=><Day
              key={d}
              date={d}
              state={m.dayStates[idx]}
              dots={m.dots[idx]}
              dayIndex={idx}
              compact={compact}
              showHolidays={prefs?.show_holidays}
              deadline={m.deadlines[idx]}
              rows={m.cells[idx]}
              current={d===now}
              outside={d.slice(0,7)!==view.date.slice(0,7)}
              selected={d===selected}
              onSelect={choose}
            />)}
          </div>
        </section>

        <form className="quick-add" onSubmit={e=>{
          e.preventDefault()
          if(quickOptsRef.current)quickOptsRef.current.open=false
          void management.addQuick(title,{kind,color}).then(ok=>{if(ok)setTitle('')})
        }}>
          <BoltIcon size={15} className="quick-bolt"/>
          <input
            name="quickTitle"
            autoComplete="off"
            aria-label="事项标题"
            placeholder={`快速添加到 ${shortCnDate(selected)}，回车保存`}
            maxLength={200}
            value={title}
            onChange={e=>setTitle(e.target.value)}
          />
          <details ref={quickOptsRef} className="quick-options">
            <summary title="选择事项类型与颜色" aria-label={`事项选项：${kindLabel}`}>
              <i className="color-dot" style={{'--item-color':color} as CSSProperties} aria-hidden="true"/>
              <span>{kindLabel}</span>
              <ChevronDownIcon size={11}/>
            </summary>
            <div className="quick-popover" role="group" aria-label="快捷添加选项">
              <div className="popover-section">
                <span className="popover-label">事项类型</span>
                <div className="segmented-kind" role="group" aria-label="事项类型">
                  {KIND_LABELS.map(item=><button
                    key={item.id}
                    type="button"
                    aria-pressed={kind===item.id}
                    onClick={()=>setKind(item.id)}
                  >{item.label}</button>)}
                </div>
              </div>
              <div className="popover-section">
                <span className="popover-label">标记颜色</span>
                <div className="color-swatches">
                  {PRESET_COLORS.map(hex=><button
                    key={hex}
                    type="button"
                    className="swatch-btn"
                    aria-label={'选择颜色 '+hex}
                    aria-pressed={color.toLowerCase()===hex}
                    style={{'--item-color':hex} as CSSProperties}
                    onClick={()=>setColor(hex)}
                  />)}
                  <label className="swatch-custom" title="自定义颜色">
                    <input type="color" aria-label="事项颜色" value={color} onChange={e=>setColor(e.target.value)}/>
                    <span>+</span>
                  </label>
                </div>
              </div>
            </div>
          </details>
          <button type="submit" className="quick-submit" title="快速添加" aria-label="新增事项" disabled={!m||!title.trim()}><PlusIcon size={14}/></button>
        </form>

        {management.overlay}

        <section className="compact-agenda-card" data-open={agendaOpen?'true':'false'} aria-label="日程与截止列表">
          <div className="agenda-header">
            <button type="button" className="agenda-toggle" aria-expanded={agendaOpen} onClick={toggleAgenda}>
              <ChevronDownIcon size={13} className="agenda-chevron"/>
              <span className="agenda-date tabular-nums">{shortCnDate(selected)} · {weekdayCn(selected)}</span>
              <span className="agenda-count tabular-nums">{selectedRows.length} 项</span>
            </button>
            <div className="agenda-header-actions">
              {management.selectedIds.length>0 && <>
                <button type="button" className="btn-batch" onClick={()=>management.open('batch','new',management.selectedIds)}>
                  批量 ({management.selectedIds.length})
                </button>
                <button type="button" className="btn-quiet" onClick={management.clearSelection}>取消</button>
              </>}
              <button type="button" className="btn-quiet" disabled={!m} title="管理习惯清单" onClick={()=>management.open('routines')}>
                <HabitIcon size={12}/><span>习惯</span>
              </button>
              <button type="button" className="btn-accent-icon" disabled={!m} title="完整新建事项" aria-label="完整新建事项" onClick={()=>management.open('event')}>
                <PlusIcon size={14}/>
              </button>
            </div>
          </div>

          {agendaOpen && <div className="compact-agenda-body">
            <Deadlines variant="pinned" edit={management.openRow} title="紧急 DDL" group={info?.pinned}/>
            {m&&<Agenda
              key={selected}
              date={selected}
              i={i}
              compact={compact}
              rows={selectedRows}
              edit={edit}
              remove={management.removeRow}
              toggle={management.toggleDone}
            />}
            <Deadlines variant="regular" edit={management.openRow} title="后续截止" group={info?.regular}/>
          </div>}
        </section>
      </> : <>
        <section className="grid">
          {['一','二','三','四','五','六','日'].map(x=><label key={x}>周{x}</label>)}
          {m?.dates.map((d,idx)=><Day
            key={d}
            date={d}
            state={m.dayStates[idx]}
            dots={m.dots[idx]}
            dayIndex={idx}
            compact={compact}
            showHolidays={prefs?.show_holidays}
            deadline={m.deadlines[idx]}
            rows={m.cells[idx]}
            current={d===now}
            outside={d.slice(0,7)!==view.date.slice(0,7)}
            selected={d===selected}
            onSelect={choose}
          />)}
        </section>

        <aside>
          <form onSubmit={e=>{
            e.preventDefault()
            void management.addQuick(title).then(ok=>{if(ok)setTitle('')})
          }}>
            <input
              name="quickTitle"
              autoComplete="off"
              aria-label="事项标题"
              placeholder="事项标题"
              maxLength={200}
              value={title}
              onChange={e=>setTitle(e.target.value)}
            />
            <button disabled={!m||!title.trim()}>新增事项</button>
          </form>

          {management.tools}
          {management.overlay}

          {agendaOpen&&m&&<Agenda
            key={selected}
            date={selected}
            i={i}
            compact={compact}
            rows={selectedRows}
            edit={edit}
            remove={management.removeRow}
            toggle={management.toggleDone}
          />}
        </aside>
      </>}
    </div>

    {compact && <div className="compact-dock">
      <CommandPanel
        cursor={m?.cursor}
        activate={handleCommandActivate}
        renderTrigger={openGroup=><>
          <div className="dock-links">
            <button type="button" className="dock-link" onClick={()=>openGroup('week')}>
              <span>未来 7 天</span><ChevronRightIcon size={11}/>
            </button>
            <button type="button" className="dock-link" onClick={()=>openGroup('ddl')}>
              <span>DDL 列表</span><ChevronRightIcon size={11}/>
            </button>
          </div>
          <div className="dock-tools">
            <button type="button" className="dock-search" title="搜索与命令 (Ctrl+K)" aria-label="搜索 / 命令" onClick={()=>openGroup('search')}>
              <SearchIcon size={12}/>
              <span className="dock-search-label">搜索<span className="dock-search-extra"> / 命令</span></span>
              <kbd className="dock-kbd tabular-nums">Ctrl+K</kbd>
            </button>
            <SettingsEntry
              date={selected}
              open={settingsOpen}
              onOpenChange={setSettingsOpen}
              renderTrigger={()=>(
                <button type="button" className="dock-settings" title="设置" aria-label="设置" onClick={openSettings}>
                  <SettingsIcon size={12}/>
                  <span>设置</span>
                </button>
              )}
            />
          </div>
        </>}
      />
    </div>}

    {showSystemFooter && <footer className={compact?'system-footer':''}>
      {(!compact||view.error||infoError||!m)&&<button onClick={()=>void view.load(view.date||now)}>刷新 / 重连</button>}
      {import.meta.env.MODE!=='product'&&(!compact||window.bridge.fixtureDate)&&<button disabled={!m||measuring} onClick={()=>void run()}>{measuring?'测量中…':'测量切日与空闲资源'}</button>}
      <output role="status" aria-live="polite">{view.error||message||infoError||(view.pending?'正在读取…':compact?'':'合成档案')}</output>
      {compact&&message&&!view.error&&!infoError&&<button type="button" className="system-footer-dismiss" aria-label="关闭提示" title="关闭提示" onClick={()=>msg('')}>×</button>}
    </footer>}
    {report&&<pre>{report}</pre>}
  </main>
}

declare global {interface Window {calendarHost?:{mode:'compact'|'global';active():Promise<boolean>;onActive(f:(v:boolean)=>void):()=>void}}}
const Chat=lazy(()=>import('./chat'))
const SettingsWindow=lazy(()=>import('./settings'))
const Workspace=lazy(()=>import('./workspace'))
function StandaloneChat(){
  const {theme,colorMode}=useResolvedAppearance()
  useEffect(()=>{
    document.title='disconnect' in window.bridge?'日历 AI 助理 · 实验档案':'日历 AI 助理 · 桌面月历'
  },[])
  return <main className="workspace" data-theme={theme} data-color-mode={colorMode} data-material="solid"><Suspense fallback={null}><Chat/></Suspense></main>
}
function StandaloneSettings(){
  const {theme,colorMode}=useResolvedAppearance()
  const [date,setDate]=useState(()=>window.calendarSettings?.initialDate||today())
  useEffect(()=>{
    document.title='设置中心 · 桌面月历'
  },[])
  useEffect(()=>window.calendarSettings?.onDate?.(d=>setDate(d)),[])
  const close=useCallback(()=>{window.close()},[])
  return <main className="standalone-settings-host" data-theme={theme} data-color-mode={colorMode} data-material="solid">
    <Suspense fallback={null}><SettingsWindow standalone date={date} close={close}/></Suspense>
  </main>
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
  if(window.calendarSettings?.standalone)return <StandaloneSettings/>
  if(!active)return null
  return host?.mode==='global'?<Suspense fallback={<p>正在打开工作台…</p>}><Workspace/></Suspense>:<App/>
}
applyInitialRootAppearance()
createRoot(document.getElementById('root')!).render(<Profiler id="calendar" onRender={(_id,_phase,ms)=>{commits.reactMs+=ms}}><Host/></Profiler>)
