import {useEffect,useRef,useState,type CSSProperties,type ReactNode} from 'react'
import type {CompactInfo,DeadlineGroup} from './model'
import {ChevronDownIcon,MoreHorizontalIcon} from './icons'

export interface Layer {pinned:boolean;autoLower:boolean;maximized?:boolean}
declare global {
  interface Window {
    compactShell?:{act(action:string):void;onLayer(listener:(s:Layer)=>void):()=>void}
  }
}

export function useWindowLayer(){
  const [layer,setLayer]=useState<Layer>({pinned:false,autoLower:true})
  useEffect(()=>window.compactShell?.onLayer(setLayer),[])
  return layer
}

export function useCompactInfo(version:number,connected:boolean){
  const [info,setInfo]=useState<CompactInfo|null>(null)
  const [error,setError]=useState('')
  useEffect(()=>{
    if(!window.compactShell || !connected){setInfo(null);return}
    let active=true,timer:ReturnType<typeof setTimeout>
    async function read(){
      try{
        const value=await window.bridge.compactInfo()
        if(!active)return
        setInfo(value);setError('')
        if(value.nextBoundary)timer=setTimeout(read,Math.min(2147483647,Math.max(100,value.nextBoundary-Date.now()+50)))
      }catch(e){if(active){setInfo(null);setError(String(e))}}
    }
    void read()
    return ()=>{active=false;clearTimeout(timer)}
  },[version,connected])
  return {info,error}
}

export function IconButton({label,onClick,children,className,disabled,pressed}:{
  label:string
  onClick:()=>void
  children:ReactNode
  className?:string
  disabled?:boolean
  pressed?:boolean
}){
  return <button
    type="button"
    className={className}
    title={label}
    aria-label={label}
    aria-pressed={pressed}
    disabled={disabled}
    onClick={onClick}
  >{children}</button>
}

export function WindowMenu({theme,layer,canEdit,mode='compact',summaryClassName='icon-btn',changeTheme,pin,opacity,opacityLocked,onOpenSettings,onCategories,onUndo,onRedo}:{
  theme:string
  layer:Layer
  canEdit:boolean
  mode?:'compact'|'global'
  summaryClassName?:string
  changeTheme:()=>void
  pin:()=>void
  opacityLocked?:boolean
  opacity:()=>void
  onOpenSettings?:()=>void
  onCategories?:()=>void
  onUndo?:()=>void
  onRedo?:()=>void
}){
  const ref=useRef<HTMLDetailsElement>(null)
  useEffect(()=>{
    const closeOutside=(e:MouseEvent)=>{
      if(ref.current?.open && e.target instanceof Node && !ref.current.contains(e.target))ref.current.open=false
    }
    const closeEsc=(e:KeyboardEvent)=>{
      if(e.key==='Escape' && ref.current?.open)ref.current.open=false
    }
    document.addEventListener('click',closeOutside)
    document.addEventListener('keydown',closeEsc)
    return ()=>{document.removeEventListener('click',closeOutside);document.removeEventListener('keydown',closeEsc)}
  },[])
  const act=(action:string)=>{if(ref.current)ref.current.open=false;window.compactShell?.act(action)}
  const run=(fn?:()=>void)=>()=>{if(ref.current)ref.current.open=false;fn?.()}

  return <details ref={ref} className="window-menu">
    <summary className={summaryClassName} title="窗口菜单" aria-label="窗口菜单">
      <MoreHorizontalIcon size={14}/>
    </summary>
    <div role="menu" aria-label="窗口菜单" className="window-menu-panel">
      {/* First button MUST stay theme toggle for contract compatibility */}
      <button type="button" role="menuitem" className="window-menu-item" onClick={run(changeTheme)}>
        <span>主题 · {theme==='modern'?'Modern':'Slate'}</span>
        <kbd className="window-menu-kbd tw:tabular-nums">切换</kbd>
      </button>
      {onOpenSettings&&<button type="button" role="menuitem" className="window-menu-item" onClick={run(onOpenSettings)}><span>设置</span></button>}
      <button type="button" role="menuitem" className="window-menu-item" onClick={()=>act('switch')}>
        <span>{mode==='global'?'返回 Compact 挂件':'打开 Global 工作台'}</span>
      </button>
      <button type="button" role="menuitem" className="window-menu-item" onClick={()=>act('chat')}>
        <span>独立 AI 助理</span>
      </button>
      <hr/>
      {onCategories&&<button type="button" role="menuitem" className="window-menu-item" disabled={!canEdit} onClick={run(onCategories)}>
        <span>管理事项分类…</span>
      </button>}
      {onUndo&&<button type="button" role="menuitem" className="window-menu-item" disabled={!canEdit} onClick={run(onUndo)}>
        <span>撤销</span>
        <kbd className="window-menu-kbd tw:tabular-nums">Ctrl+Z</kbd>
      </button>}
      {onRedo&&<button type="button" role="menuitem" className="window-menu-item" disabled={!canEdit} onClick={run(onRedo)}>
        <span>重做</span>
        <kbd className="window-menu-kbd tw:tabular-nums">Ctrl+Y</kbd>
      </button>}
      <hr/>
      <button
        type="button"
        role="menuitem"
        className="window-menu-item"
        aria-pressed={layer.pinned}
        data-selected={layer.pinned?'true':undefined}
        onClick={run(pin)}
      >
        <span>{layer.pinned?'取消窗口置顶':'窗口置顶'}</span>
      </button>
      {mode==='compact'&&<button type="button" role="menuitem" className="window-menu-item" disabled={layer.pinned} onClick={()=>act('auto-lower')}>
        <span>{layer.autoLower?'切换为普通窗口':'启用桌面归位'}</span>
      </button>}
      <button type="button" role="menuitem" className="window-menu-item" disabled={opacityLocked} onClick={run(opacity)}>
        <span>切换窗口透明度</span>
      </button>
      <hr/>
      {'disconnect' in window.bridge&&<button type="button" role="menuitem" className="window-menu-item" onClick={()=>act('backend')}>
        <span>后端诊断</span>
      </button>}
      <button type="button" role="menuitem" className="window-menu-item menu-danger" onClick={()=>act('quit')}>
        <span>退出桌面月历</span>
      </button>
    </div>
  </details>
}

function formatCnMd(isoDateTime:string){
  const m=Number(isoDateTime.slice(5,7))
  const d=Number(isoDateTime.slice(8,10))
  return m && d ? `${m}月${d}日` : isoDateTime.slice(5,10)
}

function formatOverdueDays(isoEnd:string,nowDate?:string){
  const targetStr=isoEnd.slice(0,10)
  const baseStr=nowDate?.slice(0,10)
  if(!targetStr||!baseStr)return '已逾期'
  const t=Date.parse(targetStr+'T00:00:00Z')
  const n=Date.parse(baseStr+'T00:00:00Z')
  if(Number.isNaN(t)||Number.isNaN(n))return '已逾期'
  const diff=Math.round((n-t)/86400000)
  return diff>=1?`已逾期 ${diff} 天`:'已逾期'
}

export function Deadlines({group,title,variant='pinned',now,edit,onMore}:{
  group?:DeadlineGroup
  title:string
  variant?:'pinned'|'regular'|'inline'|'expanded'
  now?:string
  edit:(row:{id:string;kind:string})=>void
  onMore?:()=>void
}){
  if(!group?.total)return null

  const inline=variant==='inline'
  const rows=inline?group.rows.slice(0,3):group.rows
  const items=<div className="deadlines-list">
    {rows.map(r=>{
      const md=formatCnMd(r.end)
      const tierBadge=r.tier==='overdue'
        ? formatOverdueDays(r.end,now)
        : r.tier==='due_soon'
          ? '24h 内到期'
          : ''
      return <button
        type="button"
        key={r.id}
        className="deadline-row"
        data-tier={r.tier}
        style={{'--item-color':r.color} as CSSProperties}
        onClick={()=>edit({id:r.id,kind:'ddl'})}
      >
        <span className="deadline-row-main">
          <span className="deadline-marker" aria-hidden="true">◆</span>
          <span className="deadline-title" title={r.title}>{r.title}</span>
        </span>
        <span className="deadline-meta">
          {!inline&&<time dateTime={r.end} className="deadline-time tabular-nums">{md}</time>}
          {tierBadge&&<span className="deadline-badge tabular-nums">{tierBadge}</span>}
        </span>
      </button>
    })}
    {inline&&group.total>rows.length&&onMore&&(
      <button type="button" className="deadlines-inline-more" onClick={onMore}>
        查看全部 {group.total} 项紧急 DDL ›
      </button>
    )}
  </div>

  if(inline){
    return <section className="deadlines deadlines-pinned deadlines-inline" aria-label={title}>
      {items}
    </section>
  }

  if(variant==='regular'){
    return <details className="deadlines deadlines-regular">
      <summary className="deadlines-head">
        <span className="deadlines-title-wrap">
          <ChevronDownIcon size={12} className="deadlines-chevron"/>
          <h3>{title}</h3>
        </span>
        <span className="deadlines-count tabular-nums">{group.total} 项</span>
      </summary>
      {items}
    </details>
  }

  if(variant==='expanded'){
    return <section className="deadlines deadlines-regular deadlines-expanded" aria-label={title}>
      <div className="deadlines-head">
        <h3>{title}</h3>
        <span className="deadlines-count tabular-nums">{group.total} 项</span>
      </div>
      {items}
    </section>
  }

  return <section className="deadlines deadlines-pinned" aria-label={title}>
    <div className="deadlines-head">
      <h3>{title}</h3>
      <span className="deadlines-count tabular-nums">{group.total} 项</span>
    </div>
    {items}
  </section>
}
