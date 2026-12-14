import {useEffect,useRef,useState,type KeyboardEvent as ReactKeyboardEvent,type ReactNode} from 'react'
import './settings.css'
import {equal,type Cursor} from './model'
import {ReturnKeyIcon,SearchIcon} from './icons'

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
  const session=cursor?.session,seq=cursor?.seq

  function open(value:Group){
    setGroup(value);setPage(0);setText('');show(undefined);report('');setActiveIdx(0)
  }

  useEffect(()=>{
    const key=(event:KeyboardEvent)=>{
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
  },[shortcut])

  useEffect(()=>{
    if(group&&!dialog.current?.open)dialog.current?.showModal()
    if(group==='search')input.current?.focus()
  },[group])

  useEffect(()=>{
    if(!group||!session)return
    let live=true
    const timer=setTimeout(()=>{
      const api=window.bridge as typeof window.bridge & {commandSearch(p:{group:Group;text:string;page:string}):Promise<Page>}
      api.commandSearch({group,text:text.trim(),page:String(page)})
        .then(v=>{if(live){show(v);report('')}})
        .catch(e=>{if(live)report(String(e))})
    },text?120:0)
    return ()=>{live=false;clearTimeout(timer)}
  },[group,text,page,session,seq])

  const current=cursor&&found&&equal(cursor,found.cursor)?found:undefined
  const rows=current?.rows??[]

  useEffect(()=>{setActiveIdx(0)},[group,text,page,current])

  useEffect(()=>{
    if(!rows.length)return
    const el=listRef.current?.querySelector<HTMLElement>('[data-active="true"]')
    el?.scrollIntoView({block:'nearest'})
  },[activeIdx,current,rows.length])

  function runResult(r:Result){
    if(r.kind==='command'&&r.id==='ddl'){open('ddl');return}
    if(r.kind==='command'&&r.id==='date'){setText('');input.current?.focus();report('请输入 YYYY-MM-DD');return}
    setGroup(null);activate(r)
  }

  function handleKeyDown(e:ReactKeyboardEvent<HTMLDialogElement>){
    if(e.nativeEvent.isComposing)return
    if(e.key==='ArrowDown'){
      e.preventDefault()
      if(rows.length)setActiveIdx(i=>(i+1)%rows.length)
      return
    }
    if(e.key==='ArrowUp'){
      e.preventDefault()
      if(rows.length)setActiveIdx(i=>(i-1+rows.length)%rows.length)
      return
    }
    if(e.key==='Enter'){
      const target=e.target instanceof Element?e.target:null
      if(target?.closest('button')&&!target.closest('.palette-item'))return
      const picked=rows[activeIdx]??rows[0]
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
          className="command-palette settings-center"
          aria-label="搜索与快捷命令"
          onCancel={()=>setGroup(null)}
          onClick={e=>{if(e.target===dialog.current)setGroup(null)}}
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
                  onClick={()=>open(g)}
                >
                  {label}
                </button>
              ))}
            </nav>
            <button type="button" className="dialog-close" onClick={()=>setGroup(null)}>关闭</button>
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
                placeholder="搜索事项标题、输入 YYYY-MM-DD 或选择快捷命令…"
                maxLength={200}
                value={text}
                onChange={e=>{show(undefined);setText(e.target.value)}}
              />
            </div>
          )}

          <div className="palette-list" ref={listRef} role="listbox" aria-label="检索结果">
            {rows.map((r,idx)=>{
              const active=idx===activeIdx
              return (
                <button
                  key={r.kind+':'+r.id+':'+idx}
                  type="button"
                  role="option"
                  aria-selected={active}
                  className="palette-item"
                  data-active={active?'true':undefined}
                  data-kind={r.kind}
                  onMouseEnter={()=>setActiveIdx(idx)}
                  onClick={()=>runResult(r)}
                >
                  <span className="palette-item-bar" aria-hidden="true"/>
                  <span className="palette-item-main">
                    <span className="palette-item-top">
                      {r.tier&&<span className="palette-tier" data-tier={r.tier}>{tiers[r.tier]}</span>}
                      <span className="palette-item-title">{r.title}</span>
                    </span>
                    {r.kind==='command'&&<span className="palette-item-sub">快捷命令</span>}
                  </span>
                  <span className="palette-item-meta">
                    {r.date&&<span className="palette-item-date tabular-nums">{r.date}</span>}
                    <span className="palette-item-enter" aria-hidden="true"><ReturnKeyIcon size={13}/></span>
                  </span>
                </button>
              )
            })}
            {!error&&current&&!rows.length&&(
              <div className="palette-empty">
                {group==='search'?'未找到匹配的事项或快捷命令':'当前范围内暂无事项'}
              </div>
            )}
          </div>

          <footer className="palette-footer">
            <output role="status" aria-live="polite" className="palette-output tabular-nums" data-error={error?'true':undefined}>{statusMessage}</output>
            <div className="palette-footer-right">
              {group!=='search'&&(
                <nav className="palette-pager" aria-label="结果分页">
                  <button type="button" className="btn-secondary btn-xs" disabled={!page} onClick={()=>setPage(page-1)}>上一页</button>
                  <span className="palette-page-num tabular-nums">第 {page+1} 页</span>
                  <button type="button" className="btn-secondary btn-xs" disabled={!current?.more} onClick={()=>setPage(page+1)}>下一页</button>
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
