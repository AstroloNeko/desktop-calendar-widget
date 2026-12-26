import {useEffect,useRef,useState} from 'react'
import {AlertTriangleIcon,ClockIcon,CloseIcon,TrashIcon} from './icons'
import type {Request} from './editor-client'
import {equal,type Cursor} from './model'
import {initialDraft,type Draft,type EditorAPI} from './time-editor-client'
import {TimeEditor} from './time-editor'

import {timeSession,type TimeSession} from './time-session'
import type {Proposal} from './time-gesture'
declare global {interface Window {timeDesktop:EditorAPI & {
  session?:()=>TimeSession|null
  grid:(p:Proposal&{cursor:Cursor})=>Promise<{cursor:Cursor;draft:Draft}>
  remove:(p:{cursor:Cursor;eventId:string;confirm:true;operation:string})=>Promise<{
    cursor:Cursor;changed:boolean;replayed:boolean;committedRevision:number}>
}}}

export default function TimeDialog({request,close,initial}:{request:Request;close:()=>void;initial?:Draft}){
  const dialog=useRef<HTMLDialogElement>(null)
  const {cursor,day,id,endDay}=request
  const eventId=id==='new'?null:id
  const zone=timeSession(cursor)?.zone??Intl.DateTimeFormat().resolvedOptions().timeZone
  const [data,set]=useState<{draft:Draft;legacy?:boolean}|null>(null)
  const [failed,fail]=useState(false)
  const [message,report]=useState('')
  const locked=useRef(false)
  async function remove(){
    if(!eventId||!request.deleting||locked.current)return
    locked.current=true
    const operation=crypto.randomUUID()
    report('正在核对…')
    try{
      const result=await window.timeDesktop.remove({cursor,eventId,confirm:true,operation})
      const c=result.cursor
      if(result.changed&&!result.replayed&&c.session===cursor.session&&c.epoch===cursor.epoch&&
         c.seq===cursor.seq+1&&c.revision.generation===cursor.revision.generation+1&&
         c.revision.generation===result.committedRevision){close();return}
    }catch{/* Never replay a deletion with an uncertain outcome. */}
    report('请核对删除结果，勿重复提交。操作号 '+operation)
  }
  useEffect(()=>{
    const node=dialog.current!
    const prior=document.activeElement
    node.showModal()
    let active=true
    if(initial)set({draft:initial})
    else if(eventId===null){
      const draft=initialDraft(day,zone)
      if(endDay&&draft.placement.kind==='date')draft.placement.endDate=endDay
      set({draft})
    }
    else window.timeDesktop.read({cursor,eventId}).then(value=>{
      if(value.eventId!==eventId||!equal(value.cursor,cursor))throw Error('stale_cursor')
      if(active)set(value)
    }).catch(()=>{if(active)fail(true)})
    return ()=>{
      active=false
      node.close()
      if(prior instanceof HTMLElement&&prior.isConnected&&document.activeElement===document.body)
        prior.focus({preventScroll:true})
    }
  },[cursor,eventId,day,endDay,initial])
  const compact=!data||Boolean(request.deleting)
  return <dialog className="te-desktop-dialog" ref={dialog} data-compact={compact?'true':undefined}
    data-deleting={request.deleting?'true':undefined} onCancel={e=>e.preventDefault()}>
    {data&&request.deleting?<div className="te-editor">
      <header className="te-header">
        <div className="te-title-wrap">
          <span className="te-title-icon te-title-icon-danger" aria-hidden="true"><TrashIcon size={14}/></span>
          <h2>删除整个事项「{data.draft.title}」？</h2>
        </div>
        <button type="button" className="te-close-btn" aria-label="关闭" title="关闭" onClick={close}>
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
        <button type="button" className="te-btn-secondary" onClick={close}>关闭</button>
        <button type="button" className="te-btn-danger" disabled={!!message} onClick={()=>void remove()}>确认删除</button>
      </footer>
    </div>:data?<TimeEditor api={window.timeDesktop} cursor={cursor} eventId={eventId} initial={data.draft}
      zone={zone} legacy={data.legacy} close={close} saved={close}/>:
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
          {failed
            ? <p className="te-alert" role="alert"><AlertTriangleIcon size={14} className="te-banner-icon"/><span>无法读取事项，请刷新后重试。</span></p>
            : <p className="te-loading-text">正在读取…</p>}
        </div>
        <footer className="te-footer">
          <button type="button" className="te-btn-secondary" onClick={close}>关闭</button>
        </footer>
      </div>}
  </dialog>
}
