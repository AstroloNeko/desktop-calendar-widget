import {SelectionSlide} from './selection-slide'
import {motionMs} from './motion'
import {useEffect,useLayoutEffect,useRef,useState,type ComponentType} from 'react'
import {
  normalizeAppearanceMode,
  normalizeCompactDensity,
  normalizeTheme,
  resolveColorMode,
  settingsClient as client,
  useMaterial, useWindowControls,
  useSystemDark,
  type Fields,
  type SettingsState,
} from './settings-client'
import './settings.css'
import {OpenToolsSettingsPanel} from './open-tools-settings'
import {WeatherSettingsCard} from './weather-settings'
import {
  AlertTriangleIcon,
  BellIcon,
  CalendarGridIcon,
  CheckIcon,
  ChevronDownIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  CloseIcon,
  CopyIcon,
  DatabaseIcon,
  DownloadIcon,
  InfoIcon,
  KeyboardIcon,
  PaletteIcon,
  PlugIcon,
  RefreshIcon,
  SettingsIcon,
  ShieldCheckIcon,
  SmartphoneIcon,
  SparklesIcon,
  SunIcon,
  UploadIcon,
} from './icons'

const TABS=['外观','天气','快捷键','日期','提醒','AI','集成','远程','数据','帮助'] as const
const fixtureMode=import.meta.env.MODE==='te8'
type TabId=(typeof TABS)[number]

const TAB_META:Record<TabId,{title:string;desc:string;Icon:ComponentType<{size?:number;className?:string}>}>={
  外观:{title:'外观与窗口',desc:'修改下方任意选项都会实时预览并立即生效，无需关闭设置窗口。',Icon:PaletteIcon},
  天气:{title:'天气胶囊',desc:'配置 Compact 与 Global 顶栏的实况天气胶囊与所在城市，开关与城市变更实时生效。',Icon:SunIcon},
  快捷键:{title:'快捷键',desc:'配置全局呼出快捷键与应用内本地操作快捷键，点击右下角「应用修改」生效。',Icon:KeyboardIcon},
  日期:{title:'请假与放假管理',desc:'快速为指定日期或连续区间增删请假/假日标记，立即生效并同步到月历与「跳过非工作日」计算。',Icon:CalendarGridIcon},
  提醒:{title:'提醒与简报',desc:'配置日程提醒规则、早晚每日简报、通知通道与调度状态。',Icon:BellIcon},
  AI:{title:'AI 助理',desc:'配置远程模型接口、授权范围与本机 HTTP API 服务。',Icon:SparklesIcon},
  集成:{title:'开放集成（CLI / MCP）',desc:'独立开关内置 Agent 推理，按最小权限管理本机 CLI 与 MCP 授权、配对示例与原生审批说明。',Icon:PlugIcon},
  远程:{title:'私人远程服务',desc:'通过 QQ 查询日程、处理提醒，也可开启内置助理，用自然语言安排事项。',Icon:SmartphoneIcon},
  数据:{title:'数据管理',desc:'查看当前存储引擎，执行安全备份、恢复与旧版档案导入。',Icon:DatabaseIcon},
  帮助:{title:'关于与帮助',desc:'查看常用快捷操作说明、当前版本信息与更新记录。',Icon:InfoIcon},
}

const WEEKDAY_CN=['周日','周一','周二','周三','周四','周五','周六']
function addDaysIso(isoDate:string,delta:number){
  const dt=new Date(isoDate+'T12:00:00')
  if(Number.isNaN(dt.getTime()))return isoDate
  dt.setDate(dt.getDate()+delta)
  return `${dt.getFullYear()}-${String(dt.getMonth()+1).padStart(2,'0')}-${String(dt.getDate()).padStart(2,'0')}`
}
function diffDaysInclusive(startIso:string,endIso:string){
  const a=new Date(startIso+'T12:00:00'), b=new Date(endIso+'T12:00:00')
  if(Number.isNaN(a.getTime())||Number.isNaN(b.getTime()))return 1
  return Math.max(1,Math.round((b.getTime()-a.getTime())/86400000)+1)
}
function shiftMonthFirst(isoDate:string,deltaMonths:number){
  const dt=new Date(isoDate.slice(0,7)+'-01T12:00:00')
  if(Number.isNaN(dt.getTime()))return isoDate
  dt.setMonth(dt.getMonth()+deltaMonths)
  return `${dt.getFullYear()}-${String(dt.getMonth()+1).padStart(2,'0')}-01`
}
function formatShortDay(isoDate:string){
  const dt=new Date(isoDate+'T12:00:00')
  if(Number.isNaN(dt.getTime()))return isoDate
  return `${dt.getMonth()+1}月${dt.getDate()}日 · ${WEEKDAY_CN[dt.getDay()]}`
}

const THEME_PREVIEWS:{
  id:'modern'|'slate'
  name:string
  lightCaption:string
  darkCaption:string
}[]=[
  {id:'modern',name:'现代 Modern',lightCaption:'暖纸浅色 · 边框清晰',darkCaption:'暖炭深色 · 边框清晰'},
  {id:'slate',name:'岩灰 Slate',lightCaption:'静谧岩白 · 靛蓝点缀',darkCaption:'深海岩灰 · 靛蓝点缀'},
]

const localLabels:Record<string,string>={
  search:'搜索 / 命令',
  primary:'打开当天 / 新建',
  today:'回到今天',
  toggle_view:'切换视图',
  undo:'撤销',
  redo:'重做',
  previous_month:'上月',
  next_month:'下月',
  left_day:'前一天',
  right_day:'后一天',
  up_week:'上一周',
  down_week:'下一周',
  save_editor:'保存编辑',
  save_event:'保存事项',
}

const OPTION_ITEMS:Record<string,[string,string][]>={
  theme:[['modern','现代 Modern'],['slate','岩灰 Slate']],
  appearance_mode:[['light','浅色'],['dark','深色'],['system','跟随系统']],
  compact_density:[['compact','紧凑（372 DIP）'],['standard','默认（420 DIP）'],['spacious','宽松（460 DIP）']],
  opacity:[['1','100%（不透明）'],['0.97','97%（微透）'],['0.92','92%（轻透）']],

  general_days:[['0','当天（0 天）'],['1','提前 1 天'],['3','提前 3 天']],
  ddl_days:[['0','当天（0 天）'],['1','提前 1 天'],['3','提前 3 天']],
  remote_safety_check_minutes:[['0','关闭'],['10','每 10 分钟'],['30','每 30 分钟'],['60','每 60 分钟']],
}

const DAY_STATUS_LABELS:Record<string,string>={normal:'正常',leave:'请假',holiday:'假日'}

const BRIEF_CONTENT_ITEMS:[string,string][]=[
  ['timed','当天定时事项'],
  ['untimed','全天或无具体时间'],
  ['unfinished','其余当天未完成事项'],
  ['upcoming','近期未完成 DDL'],
  ['overdue','已逾期 DDL'],
  ['completion','晚间完成统计'],
  ['send_empty','无事项时仍发送'],
]

function collect(form:HTMLFormElement,values:object,prefix=''){
  const result:Fields={}
  for(const [k,v] of Object.entries(values)){
    const el=form.elements.namedItem(prefix+k) as HTMLInputElement|null
    if(el)result[k]=typeof v==='boolean'?el.checked:typeof v==='number'?Number(el.value):el.value.trim()
  }
  return result
}

function SelectField({name,label,value,optionKey}:{name:string;label:string;value:string|number|boolean|undefined;optionKey:string}){
  const strVal=String(value??'')
  const items=OPTION_ITEMS[optionKey]??[]
  const hasCurrent=items.some(([val])=>val===strVal)
  return (
    <label className="setting-row">
      <span className="setting-label">{label}</span>
      <select className="setting-select" name={name} defaultValue={strVal}>
        {!hasCurrent&&strVal&&<option value={strVal}>{strVal}</option>}
        {items.map(([val,text])=><option key={val} value={val}>{text}</option>)}
      </select>
    </label>
  )
}

function CheckField({name,label,checked}:{name:string;label:string;checked:boolean}){
  return (
    <label className="setting-check">
      <input name={name} type="checkbox" defaultChecked={checked}/>
      <span>{label}</span>
    </label>
  )
}

function DangerConfirmBar({
  prompt,
  confirmLabel,
  busy,
  onCancel,
  onConfirm,
}:{
  prompt:string
  confirmLabel:string
  busy?:boolean
  onCancel:()=>void
  onConfirm:()=>void
}){
  return (
    <div className="danger-confirm-bar" role="alert">
      <span className="danger-confirm-prompt">
        <AlertTriangleIcon size={14}/>
        <span>{prompt}</span>
      </span>
      <div className="danger-confirm-actions">
        <button type="button" className="btn-secondary btn-xs" disabled={busy} onClick={onCancel}>
          取消
        </button>
        <button type="button" className="btn-danger-solid btn-xs" disabled={busy} onClick={onConfirm}>
          {confirmLabel}
        </button>
      </div>
    </div>
  )
}

export type StatusTone='ok'|'accent'|'warn'|'danger'|'neutral'

export const DELIVERY_CHANNEL_LABELS:Record<string,string>={
  windows:'Windows 通知',
  qq:'QQ 通知',
}

export const DELIVERY_STATUS_LABELS:Record<string,string>={
  pending:'待发送',
  dispatching:'待发送 · 等待结果',
  submitted:'Windows 已提交',
  sent:'QQ 发送成功',
  failed:'明确发送失败',
  unknown:'发送结果不确定',
  expired:'已过期',
  cancelled:'已取消',
  skipped:'无事项，已跳过',
  rate_limited:'发送频率受限',
  user_opt_out:'用户已关闭主动通知',
}

function WindowControls(){
  const {state,busy,failed,change}=useWindowControls()
  return <div className="check-stack">
    {state?.startup!==undefined&&<label className="setting-check">
      <input type="checkbox" disabled={busy||state.startup===null} checked={state.startup===true}
        onChange={e=>change('startup',e.target.checked)}/>开机自动启动
    </label>}
    {state&&<>
      <label className="setting-row"><span className="setting-label">Compact 窗口行为</span>
        <select className="setting-select window-behavior" disabled={busy} value={state.behavior}
          onChange={e=>change('behavior',e.target.value)}>
          <option value="desktop">桌面挂件（失焦归位）</option>
          <option value="normal">普通窗口</option>
          <option value="edge">边缘面板（上、左、右）</option>
        </select>
      </label>
      {state.behavior==='edge'&&<span className="bento-desc">拖到屏幕上沿或左右边缘停靠。置顶时暂停隐藏，可从托盘找回。</span>}
      <label className="setting-check"><input type="checkbox" disabled={busy} checked={state.locked}
        onChange={e=>change('lock',e.target.checked)}/>锁定 Compact 位置</label>
    </>}
    {(failed||state?.startup===null)&&<div role="alert" className="material-status-note" data-state="fallback">
      {state?.startup===null?'无法核验自启脚本，请检查安装位置和启动目录。':'窗口设置未能完成。'}
      <button type="button" className="btn-secondary btn-xs" disabled={busy} onClick={()=>change('read')}>重新读取</button>
    </div>}
  </div>
}

export function deliveryChannelLabel(channel:string):string{
  return DELIVERY_CHANNEL_LABELS[channel]??channel
}

export function deliveryStatusLabel(code:string):string{
  return DELIVERY_STATUS_LABELS[code]??code
}

export function deliveryStatusTone(code:string):StatusTone{
  switch(code){
    case 'sent':return 'ok'
    case 'submitted':return 'accent'
    case 'failed':
    case 'rate_limited':
    case 'user_opt_out':return 'danger'
    case 'unknown':
    case 'expired':return 'warn'
    default:return 'neutral'
  }
}

export function deliverySummaryTone(results:{status:string}[]):Exclude<StatusTone,'neutral'>|undefined{
  if(!results.length)return undefined
  const tones=results.map(r=>deliveryStatusTone(r.status))
  if(tones.includes('danger'))return 'danger'
  if(tones.includes('warn'))return 'warn'
  if(tones.every(t=>t==='ok'))return 'ok'
  if(tones.every(t=>t==='ok'||t==='accent'))return 'accent'
  return undefined
}

function reminderTone(status:string,snoozed:boolean):StatusTone{
  if(snoozed)return 'warn'
  if(/失败|已错过|停止|拒收|限流/.test(status))return 'danger'
  if(/不确定|已到|待处理|已结束|取消/.test(status))return 'warn'
  if(/已提交/.test(status))return 'accent'
  if(/成功/.test(status))return 'ok'
  return 'neutral'
}

function isAttentionStatus(status:string):boolean{
  return /已到|已错过|失败|停止|不确定|已结束|限流|拒收|取消/.test(status)
}

type BriefPreviewData={slot:string;at:string;count:number;titles:string[];progress:string}
type DeliveryResult={channel:string;status:string;detail:string}

export default function Settings({close,date,standalone=false}:{close:()=>void;date:string;standalone?:boolean}){
  const [state,set]=useState<SettingsState>(),[tab,pick]=useState<TabId>(fixtureMode?'提醒':'外观'),[message,setMessage]=useState(''),[messageTone,setMessageTone]=useState<Exclude<StatusTone,'neutral'>>(),[busy,wait]=useState(false)
  const timeLab=fixtureMode||Boolean(state?.isolatedTimeZone)
  function notice(text:string,tone?:Exclude<StatusTone,'neutral'>){setMessage(text);setMessageTone(tone)}
  const systemDark=useSystemDark()
  const [startDate,setStartDate]=useState(date),[end,setEnd]=useState(date)
  const [day,setDay]=useState<Awaited<ReturnType<typeof client.day>>>()
  const [monthMarks,setMonthMarks]=useState<{date:string;kind:'leave'|'holiday';label:string}[]>([])
  const [rows,showRows]=useState<Awaited<ReturnType<typeof client.reminders>>>()
  const [batch,setBatch]=useState('')
  useEffect(()=>window.calendarSettings?.onNotification?.(action=>{
    if(action.kind==='batch'){setBatch(action.key);pick('提醒')}
  }),[])
  useEffect(()=>{
    if(!batch)return
    let current=true
    client.reminders(0,batch).then(result=>{if(current){showRows(result);setPage(0)}}).catch(error=>{if(current)notice(String(error),'danger')})
    return ()=>{current=false}
  },[batch])
  const [page,setPage]=useState(0),[history,setHistory]=useState<Awaited<ReturnType<typeof client.remoteHistory>>>([])
  const [release,setRelease]=useState<Awaited<ReturnType<typeof client.releases>>>()
  const [updateCheck,setUpdateCheck]=useState<import('./settings-client').UpdateCheckResult>()
  const [updatePct,setUpdatePct]=useState<number|null>(null)
  const material=useMaterial()
  const opacityLocked=material==='frosted'
  const [remoteStatus,status]=useState('')
  const [briefPreview,setBriefPreview]=useState<BriefPreviewData|null>(null)
  const [deliveryResults,setDeliveryResults]=useState<DeliveryResult[]|null>(null)
  const [bindOpen,setBindOpen]=useState(true)
  const [confirmClearAI,setConfirmClearAI]=useState(false)
  const [confirmUnbind,setConfirmUnbind]=useState(false)
  const [pendingFileAction,setPendingFileAction]=useState<'restore'|'import'|null>(null)
  const [formNonce,setFormNonce]=useState(0)
  const box=useRef<HTMLDialogElement>(null),active=useRef(false),locked=useRef(false)
  const settingsBodyRef=useRef<HTMLDivElement>(null)
  const prevTabRef=useRef(tab)
  const bindDetailsRef=useRef<HTMLDetailsElement>(null)
  const dateReqRef=useRef(0)

  useLayoutEffect(()=>{
    const prev=prevTabRef.current
    prevTabRef.current=tab
    if(prev===tab||!state||document.hidden||matchMedia('(prefers-reduced-motion: reduce)').matches)return
    const body=settingsBodyRef.current
    if(!body)return
    const targets=Array.from(body.children).filter((el):el is HTMLElement=>
      el instanceof HTMLElement&&!el.hidden&&!el.classList.contains('settings-page-head')&&Boolean(el.animate))
    if(!targets.length)return
    const style=getComputedStyle(body)
    const duration=motionMs(style.getPropertyValue('--motion-surface'))
    const easing=style.getPropertyValue('--motion-soft').trim()
    const shift=parseFloat(style.getPropertyValue('--motion-shift'))||0
    if(!duration||!easing)return
    const fadeDur=motionMs(style.getPropertyValue('--dur-normal'))||130
    const anims:Animation[]=[]
    for(const el of targets){
      anims.push(el.animate([{translate:`0px ${shift}px`},{translate:'0px 0px'}],{duration,easing}))
      anims.push(el.animate([{opacity:0.55},{opacity:1}],{duration:fadeDur,easing:'ease-out'}))
    }
    const stop=()=>{
      document.removeEventListener('visibilitychange',stop)
      for(const a of anims)a.cancel()
    }
    document.addEventListener('visibilitychange',stop)
    anims[0].onfinish=stop
    return stop
  },[tab,Boolean(state)])

  useEffect(()=>{
    setStartDate(date)
    setEnd(date)
  },[date])

  async function refreshDatePanel(targetStart:string){
    const req=++dateReqRef.current
    const monthStart=targetStart.slice(0,7)+'-01'
    const [info,labels]=await Promise.all([client.day(targetStart),client.holidays(monthStart)])
    if(!active.current||req!==dateReqRef.current)return
    setDay(info)
    const monthPrefix=targetStart.slice(0,7)
    const marks=Object.entries(labels)
      .filter(([d,lbl])=>d.startsWith(monthPrefix)&&(lbl==='请假'||lbl==='假日'))
      .sort(([a],[b])=>a.localeCompare(b))
      .map(([d,lbl])=>({date:d,kind:(lbl==='请假'?'leave':'holiday') as 'leave'|'holiday',label:lbl}))
    setMonthMarks(marks)
  }

  useEffect(()=>{
    if(tab!=='日期')return
    let live=true
    refreshDatePanel(startDate).catch(e=>{if(live)notice(String(e),'danger')})
    return ()=>{live=false}
  },[startDate,tab])

  useEffect(()=>window.calendarSettings?.onAppearance?.(prefs=>{
    set(prev=>prev?{...prev,appearance:{...prev.appearance,...prefs}}:prev)
  }),[])

  useEffect(()=>{
    active.current=true
    if(!standalone)box.current?.showModal()
    const start=standalone&&window.bridge?.connect?window.bridge.connect().then(()=>client.read()):client.read()
    start.then(s=>{
      if(!active.current)return
      if(s.isolatedTimeZone)pick('提醒')
      set(s)
    }).catch(e=>{if(active.current)notice(String(e),'danger')})
    if(!standalone)return ()=>{active.current=false}
    const onKey=(e:KeyboardEvent)=>{
      if(!locked.current&&e.key==='Escape'&&!(e.target instanceof Element&&e.target.closest('input,select,textarea')))close()
    }
    window.addEventListener('keydown',onKey)
    return ()=>{active.current=false;window.removeEventListener('keydown',onKey)}
  },[standalone,close])

  useEffect(()=>{
    if(tab!=='远程'||!window.calendarSettings?.onRemote)return
    let live=true
    const off=window.calendarSettings.onRemote(data=>{if(live)status(data.status)})
    return ()=>{live=false;off()}
  },[tab])

  useEffect(()=>{
    if(tab!=='帮助'||!window.calendarSettings?.onUpdateProgress)return
    let live=true
    const off=window.calendarSettings.onUpdateProgress(data=>{
      if(live){setUpdatePct(data.percent);notice(`正在下载并校验更新（${data.percent}%）…`,'accent')}
    })
    return ()=>{live=false;off()}
  },[tab])

  useEffect(()=>{
    if(state)setBindOpen(Boolean(state.remote.pendingSave)||!Boolean(state.remote.bound))
  },[state?.version,state?.remote.bound,state?.remote.pendingSave])

  function selectTab(next:TabId,el?:HTMLButtonElement){
    pick(next)
    notice('')
    setConfirmClearAI(false)
    setConfirmUnbind(false)
    setPendingFileAction(null)
    el?.scrollIntoView?.({inline:'nearest',block:'nearest'})
  }

  async function run(task:()=>Promise<unknown>,success='已保存',bumpForm=false){
    if(locked.current)return
    locked.current=true;wait(true);notice('')
    try{
      const result=await task()
      if(active.current){
        if(result&&typeof result==='object'&&'version' in result){
          set(result as SettingsState)
          setHistory([])
          showRows(undefined)
          status('')
          setBriefPreview(null)
          setDeliveryResults(null)
          setConfirmClearAI(false)
          setConfirmUnbind(false)
          setPendingFileAction(null)
          if(bumpForm)setFormNonce(n=>n+1)
        }
        const updateReceipt=result&&typeof result==='object'&&'newer' in result&&'tag' in result
          ?(result as {newer:boolean;tag:string;current:string})
          :null
        const receipt=(result as {bindingResult?:{code?:string;message:string}}|null)?.bindingResult
        if(receipt?.message){
          notice(receipt.message,receipt.code?'danger':'ok')
        }else if(updateReceipt){
          notice(updateReceipt.newer?`发现新版本 ${updateReceipt.tag}`:`当前已是最新版本 v${updateReceipt.current}`,updateReceipt.newer?'accent':'ok')
        }else if(result===false){
          notice('操作未执行','warn')
        }else{
          notice(success,'ok')
        }
      }
    }catch(e){
      if(active.current)notice(String(e),'danger')
    }finally{
      locked.current=false;if(active.current)wait(false)
    }
  }

  function applyAppearanceNow(patch:Record<string,string|number|boolean>){
    if(!state)return
    void run(()=>client.save('saveAppearance',state.version,patch),'已即时应用')
  }

  function applyDayRange(targetStart:string,targetEnd:string,nextStatus:'normal'|'leave'|'holiday',label:string){
    void run(async()=>{
      const latest=await client.day(targetStart)
      const changed=await client.setDay(targetStart,targetEnd,nextStatus,latest.cursor)
      await refreshDatePanel(startDate)
      return changed
    },label)
  }

  function loadPage(n:number){
    return run(async()=>{const result=await client.reminders(n,batch);if(active.current){showRows(result);setPage(n)}},'已读取提醒状态')
  }

  const v=state
  const brief=v?.reminders.brief
  const reminderRows=rows?.rows??[]
  const pageLabel=rows&&rows.total>reminderRows.length?'本页':''
  const snoozedCount=reminderRows.filter(r=>r.snoozed).length
  const attentionCount=reminderRows.filter(r=>!r.snoozed&&isAttentionStatus(r.status)).length
  const upcomingCount=Math.max(0,reminderRows.length-snoozedCount-attentionCount)
  const canSave=Boolean(v&&tab!=='外观'&&tab!=='天气'&&tab!=='日期'&&tab!=='集成'&&tab!=='数据'&&tab!=='帮助')
  const instantTab=tab==='外观'||tab==='天气'||tab==='日期'||tab==='集成'
  const currentTheme=normalizeTheme(v?.appearance.theme)
  const currentAppearanceMode=normalizeAppearanceMode(v?.appearance.appearance_mode)
  const resolvedColorMode=resolveColorMode(currentAppearanceMode,systemDark)
  const rangeDays=diffDaysInclusive(startDate,end)
  const meta=tab==='远程'&&v?.remote.qqQueryOnly===true
    ? {...TAB_META[tab],desc:'当前连接未启用完整交互。发送 /help 查看可用命令。'}
    : TAB_META[tab]
  const liveRemoteStatus=v?(remoteStatus||String(v.remote.status||'')):''
  const remoteBound=Boolean(v?.remote.bound)
  const remotePendingSave=String(v?.remote.pendingSave||'')
  const remotePendingUrl=String(v?.remote.pendingUrl||'')
  const remoteEnabled=Boolean(v?.remote.remote_enabled)
  const remoteError=/失败|错误|断开|超时|异常|失效/.test(liveRemoteStatus)
  const remoteOnline=remoteBound&&remoteEnabled&&/在线|已连接|正常|运行中/.test(liveRemoteStatus)&&!remoteError
  const remoteHeroTone:StatusTone=remotePendingSave?'warn':remoteError?'danger':remoteOnline?'ok':remoteBound?'accent':'neutral'
  const remoteHeroTitle=remotePendingSave?'待完成本地保存':!remoteBound?'尚未绑定设备':!remoteEnabled?'远程服务已关闭':remoteOnline?'实时在线':remoteError?'连接异常':'已绑定'

  const content=(
    <>
      <header className="settings-header">
        <div className="settings-title-group">
          <span className="settings-title-icon"><SettingsIcon size={15}/></span>
          <h2>设置中心</h2>
        </div>
        <button type="button" className="dialog-close" disabled={busy} onClick={close}>关闭</button>
      </header>

      <div className="settings-shell">
        <nav className="settings-sidebar" aria-label="设置分类">
          {TABS.map(t=>{
            if(timeLab&&t!=='外观'&&t!=='提醒'&&t!=='日期')return null
            const TabIcon=TAB_META[t].Icon
            return (
              <button
                key={t}
                type="button"
                className="settings-nav-item"
                aria-pressed={tab===t}
                title={TAB_META[t].title}
                onClick={e=>selectTab(t,e.currentTarget)}
              >
                <TabIcon size={15} className="settings-nav-icon"/>
                <span>{t}</span>
              </button>
            )
          })}
          <SelectionSlide value={tab}/>
        </nav>

        <div className="settings-main">
          {!v&&(
            <div className="settings-body settings-loading">正在读取设置…</div>
          )}

          {v&&(
            <form
              id="settings-form"
              key={tab==='外观'||tab==='快捷键'?'appearance-'+formNonce:tab+v.version}
              className="settings-form"
              onSubmit={e=>{
                e.preventDefault()
                if(timeLab&&tab!=='提醒')return
                const form=e.currentTarget
                if(tab==='外观'||tab==='快捷键'){
                  const appearanceFields=collect(form,v.appearance)
                  // The disabled value describes the HWND, not a saved preference.
                  if(opacityLocked)delete appearanceFields.opacity
                  void run(()=>client.save('saveAppearance',v.version,{
                    ...appearanceFields,
                    keyboard_hotkeys:collect(form,v.appearance.keyboard_hotkeys,'key-'),
                  }),'已保存',true)
                }
                if(tab==='提醒'){
                  const fields=collect(form,v.reminders)
                  const briefFields=brief?collect(form,brief,'brief-'):{}
                  const risk=!timeLab&&!!(fields.qq||briefFields.qq||(v.reminders.private&&!fields.private))
                  if(risk&&!confirm('这些设置可能向已绑定的 QQ 通道发送私人日历内容。授权保存？'))return
                  void run(()=>client.save('saveReminders',v.version,{...fields,brief:briefFields,authorized:risk}))
                }
                if(tab==='AI'){
                  const input=form.elements.namedItem('secret') as HTMLInputElement
                  const patch=collect(form,v.provider)
                  if(input.value)patch.api_key=input.value
                  input.value=''
                  void run(()=>client.save('saveProvider',v.version,patch))
                }
                if(tab==='远程'){
                  const patch=collect(form,v.remote)
                  const token=form.elements.namedItem('workerToken') as HTMLInputElement
                  const url=(form.elements.namedItem('url') as HTMLInputElement).value.trim()
                  if(!remotePendingSave&&url!==v.remote.remote_url)patch.remote_url=url
                  if(!remotePendingSave&&token.value)patch.remote_token=token.value
                  token.value=''
                  void run(()=>client.save('saveRemote',v.version,patch))
                }
              }}
            >
              <div className="settings-scroll">
                <fieldset className="settings-fieldset" disabled={busy}>
                  <div className="settings-body" ref={settingsBodyRef}>
                    <div className="settings-page-head">
                      <div className="settings-page-head-text" key={tab}>
                        <h3>{meta.title}</h3>
                        <p>{timeLab?(tab==='提醒'?`隔离档案 · ${v.isolatedTimeZone??'Asia/Shanghai'}。设置仅在本次隔离档案中保存，不实际发送通知。`:tab==='外观'?'仅保存隔离窗口的显示偏好。':'修改日期标记会中断事项撤销历史。请用「恢复正常」清除标记。'):meta.desc}</p>
                      </div>
                      {tab==='远程'&&(
                        <label className="remote-enable-toggle">
                          <input name="remote_enabled" type="checkbox" defaultChecked={remoteEnabled} disabled={Boolean(remotePendingSave)}/>
                          <span>启用</span>
                        </label>
                      )}
                    </div>

              {(tab==='外观'||tab==='快捷键')&&(
                <>
                  <div className="settings-section-stack" hidden={tab!=='外观'}>
                    <section className="bento-card">
                      <div className="bento-card-head">
                        <h3>主题风格</h3>
                        <span className="bento-details-hint">点击即可实时切换</span>
                      </div>
                      <input type="hidden" name="theme" value={currentTheme}/>
                      <div className="theme-picker-grid" role="group" aria-label="选择主题风格">
                        {THEME_PREVIEWS.map(item=>{
                          const activeTheme=currentTheme===item.id
                          return (
                            <button
                              key={item.id}
                              type="button"
                              className="theme-preview-card"
                              data-preview-theme={item.id}
                              aria-pressed={activeTheme}
                              onClick={()=>{if(currentTheme!==item.id)applyAppearanceNow({theme:item.id})}}
                            >
                              <div
                                className="theme-mini-canvas"
                                data-theme={item.id}
                                data-color-mode={resolvedColorMode}
                                data-material="solid"
                                aria-hidden="true"
                              >
                                <div className="theme-mini-bar">
                                  <span className="theme-mini-title"/>
                                  <span className="theme-mini-pill"/>
                                </div>
                                <div className="theme-mini-grid">
                                  <span/><span/><span/><span className="is-ddl"/><span/><span/><span/>
                                  <span/><span/><span className="is-today"/><span/><span/><span/><span/>
                                  <span/><span/><span/><span/><span/><span/><span/>
                                </div>
                              </div>
                              <div className="theme-preview-meta">
                                <span className="theme-preview-name">{item.name}</span>
                                <span className="theme-preview-caption">
                                  {resolvedColorMode==='dark'?item.darkCaption:item.lightCaption}
                                </span>
                              </div>
                              {activeTheme&&<span className="theme-preview-badge" aria-hidden="true"><CheckIcon size={11}/></span>}
                            </button>
                          )
                        })}
                      </div>
                    </section>

                    <div className="bento-grid-2">
                      <section className="bento-card">
                        <div className="bento-card-head">
                          <h3>窗口外观</h3>
                        </div>
                        <label className="setting-row">
                          <span className="setting-label">外观模式</span>
                          <select
                            className="setting-select"
                            name="appearance_mode"
                            value={currentAppearanceMode}
                            onChange={e=>applyAppearanceNow({appearance_mode:e.target.value})}
                          >
                            {OPTION_ITEMS.appearance_mode.map(([val,text])=><option key={val} value={val}>{text}</option>)}
                          </select>
                        </label>
                        <label className="setting-row">
                          <span className="setting-label">紧凑窗口密度</span>
                          <select
                            className="setting-select"
                            name="compact_density"
                            value={normalizeCompactDensity(v.appearance.compact_density)}
                            onChange={e=>applyAppearanceNow({compact_density:e.target.value})}
                          >
                            {OPTION_ITEMS.compact_density.map(([val,text])=><option key={val} value={val}>{text}</option>)}
                          </select>
                        </label>
                        {!timeLab&&<>
                        <label className="setting-row">
                          <span className="setting-label">窗口材质</span>
                          <select className="setting-select" name="material" value={v.appearance.material??'solid'}
                            onChange={e=>applyAppearanceNow({material:e.target.value})}>
                            <option value="solid">Solid（纯色）</option>
                            <option value="frosted">Frosted（磨砂）</option>
                          </select>
                        </label>
                        {v.appearance.material==='frosted'&&<p
                          role="status"
                          className="material-status-note"
                          data-state={opacityLocked?'frosted':material==='unsupported'||material==='failed'?'fallback':'checking'}
                        >
                          {opacityLocked?'磨砂窗口失焦时可能转为纯色。切回 Solid 可恢复原透明度。':
                            material==='unsupported'?'当前系统或辅助功能设置不支持磨砂，已使用纯色。':
                            material==='failed'?'无法启用磨砂，已回退纯色。可切回 Solid 后重试。':'正在检查磨砂支持。'}
                        </p>}
                        <label className="setting-row">
                          <span className="setting-label">窗口透明度</span>
                          <select
                            className="setting-select"
                            name="opacity"
                            disabled={opacityLocked}
                            value={opacityLocked?'1':String(v.appearance.opacity??'1')}
                            onChange={e=>applyAppearanceNow({opacity:Number(e.target.value)})}
                          >
                            {!OPTION_ITEMS.opacity.some(([val])=>val===String(v.appearance.opacity??'1'))&&v.appearance.opacity!==undefined&&(
                              <option value={String(v.appearance.opacity)}>{Math.round(Number(v.appearance.opacity)*100)}%</option>
                            )}
                            {OPTION_ITEMS.opacity.map(([val,text])=><option key={val} value={val}>{text}</option>)}
                          </select>
                        </label>
                        </>}
                      </section>
                      {!timeLab&&<section className="bento-card">
                        <div className="bento-card-head"><h3>启动与窗口行为</h3></div>
                        <WindowControls/>
                        <label className="setting-check">
                          <input type="checkbox" name="window_mode" checked={v.appearance.window_mode==='pinned'}
                            onChange={e=>applyAppearanceNow({window_mode:e.target.checked?'pinned':'desktop'})}/>
                          <span>Compact 始终置顶</span>
                        </label>
                      </section>}

                      <section className="bento-card">
                        <div className="bento-card-head">
                          <h3>显示选项</h3>
                        </div>
                        <div className="check-stack">
                          <label className="setting-check">
                            <input
                              name="agenda_open"
                              type="checkbox"
                              checked={Boolean(v.appearance.agenda_open)}
                              onChange={e=>applyAppearanceNow({agenda_open:e.target.checked})}
                            />
                            <span>展开紧凑日程区</span>
                          </label>
                          <label className="setting-check">
                            <input
                              name="show_holidays"
                              type="checkbox"
                              checked={Boolean(v.appearance.show_holidays)}
                              onChange={e=>applyAppearanceNow({show_holidays:e.target.checked})}
                            />
                            <span>显示节假日与常用节日</span>
                          </label>
                          {!timeLab&&<label className="setting-check">
                            <input
                              name="global_pinned"
                              type="checkbox"
                              checked={Boolean(v.appearance.global_pinned)}
                              onChange={e=>applyAppearanceNow({global_pinned:e.target.checked})}
                            />
                            <span>Global 工作台置顶</span>
                          </label>}
                        </div>
                      </section>
                    </div>
                  </div>

                  <div className="settings-section-stack" hidden={tab!=='快捷键'}>
                    <section className="bento-card">
                      <div className="bento-card-head">
                        <h3>全局快捷键</h3>
                        {v.registered&&(
                          <div className="status-chip-row">
                            <span className="status-pill tabular-nums" data-tone={v.registered.global?'ok':'neutral'}>
                              Global · {v.registered.global||'未注册'}
                            </span>
                            <span className="status-pill tabular-nums" data-tone={v.registered.assistant?'ok':'neutral'}>
                              助理 · {v.registered.assistant||'未注册'}
                            </span>
                          </div>
                        )}
                      </div>
                      <p className="bento-desc">在任意桌面窗口呼出工作台或 AI 助理，留空表示停用对应全局快捷键。</p>
                      <div className="bento-grid-2">
                        <label className="setting-stack-field">
                          <span className="setting-label">Global 工作台快捷键</span>
                          <input
                            className="setting-input tabular-nums"
                            name="global_view_hotkey"
                            type="text"
                            placeholder="例如 Ctrl+Alt+G"
                            defaultValue={String(v.appearance.global_view_hotkey??'')}
                          />
                        </label>
                        <label className="setting-stack-field">
                          <span className="setting-label">AI 助理快捷键</span>
                          <input
                            className="setting-input tabular-nums"
                            name="assistant_hotkey"
                            type="text"
                            placeholder="例如 Ctrl+Alt+A"
                            defaultValue={String(v.appearance.assistant_hotkey??'')}
                          />
                        </label>
                      </div>
                    </section>

                    <section className="bento-card">
                      <div className="bento-card-head">
                        <h3>应用内本地快捷键</h3>
                        <span className="bento-details-hint">应用窗口聚焦时生效</span>
                      </div>
                      <div className="hotkey-grid hotkey-grid-flat">
                        {Object.entries(v.appearance.keyboard_hotkeys).map(([k,val])=>(
                          <label key={k} className="setting-row hotkey-row">
                            <span className="setting-label">{localLabels[k]??k}</span>
                            <input
                              className="setting-input setting-input-sm tabular-nums"
                              name={'key-'+k}
                              type="text"
                              defaultValue={String(val)}
                            />
                          </label>
                        ))}
                      </div>
                    </section>
                  </div>
                </>
              )}

              {tab==='天气'&&(
                <div className="settings-section-stack">
                  <WeatherSettingsCard standalone={standalone}/>
                </div>
              )}

              {tab==='日期'&&(
                <>
                  <section className="bento-card">
                    <div className="bento-card-head">
                      <div className="bento-head-left">
                        <h3>新增或调整日期标记</h3>
                        <span className="status-pill tabular-nums" data-tone={day?.status==='holiday'?'danger':day?.status==='leave'?'warn':'neutral'}>
                          起始日 · {DAY_STATUS_LABELS[day?.status??'']||'读取中'}
                        </span>
                      </div>
                      <span className="bento-details-hint tabular-nums">已选 {rangeDays} 天</span>
                    </div>

                    <div className="date-range-grid-2">
                      <label className="setting-stack-field">
                        <span className="setting-label">起始日期</span>
                        <input
                          className="setting-input tabular-nums"
                          type="date"
                          value={startDate}
                          onChange={e=>{
                            const next=e.target.value
                            if(!next)return
                            setStartDate(next)
                            if(end<next)setEnd(next)
                          }}
                        />
                      </label>
                      <label className="setting-stack-field">
                        <span className="setting-label">结束日期</span>
                        <input
                          className="setting-input tabular-nums"
                          type="date"
                          min={startDate}
                          value={end}
                          onChange={e=>{
                            const next=e.target.value
                            if(next)setEnd(next<startDate?startDate:next)
                          }}
                        />
                      </label>
                    </div>

                    <div className="date-quick-row">
                      <span className="setting-label">快捷跨度</span>
                      <div className="date-quick-pills">
                        {([
                          [1,'仅当天'],
                          [2,'2 天'],
                          [3,'3 天'],
                          [5,'5 天'],
                          [7,'连续一周'],
                        ] as const).map(([days,text])=>(
                          <button
                            key={days}
                            type="button"
                            className="date-pill-btn tabular-nums"
                            aria-pressed={rangeDays===days}
                            onClick={()=>setEnd(addDaysIso(startDate,days-1))}
                          >
                            {text}
                          </button>
                        ))}
                      </div>
                    </div>

                    <hr className="bento-divider"/>

                    <div className="date-action-bar">
                      <button
                        type="button"
                        className="btn-date-leave"
                        onClick={()=>applyDayRange(startDate,end,'leave',`已将 ${startDate}${end!==startDate?' 至 '+end:''} 设为请假`)}
                      >
                        设为请假
                      </button>
                      <button
                        type="button"
                        className="btn-date-holiday"
                        onClick={()=>applyDayRange(startDate,end,'holiday',`已将 ${startDate}${end!==startDate?' 至 '+end:''} 设为假日`)}
                      >
                        设为假日
                      </button>
                      <button
                        type="button"
                        className="btn-secondary btn-sm"
                        onClick={()=>applyDayRange(startDate,end,'normal',`已清除 ${startDate}${end!==startDate?' 至 '+end:''} 的自定义标记`)}
                      >
                        恢复正常（清除）
                      </button>
                    </div>
                  </section>

                  <section className="bento-card">
                    <div className="bento-card-head">
                      <div className="bento-head-left">
                        <h3 className="tabular-nums">{startDate.slice(0,4)} 年 {Number(startDate.slice(5,7))} 月已标记日期</h3>
                        <span className="status-pill tabular-nums" data-tone="neutral">{monthMarks.length} 天</span>
                      </div>
                      <div className="date-month-nav">
                        <button
                          type="button"
                          className="btn-secondary btn-xs"
                          aria-label="上一月"
                          onClick={()=>{
                            const next=shiftMonthFirst(startDate,-1)
                            setStartDate(next);setEnd(next)
                          }}
                        >
                          <ChevronLeftIcon size={12}/>上月
                        </button>
                        <button
                          type="button"
                          className="btn-secondary btn-xs"
                          aria-label="下一月"
                          onClick={()=>{
                            const next=shiftMonthFirst(startDate,1)
                            setStartDate(next);setEnd(next)
                          }}
                        >
                          下月<ChevronRightIcon size={12}/>
                        </button>
                      </div>
                    </div>

                    {monthMarks.length>0?(
                      <div className="date-marks-list">
                        {monthMarks.map(m=>(
                          <div key={m.date} className="date-mark-chip" data-kind={m.kind}>
                            <button
                              type="button"
                              className="date-mark-select tabular-nums"
                              title="选中此日期"
                              onClick={()=>{setStartDate(m.date);setEnd(m.date)}}
                            >
                              <span>{formatShortDay(m.date)}</span>
                              <span className="date-mark-tag">{m.label}</span>
                            </button>
                            <button
                              type="button"
                              className="date-mark-remove"
                              aria-label={`移除 ${m.date} 的${m.label}标记`}
                              title="移除标记（恢复正常）"
                              onClick={()=>applyDayRange(m.date,m.date,'normal',`已移除 ${m.date} 的${m.label}标记`)}
                            >
                              <CloseIcon size={11}/>
                            </button>
                          </div>
                        ))}
                      </div>
                    ):(
                      <p className="bento-desc">本月暂未手动标记请假或假日日期。选择上方日期范围后点击「设为请假」或「设为假日」即可添加。</p>
                    )}
                  </section>
                </>
              )}

              {tab==='提醒'&&(
                <>
                  <div className="bento-grid-2">
                    <section className="bento-card">
                      <div className="bento-card-head">
                        <h3>日程提醒规则</h3>
                      </div>
                      <CheckField name="enabled" label="启用默认即时提醒" checked={Boolean(v.reminders.enabled)}/>
                      <label className="setting-row">
                        <span className="setting-label">默认提醒时间</span>
                        <input
                          className="setting-input setting-input-time tabular-nums"
                          name="time"
                          type="time"
                          defaultValue={String(v.reminders.time??'09:00')}
                        />
                      </label>
                      <SelectField name="general_days" label="一般 / 紧急提前" value={v.reminders.general_days} optionKey="general_days"/>
                      <SelectField name="ddl_days" label="DDL / 末日 DDL 提前" value={v.reminders.ddl_days} optionKey="ddl_days"/>
                      <p className="bento-desc">{timeLab?'控制默认提醒和精确时段提醒，旧事项的独立规则保留。':'仅控制使用默认规则的事项，单事项自定义规则独立生效。'}</p>
                    </section>

                    <section className="bento-card">
                      <div className="bento-card-head">
                        <h3>通知通道与聚合</h3>
                      </div>
                      <div className="check-stack">
                        <CheckField name="windows" label="Windows 系统通知" checked={Boolean(v.reminders.windows)}/>
                        {!timeLab&&<CheckField name="qq" label="QQ 主动推送" checked={Boolean(v.reminders.qq)}/>}
                      </div>
                      <hr className="bento-divider"/>
                      <div className="check-stack">
                        <CheckField name="aggregate" label="合并同一分钟触发的同类提醒" checked={Boolean(v.reminders.aggregate)}/>
                        <CheckField name="merge_backlog" label="恢复运行时合并积压提醒" checked={Boolean(v.reminders.merge_backlog)}/>
                        <CheckField name="private" label="隐私保护：隐藏通知事项标题及详情" checked={Boolean(v.reminders.private)}/>
                      </div>
                    </section>
                  </div>

                  {brief&&(
                    <div className="bento-grid-2">
                      <section className="bento-card">
                        <div className="bento-card-head">
                          <h3>早晚每日简报</h3>
                        </div>
                        <div className="brief-slots-grid">
                          <div className="brief-slot-box">
                            <CheckField name="brief-enabled" label="晨间简报" checked={Boolean(brief.enabled)}/>
                            <input
                              className="setting-input setting-input-time tabular-nums"
                              aria-label="晨间简报时间"
                              name="brief-time"
                              type="time"
                              defaultValue={String(brief.time??'08:30')}
                            />
                          </div>
                          <div className="brief-slot-box">
                            <CheckField name="brief-evening_enabled" label="晚间简报" checked={Boolean(brief.evening_enabled)}/>
                            <input
                              className="setting-input setting-input-time tabular-nums"
                              aria-label="晚间简报时间"
                              name="brief-evening_time"
                              type="time"
                              defaultValue={String(brief.evening_time??'20:30')}
                            />
                          </div>
                        </div>

                        <span className="bento-subhead">简报内容</span>
                        <div className="brief-checks-grid">
                          {BRIEF_CONTENT_ITEMS.filter(([k])=>k in brief).map(([k,label])=>(
                            <CheckField key={k} name={'brief-'+k} label={label} checked={Boolean(brief[k])}/>
                          ))}
                        </div>

                        <label className="setting-row">
                          <span className="setting-label">DDL 展望天数</span>
                          <input
                            className="setting-input setting-input-num tabular-nums"
                            name="brief-days"
                            type="number"
                            min={1}
                            max={30}
                            defaultValue={String(brief.days??3)}
                          />
                        </label>

                        <hr className="bento-divider"/>
                        <div className="brief-channels-row">
                          <span className="setting-label">简报通道</span>
                          <div className="inline-checks">
                            <CheckField name="brief-windows" label="Windows" checked={Boolean(brief.windows)}/>
                            {!timeLab&&<CheckField name="brief-qq" label="QQ" checked={Boolean(brief.qq)}/>}
                          </div>
                        </div>
                      </section>

                      <section className="bento-card">
                        <div className="bento-card-head">
                          <h3>简报实时预览</h3>
                        </div>
                        <div className="action-row">
                          {(['morning','evening'] as const).map(slot=>(
                            <button
                              type="button"
                              key={slot}
                              className="btn-secondary btn-sm"
                              onClick={async e=>{
                                const form=e.currentTarget.form!
                                const briefPatch=collect(form,brief,'brief-')
                                const priv=(form.elements.namedItem('private') as HTMLInputElement).checked
                                try{
                                  const r=await client.preview(slot,briefPatch,priv)
                                  if(active.current){
                                    setBriefPreview({slot,...r})
                                    notice([r.at,r.count+' 项',r.progress,...r.titles].filter(Boolean).join(' · '),'accent')
                                  }
                                }catch(error){
                                  if(active.current)notice(String(error),'danger')
                                }
                              }}
                            >
                              {slot==='morning'?'预览晨间简报':'预览晚间简报'}
                            </button>
                          ))}
                        </div>
                        <div className="brief-preview-box">
                          {briefPreview?(
                            <>
                              <div className="brief-preview-head">
                                <strong>{briefPreview.slot==='morning'?'晨间简报预览':'晚间简报预览'}</strong>
                                <span className="status-pill tabular-nums" data-tone="accent">{briefPreview.count} 项</span>
                              </div>
                              <div className="brief-preview-meta tabular-nums">
                                <span>{briefPreview.at.replace('T',' ')}</span>
                                {briefPreview.progress&&<span>· {briefPreview.progress}</span>}
                              </div>
                              {briefPreview.titles.length>0?(
                                <ul className="brief-preview-list">
                                  {briefPreview.titles.map((t,i)=><li key={i}>{t}</li>)}
                                </ul>
                              ):(
                                <p className="bento-desc">当前预览时段暂无安排。</p>
                              )}
                            </>
                          ):(
                            <p className="brief-preview-empty">点击上方按钮，按当前勾选内容实时预览晨间或晚间简报。</p>
                          )}
                        </div>
                      </section>
                    </div>
                  )}

                  {!timeLab&&<section className="bento-card">
                    <div className="bento-card-head">
                      <h3>通道试发与回执</h3>
                    </div>
                    <div className="delivery-toolbar">
                      <select className="setting-select" name="deliverySlot" aria-label="试发内容">
                        <option value="test">通道测试</option>
                        <option value="morning">晨间简报</option>
                        <option value="evening">晚间简报</option>
                      </select>
                      {(['windows','qq'] as const).map(channel=>(
                        <button
                          type="button"
                          key={channel}
                          className="btn-secondary btn-sm"
                          onClick={e=>{
                            const form=e.currentTarget.form!
                            const slot=(form.elements.namedItem('deliverySlot') as HTMLSelectElement).value
                            if(channel==='qq'&&!confirm('向当前绑定的 QQ 通道发送所选测试内容？'))return
                            void run(
                              ()=>client.delivery(
                                slot,
                                channel,
                                v.version,
                                brief?collect(form,brief,'brief-'):{},
                                (form.elements.namedItem('private') as HTMLInputElement).checked
                              ),
                              '已提交测试，可查看投递结果'
                            )
                          }}
                        >
                          试发 {channel==='windows'?'Windows 通知':'QQ 通知'}
                        </button>
                      ))}
                      <button
                        type="button"
                        className="btn-secondary btn-sm"
                        onClick={async()=>{
                          try{
                            const results=await client.deliveries()
                            if(active.current){
                              setDeliveryResults(results)
                              notice(
                                results.map(r=>[deliveryChannelLabel(r.channel),deliveryStatusLabel(r.status),r.detail].filter(Boolean).join(' · ')).join(' ｜ ')||'暂无试发',
                                deliverySummaryTone(results)
                              )
                            }
                          }catch(e){
                            if(active.current)notice(String(e),'danger')
                          }
                        }}
                      >
                        查看试发结果
                      </button>
                    </div>
                    {deliveryResults!==null&&(
                      <div className="delivery-results">
                        {deliveryResults.length>0?deliveryResults.map((r,i)=>{
                          const tone=deliveryStatusTone(r.status)
                          return (
                            <div key={i} className="delivery-row" data-tone={tone}>
                              <span className="status-pill" data-tone="neutral">{deliveryChannelLabel(r.channel)}</span>
                              <span className="status-pill" data-tone={tone}>
                                {deliveryStatusLabel(r.status)}
                              </span>
                              <span className="delivery-detail">{r.detail}</span>
                            </div>
                          )
                        }):<p className="bento-desc">暂无试发记录。</p>}
                      </div>
                    )}
                  </section>}

                  {(!timeLab||v.isolatedTimeZone)&&<section className="bento-card">
                    <div className="bento-card-head">
                      <div className="bento-head-left">
                        <h3>提醒计划明细</h3>
                        {rows&&<span className="status-pill tabular-nums" data-tone="neutral">共 {rows.total} 条</span>}
                      </div>
                      <button type="button" className="btn-secondary btn-sm" onClick={()=>void loadPage(0)}>
                        <RefreshIcon size={12}/>
                        <span>查看提醒状态</span>
                      </button>
                    </div>

                    {rows?(
                      <>
                        {batch&&(
                          <div className="batch-filter-bar">
                            <span>当前仅显示通知批次：<strong className="tabular-nums">{batch}</strong></span>
                            <button
                              type="button"
                              className="btn-secondary btn-xs"
                              onClick={()=>{
                                setBatch('')
                                void run(async()=>{
                                  const result=await client.reminders()
                                  if(active.current){showRows(result);setPage(0)}
                                },'已读取全部提醒')
                              }}
                            >
                              查看全部提醒
                            </button>
                          </div>
                        )}
                        <div className="metric-strip">
                          <div className="metric-tile" data-tone={attentionCount>0?'danger':'neutral'}>
                            <strong className="tabular-nums">{attentionCount}</strong>
                            <span>{pageLabel}需要处理</span>
                          </div>
                          <div className="metric-tile" data-tone={snoozedCount>0?'warn':'neutral'}>
                            <strong className="tabular-nums">{snoozedCount}</strong>
                            <span>{pageLabel}已稍后提醒</span>
                          </div>
                          <div className="metric-tile" data-tone="accent">
                            <strong className="tabular-nums">{upcomingCount}</strong>
                            <span>{pageLabel}{timeLab?'其他计划':'即将提醒'}</span>
                          </div>
                        </div>

                        {reminderRows.length>0?(
                          <div className="reminder-table-wrap">
                            <table className="reminder-table">
                              <thead>
                                <tr>
                                  <th>事项</th>
                                  <th>提醒状态</th>
                                  <th>计划时间</th>
                                  <th>Windows</th>
                                  <th>QQ</th>
                                  <th>操作</th>
                                </tr>
                              </thead>
                              <tbody>
                                {reminderRows.map((r,i)=>(
                                  <tr key={r.id+':'+r.plan+':'+i}>
                                    <td>
                                      <div className="reminder-title">{r.title}</div>
                                      {r.detail&&<div className="reminder-detail">{r.detail}</div>}
                                    </td>
                                    <td>
                                      <span className="status-pill" data-tone={reminderTone(r.status,r.snoozed)}>
                                        {r.status}
                                      </span>
                                    </td>
                                    <td className="tabular-nums reminder-when" title={r.when}>{r.when.replace('T',' ')}</td>
                                    <td className="reminder-chan">{r.windows}</td>
                                    <td className="reminder-chan">{r.qq}</td>
                                    <td>
                                      {r.snoozed?(
                                        <button
                                          type="button"
                                          className="btn-secondary btn-xs"
                                          onClick={()=>void run(async()=>{
                                            const changed=await client.cancelSnooze(r.id,r.plan,rows.cursor)
                                            if(active.current)showRows(await client.reminders(page,batch))
                                            return changed
                                          },'已取消稍后提醒')}
                                        >
                                          取消稍后提醒
                                        </button>
                                      ):<span className="reminder-dash">—</span>}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        ):(
                          <p className="bento-desc">当前页暂无提醒计划。</p>
                        )}

                        <nav className="settings-pager" aria-label="提醒计划分页">
                          <button type="button" className="btn-secondary btn-xs" disabled={!page} onClick={()=>void loadPage(page-1)}>上一页</button>
                          <span className="pager-text tabular-nums">第 {page+1} / {Math.max(1,Math.ceil(rows.total/50))} 页</span>
                          <button type="button" className="btn-secondary btn-xs" disabled={(page+1)*50>=rows.total} onClick={()=>void loadPage(page+1)}>下一页</button>
                        </nav>
                      </>
                    ):(
                      <p className="bento-desc">点击「查看提醒状态」读取当前调度计划、渠道回执与稍后提醒条目。</p>
                    )}
                  </section>}
                </>
              )}

              {tab==='AI'&&(
                <>
                  <div className="status-banner">
                    <span
                      className="status-pill"
                      data-tone={v.provider.httpRunning?'ok':v.provider.http_enabled?'warn':'neutral'}
                    >
                      本机 API · {v.provider.httpRunning?'运行中':v.provider.http_enabled?'未启动，请检查端口':'已关闭'}
                    </span>
                    <span className="status-pill" data-tone={v.provider.hasKey?'ok':'neutral'}>
                      模型密钥 · {v.provider.hasKey?'已配置':'尚未配置'}
                    </span>
                  </div>

                  <div className="bento-grid-2">
                    <section className="bento-card">
                      <div className="bento-card-head">
                        <h3>远程模型配置</h3>
                      </div>
                      <p className="bento-desc">仅发送必要消息及查询到的日历片段，不会上传完整档案。</p>
                      <label className="setting-stack-field">
                        <span className="setting-label">模型 HTTPS 地址</span>
                        <input
                          className="setting-input"
                          name="endpoint"
                          type="text"
                          defaultValue={String(v.provider.endpoint??'')}
                        />
                      </label>
                      <div className="field-inline-2">
                        <label className="setting-stack-field">
                          <span className="setting-label">模型名称</span>
                          <input
                            className="setting-input"
                            name="model"
                            type="text"
                            defaultValue={String(v.provider.model??'')}
                          />
                        </label>
                        <label className="setting-stack-field">
                          <span className="setting-label">超时秒数</span>
                          <input
                            className="setting-input tabular-nums"
                            name="timeout"
                            type="number"
                            defaultValue={String(v.provider.timeout??30)}
                          />
                        </label>
                      </div>
                      <label className="setting-stack-field">
                        <span className="setting-label">API Key（{v.provider.hasKey?'已配置，留空保留':'尚未配置'}）</span>
                        <input
                          className="setting-input"
                          type="password"
                          name="secret"
                          autoComplete="new-password"
                          maxLength={2048}
                          placeholder={v.provider.hasKey?'留空保留已有密钥':'输入模型服务 API Key'}
                        />
                      </label>
                      <div className="security-hint">
                        <ShieldCheckIcon size={14}/>
                        <span>密钥仅保存在本机受保护凭据区，留空提交将保留当前密钥且不会明文回显。</span>
                      </div>
                      <CheckField name="consent" label="允许将消息发送至模型服务" checked={Boolean(v.provider.consent)}/>
                    </section>

                    <section className="bento-card">
                      <div className="bento-card-head">
                        <h3>本机 API 与操作</h3>
                      </div>
                      <CheckField name="http_enabled" label="启用本机 API" checked={Boolean(v.provider.http_enabled)}/>
                      <label className="setting-row">
                        <span className="setting-label">本机 API 端口</span>
                        <input
                          className="setting-input setting-input-num tabular-nums"
                          name="port"
                          type="number"
                          defaultValue={String(v.provider.port??'')}
                        />
                      </label>
                      <hr className="bento-divider"/>
                      <span className="bento-subhead">连通性与密钥管理</span>
                      <div className="action-grid-2">
                        <button type="button" className="btn-secondary btn-sm" onClick={()=>void run(client.checkProvider,'已收到模型响应')}>
                          测试已保存配置
                        </button>
                        <button type="button" className="btn-secondary btn-sm" onClick={()=>void run(client.copyToken,'本机 API Token 已复制')}>
                          <CopyIcon size={12}/>
                          <span>复制本机 Token</span>
                        </button>
                        <button type="button" className="btn-secondary btn-sm" onClick={()=>void run(()=>client.save('saveProvider',v.version,{api_key:''}),'已移除密钥')}>
                          移除密钥
                        </button>
                        <button
                          type="button"
                          className="btn-danger-ghost btn-sm"
                          onClick={()=>setConfirmClearAI(true)}
                        >
                          清除 AI 设置
                        </button>
                      </div>
                      {confirmClearAI&&(
                        <DangerConfirmBar
                          prompt="重置 AI 配置、清除模型密钥并关闭依赖的远程服务？"
                          confirmLabel="确认重置"
                          busy={busy}
                          onCancel={()=>setConfirmClearAI(false)}
                          onConfirm={()=>{
                            setConfirmClearAI(false)
                            void run(()=>client.clearProvider(v.version),'已重置 AI 配置')
                          }}
                        />
                      )}
                    </section>
                  </div>
                </>
              )}

              {tab==='集成'&&(
                <div className="settings-section-stack">
                  <OpenToolsSettingsPanel standalone={standalone}/>
                </div>
              )}

              {tab==='远程'&&(
                <>
                  <section className="bento-card remote-hero-card">
                    <div className="remote-hero-head">
                      <div>
                        <h4 className="remote-hero-title" data-tone={remoteHeroTone}>{remoteHeroTitle}</h4>
                        <p className="remote-hero-sub">
                          {liveRemoteStatus||(remoteBound?'已绑定到本机。':'填写下方服务器地址与激活码完成设备绑定，再开启右上角「启用」。')}
                        </p>
                      </div>
                      <span className="status-pill" data-tone={remotePendingSave?'warn':remoteBound?'ok':'neutral'}>
                        {remotePendingSave?'待本地保存':remoteBound?'已绑定':'未绑定'}
                      </span>
                    </div>

                    {remotePendingSave&&(
                      <div className="remote-pending-callout" role="alert">
                        <AlertTriangleIcon size={15}/>
                        <span>服务器已完成激活，但本地配置保存尚未完成。请直接点击下方「重试本地保存」完成绑定，无需重新申请激活码。</span>
                      </div>
                    )}

                    <hr className="bento-divider"/>

                    <dl className="remote-kv-list">
                      <div className="remote-kv-row">
                        <dt>绑定账户</dt>
                        <dd>{remoteBound?(String(v.remote.remote_display_name||'已绑定账户')):'未绑定'}</dd>
                      </div>
                      <div className="remote-kv-row">
                        <dt>设备状态</dt>
                        <dd>{remotePendingSave?'等待重试本地保存':remoteBound?'已绑定到本机':'等待激活码绑定'}</dd>
                      </div>
                      <div className="remote-kv-row">
                        <dt>AI 助理</dt>
                        <dd>{v.provider.hasKey?'已配置':'尚未配置'}</dd>
                      </div>
                      {remoteBound&&Boolean(v.remote.remote_url)&&(
                        <div className="remote-kv-row">
                          <dt>服务地址</dt>
                          <dd className="remote-kv-url" title={String(v.remote.remote_url)}>{String(v.remote.remote_url)}</dd>
                        </div>
                      )}
                    </dl>

                    <div className="remote-hero-actions">
                      <button
                        type="button"
                        className="btn-secondary btn-sm"
                        disabled={!remoteBound}
                        onClick={()=>void run(client.checkRemote,'已请求连接检查')}
                      >
                        立即检查队列
                      </button>
                      <button
                        type="button"
                        className="btn-secondary btn-sm"
                        onClick={()=>{
                          const next=!bindOpen
                          setBindOpen(next)
                          if(next)requestAnimationFrame(()=>bindDetailsRef.current?.scrollIntoView({behavior:'smooth',block:'nearest'}))
                        }}
                      >
                        {remoteBound?(bindOpen?'收起重新绑定':'重新绑定'):(bindOpen?'收起绑定表单':'开始绑定')}
                      </button>
                    </div>
                  </section>

                  <details
                    ref={bindDetailsRef}
                    className="bento-card bento-details"
                    open={bindOpen}
                    onToggle={e=>setBindOpen(e.currentTarget.open)}
                  >
                    <summary className="bento-details-summary">
                      <span className="bento-details-title">
                        <ChevronDownIcon size={14} className="bento-chevron"/>
                        <span>{remotePendingSave?'设备绑定（待完成本地保存）':remoteBound?'设备绑定信息（已折叠）':'设备绑定（激活码）'}</span>
                      </span>
                      <span className="bento-details-hint">
                        {remotePendingSave?'点击下方按钮重试保存':remoteBound?'点击展开可重新绑定':'使用服务器地址与一次性激活码'}
                      </span>
                    </summary>
                    <div className="bento-details-body">
                      <label className="setting-stack-field">
                        <span className="setting-label">服务器地址（HTTPS 根地址）</span>
                        <input
                          className="setting-input"
                          name="url"
                          type="text"
                          defaultValue={String(remotePendingUrl||v.remote.remote_url||'')}
                          disabled={Boolean(remotePendingSave)}
                          placeholder="https://..."
                        />
                      </label>
                      <label className="setting-stack-field">
                        <span className="setting-label">客户端激活码</span>
                        <input
                          className="setting-input tabular-nums"
                          name="code"
                          type="text"
                          autoComplete="off"
                          disabled={Boolean(remotePendingSave)}
                          placeholder={remotePendingSave?'服务器已激活，请直接点击下方“重试本地保存”':'向机器人获取一次性激活码后粘贴于此'}
                        />
                      </label>
                      <div className="action-row">
                        <button
                          type="button"
                          className="btn-primary btn-sm"
                          onClick={e=>{
                            const form=e.currentTarget.form!
                            const url=(form.elements.namedItem('url') as HTMLInputElement).value
                            const code=form.elements.namedItem('code') as HTMLInputElement
                            const value=code.value
                            code.value=''
                            void run(()=>v.remote.pendingSave?client.retryBinding(String(v.remote.pendingSave)):client.bind(v.version,url,value),'绑定完成')
                          }}
                        >
                          {v.remote.pendingSave?'重试本地保存':remoteBound?'使用新激活码重新绑定':'绑定设备'}
                        </button>
                        <span className="bento-desc">绑定成功后，此处表单将自动收起。</span>
                      </div>
                    </div>
                  </details>

                  <details className="bento-card bento-details">
                    <summary className="bento-details-summary">
                      <span className="bento-details-title">
                        <ChevronDownIcon size={14} className="bento-chevron"/>
                        <span>最近远程处理记录</span>
                      </span>
                      <span className="bento-details-hint tabular-nums">
                        {history.length>0?`${history.length} 条本机记录`:'点击展开并读取'}
                      </span>
                    </summary>
                    <div className="bento-details-body">
                      <div className="action-row">
                        <button
                          type="button"
                          className="btn-secondary btn-sm"
                          onClick={()=>void run(async()=>{const h=await client.remoteHistory();if(active.current)setHistory(h)},'已读取当前绑定的处理历史')}
                        >
                          <RefreshIcon size={12}/>
                          <span>刷新最近记录</span>
                        </button>
                      </div>
                      {history.length>0?(
                        <div className="history-list">
                          {history.map((r,i)=>(
                            <div key={i} className="history-row">
                              <span className="status-pill" data-tone="accent">{r.channel}</span>
                              <span className="status-pill" data-tone={/失败|错误/.test(r.result)?'danger':/不确定|超时/.test(r.result)?'warn':/已提交/.test(r.result)?'accent':/成功|完成/.test(r.result)?'ok':'neutral'}>
                                {r.result}
                              </span>
                              <span className="history-meta">{r.upload}</span>
                              <span className="history-meta">{r.notification}</span>
                            </div>
                          ))}
                        </div>
                      ):(
                        <p className="bento-desc">暂无已加载的远程处理记录，可点击上方按钮读取。</p>
                      )}
                    </div>
                  </details>

                  <details className="bento-card bento-details">
                    <summary className="bento-details-summary">
                      <span className="bento-details-title">
                        <ChevronDownIcon size={14} className="bento-chevron"/>
                        <span>远程绑定与使用说明</span>
                      </span>
                      <span className="bento-details-hint">首次绑定、重新绑定与日常使用</span>
                    </summary>
                    <div className="bento-details-body remote-guide-list">
                      <div className="remote-guide-item">
                        <strong>首次绑定</strong>
                        <p>向服务器提供的 QQ Bot 发送「绑定 + 邀请码」。收到服务器地址与一次性激活码后，在上方绑定设备，再勾选右上角「启用」并保存。</p>
                      </div>
                      <div className="remote-guide-item">
                        <strong>重新绑定</strong>
                        <p>向机器人发送「重新获取激活码」，点击「重新绑定」填入新激活码。绑定成功后，旧设备的访问密钥将自动失效。</p>
                      </div>
                      <div className="remote-guide-item">
                        <strong>日常使用</strong>
                        <p>{v.remote.qqQueryOnly===true
                          ? '可尝试 /today 查看今天的日程，或 /brief 获取即时简报。调整事项请使用桌面月历。'
                          : '发送 /help 查看可用命令。/today、/tomorrow、/week、/ddl、/reminders 和 /brief 无需内置助理。开启助理后，可引用查询结果并指定编号来修改事项。请先核对预览，再按提示确认。'}</p>
                      </div>
                      <div className="remote-guide-item">
                        <strong>微信兼容</strong>
                        <p>原有微信绑定、历史记录与回执继续保留，可用指令以服务器当前开放渠道为准。</p>
                      </div>
                    </div>
                  </details>

                  <details className="bento-card bento-details">
                    <summary className="bento-details-summary">
                      <span className="bento-details-title">
                        <ChevronDownIcon size={14} className="bento-chevron"/>
                        <span>高级连接设置</span>
                      </span>
                      <span className="bento-details-hint">在线兜底检查、手动调试凭证与清除绑定</span>
                    </summary>
                    <div className="bento-details-body">
                      <SelectField
                        name="remote_safety_check_minutes"
                        label="在线兜底检查"
                        value={v.remote.remote_safety_check_minutes}
                        optionKey="remote_safety_check_minutes"
                      />
                      <hr className="bento-divider"/>
                      <label className="setting-stack-field">
                        <span className="setting-label">手动 Worker Token（旧版调试 / 兼容模式，留空保留）</span>
                        <input
                          className="setting-input"
                          type="password"
                          name="workerToken"
                          autoComplete="new-password"
                          disabled={Boolean(remotePendingSave)}
                          placeholder="正常使用激活码绑定无需填写，留空保留当前凭证"
                        />
                      </label>
                      <div className="action-row">
                        <button
                          type="button"
                          className="btn-secondary btn-sm"
                          onClick={e=>{
                            const url=(e.currentTarget.form!.elements.namedItem('url') as HTMLInputElement).value
                            void run(async()=>{if(!await client.health(url))throw Error('公共健康检查失败')},'公共健康检查通过')
                          }}
                        >
                          测试连接
                        </button>
                        <span className="bento-desc">修改 Token 或兜底周期后，需点击右下角「应用修改」生效。</span>
                      </div>

                      <div className="danger-zone">
                        <div className="danger-zone-head">
                          <AlertTriangleIcon size={16} className="danger-zone-icon"/>
                          <div className="danger-zone-copy">
                            <strong>危险操作 · 清除设备绑定</strong>
                            <p>解绑后将立即停止远程队列轮询，并清除本机设备绑定状态与访问凭证；恢复远程控制需重新申请激活码。</p>
                          </div>
                        </div>
                        {confirmUnbind?(
                          <DangerConfirmBar
                            prompt="确定解绑并停止当前设备的远程服务？"
                            confirmLabel="确认解绑"
                            busy={busy}
                            onCancel={()=>setConfirmUnbind(false)}
                            onConfirm={()=>{
                              setConfirmUnbind(false)
                              void run(()=>client.unbind(v.version),'已解绑')
                            }}
                          />
                        ):(
                          <div className="action-row">
                            <button
                              type="button"
                              className="btn-danger-ghost btn-sm"
                              disabled={!remoteBound}
                              onClick={()=>setConfirmUnbind(true)}
                            >
                              清除绑定信息
                            </button>
                          </div>
                        )}
                      </div>
                    </div>
                  </details>
                </>
              )}

              {tab==='数据'&&(
                <>
                  <section className="bento-card">
                    <div className="bento-card-head">
                      <h3>存储引擎与安全备份</h3>
                      <span className="status-pill" data-tone={v.storage==='SQLite'?'ok':'warn'}>
                        当前存储 · {v.storage}
                      </span>
                    </div>
                    <div className="storage-trust-row">
                      <ShieldCheckIcon size={15}/>
                      <span>当前日历档案使用事务型本地存储引擎。建议在重要调整或更换设备前定期创建独立备份文件。</span>
                    </div>
                    <div className="action-row">
                      <button
                        type="button"
                        className="btn-primary btn-sm"
                        onClick={()=>void run(()=>client.file('backup'),'文件操作已完成')}
                      >
                        <DownloadIcon size={13}/>
                        <span>创建备份</span>
                      </button>
                    </div>
                  </section>

                  <section className="bento-card danger-zone-card">
                    <div className="bento-card-head">
                      <div className="bento-head-left">
                        <AlertTriangleIcon size={16} className="danger-zone-icon"/>
                        <h3>数据恢复与旧版档案导入</h3>
                      </div>
                      <span className="status-pill" data-tone="danger">高风险 · 需二次确认</span>
                    </div>
                    <p className="bento-desc">
                      恢复备份将替换当前日历数据，导入旧 JSON 仅用于迁移早期档案。执行前系统会核验文件并自动创建保护副本，但原撤销历史与待确认 AI 操作将失效。
                    </p>
                    <div className="action-row">
                      <button
                        type="button"
                        className="btn-danger-ghost btn-sm"
                        onClick={()=>setPendingFileAction('restore')}
                      >
                        <UploadIcon size={13}/>
                        <span>恢复备份</span>
                      </button>
                      <button
                        type="button"
                        className="btn-danger-ghost btn-sm"
                        onClick={()=>setPendingFileAction('import')}
                      >
                        <UploadIcon size={13}/>
                        <span>导入旧 JSON</span>
                      </button>
                    </div>
                    {pendingFileAction&&(
                      <DangerConfirmBar
                        prompt={pendingFileAction==='restore'
                          ?'确认从备份文件恢复并替换当前 SQLite 日历档案？随后可在文件选择器与系统核验框中再次确认。'
                          :'确认导入旧版 JSON 档案？系统将在核验目标档案状态并创建保护副本后写入数据。'}
                        confirmLabel="继续选择文件"
                        busy={busy}
                        onCancel={()=>setPendingFileAction(null)}
                        onConfirm={()=>{
                          const action=pendingFileAction
                          setPendingFileAction(null)
                          void run(()=>client.file(action),'文件操作已完成')
                        }}
                      />
                    )}
                  </section>
                </>
              )}

              {tab==='帮助'&&(
                <>
                  <section className="bento-card">
                    <div className="bento-card-head">
                      <h3>快捷操作指南</h3>
                    </div>
                    <ul className="help-list">
                      <li>在「搜索 / 命令」中输入事项名称或 <code>YYYY-MM-DD</code> 日期，也可快速切换日 / 周、月度排期、时间轴，或浏览未来 7 天与全部 DDL。</li>
                      <li>日 / 周时间表支持直接拖动精确时段调整时间、拖动上下边缘调整时长，以及在空白时间格拖选新建；点击日期表头可切换单日与周视图。</li>
                      <li>月度排期与时间轴支持直接拖动事项条或首尾边缘调整排期跨度，拖动过程中按 <code>Esc</code> 可取消。</li>
                      <li>按住 <code>Ctrl</code> 点击可多选事项，按住 <code>Shift</code> 可连选区间，右键打开快捷菜单；全局与应用内快捷键可在「快捷键」页查看或自定义。</li>
                    </ul>
                  </section>

                  <section className="bento-card">
                    <div className="bento-card-head">
                      <div className="bento-head-left">
                        <h3>Desktop Calendar · v{v.productVersion}</h3>
                        {updateCheck&&(
                          <span className="status-pill" data-tone={updateCheck.newer?'accent':'ok'}>
                            {updateCheck.newer?`发现新版本 ${updateCheck.tag}`:'已是最新版本'}
                          </span>
                        )}
                      </div>
                    </div>
                    <p className="bento-desc">核心产品许可 · PolyForm-Noncommercial-1.0.0</p>
                    <div className="action-row">
                      {window.calendarSettings?.checkUpdate&&(
                        <button
                          type="button"
                          className="btn-primary btn-sm"
                          onClick={()=>void run(async()=>{
                            setUpdatePct(null)
                            const r=await client.checkUpdate()
                            if(r&&active.current)setUpdateCheck(r)
                            return r
                          },'版本检查完成')}
                        >
                          检查更新
                        </button>
                      )}
                      <button
                        type="button"
                        className="btn-secondary btn-sm"
                        onClick={()=>void run(async()=>{const r=await client.releases('current');if(active.current)setRelease(r)},'已读取本地更新记录')}
                      >
                        版本与更新日志
                      </button>
                      {window.calendarSettings?.projectHome&&(
                        <button type="button" className="btn-secondary btn-sm" onClick={()=>void run(async()=>client.home(),'已打开项目主页')}>
                          GitHub 项目主页
                        </button>
                      )}
                      {window.calendarSettings?.productUpdate&&(
                        <button
                          type="button"
                          className="btn-secondary btn-sm"
                          onClick={()=>{
                            if(confirm('退出桌面月历并打开独立修复工具（用于修复程序文件或重装当前版本）？'))void run(async()=>client.update(),'已打开修复工具')
                          }}
                        >
                          修复或重装…
                        </button>
                      )}
                    </div>
                    {updatePct!==null&&(
                      <div className="update-progress-wrap">
                        <div className="update-progress-head tabular-nums">
                          <span>正在下载并校验更新安装包…</span>
                          <span>{updatePct}%</span>
                        </div>
                        <div className="update-progress-track">
                          <div className="update-progress-fill" style={{width:`${Math.max(0,Math.min(100,updatePct))}%`}}/>
                        </div>
                      </div>
                    )}
                    {updateCheck&&(
                      <div className="release-viewer">
                        {!updateCheck.newer?(
                          <p className="bento-desc">
                            当前已是最新版本 v{updateCheck.current}（GitHub 最新正式版 {updateCheck.tag}）。检查期间月历、提醒与远程服务保持正常运行。
                          </p>
                        ):(
                          <>
                            <div className="action-row">
                              <span className="status-pill" data-tone="accent">发现新版本 {updateCheck.tag}</span>
                              <span className="bento-desc tabular-nums">
                                当前 v{updateCheck.current} → {updateCheck.tag}{updatePct!==null?` · 下载进度 ${updatePct}%`:''}
                              </span>
                              {window.calendarSettings?.installUpdate&&(
                                <button
                                  type="button"
                                  className="btn-primary btn-sm"
                                  onClick={()=>{
                                    if(!confirm(`确认下载并安装 ${updateCheck.tag}？下载与 SHA-256 校验期间月历继续运行；校验通过后将自动退出并启动更新器。`))return
                                    setUpdatePct(0)
                                    void run(async()=>{
                                      try{return await client.installUpdate(updateCheck.tag)}
                                      finally{if(active.current)setUpdatePct(null)}
                                    },'校验通过，正在启动更新器…')
                                  }}
                                >
                                  下载并安装更新
                                </button>
                              )}
                              <button type="button" className="btn-secondary btn-sm" onClick={()=>{setUpdateCheck(undefined);setUpdatePct(null);notice('')}}>
                                稍后再说
                              </button>
                            </div>
                            <pre className="release-notes">{updateCheck.notes||'此版本未附带详细说明。'}</pre>
                          </>
                        )}
                      </div>
                    )}
                    {release&&(
                      <div className="release-viewer">
                        <select
                          className="setting-select"
                          aria-label="版本"
                          value={release.current}
                          onChange={e=>{
                            const ver=e.target.value
                            void run(async()=>{const r=await client.releases(ver);if(active.current)setRelease(r)},'已读取')
                          }}
                        >
                          {release.versions.map(ver=><option key={ver} value={ver}>{ver}</option>)}
                        </select>
                        <pre className="release-notes">{release.notes}</pre>
                      </div>
                    )}
                  </section>
                </>
              )}

                  </div>
                </fieldset>
              </div>
            </form>
          )}

          <footer className="settings-footer">
            <output
              role="status"
              aria-live="polite"
              className="settings-status"
              data-tone={messageTone??(/失败|错误|无效|变化|未启动|未执行|未完成|无法|重试|待核对|停用|过多/.test(message)?'danger':/已保存|已即时应用|已将|已清除|已移除|已完成|通过|已复制|已读取|已重新读取|已取消|已重置|绑定完成|已解绑|当前已是最新版本|发现新版本|已打开|正在启动更新器/.test(message)?'ok':undefined)}
            >{message||(instantTab?'本页操作实时生效，无需关闭设置窗口':'')}</output>
            <div className="settings-footer-actions">
              <button
                type="button"
                className="btn-secondary"
                disabled={busy}
                onClick={()=>void run(client.read,'已重新读取',true)}
              >
                重新读取
              </button>
              {canSave&&(
                <button
                  type="submit"
                  form="settings-form"
                  className="btn-primary"
                  disabled={busy}
                >
                  应用修改
                </button>
              )}
            </div>
          </footer>
        </div>
      </div>
    </>
  )

  if(standalone){
    return <div className="settings-center" data-standalone="true" role="dialog" aria-label="设置中心">{content}</div>
  }

  return (
    <dialog className="settings-center" ref={box} aria-label="设置中心" onCancel={e=>{e.preventDefault();if(!busy)close()}}>
      {content}
    </dialog>
  )
}
