import {CompletedShelf,useCompleted} from './completed'
import {SelectionSlide} from './selection-slide'
import {useCalendarMotion,useSurfaceTransition} from './content-motion'
import {motionMs} from './motion'
import {lazy,Profiler,Suspense,useCallback,useEffect,useLayoutEffect,useMemo,useReducer,useRef,useState,type CSSProperties} from 'react'
import {createRoot} from 'react-dom/client'
import {View,formatErrorText,type API,type Row} from './model'
import {applyInitialRootAppearance,settingsClient,useMaterial,useResolvedAppearance} from './settings-client'
import {useCalendarKeys} from './shortcuts'
import {CommandPanel} from './command-panel'
import {SettingsEntry} from './settings-entry'
import './tailwind.css'
import './tokens.css'
import './modern.css'
import './compact.css'
import './interaction.css'
import {QuickAddBar} from './quick-add'
import type {QuickCategory} from './quick-add-model'
import {Deadlines,IconButton,WindowMenu,useCompactInfo,useWindowLayer} from './compact'
import {WeatherCapsule} from './weather-capsule'
import {
  AlertTriangleIcon,
  CheckCircleIcon,
  CheckIcon,
  ArrowUpIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  CircleIcon,
  EditIcon,
  MinimizeIcon,
  PinIcon,
  PlusIcon,
  SearchIcon,
  SettingsIcon,
  WorkbenchIcon,
} from './icons'

declare global {interface Window {bridge:API}}
import {useManagement} from './management'
import {timeSession} from './time-session'
import {Day,Agenda} from './calendar-components'
import {iso,today} from './dates'
import {commits} from './metrics'

const empty:Row[]=[]
const emptyCategories:QuickCategory[]=[]
const WEEKDAY_SHORT=['周日','周一','周二','周三','周四','周五','周六']
const AGENDA_TAB_ORDER=['agenda','ddl','habits','done'] as const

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
  const [report,setReport]=useState(''),[measuring,measure]=useState(false)
  const [settingsOpen,setSettingsOpen]=useState(false)
  const [agendaTab,setAgendaTab]=useState<'agenda'|'ddl'|'habits'|'done'>('agenda')
  const firstCommit=useRef(0), alive=useRef(false)
  const cold=useRef<Promise<unknown>|null>(null)
  const m=view.month
  const management=useManagement(view.pending||timeSession(m?.cursor)?.readOnly?undefined:m?.cursor,selected,msg)
  useCalendarMotion(management.root,m?view.date.slice(0,7):'',selected)
  const compact=Boolean(window.compactShell)
  const transition=useSurfaceTransition('calendar',compact&&!!m,view.date.slice(0,7))
  const layer=useWindowLayer()
  const {info,error:infoError}=useCompactInfo(view.ddlVersion,Boolean(m))
  const frosted=useMaterial()==='frosted'
  const {prefs,theme,colorMode,compactDensity}=useResolvedAppearance(info?.theme)
  const agendaOpen=!compact||(prefs?.agenda_open??info?.agendaOpen??true)
  // Retain the content while Main shrinks the viewport; the dock follows its
  // bottom edge. Also settle when the platform cannot deliver a final resize.
  const agendaCard=useRef<HTMLElement>(null)
  const prevAgendaTab=useRef(agendaTab)
  const [holdAgenda,setHoldAgenda]=useState(false)
  useLayoutEffect(()=>{
    const prev=prevAgendaTab.current
    prevAgendaTab.current=agendaTab
    if(prev===agendaTab||!agendaOpen||document.hidden||matchMedia('(prefers-reduced-motion: reduce)').matches)return
    const body=agendaCard.current?.querySelector<HTMLElement>('.compact-agenda-body')
    if(!body?.animate)return
    const style=getComputedStyle(body)
    const duration=motionMs(style.getPropertyValue('--motion-surface'))
    const easing=style.getPropertyValue('--motion-soft').trim()
    const shift=parseFloat(style.getPropertyValue('--motion-shift'))||0
    if(!duration||!easing)return
    const dir=AGENDA_TAB_ORDER.indexOf(agendaTab)>AGENDA_TAB_ORDER.indexOf(prev)?1:-1
    const move=body.animate([
      {translate:`${dir*shift*2}px 0px`},
      {translate:'0px 0px'},
    ],{duration,easing})
    const fade=body.animate([
      {opacity:0.6},
      {opacity:1},
    ],{duration:motionMs(style.getPropertyValue('--dur-normal'))||130,easing:'ease-out'})
    const stop=()=>{
      document.removeEventListener('visibilitychange',stop)
      move.cancel()
      fade.cancel()
    }
    document.addEventListener('visibilitychange',stop)
    move.onfinish=stop
    return stop
  },[agendaTab,agendaOpen])
  useLayoutEffect(()=>{
    if(agendaOpen){setHoldAgenda(true);return}
    const finish=()=>setHoldAgenda(false)
    if(innerHeight<=561||document.hidden||matchMedia('(prefers-reduced-motion: reduce)').matches){finish();return}
    // Capture the actual rail once. The viewport drives the remaining clip,
    // including when the work area limits the expanded height.
    const card=agendaCard.current
    const header=card?.querySelector<HTMLElement>('.agenda-header')
    if(card&&header){
      const rail=header.offsetHeight+card.offsetHeight-card.clientHeight
      card.style.setProperty('--fold-rail',rail+'px')
      card.style.setProperty('--fold-ratio',String(Math.max(0,card.offsetHeight-rail)/(innerHeight-561)))
    }
    const resized=()=>{if(innerHeight<=561)finish()}
    const timer=setTimeout(finish,420)
    window.addEventListener('resize',resized)
    return ()=>{
      clearTimeout(timer)
      window.removeEventListener('resize',resized)
      card?.style.removeProperty('--fold-rail')
      card?.style.removeProperty('--fold-ratio')
    }
  },[agendaOpen])
  const showAgenda=agendaOpen||holdAgenda

  const quick=(patch:Parameters<typeof settingsClient.quick>[0])=>settingsClient.quick(patch).catch(e=>msg(formatErrorText(e)))
  function chooseAgendaTab(tab:typeof agendaTab){
    setAgendaTab(tab)
    if(!agendaOpen)toggleAgenda()
  }
  function toggleAgenda(){
    void settingsClient.quick({agenda_open:!agendaOpen}).catch(e=>msg(formatErrorText(e)))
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
  const go=(date:string)=>transition({month:date.slice(0,7)},()=>{
    compactMonth=date
    choose(date)
    msg('')
    if(!view.month || view.date.slice(0,7)!==date.slice(0,7))void view.load(date)
  })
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
    }catch(e){msg(formatErrorText(e))}finally{if(alive.current)measure(false)}
  }
  const i=m?.dates.indexOf(selected)??-1
  const selectedRows=m?.cells[i]??empty
  const eventRows=useMemo(()=>selectedRows.filter(r=>r.kind!=='habit'),[selectedRows])
  const habitRows=useMemo(()=>selectedRows.filter(r=>r.kind==='habit'),[selectedRows])
  const shelf=useCompleted(eventRows,i,[selected,agendaOpen,agendaTab,m?.cursor.epoch,m?.cursor.session].join('/'),management.toggleDone)
  const eventTotal=eventRows.length
  const eventDone=shelf.done.length
  const eventRemaining=eventTotal-eventDone
  const habitDoneCount=i>=0?habitRows.filter(r=>r.done.includes(i)).length:0
  const isSelectedToday=selected===now
  const dayWord=isSelectedToday?'今日':'当日'
  const heroSubtitle=eventTotal>0
    ? (eventRemaining===0
        ? `${dayWord} ${eventTotal} 项已全部完成`
        : eventDone>0
          ? `${dayWord} ${eventRemaining} 项待办 · ${eventDone} 项已完成`
          : `${dayWord} ${eventRemaining} 项待办`)
    : habitRows.length>0
      ? `${dayWord}暂无日程 · 习惯 ${habitDoneCount}/${habitRows.length}`
      : '当天暂无安排'
  const pinnedTotal=info?.pinned.total??0
  const regularDdlTotal=info?.regular.total??0
  const upcomingDdlTotal=pinnedTotal+regularDdlTotal
  const pinnedRows=info?.pinned.rows??[]
  const overdueCount=pinnedRows.filter(r=>r.tier==='overdue').length
  const dueSoonCount=pinnedRows.filter(r=>r.tier==='due_soon').length
  const pinnedTruncated=pinnedTotal>pinnedRows.length
  const heroDdlText=pinnedTotal===0
    ? (regularDdlTotal>0?`临近 ${regularDdlTotal} 项`:'DDL 列表')
    : pinnedTruncated
      ? (overdueCount>0?`逾期 ${overdueCount}+ · 共 ${pinnedTotal} 项`:`紧急 DDL ${pinnedTotal} 项`)
      : overdueCount>0 && dueSoonCount>0
        ? `逾期 ${overdueCount} · 24h ${dueSoonCount}`
        : overdueCount>0
          ? `逾期 ${overdueCount} 项`
          : dueSoonCount>0
            ? `24h 内 ${dueSoonCount} 项`
            : `紧急 DDL ${pinnedTotal} 项`
  const layerText=layer.pinned?'置顶':layer.edgeMode?'边缘面板':layer.autoLower?'桌面层':'普通'
  const compactHeaderTitle=`${(view.date||now).slice(0,4)}年 ${(view.date||now).slice(5,7)}月`
  const maxHabitPills=compactDensity==='compact'?2:3
  const showSystemFooter=!compact||Boolean(view.error||message||infoError||!m||window.bridge.fixtureDate)
  const footerAlert=Boolean(view.error||infoError)

  const openSettings=useCallback(()=>{
    if(window.calendarSettings?.openWindow){
      void window.calendarSettings.openWindow(selected).catch(e=>msg(formatErrorText(e)))
      return
    }
    setSettingsOpen(true)
  },[selected])

  const handleCommandActivate=(r:{kind:string;id:string;date:string})=>{
    if(r.kind==='event'||r.kind==='date'){go(r.date);if(r.kind==='event')management.open('event',r.id)}
    else if(r.id==='new'||r.id==='categories')management.open(r.id==='new'?'event':'categories')
    else if(r.id==='today')go(now)
    else if((r.id==='week'||r.id==='flow'||r.id==='timeline')&&m){
      const api=window.bridge as import('./workspace-model').WorkspaceAPI
      void api.setDisplay({mode:r.id,cursor:m.cursor}).then(()=>window.compactShell?.act('switch')).catch(e=>msg(formatErrorText(e)))
    }
  }

  const handleHeroDdlClick=()=>{
    if(upcomingDdlTotal===0){
      window.dispatchEvent(new Event('calendar-ddl'))
      return
    }
    if(!agendaOpen){
      setAgendaTab('ddl')
      toggleAgenda()
      return
    }
    if(agendaTab!=='ddl'){
      setAgendaTab('ddl')
      return
    }
    window.dispatchEvent(new Event('calendar-ddl'))
  }

  return <main ref={management.root} {...management.handlers} data-color-mode={colorMode} data-material={frosted?'frosted':'solid'} data-density={compact?compactDensity:undefined} className={compact?'compact':''} data-theme={theme} onKeyDown={e=>{
    if(!window.calendarSettings && compact && !(e.target instanceof Element && e.target.closest('dialog,input,textarea,select')) && ['PageUp','PageDown'].includes(e.key)){
      e.preventDefault();move(e.key==='PageUp'?-1:1)
    }
  }}>
    <header>
      <div className={compact?'header-left':'header-title'}>
        {!compact&&<small>桌面月历</small>}
        <h1 key={compactHeaderTitle} className="tabular-nums">{compact?compactHeaderTitle:(view.date||now).slice(0,7).replace('-',' 年 ')+' 月'}</h1>
        {compact&&<div className="nav-cluster" role="group" aria-label="月份导航">
          <IconButton className="icon-btn" label="上个月" onClick={()=>move(-1)}><ChevronLeftIcon size={14}/></IconButton>
          <IconButton className="today-btn" label="回到今天" onClick={()=>go(now)}>今</IconButton>
          <IconButton className="icon-btn" label="下个月" onClick={()=>move(1)}><ChevronRightIcon size={14}/></IconButton>
        </div>}
        {compact&&<WeatherCapsule variant="compact"/>}
      </div>
      <nav aria-label="月历操作">
        {compact ? <>
          <IconButton
            className="icon-btn pin-btn"
            label={layer.pinned?`窗口已置顶 · 点击恢复${layer.edgeMode?'边缘面板':layer.autoLower?'桌面层':'普通窗口'}`:`当前${layerText}模式 · 点击置顶`}
            pressed={layer.pinned}
            onClick={()=>void quick({window_mode:layer.pinned?'desktop':'pinned'})}
          >
            <PinIcon size={14}/>
          </IconButton>
          <WindowMenu
            theme={theme}
            layer={layer}
            canEdit={Boolean(m)}
            mode="compact"
            changeTheme={()=>void quick({theme:theme==='modern'?'slate':'modern'})}
            onOpenSettings={openSettings}
            pin={()=>void quick({window_mode:prefs?.window_mode==='pinned'?'desktop':'pinned'})}
            opacityLocked={frosted}
            opacity={()=>void quick({opacity:prefs?.opacity===.92?1:.92})}
            onCategories={()=>management.open('categories')}
            onUndo={()=>void management.runHistory('undo')}
            onRedo={()=>void management.runHistory('redo')}
          />
          <IconButton className="icon-btn" label="打开 Global 工作台" onClick={()=>window.compactShell?.act('switch')}>
            <WorkbenchIcon size={14}/>
          </IconButton>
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
              {!isSelectedToday && (
                <button type="button" className="hero-today-btn" title="跳转到今天" onClick={()=>go(now)}>回到今天</button>
              )}
            </div>
            <span className="hero-summary tabular-nums">{heroSubtitle}</span>
          </div>
          <button
            type="button"
            className="hero-ddl-pill"
            data-urgent={pinnedTotal>0?'true':undefined}
            title={upcomingDdlTotal===0?'打开 DDL 列表':agendaOpen&&agendaTab==='ddl'?'打开完整 DDL 列表':'查看临近 DDL'}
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

        <QuickAddBar
          variant="compact"
          density={compactDensity}
          date={selected}
          title={title}
          onTitleChange={setTitle}
          categories={info?.categories??emptyCategories}
          disabled={!m}
          onSubmit={management.addQuick}
          onManageCategories={()=>management.open('categories')}
        />

        {management.overlay}

        <section ref={agendaCard} className="compact-agenda-card" data-folding={!agendaOpen&&holdAgenda} data-open={showAgenda?'true':'false'} data-tab={agendaTab} aria-label="日程与截止列表">
          <div className="agenda-header">
            <div className="agenda-header-main">
              <button
                type="button"
                className="agenda-toggle"
                aria-expanded={agendaOpen}
                aria-label={agendaOpen?'收起日程卡片':'展开日程卡片'}
                title={agendaOpen?'收起日程卡片':'展开日程卡片'}
                onClick={toggleAgenda}
              >
                <ArrowUpIcon size={14} className="agenda-arrow"/>
              </button>
              <div className="agenda-tabs" role="tablist" aria-label="日程视图切换">
                <button
                  type="button"
                  role="tab"
                  className="agenda-tab"
                  aria-selected={agendaTab==='agenda'}
                  onClick={()=>chooseAgendaTab('agenda')}
                >
                  <span className="tabular-nums">{dayWord}日程 {eventRemaining}</span>
                </button>
                <button
                  type="button"
                  role="tab"
                  className="agenda-tab"
                  aria-selected={agendaTab==='ddl'}
                  data-urgent={pinnedTotal>0?'true':undefined}
                  onClick={()=>chooseAgendaTab('ddl')}
                >
                  <span className="tabular-nums">临近 DDL {upcomingDdlTotal}</span>
                </button>
                <button
                  type="button"
                  role="tab"
                  className="agenda-tab"
                  aria-selected={agendaTab==='habits'}
                  onClick={()=>chooseAgendaTab('habits')}
                >
                  <span className="tabular-nums">习惯 {habitDoneCount}/{habitRows.length}</span>
                </button>
                <button type="button" role="tab" className="agenda-tab completed-tab" data-done-target=""
                  aria-selected={agendaTab==='done'} aria-label={'已完成 '+eventDone} title="查看已完成日程"
                  onClick={()=>chooseAgendaTab('done')}>
                  <CheckCircleIcon size={13}/><span className="tabular-nums">{eventDone}</span>
                </button>
                <SelectionSlide value={agendaTab}/>
              </div>
            </div>
            <div className="agenda-header-actions">
              {management.selectedIds.length>0 ? <>
                <button type="button" className="btn-batch" onClick={()=>management.open('batch','new',management.selectedIds)}>
                  批量 ({management.selectedIds.length})
                </button>
                <button type="button" className="btn-quiet" onClick={management.clearSelection}>取消</button>
              </> : (
                <button type="button" className="agenda-full-add" title="完整新增" aria-label="完整新增" disabled={!m} onClick={()=>management.open('event')}>
                  <PlusIcon size={12}/><span>完整新增</span>
                </button>
              )}
            </div>
          </div>

          {showAgenda && agendaTab==='done' && <div className="compact-agenda-body">
            <CompletedShelf key={selected} compact rows={shelf.done} index={i} toggle={management.toggleDone} edit={edit}/>
          </div>}
          {showAgenda && agendaTab==='agenda' && <>
            <div className="compact-agenda-body">
              <Deadlines variant="inline" edit={management.openRow} title="紧急 DDL" group={info?.pinned} now={now} onMore={()=>setAgendaTab('ddl')}/>
              {m&&<Agenda
                key={selected}
                date={selected}
                i={i}
                compact={compact}
                timeRight
                rows={shelf.active} reserved={shelf.reserved} reservedHeight={shelf.reservedHeight} completedCount={shelf.done.length}
                edit={edit}
                remove={management.removeRow}
                toggle={shelf.check}
              />}
            </div>
            <div className="compact-habits-bar" role="group" aria-label="每日习惯快速打卡">
              <button type="button" className="habits-bar-label" title="查看全部每日习惯" onClick={()=>setAgendaTab('habits')}>
                每日习惯
              </button>
              <div className="habits-bar-pills">
                {habitRows.length===0 ? (
                  <button type="button" className="habit-chip-empty" disabled={!m} onClick={()=>management.open('routines')}>
                    <PlusIcon size={11}/><span>添加习惯</span>
                  </button>
                ) : <>
                  {habitRows.slice(0,maxHabitPills).map(r=>{
                    const done=i>=0&&r.done.includes(i)
                    return <button
                      key={r.id}
                      type="button"
                      role="checkbox"
                      aria-checked={done}
                      className="habit-chip"
                      data-done={done?'true':undefined}
                      title={(done?'取消打卡：':'打卡：')+r.title}
                      onClick={()=>void management.toggleDone(r,i)}
                    >
                      {done?<CheckCircleIcon size={12} className="habit-chip-icon"/>:<CircleIcon size={12} className="habit-chip-icon"/>}
                      <span className="habit-chip-title">{r.title}</span>
                    </button>
                  })}
                  {habitRows.length>maxHabitPills && (
                    <button type="button" className="habit-chip-more tabular-nums" title={`查看全部 ${habitRows.length} 个习惯`} onClick={()=>setAgendaTab('habits')}>
                      +{habitRows.length-maxHabitPills}
                    </button>
                  )}
                </>}
              </div>
            </div>
          </>}

          {showAgenda && agendaTab==='ddl' && <>
            <div className="compact-agenda-body">
              {upcomingDdlTotal===0 ? (
                <div className="agenda-empty">
                  <p>近期暂无临近截止事项</p>
                  <small>可通过上方快录栏切换 ◆ DDL 快速创建</small>
                </div>
              ) : <>
                <Deadlines variant="pinned" edit={management.openRow} title="紧急 DDL" group={info?.pinned} now={now}/>
                <Deadlines variant="expanded" edit={management.openRow} title="后续截止" group={info?.regular} now={now}/>
              </>}
            </div>
            <div className="compact-tab-foot">
              <span className="tab-foot-meta tabular-nums">紧急 {pinnedTotal} · 后续 {regularDdlTotal}</span>
              <button type="button" className="tab-foot-link" onClick={()=>window.dispatchEvent(new Event('calendar-ddl'))}>
                查看全部 DDL ›
              </button>
            </div>
          </>}

          {showAgenda && agendaTab==='habits' && <>
            <div className="compact-agenda-body">
              {habitRows.length===0 ? (
                <div className="agenda-empty">
                  <p>当天暂无每日习惯</p>
                  <small>点击右下角「管理习惯」添加每日例行事项</small>
                </div>
              ) : (
                <div className="compact-habits-list" role="list" aria-label={selected+' 每日习惯'}>
                  {habitRows.map(r=>{
                    const done=i>=0&&r.done.includes(i)
                    return <div
                      key={r.id}
                      role="listitem"
                      className="compact-habit-row"
                      data-record={r.id}
                      data-entity="routine"
                      data-done={done?'true':undefined}
                      style={{'--item-color':r.color} as CSSProperties}
                    >
                      <button
                        type="button"
                        role="checkbox"
                        aria-checked={done}
                        className="agenda-check"
                        aria-label={(done?'取消打卡 ':'打卡 ')+r.title}
                        onClick={()=>void management.toggleDone(r,i)}
                      >
                        {done&&<CheckIcon size={10}/>}
                      </button>
                      <button type="button" className="compact-habit-main" onClick={()=>void management.toggleDone(r,i)}>
                        <span className="compact-habit-title" title={r.title}>{r.title}</span>
                        {r.progress?.[i]&&<small className="compact-habit-sub tabular-nums">{r.progress[i]}</small>}
                      </button>
                      <button type="button" className="icon-act" title="编辑习惯" aria-label={'编辑 '+r.title} onClick={()=>management.openRow(r)}>
                        <EditIcon size={12}/>
                      </button>
                    </div>
                  })}
                </div>
              )}
            </div>
            <div className="compact-tab-foot">
              <span className="tab-foot-meta tabular-nums">已完成 {habitDoneCount} / {habitRows.length}</span>
              <button type="button" className="tab-foot-link" disabled={!m} onClick={()=>management.open('routines')}>
                管理习惯 ›
              </button>
            </div>
          </>}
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

    {showSystemFooter && <footer className={compact?'system-footer':''} data-alert={footerAlert?'true':undefined}>
      {(!compact||view.error||infoError||!m)&&<button onClick={()=>void view.load(view.date||now)}>刷新 / 重连</button>}
      {import.meta.env.MODE!=='product'&&(!compact||window.bridge.fixtureDate)&&<button disabled={!m||measuring} onClick={()=>void run()}>{measuring?'测量中…':'测量切日与空闲资源'}</button>}
      {compact&&footerAlert&&<AlertTriangleIcon size={13} className="system-footer-icon" aria-hidden="true"/>}
      <output role={footerAlert?'alert':'status'} aria-live={footerAlert?'assertive':'polite'}>{view.error||message||infoError||(view.pending?'正在读取…':compact?'':'合成档案')}</output>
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
  const frosted=useMaterial()==='frosted'
  const {theme,colorMode}=useResolvedAppearance()
  useEffect(()=>{
    document.title='日历 AI 助理 · 桌面月历'
  },[])
  return <main className="workspace standalone-chat-host" data-theme={theme} data-color-mode={colorMode} data-material={frosted?'frosted':'solid'}><Suspense fallback={null}><Chat/></Suspense></main>
}
function StandaloneSettings(){
  const frosted=useMaterial()==='frosted'
  const {theme,colorMode}=useResolvedAppearance()
  const [date,setDate]=useState(()=>window.calendarSettings?.initialDate||today())
  useEffect(()=>{
    document.title='设置中心 · 桌面月历'
  },[])
  useEffect(()=>window.calendarSettings?.onDate?.(d=>setDate(d)),[])
  const close=useCallback(()=>{window.close()},[])
  return <main className="standalone-settings-host" data-theme={theme} data-color-mode={colorMode} data-material={frosted?'frosted':'solid'}>
    <Suspense fallback={null}><SettingsWindow standalone date={date} close={close}/></Suspense>
  </main>
}
const MotionLab=import.meta.env.MODE==='production'?lazy(()=>import('./motion-lab')):null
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
  return <>
    {host?.mode==='global'?<Suspense fallback={<p>正在打开工作台…</p>}><Workspace/></Suspense>:<App/>}
    {MotionLab&&host&&!window.bridge.fixtureDate&&<Suspense fallback={null}><MotionLab/></Suspense>}
  </>
}
applyInitialRootAppearance()
createRoot(document.getElementById('root')!).render(<Profiler id="calendar" onRender={(_id,_phase,ms)=>{commits.reactMs+=ms}}><Host/></Profiler>)
