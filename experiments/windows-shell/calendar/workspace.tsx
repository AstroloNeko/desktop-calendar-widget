import {CompletedShelf,useCompleted} from './completed'
import {SelectionSlide} from './selection-slide'
import {useCalendarMotion,useSurfaceTransition} from './content-motion'
import {lazy,Suspense,useCallback,useEffect,useMemo,useReducer,useRef,useState,type CSSProperties,type PointerEvent as ReactPointerEvent} from 'react'
import {useManagement} from './management'
import {Agenda} from './calendar-components'
import {slotStyle} from './slot-palette'
import {iso,today} from './dates'
import {View,equal,formatErrorText,sameEra,type Cursor,type Row} from './model'
import {Flow,Timeline} from './schedule'
import {TimeGrid} from './time-grid'
import {timeSession} from './time-session'
import {shift} from './time-grid-model'
import {categoryFilter,globalViews,globalView,flowLabels,type Item,type ViewMode,type Schedule,type Settings,type WorkspaceAPI} from './workspace-model'
import {useCalendarKeys} from './shortcuts'
import {CommandPanel} from './command-panel'
import {SettingsEntry} from './settings-entry'
import {WindowMenu,useWindowLayer} from './compact'
import {settingsClient,useMaterial,useResolvedAppearance} from './settings-client'
import {
  AlertTriangleIcon,
  CalendarGridIcon,
  CheckIcon,
  ChevronDownIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  CompactWindowIcon,
  EditIcon,
  FilterIcon,
  FlowLayoutIcon,
  HabitIcon,
  MaximizeIcon,
  MinimizeIcon,
  PinIcon,
  PlusIcon,
  RestoreIcon,
  SearchIcon,
  SidebarLeftIcon,
  SidebarRightIcon,
  TagIcon,
  TimelineBarsIcon,
} from './icons'
import './workspace.css'
import {QuickAddBar} from './quick-add'
import {MemoNoteIcon} from './icons'
import {getSharedMemoController} from './memo-client'
import {QuickMemoPanel} from './memo-panel'
import {WeatherCapsule} from './weather-capsule'

const names:Record<ViewMode,string>={week:'日 / 周',flow:'月度排期',timeline:'时间轴'}
const WEEKDAY_SHORT=['周日','周一','周二','周三','周四','周五','周六']
const empty:Row[]=[]
const api=window.bridge as WorkspaceAPI
const clampSidebarWidth=(n:number)=>Math.max(200,Math.min(540,Math.round(n)))

function shortCnDate(d:string){
  const m=Number(d.slice(5,7)), day=Number(d.slice(8,10))
  return m && day ? `${m}月${day}日` : d
}
function weekdayCn(d:string){
  const dt=new Date(d+'T12:00:00')
  return Number.isNaN(dt.getTime()) ? '' : WEEKDAY_SHORT[dt.getDay()]
}

const Chat=lazy(()=>import('./chat'))
export default function Workspace(){
  const [chat,setChat]=useState(()=>sessionStorage.getItem('global.sidebarTab')==='chat')
  const showChat=(value:boolean)=>{setChat(value);sessionStorage.setItem('global.sidebarTab',value?'chat':'day')}
  const [,refresh]=useReducer(n=>n+1,0)
  const [view]=useState(()=>new View(api,refresh))
  const [date,setDate]=useState(()=>sessionStorage.getItem('global.date')||api.fixtureDate||today())
  const [month,setMonth]=useState(()=>sessionStorage.getItem('global.month')||date.slice(0,7))
  const [settings,configure]=useState<Settings|null>(null)
  const [mode,setMode]=useState<ViewMode>('timeline')
  const [single,setSingle]=useState(false)
  const timeMode=mode==='week'
  const [page,setPage]=useState(0),[filters,filter]=useState<(string|null)[]|null>(null)
  const [focus,locate]=useState('')
  const [response,setResponse]=useState<{key:string;mode:ViewMode;month:string;session:string;data:Schedule;tick:number}|null>(null)
  const [selected,select]=useState(''),[input,setInput]=useState('')
  const [inspection,setInspection]=useState<{day:string;id:string;hint:string;cursor:Cursor;readOnly:boolean}>()
  const [width,setWidth]=useState(280),[opened,open]=useState(true)
  const [catOpen,setCatOpen]=useState(true)
  const [settingsOpen,setSettingsOpen]=useState(false)
  const [memoDropOpen,setMemoDropOpen]=useState(false)
  const memoController=useMemo(()=>typeof window!=='undefined'&&window.calendarMemos?getSharedMemoController():null,[])
  const [message,msg]=useState(''),[retry,again]=useReducer(n=>n+1,0)
  const layer=useWindowLayer()
  const [pinned,pin]=useState(false)
  const [currentDay,setCurrentDay]=useState(today)
  const layout=useRef<HTMLDivElement>(null), drag=useRef<AbortController|null>(null)
  const catDropRef=useRef<HTMLDetailsElement>(null)
  const memoDropRef=useRef<HTMLDivElement>(null)
  const monthInputRef=useRef<HTMLInputElement>(null)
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
  const chosenModeSession=useRef('')
  if(m)lastSession.current=m.cursor.session+'/'+m.cursor.epoch
  const session=lastSession.current
  useEffect(()=>{
    if(!session)return
    let active=true
    api.workspaceState().then(s=>{if(active){
      configure(s)
      // Invalidation can read the previous mode before setDisplay completes.
      if(chosenModeSession.current!==session)setMode(globalView(s.mode))
      setWidth(clampSidebarWidth(s.width));open(s.opened)
    }}).catch(e=>{if(active)msg(formatErrorText(e))})
    return ()=>{active=false}
  },[session,retry,view.settingsVersion])
  useEffect(()=>{pin(layer.pinned)},[layer])
  useEffect(()=>{
    const closeOutside=(e:MouseEvent)=>{
      if(catDropRef.current?.open&&e.target instanceof Node&&!catDropRef.current.contains(e.target))catDropRef.current.open=false
      if(memoDropOpen&&e.target instanceof Node&&memoDropRef.current&&!memoDropRef.current.contains(e.target)){
        void memoController?.flushNow()
        setMemoDropOpen(false)
      }
    }
    const closeEsc=(e:KeyboardEvent)=>{
      if(e.key==='Escape'&&catDropRef.current?.open)catDropRef.current.open=false
      if(e.key==='Escape'&&memoDropOpen){
        void memoController?.flushNow()
        setMemoDropOpen(false)
      }
    }
    document.addEventListener('click',closeOutside)
    document.addEventListener('keydown',closeEsc)
    return ()=>{document.removeEventListener('click',closeOutside);document.removeEventListener('keydown',closeEsc)}
  },[memoDropOpen,memoController])
  useEffect(()=>{
    if(!memoController||!window.calendarHost)return
    return window.calendarHost.onActive(active=>{
      if(!active)void memoController.flushNow()
      else void memoController.activate()
    })
  },[memoController])
  const categoryKey=JSON.stringify(filters)
  const visible=useMemo(()=>categoryFilter(filters,focus),[filters,focus])
  const tick=view.domainTick
  const connected=Boolean(m)
  const queryKey=JSON.stringify([session,month,mode,categoryKey,page,focus])
  const schedule=connected && response?.key===queryKey?response.data:null
  const owner=timeSession(m?.cursor)
  const canEdit=!owner?.readOnly&&!view.pending&&(timeMode||(Boolean(schedule)&&response?.tick===tick))
  const management=useManagement(canEdit?m?.cursor:undefined,date,msg,JSON.stringify([month,mode,page,filters]))
  const scheduleRefreshing=!timeMode&&Boolean(session)&&!schedule&&Boolean(response&&response.session===session&&response.mode===mode&&!view.error&&!message)
  const viewSchedule=schedule??(scheduleRefreshing?response!.data:null)
  const viewMonth=schedule?month:(scheduleRefreshing?response!.month:month)
  const viewDate=schedule?date:(scheduleRefreshing&&response!.data.days.includes(date)?date:'')
  const viewSelected=schedule?selected:''
  const displayed=m&&view.date.slice(0,7)===month&&(timeMode||schedule)
  useCalendarMotion(management.root,displayed?month:'',date,mode,page)
  const transition=useSurfaceTransition(mode,!!displayed,month)
  useEffect(()=>{
    let active=true
    if(!connected||view.pending||view.date.slice(0,7)!==month||!settings||mode==='week'){
      if(mode==='week')setResponse(old=>old?null:old)
      return
    }
    api.workspace({date:month+'-01',mode,filter:categoryKey,page:String(page),...(focus?{focus}:{})}).then(data=>{
      if(!active || !view.month || view.domainTick!==tick)return
      const current=view.month.cursor
      if(equal(data.cursor,current) || (sameEra(data.cursor,current) && data.cursor.seq<current.seq)){
        setResponse(previous=>{
          if(data.weeks && previous?.key===queryKey && sameEra(data.cursor,previous.data.cursor)){
            const old=previous.data.weeks
            data.weeks=data.weeks.map((week,i)=>old?.[i]?.version===week.version?old[i]:week)
          }
          return {key:queryKey,mode,month,session,data,tick}
        })
      }else void view.load(month+'-01')
    }).catch(e=>{if(active){setResponse(null);msg(formatErrorText(e))}})
    return ()=>{active=false}
  },[connected,view,view.pending,view.date,settings,mode,categoryKey,page,month,session,tick,queryKey,focus])
  const choose=useCallback((day:string)=>{
    setDate(day);sessionStorage.setItem('global.date',day);select('');setInspection(undefined);setInput('');msg('')
  },[])
  const pick=useCallback((item:Item,day:string)=>{choose(day);select(item.id);open(true)},[choose])
  const inspectRow=useCallback((r:Row)=>select(r.id),[])
  const switchSide=(value:boolean)=>{
    if(value!==chat)transition(value?'to-chat':'to-day',()=>showChat(value))
  }
  const navigate=(day:string)=>transition({month:day.slice(0,7)},()=>{
    choose(day);locate('');setMonth(day.slice(0,7));sessionStorage.setItem('global.month',day.slice(0,7));setPage(0);msg('')
  })
  const move=(n:number)=>{
    if(timeMode){navigate(shift(date,n*(single?1:7)));return}
    const d=new Date(month+'-01T12:00:00');d.setMonth(d.getMonth()+n);navigate(iso(d))
  }
  const unit=timeMode?(single?'日':'周'):'月'
  useEffect(()=>window.calendarSettings?.onNotification?.(action=>{
    if(action.kind==='event'){
      navigate(action.date);select(action.id);locate(action.id);open(true);showChat(false)
    }
  }),[])
  const changeMode=(next:ViewMode)=>{
    if(mode===next||!m)return
    chosenModeSession.current=session
    transition(next,()=>{setMode(next);setPage(0);select('');setInspection(undefined);msg('')})
    if(next!=='week'||owner)void api.setDisplay({mode:next,cursor:m.cursor}).catch(e=>msg(formatErrorText(e)))
  }
  const saveSidebar=(size:number,show:boolean)=>{
    if(m)void api.setSidebar({width:String(size),open:show?'yes':'no',cursor:m.cursor}).catch(e=>msg(formatErrorText(e)))
  }
  const clamp=clampSidebarWidth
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
  const allCatIds=useMemo(()=>[...(settings?.categories??[]).map(x=>x.id),null],[settings?.categories])
  useEffect(()=>{
    if(!settings?.categories)return
    const live=new Set(allCatIds)
    filter(old=>{
      if(old===null)return null
      const kept=old.filter(id=>live.has(id))
      if(kept.length===old.length)return old
      const allSelected=kept.length===allCatIds.length&&allCatIds.every(x=>kept.includes(x))
      return allSelected?null:kept
    })
  },[settings?.categories,allCatIds])
  const isCatChecked=(id:string|null)=>filters===null||filters.includes(id)
  const toggleCat=(id:string|null)=>{
    const current=filters??allCatIds
    const next=current.includes(id)?current.filter(x=>x!==id):[...current,id]
    const allSelected=next.length===allCatIds.length&&allCatIds.every(x=>next.includes(x))
    filter(allSelected?null:next)
    setPage(0)
  }
  const activeCatCount=filters===null?allCatIds.length:filters.length
  const i=m?.dates.indexOf(date)??-1,rows=visible(m?.cells[i]??empty)
  const shelf=useCompleted(rows,i,[date,mode,opened,chat,m?.cursor.epoch,m?.cursor.session].join('/'),management.toggleDone)
  const item=schedule?.rows?.find(r=>r.id===selected) ||
    schedule?.weeks?.flatMap(w=>w.blocks).find(b=>b.item.id===selected)?.item
  const dayItem=rows.find(r=>r.id===selected)
  const inspected=timeMode&&m&&inspection&&inspection.id===selected&&inspection.day===date&&
    equal(inspection.cursor,m.cursor)?inspection:undefined
  const category=dayItem&&'category' in dayItem?settings?.categories.find(c=>c.id===dayItem.category):undefined
  const startEdit=management.openRow
  const openSettings=useCallback(()=>{
    if(window.calendarSettings?.openWindow){
      void window.calendarSettings.openWindow(date).catch(e=>msg(formatErrorText(e)))
      return
    }
    setSettingsOpen(true)
  },[date])
  const frosted=useMaterial()==='frosted'
  const {prefs,theme,colorMode}=useResolvedAppearance(settings?.theme)
  const flow=useMemo(()=>mode==='flow'&&viewSchedule&&(m||scheduleRefreshing)
    ? {...viewSchedule,dayLabels:m?flowLabels(viewSchedule.dayLabels,m,prefs?.show_holidays??true):viewSchedule.dayLabels}
    : null,[mode,viewSchedule,m,scheduleRefreshing,prefs?.show_holidays])
  useEffect(()=>{if(prefs)pin(Boolean(prefs.global_pinned))},[prefs?.global_pinned])
  useCalendarKeys(prefs,date,navigate,move,()=>management.open('event'),management.runHistory)
  useEffect(()=>{
    if(!('disconnect' in window.bridge))document.title='桌面月历 · 全局工作台'
  },[])

  const [yearPart,monthPart]=month.split('-')
  const monthHeading=`${yearPart}年 ${Number(monthPart)}月`
  const categories=settings?.categories??[]

  const renderCategoryItems=(closeOnManage?:boolean)=><>
    <div className="cat-quick">
      <button type="button" className="cat-quick-btn" aria-pressed={filters===null} onClick={()=>{filter(null);setPage(0)}}>全部</button>
      <button type="button" className="cat-quick-btn" aria-pressed={filters!==null&&filters.length===0} onClick={()=>{filter([]);setPage(0)}}>全不选</button>
    </div>
    <div className="cat-list" role="group" aria-label="分类筛选列表">
      {categories.map(c=>{
        const checked=isCatChecked(c.id)
        return <button
          type="button"
          key={c.id}
          className="cat-row"
          aria-pressed={checked}
          onClick={()=>toggleCat(c.id)}
        >
          <span className="cat-dot" style={{'--cat-color':c.color} as CSSProperties} aria-hidden="true"/>
          <span className="cat-name" title={c.name}>{c.name}</span>
          <span className="cat-check" aria-hidden="true">{checked&&<CheckIcon size={12}/>}</span>
        </button>
      })}
      <button
        type="button"
        className="cat-row"
        aria-pressed={isCatChecked(null)}
        onClick={()=>toggleCat(null)}
      >
        <span className="cat-dot cat-dot-hollow" aria-hidden="true"/>
        <span className="cat-name">未分类</span>
        <span className="cat-check" aria-hidden="true">{isCatChecked(null)&&<CheckIcon size={12}/>}</span>
      </button>
    </div>
    <div className="cat-divider" role="separator" aria-hidden="true"/>
    <div className="cat-ddl-wrap">
      <button
        type="button"
        className="cat-ddl-btn"
        disabled={!m}
        onClick={()=>{
          if(closeOnManage&&catDropRef.current)catDropRef.current.open=false
          window.dispatchEvent(new Event('calendar-ddl'))
        }}
      >
        <span className="cat-ddl-label">
          <span className="ddl-diamond" aria-hidden="true">◆</span>
          <span>全部 DDL</span>
        </span>
        <ChevronRightIcon size={12} className="cat-ddl-arrow"/>
      </button>
    </div>
    <div className="cat-footer">
      <button
        type="button"
        className="cat-manage-btn"
        disabled={!canEdit}
        onClick={()=>{
          if(closeOnManage&&catDropRef.current)catDropRef.current.open=false
          management.open('categories')
        }}
      >
        <TagIcon size={12}/>管理分类…
      </button>
    </div>
  </>

  const openMonthPicker=()=>{
    const el=monthInputRef.current as (HTMLInputElement & {showPicker?:()=>void}) | null
    if(!el)return
    if(typeof el.showPicker==='function'){
      try{el.showPicker();return}catch{}
    }
    el.focus()
  }

  return <main ref={management.root} {...management.handlers} data-color-mode={colorMode} data-material={frosted?'frosted':'solid'} className="workspace" data-theme={theme}>
    <header className="work-header">
      <div className="header-left">
        <button
          type="button"
          className="hdr-icon-btn cat-toggle-btn"
          aria-expanded={catOpen}
          aria-label={catOpen?'收起分类栏':'展开分类栏'}
          title={catOpen?'收起分类栏':'展开分类栏'}
          onClick={()=>{
            if(catOpen)void memoController?.flushNow()
            transition(catOpen?'left-close':'left-open',()=>setCatOpen(v=>!v))
          }}
        ><SidebarLeftIcon size={15}/></button>
        <details ref={catDropRef} className="cat-dropdown">
          <summary className="hdr-btn cat-drop-summary" aria-label="工作分类筛选">
            <FilterIcon size={12}/>
            <span>分类{filters!==null?` (${activeCatCount})`:''}</span>
            <ChevronDownIcon size={11}/>
          </summary>
          <div className="cat-dropdown-pop">
            <div className="cat-header">
              <span>工作分类</span>
              <span className="cat-header-meta tabular-nums">{filters===null?'全部':`${activeCatCount}/${allCatIds.length}`}</span>
            </div>
            {renderCategoryItems(true)}
          </div>
        </details>
        {memoController&&<div ref={memoDropRef} className="memo-narrow-wrap">
          <button
            type="button"
            className="hdr-btn memo-narrow-btn"
            aria-expanded={memoDropOpen}
            aria-haspopup="dialog"
            aria-label="快捷备忘录"
            title="快捷备忘录"
            onClick={()=>{
              if(memoDropOpen)void memoController.flushNow()
              setMemoDropOpen(v=>!v)
            }}
          >
            <MemoNoteIcon size={12}/>
            <span>备忘录</span>
          </button>
          {memoDropOpen&&<div className="memo-narrow-popover" role="dialog" aria-label="快捷备忘录">
            <QuickMemoPanel controller={memoController} forceExpanded variant="popover"/>
          </div>}
        </div>}
        <div className="month-trigger">
          <button
            type="button"
            className="month-trigger-btn"
            aria-label={`选择月份，当前 ${monthHeading}`}
            title="切换月份"
            onClick={openMonthPicker}
          >
            <h1 key={monthHeading} className="tabular-nums">{monthHeading}</h1>
            <ChevronDownIcon size={13} className="month-trigger-chevron"/>
          </button>
          <input
            ref={monthInputRef}
            tabIndex={-1}
            className="month-picker tabular-nums"
            aria-label="月份"
            type="month"
            value={month}
            onChange={e=>e.target.value&&navigate(e.target.value+'-01')}
          />
        </div>
        <div className="nav-cluster" role="group" aria-label={timeMode?'时间导航':'月份导航'}>
          <button type="button" className="nav-icon-btn" aria-label={'上'+unit} title={'上'+unit} onClick={()=>move(-1)}><ChevronLeftIcon size={14}/></button>
          <button type="button" className="nav-today-btn" title="回到今天" onClick={()=>navigate(today())}>今</button>
          <button type="button" className="nav-icon-btn" aria-label={'下'+unit} title={'下'+unit} onClick={()=>move(1)}><ChevronRightIcon size={14}/></button>
        </div>
        <WeatherCapsule variant="global"/>
      </div>

      <div className="header-center">
        <div className="view-switch" role="group" aria-label="视图切换">
          {globalViews.map(k=><button
            type="button"
            key={k}
            className="view-tab"
            disabled={!m||!settings}
            aria-pressed={mode===k}
            onClick={()=>changeMode(k)}
          >
            {k==='week'?<CalendarGridIcon size={13}/>:k==='flow'?<FlowLayoutIcon size={13}/>:<TimelineBarsIcon size={13}/>}
            {names[k]}
          </button>)}
          <SelectionSlide value={mode}/>
        </div>
        <div className="cmd-search-wrap">
          <CommandPanel
            cursor={m?.cursor}
            activate={r=>{
              if(r.kind==='event'||r.kind==='date'){navigate(r.date);if(r.kind==='event'){select(r.id);locate(r.id);open(true);management.open('event',r.id)}}
              else if(r.id==='new'||r.id==='categories')management.open(r.id==='new'?'event':'categories')
              else if(r.id==='week'||r.id==='flow'||r.id==='timeline')changeMode(r.id)
              else if(r.id==='today')navigate(today())
            }}
            renderTrigger={openGroup=>(
              <button
                type="button"
                className="cmd-search-btn"
                aria-label="搜索或打开命令面板"
                title="搜索 / 命令 (Ctrl+K)"
                onClick={()=>openGroup('search')}
              >
                <SearchIcon size={13}/>
                <span className="cmd-search-label">搜索<span className="cmd-search-extra"> / 命令</span></span>
              </button>
            )}
          />
          <kbd className="cmd-kbd" aria-hidden="true">Ctrl+K</kbd>
        </div>
      </div>

      <nav className="header-actions" aria-label="工作台操作">
        <button type="button" className="btn-primary" disabled={!canEdit} aria-label="完整新增事项" title="完整新增事项" onClick={()=>management.open('event')}><PlusIcon size={13}/><span>完整新增</span></button>
        <button type="button" className="hdr-btn" disabled={!canEdit} aria-label="习惯清单" title="习惯清单" onClick={()=>management.open('routines')}><HabitIcon size={13}/><span>习惯清单</span></button>
        <button
          type="button"
          className="hdr-btn btn-pin"
          aria-pressed={pinned}
          aria-label={pinned?'取消窗口置顶':'窗口置顶'}
          title={pinned?'取消窗口置顶':'窗口置顶'}
          onClick={()=>void settingsClient.quick({global_pinned:!pinned}).catch(e=>msg(formatErrorText(e)))}
        ><PinIcon size={13}/><span>置顶</span></button>
        <button
          type="button"
          className="hdr-icon-btn side-toggle-btn"
          aria-expanded={opened}
          aria-label={opened?'收起右栏':'展开右栏'}
          title={opened?'收起右栏':'展开右栏'}
          onClick={()=>{transition(opened?'close':'open',()=>open(!opened));saveSidebar(width,!opened)}}
        ><SidebarRightIcon size={15}/></button>
        <span className="hdr-sep" aria-hidden="true"/>
        <WindowMenu
          mode="global"
          summaryClassName="win-icon-btn"
          theme={theme}
          layer={{...layer,pinned}}
          canEdit={canEdit}
          changeTheme={()=>void settingsClient.quick({theme:theme==='modern'?'slate':'modern'}).catch(e=>msg(formatErrorText(e)))}
          onOpenSettings={openSettings}
          pin={()=>void settingsClient.quick({global_pinned:!pinned}).catch(e=>msg(formatErrorText(e)))}
          opacityLocked={frosted}
          opacity={()=>void settingsClient.quick({opacity:prefs?.opacity===.92?1:.92}).catch(e=>msg(formatErrorText(e)))}
          onCategories={()=>management.open('categories')}
          onUndo={()=>void management.runHistory('undo')}
          onRedo={()=>void management.runHistory('redo')}
        />
        <button type="button" className="win-icon-btn" title="返回 Compact" aria-label="返回 Compact" onClick={()=>{void memoController?.flushNow();window.compactShell?.act('switch')}}>
          <CompactWindowIcon size={14}/>
        </button>
        <button
          type="button"
          className="win-icon-btn"
          title={layer.maximized?'还原':'最大化'}
          aria-label={layer.maximized?'还原':'最大化'}
          aria-pressed={Boolean(layer.maximized)}
          onClick={()=>window.compactShell?.act('maximize')}
        >
          {layer.maximized?<RestoreIcon size={14}/>:<MaximizeIcon size={14}/>}
        </button>
        <button type="button" className="win-icon-btn" title="隐藏" aria-label="隐藏" onClick={()=>{void memoController?.flushNow();window.compactShell?.act('hide')}}>
          <MinimizeIcon size={14}/>
        </button>
      </nav>
    </header>
    <SettingsEntry date={date} open={settingsOpen} onOpenChange={setSettingsOpen} renderTrigger={()=>null}/>

    {management.overlay}

    <div className={'work-layout'+(catOpen?' with-cat':'')+(opened?' with-side':'')} ref={layout} style={{'--side':width+'px'} as CSSProperties}>
      {catOpen&&<aside className="cat-sidebar" aria-label="工作分类与备忘录">
        <div className="cat-section">
          <div className="cat-header">
            <span>工作分类</span>
            <span className="cat-header-meta tabular-nums">{filters===null?'全部':`${activeCatCount}/${allCatIds.length}`}</span>
          </div>
          {renderCategoryItems(false)}
        </div>
        {memoController&&<QuickMemoPanel controller={memoController}/>}
      </aside>}

      <div className="work-main">
        <section className="work-center" data-refreshing={scheduleRefreshing?'true':undefined} aria-busy={scheduleRefreshing||undefined}>
          {timeMode&&m&&<TimeGrid api={api} cursor={m.cursor} date={date} today={currentDay} single={single}
            filters={filters} focus={focus} select={(day,only)=>{setSingle(only);if(day!==date)navigate(day)}}
            selected={selected} inspect={(day,entry,hint,edit)=>{
              const id=entry.occurrenceId?'':entry.eventId
              const readOnly=!id||!owner||owner.readOnly||entry.blocks.length>1||
                (!!entry.anchorKind&&entry.blocks.length>0)
              if(day!==date)navigate(day)
              select(id);open(true);showChat(false)
              setInspection({day,id,hint,cursor:m.cursor,readOnly})
              if(edit&&!readOnly&&canEdit)management.open('event',id)
            }}/>}
          {!timeMode&&!viewSchedule&&((view.error||message)
            ? <div role="alert" className="work-loading">
                <AlertTriangleIcon size={16} className="work-loading-icon" aria-hidden="true"/>
                <p>{view.error||message}</p>
                <button type="button" className="btn-quiet-sm" onClick={()=>{msg('');again()}}>重试</button>
              </div>
            : <div role="status" className="work-loading"><p>正在读取排期…</p></div>)}
          {flow?.weeks&&<Flow data={flow} month={viewMonth} today={currentDay} selected={viewSelected} date={viewDate}
            refreshing={scheduleRefreshing} choose={scheduleRefreshing?()=>{}:choose} pick={scheduleRefreshing?()=>{}:pick}/>}
          {mode==='timeline'&&viewSchedule?.rows&&<>
            <Timeline data={viewSchedule} today={currentDay} selected={viewSelected} date={viewDate}
              refreshing={scheduleRefreshing} choose={scheduleRefreshing?()=>{}:choose} pick={scheduleRefreshing?()=>{}:pick}/>
            <footer className="axis-pager">
              <span className="axis-pager-info tabular-nums">第 {(viewSchedule.page??0)+1} / {Math.max(1,Math.ceil(viewSchedule.total/32))} 页 · 共 {viewSchedule.total} 项</span>
              <div className="axis-pager-btns">
                <button type="button" className="btn-quiet-sm" disabled={scheduleRefreshing||!viewSchedule.page} onClick={()=>{locate('');setPage((viewSchedule.page??0)-1)}}>上一页</button>
                <button type="button" className="btn-quiet-sm" disabled={scheduleRefreshing||((viewSchedule.page??0)+1)*32>=viewSchedule.total} onClick={()=>{locate('');setPage((viewSchedule.page??0)+1)}}>下一页</button>
              </div>
            </footer>
          </>}
        </section>

        <footer className={'work-statusbar'+(view.error||message?' has-alert':'')} role="status" aria-live="polite">
          <div className="statusbar-left">
            {management.selectedIds.length>0
              ? <div className="batch-bar" role="region" aria-label="批量操作">
                  <span className="batch-pill tabular-nums">已选 {management.selectedIds.length} 项</span>
                  <button type="button" className="btn-primary-sm" onClick={()=>management.open('batch','new',management.selectedIds)}>批量操作</button>
                  <button type="button" className="btn-quiet-sm" onClick={management.clearSelection}>取消选择</button>
                </div>
              : (view.error||message)
                ? <div className="statusbar-alert">
                    <span className="status-msg">{view.error||message}</span>
                    <button type="button" className="btn-quiet-sm" onClick={()=>{msg('');again()}}>刷新 / 重连</button>
                  </div>
                : <span className="status-tip">{timeMode?(owner?.readOnly===false?'拖动调整时段 · 点击日期切换日周':'只读时间表 · 点击日期切换日周'):'Ctrl+单击多选 · Shift+单击连选 · Esc 取消 · 双击编辑 · 右键菜单'}</span>}
          </div>
          <span className="work-stats tabular-nums">
            {!timeMode
              ? (schedule
                ? `本月 ${schedule.total} 项工作 · ${schedule.unfinished} 项未完成 · ${schedule.deadlines} 个 DDL`
                : (view.error||message?`${shortCnDate(date)} · ${weekdayCn(date)}`:'正在读取排期…'))
              : `${shortCnDate(date)} · ${weekdayCn(date)} · 当日 ${rows.length} 项`}
          </span>
        </footer>
      </div>

      {opened&&<aside className="work-side">
        <button
          type="button"
          className="splitter"
          role="separator"
          aria-label="调整详情栏宽度"
          aria-orientation="vertical"
          aria-valuemin={200}
          aria-valuemax={540}
          aria-valuenow={width}
          onPointerDown={startDrag}
          onKeyDown={e=>{if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();finishWidth(width+(e.key==='ArrowLeft'?10:-10))}}}
        />
        <nav className="side-tabs" aria-label="侧栏视图">
          <button type="button" aria-pressed={!chat} onClick={()=>switchSide(false)}>日程详情</button>
          <button type="button" aria-pressed={chat} onClick={()=>switchSide(true)}>AI 助理</button>
          <SelectionSlide value={chat}/>
        </nav>
        <div className="side-page">
        {chat
          ? <div className="side-chat"><Suspense fallback={<p className="side-loading">正在打开助理…</p>}><Chat/></Suspense></div>
          : <>
              <div className="side-body">
                {item&&<section className="selected-item" style={slotStyle(item.color,'--item-color')}>
                  <div className="selected-head">
                    <h2>{item.title}</h2>
                    <button type="button" className="btn-edit-sm" onClick={()=>startEdit(item)}><EditIcon size={12}/>编辑事项</button>
                  </div>
                  <p className="selected-dates tabular-nums">
                    {item.start===item.end?item.start:`${item.start} — ${item.end}`}
                    {item.effectiveDays>0&&` · ${item.effectiveDays} 天`}
                  </p>
                  <div className="selected-pills">
                    <span className="meta-pill">{item.category||'未分类'}</span>
                    <span className={'meta-pill'+(item.done?' is-done':'')}>{item.done?'已完成':'未完成'}</span>
                    {item.kind==='urgent'&&<span className="kind-badge kind-urgent">紧急</span>}
                    {item.ddl&&<span className="kind-badge kind-ddl tabular-nums">DDL {item.ddl}</span>}
                  </div>
                  {item.notes&&<p className="selected-notes">{item.notes}</p>}
                </section>}
                {!dayItem&&inspected&&<section className="selected-item" role="status">
                  <h2>{inspected.hint}</h2>
                  <p className="selected-dates">{date}{inspected.readOnly?' · 仅查看':''}</p>
                </section>}
                {!item&&dayItem&&<section className="selected-item" style={slotStyle(dayItem.color,'--item-color')}>
                  <div className="selected-head">
                    <h2>{dayItem.title}</h2>
                    {inspected?.readOnly||owner?.readOnly?<span className="meta-pill">仅查看</span>:
                      <button type="button" className="btn-edit-sm" onClick={()=>startEdit(dayItem)}><EditIcon size={12}/>编辑事项</button>}
                  </div>
                  <p className="selected-dates tabular-nums">{[date,dayItem.times?.[i]??dayItem.timeLabel,dayItem.progress?.[i]].filter(Boolean).join(' · ')}</p>
                  <div className="selected-pills">
                    {category&&<span className="meta-pill">{category.name}</span>}
                    {dayItem.kind==='urgent'&&<span className="kind-badge kind-urgent">紧急</span>}
                    <span className={'meta-pill'+(dayItem.done.includes(i)?' is-done':'')}>{dayItem.done.includes(i)?'已完成':'未完成'}</span>
                    {dayItem.span&&<span className="meta-pill">跨日事项</span>}
                    {dayItem.deadline===i&&<span className="kind-badge kind-ddl">DDL</span>}
                  </div>
                </section>}
                <Agenda
                  key={date}
                  date={date}
                  rows={shelf.active} reserved={shelf.reserved} reservedHeight={shelf.reservedHeight} completedCount={shelf.done.length}
                  i={i}
                  selectedId={selected}
                  edit={startEdit}
                  remove={management.removeRow}
                  toggle={shelf.check}
                  inspect={inspectRow}
                />
              </div>
              <CompletedShelf key={date} rows={shelf.done} index={i} toggle={management.toggleDone} edit={startEdit}/>
              <QuickAddBar
                variant="global"
                date={date}
                title={input}
                onTitleChange={setInput}
                categories={categories}
                disabled={!m}
                onSubmit={management.addQuick}
                onManageCategories={()=>management.open('categories')}
              />
            </>}
        </div>
      </aside>}
    </div>
  </main>
}
