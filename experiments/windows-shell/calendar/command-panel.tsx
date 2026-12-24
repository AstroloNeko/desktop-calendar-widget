import {SelectionSlide} from './selection-slide'
import {useCallback,useEffect,useRef,useState,type KeyboardEvent as ReactKeyboardEvent,type ReactNode} from 'react'
import './command-panel.css'
import {equal,sameEra,type Cursor} from './model'
import {CloseIcon,ReturnKeyIcon,SearchIcon} from './icons'

type Group='search'|'ddl'|'week'
const tiers={overdue:'已逾期',due_soon:'24 小时内',future:'后续',completed:'已完成'}
const groups:[Group,string][]=[['search','搜索'],['week','未来 7 天'],['ddl','全部 DDL']]
type Result={tier?:keyof typeof tiers;kind:string;id:string;title:string;date:string}
type Page={rows:Result[];more:boolean;cursor:Cursor}
export type CommandTarget=(result:Result)=>void

export function CommandPanel({cursor,activate,shortcut='Ctrl+K',renderTrigger}:{cursor?:Cursor;activate:CommandTarget;shortcut?:string;renderTrigger?:(open:(group:Group)=>void)=>ReactNode}){
  const [group,setGroup]=useState<Group|null>(null),[text,setText]=useState(''),[page,setPage]=useState(0)
  const [found,show]=useState<Page>(),[error,report]=useState(''),[activeIdx,setActiveIdx]=useState(0)
  const dialog=useRef<HTMLDialogElement>(null),input=useRef<HTMLInputElement>(null),listRef=useRef<HTMLDivElement>(null)
  const previousFocus=useRef<HTMLElement|null>(null),isOpenRef=useRef(false),innerPress=useRef(false),reqSeq=useRef(0)
  const cursorRef=useRef(cursor)
  cursorRef.current=cursor

  const session=cursor?.session
  const seq=cursor?.seq
  const epoch=cursor?.epoch
  const revSession=cursor?.revision.session
  const revGen=cursor?.revision.generation

  const open=useCallback((value:Group)=>{
    if(!isOpenRef.current){
      const active=document.activeElement
      previousFocus.current=active instanceof HTMLElement&&!dialog.current?.contains(active)?active:null
      isOpenRef.current=true
    }
    innerPress.current=false
    setGroup(value);setPage(0);setText('');show(undefined);report('');setActiveIdx(0)
  },[])

  const closePanel=useCallback(()=>{
    if(!isOpenRef.current&&!dialog.current?.open)return
    isOpenRef.current=false
    innerPress.current=false
    reqSeq.current++
    const returnTo=previousFocus.current
    previousFocus.current=null
    if(dialog.current?.open)dialog.current.close()
    setGroup(null)
    if(returnTo&&returnTo!==document.body&&returnTo.isConnected){
      returnTo.focus({preventScroll:true})
    }
  },[])

  useEffect(()=>{
    const key=(event:KeyboardEvent)=>{
      if(event.isComposing||event.metaKey)return
      if(document.querySelector('dialog[open]')||event.target instanceof Element&&event.target.closest('.agent-chat'))return
      const combo=[event.ctrlKey?'Ctrl':'',event.altKey?'Alt':'',event.shiftKey?'Shift':'',event.key.toUpperCase()].filter(Boolean).join('+')
      if(shortcut.split(', ').includes(combo)){event.preventDefault();open('search')}
    }
    const command=()=>open('search')
    const openDdl=()=>open('ddl')
    window.addEventListener('calendar-search',command)
    window.addEventListener('calendar-ddl',openDdl)
    if(!window.calendarSettings)window.addEventListener('keydown',key)
    return ()=>{window.removeEventListener('calendar-search',command);window.removeEventListener('calendar-ddl',openDdl);window.removeEventListener('keydown',key)}
  },[shortcut,open])

  useEffect(()=>()=>{
    isOpenRef.current=false
    if(dialog.current?.open)dialog.current.close()
  },[])

  useEffect(()=>{
    if(!group)return
    const el=dialog.current
    const opening=Boolean(el&&!el.open)
    if(opening&&el)el.showModal()
    if(group==='search')input.current?.focus()
    else if(opening)el?.querySelector<HTMLElement>('.palette-tab[aria-pressed="true"]')?.focus()
  },[group])

  useEffect(()=>{
    if(!group||!session)return
    let live=true
    const ticket=++reqSeq.current
    const timer=setTimeout(()=>{
      const api=window.bridge as typeof window.bridge & {commandSearch(p:{group:Group;text:string;page:string}):Promise<Page>}
      api.commandSearch({group,text:text.trim(),page:String(page)})
        .then(v=>{
          if(!live||ticket!==reqSeq.current)return
          const latest=cursorRef.current
          if(latest&&!equal(latest,v.cursor)&&sameEra(latest,v.cursor)&&
            (v.cursor.seq<latest.seq||(v.cursor.seq===latest.seq&&v.cursor.revision.generation<latest.revision.generation))){
            return
          }
          show(v);report('')
        })
        .catch(e=>{if(live&&ticket===reqSeq.current)report(String(e))})
    },text.trim()?120:0)
    return ()=>{live=false;clearTimeout(timer)}
  },[group,text,page,session,seq,epoch,revSession,revGen])

  const current=cursor&&found&&equal(cursor,found.cursor)?found:undefined
  const rows=current?.rows??[]
  const safeActiveIdx=rows.length?Math.min(activeIdx,rows.length-1):0

  useEffect(()=>{setActiveIdx(0)},[group,text,page,current])

  useEffect(()=>{
    if(!rows.length)return
    const el=listRef.current?.querySelector<HTMLElement>('[data-active="true"]')
    el?.scrollIntoView({block:'nearest'})
  },[safeActiveIdx,current,rows.length])

  function runResult(r:Result){
    if(r.kind==='command'&&r.id==='ddl'){open('ddl');return}
    if(r.kind==='command'&&r.id==='date'){
      show(undefined);setText('');setPage(0);setActiveIdx(0);input.current?.focus();report('请输入 YYYY-MM-DD');return
    }
    isOpenRef.current=false
    innerPress.current=false
    reqSeq.current++
    previousFocus.current=null
    if(dialog.current?.open)dialog.current.close()
    setGroup(null)
    activate(r)
  }

  function clearSearch(){
    show(undefined)
    report('')
    setText('')
    setPage(0)
    setActiveIdx(0)
    input.current?.focus()
  }

  function selectTab(g:Group){
    if(g===group){
      if(g==='search')input.current?.focus()
      return
    }
    open(g)
  }

  function handleKeyDown(e:ReactKeyboardEvent<HTMLDialogElement>){
    if(e.nativeEvent.isComposing)return
    if(e.key==='Escape'){
      e.preventDefault()
      closePanel()
      return
    }
    if(e.key==='ArrowDown'){
      e.preventDefault()
      if(!rows.length)return
      const next=(safeActiveIdx+1)%rows.length
      setActiveIdx(next)
      if(document.activeElement!==input.current){
        requestAnimationFrame(()=>listRef.current?.querySelector<HTMLElement>(`#palette-opt-${next}`)?.focus({preventScroll:true}))
      }
      return
    }
    if(e.key==='ArrowUp'){
      e.preventDefault()
      if(!rows.length)return
      const next=(safeActiveIdx-1+rows.length)%rows.length
      setActiveIdx(next)
      if(document.activeElement!==input.current){
        requestAnimationFrame(()=>listRef.current?.querySelector<HTMLElement>(`#palette-opt-${next}`)?.focus({preventScroll:true}))
      }
      return
    }
    if(e.key==='Enter'){
      const target=e.target instanceof Element?e.target:null
      if(target?.closest('button')&&!target.closest('.palette-item')&&!target.closest('.palette-tab[aria-pressed="true"]'))return
      const picked=rows[safeActiveIdx]??rows[0]
      if(picked){
        e.preventDefault()
        runResult(picked)
      }
    }
  }

  const statusMessage=error||(current?(!rows.length?'暂无结果':`${rows.length} 条结果`):'正在检索…')

  return (
    <>
      {renderTrigger?renderTrigger(open):(
        <button type="button" className="palette-trigger" onClick={()=>open('search')}>
          <SearchIcon size={13}/>搜索 / 命令
        </button>
      )}
      {group&&(
        <dialog
          ref={dialog}
          className="command-palette"
          aria-label="搜索与快捷命令"
          onCancel={e=>{e.preventDefault();closePanel()}}
          onMouseDown={e=>{innerPress.current=e.target!==dialog.current}}
          onClick={e=>{
            const wasInner=innerPress.current
            innerPress.current=false
            if(!wasInner&&e.target===dialog.current)closePanel()
          }}
          onKeyDown={handleKeyDown}
        >
          <header className="palette-header">
            <nav className="palette-tabs" aria-label="视图切换">
              {groups.map(([g,label])=>(
                <button
                  key={g}
                  type="button"
                  className="palette-tab"
                  aria-pressed={group===g}
                  onClick={()=>selectTab(g)}
                >
                  {label}
                </button>
              ))}
              <SelectionSlide value={group}/>
            </nav>
            <button type="button" className="dialog-close" onClick={closePanel}>关闭</button>
          </header>

          {group==='search'&&(
            <div className="palette-search-bar">
              <SearchIcon size={15} className="palette-search-icon"/>
              <input
                ref={input}
                name="commandSearch"
                type="text"
                autoComplete="off"
                className="palette-input"
                aria-label="搜索事项、日期或命令"
                aria-controls="command-palette-list"
                aria-activedescendant={rows.length?`palette-opt-${safeActiveIdx}`:undefined}
                placeholder="搜索事项标题、输入 YYYY-MM-DD 或选择快捷命令…"
                maxLength={200}
                value={text}
                onChange={e=>{show(undefined);setPage(0);setText(e.target.value)}}
              />
              {text&&(
                <button
                  type="button"
                  className="palette-clear"
                  aria-label="清空搜索"
                  title="清空搜索"
                  onClick={clearSearch}
                >
                  <CloseIcon size={12}/>
                </button>
              )}
            </div>
          )}

          <div id="command-palette-list" className="palette-list" ref={listRef} role="listbox" aria-label="检索结果">
            {rows.map((r,idx)=>{
              const active=idx===safeActiveIdx
              return (
                <button
                  key={r.kind+':'+r.id+':'+idx}
                  id={`palette-opt-${idx}`}
                  type="button"
                  role="option"
                  aria-selected={active}
                  className="palette-item"
                  data-active={active?'true':undefined}
                  data-kind={r.kind}
                  data-tier={r.tier}
                  onMouseEnter={()=>setActiveIdx(idx)}
                  onFocus={()=>setActiveIdx(idx)}
                  onClick={()=>runResult(r)}
                >
                  <span className="palette-item-bar" aria-hidden="true"/>
                  <span className="palette-item-main">
                    <span className="palette-item-top">
                      {r.tier&&<span className="palette-tier" data-tier={r.tier}>{tiers[r.tier]}</span>}
                      <span className="palette-item-title">{r.title}</span>
                    </span>
                    {r.kind==='command'&&<span className="palette-item-sub">快捷命令</span>}
                    {r.kind==='date'&&<span className="palette-item-sub">日期导航</span>}
                  </span>
                  <span className="palette-item-meta">
                    {r.date&&<span className="palette-item-date tabular-nums">{r.date}</span>}
                    <span className="palette-item-enter" aria-hidden="true"><ReturnKeyIcon size={13}/></span>
                  </span>
                </button>
              )
            })}
            {error&&!rows.length&&(
              <div className="palette-empty palette-state" data-tone="error" role="alert">
                {error}
              </div>
            )}
            {!error&&!current&&(
              <div className="palette-empty palette-state">
                正在检索…
              </div>
            )}
            {!error&&current&&!rows.length&&(
              <div className="palette-empty palette-state">
                {group==='search'?'未找到匹配的事项或快捷命令':'当前范围内暂无事项'}
              </div>
            )}
          </div>

          <footer className="palette-footer">
            <output role="status" aria-live="polite" className="palette-output tabular-nums" data-error={error?'true':undefined}>{statusMessage}</output>
            <div className="palette-footer-right">
              {(group!=='search'||page>0||current?.more)&&(
                <nav className="palette-pager" aria-label="结果分页">
                  <button
                    type="button"
                    className="btn-secondary btn-xs"
                    disabled={!page}
                    onClick={()=>{show(undefined);setPage(p=>Math.max(0,p-1))}}
                  >上一页</button>
                  <span className="palette-page-num tabular-nums">第 {page+1} 页</span>
                  <button
                    type="button"
                    className="btn-secondary btn-xs"
                    disabled={!current?.more}
                    onClick={()=>{show(undefined);setPage(p=>p+1)}}
                  >下一页</button>
                </nav>
              )}
              <span className="palette-hints">↑↓ 选择 · Enter 打开 · Esc 关闭</span>
            </div>
          </footer>
        </dialog>
      )}
    </>
  )
}
