import {useEffect,useRef,useState} from 'react'
import {AlertTriangleIcon,ClockIcon,CloseIcon,TrashIcon} from './icons'
import type {Request} from './editor-client'
import {equal,type Cursor} from './model'
import {initialDraft,type Draft,type EditorAPI,type EditorOptions} from './time-editor-client'
import {TimeEditor} from './time-editor'

import {timeSession,type TimeSession} from './time-session'
import type {Proposal} from './time-gesture'
declare global {interface Window {timeDesktop:EditorAPI & {
  session?:()=>TimeSession|null
  read:(p:{cursor:Cursor;eventId:null})=>Promise<{cursor:Cursor;eventId:null;draft:null}&EditorOptions>
  grid:(p:Proposal&{cursor:Cursor})=>Promise<{cursor:Cursor;draft:Draft}>
  remove:(p:{cursor:Cursor;eventId:string;confirm:true;operation:string})=>Promise<{
    cursor:Cursor;changed:boolean;replayed:boolean;committedRevision:number}>
}}}

export default function TimeDialog({request,close,initial}:{request:Request;close:()=>void;initial?:Draft}){
  const dialog=useRef<HTMLDialogElement>(null)
  const {cursor,day,id,endDay}=request
  const eventId=id==='new'?null:id
  const zone=timeSession(cursor)?.zone??Intl.DateTimeFormat().resolvedOptions().timeZone
  const [data,set]=useState<{draft:Draft;legacy?:boolean;options?:EditorOptions}|null>(null)
  const [readError,fail]=useState('')
  const [message,report]=useState('')
  const locked=useRef(false)
  const [writing,setWriting]=useState(false)
  function writePending(value:boolean){
    locked.current=value
    setWriting(value)
  }
  function dismiss(){
    if(!locked.current)close()
  }
  async function remove(){
    if(!eventId||!request.deleting||locked.current||message)return
    writePending(true)
    const operation=crypto.randomUUID()
    report('正在核对…')
    try{
      const result=await window.timeDesktop.remove({cursor,eventId,confirm:true,operation})
      const c=result.cursor
      if(result.changed&&!result.replayed&&c.session===cursor.session&&c.epoch===cursor.epoch&&
         c.seq===cursor.seq+1&&c.revision.generation===cursor.revision.generation+1&&
         c.revision.generation===result.committedRevision){close();return}
    }catch{/* Never replay a deletion with an uncertain outcome. */}
    writePending(false)
    report('请核对删除结果，勿重复提交。操作号 '+operation)
  }
  useEffect(()=>{
    const node=dialog.current!
    const prior=document.activeElement
    node.showModal()
    let active=true
    const read=eventId===null?window.timeDesktop.read({cursor,eventId:null}):window.timeDesktop.read({cursor,eventId})
    read.then(value=>{
      if(value.eventId!==eventId||!equal(value.cursor,cursor))throw Error('stale_cursor')
      if(!active)return
      if(eventId!==null&&!value.draft)throw Error('missing_event')
      const draft=initial??(eventId===null?initialDraft(day,zone):value.draft!)
      if(!initial&&!eventId&&endDay&&'endDate' in draft.placement)draft.placement.endDate=endDay
      const {categories,details,reminder,remindersEnabled}=value
      const options=categories&&reminder&&typeof remindersEnabled==='boolean'?
        {categories,details,reminder,remindersEnabled}:undefined
      set({draft,options,legacy:'legacy' in value&&value.legacy})
    }).catch(error=>{
      if(!active)return
      const code=error instanceof Error?error.message:''
      if(code==='workday_edit_required')fail('此事项会跳过非工作日，当前编辑器暂不支持修改。原安排已保留。')
      else if(code==='unsupported_placement'||code==='series_read_only')
        fail('当前编辑器暂不支持修改这类安排。可在日周时间表中查看详情。')
      else fail('无法读取事项，请刷新后重试。')
    })
    return ()=>{
      active=false
      node.close()
      if(prior instanceof HTMLElement&&prior.isConnected&&document.activeElement===document.body)
        prior.focus({preventScroll:true})
    }
  },[cursor,eventId,day,endDay,initial,zone])
  const compact=!data||Boolean(request.deleting)
  // A disabled submit button can lose focus. Repeated native close requests
  // may be non-cancelable, so suspend them for the entire write and readback.
  return <dialog className="te-desktop-dialog" ref={dialog} data-compact={compact?'true':undefined}
    closedby={writing?'none':'closerequest'}
    data-deleting={request.deleting?'true':undefined}
    onKeyDown={e=>{
      if(e.key!=='Escape'||e.nativeEvent.isComposing||e.defaultPrevented)return
      e.preventDefault()
      e.stopPropagation()
      dismiss()
    }}
    onCancel={e=>{e.preventDefault();dismiss()}}
    onClose={e=>{
      const node=e.currentTarget
      if(dialog.current!==node||node.open)return
      // The browser can close a modal independently of React. A pending
      // transaction must stay visible until its result can be checked.
      if(locked.current)node.showModal()
      else close()
    }}>
    {data&&request.deleting?<div className="te-editor">
      <header className="te-header">
        <div className="te-title-wrap">
          <span className="te-title-icon te-title-icon-danger" aria-hidden="true"><TrashIcon size={14}/></span>
          <h2>删除整个事项「{data.draft.title}」？</h2>
        </div>
        <button type="button" className="te-close-btn" aria-label="关闭" title="关闭" disabled={writing} onClick={dismiss}>
          <CloseIcon size={13}/>
        </button>
      </header>
      <div className="te-body">
        <div className="te-delete-box">
          <AlertTriangleIcon size={15} className="te-banner-icon"/>
          <p role="status">{message||'跨日安排及关联截止会一起删除。'}</p>
        </div>
      </div>
      <footer className="te-footer">
        <button type="button" className="te-btn-secondary" disabled={writing} onClick={dismiss}>关闭</button>
        <button type="button" className="te-btn-danger" disabled={!!message} onClick={()=>void remove()}>确认删除</button>
      </footer>
    </div>:data?<TimeEditor api={window.timeDesktop} cursor={cursor} eventId={eventId} initial={data.draft}
      zone={zone} legacy={data.legacy} options={data.options} close={dismiss} saved={close} onSaving={writePending}/>:
      <div className="te-editor">
        <header className="te-header">
          <div className="te-title-wrap">
            <span className="te-title-icon" aria-hidden="true"><ClockIcon size={14}/></span>
            <h2>{eventId?'编辑事项':'新增事项'}</h2>
          </div>
          <button type="button" className="te-close-btn" aria-label="关闭" title="关闭" onClick={close}>
            <CloseIcon size={13}/>
          </button>
        </header>
        <div className="te-state-body">
          {readError
            ? <p className="te-alert" role="alert"><AlertTriangleIcon size={14} className="te-banner-icon"/><span>{readError}</span></p>
            : <p className="te-loading-text">正在读取…</p>}
        </div>
        <footer className="te-footer">
          <button type="button" className="te-btn-secondary" onClick={close}>关闭</button>
        </footer>
      </div>}
  </dialog>
}
