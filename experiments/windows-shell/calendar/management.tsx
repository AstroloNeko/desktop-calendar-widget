import {scheduleGhost} from './schedule-ghost'
import {lazy,Suspense,useCallback,useEffect,useRef,useState,type MouseEvent,type PointerEvent} from 'react'
import {equal,type Cursor} from './model'
import './editor.css'
import {history,quickAdd,save,schedule,scheduleErrorMessage,type Kind,type QuickAddOptions,type Request} from './editor-client'
import {CheckIcon,ClockIcon,CloseIcon,EditIcon,ListChecksIcon,TrashIcon} from './icons'
const Editor=lazy(()=>import('./editor'))
import {timeSession} from './time-session'
const TimeDialog=lazy(()=>import('./time-desktop-editor'))
const target=(el:EventTarget)=>el instanceof Element?el.closest<HTMLElement>('[data-record]'):null
function cellAt(x:number,y:number){
  const hit=document.elementFromPoint(x,y)
  if(hit?.closest('.axis-name'))return ''
  const grid=hit?.closest('.flow-week,.axis')
  if(!grid)return ''
  const cells=Array.from(grid.querySelectorAll<HTMLElement>('[data-axis-day]'))
  for(const cell of cells){
    const rect=cell.getBoundingClientRect()
    if(x>=rect.left&&x<rect.right)return {cell,rect}
  }
  for(const cell of cells){
    const rect=cell.getBoundingClientRect()
    if(x>=rect.left-0.5&&x<=rect.right+0.5)return {cell,rect}
  }
  return ''
}
export function useManagement(cursor:Cursor|undefined,day:string,report:(s:string)=>void,scope=''){
  const [request,setRequest]=useState<Request|null>(null)
  const [ids,setIds]=useState<string[]>([]),[menu,setMenu]=useState<{request:Request;done:boolean;x:number;y:number}|null>(null)
  const anchorId=useRef(''), menuRef=useRef<HTMLDivElement>(null)
  const drag=useRef<AbortController|null>(null),pending=useRef(false),suppress=useRef(false)
  const mounted=useRef(true),activeGhost=useRef<ReturnType<typeof scheduleGhost>|null>(null)
  const abortReason=useRef<''|'stale'>(''),prevCursor=useRef<Cursor|undefined>(cursor)
  const suppressTimer=useRef<ReturnType<typeof setTimeout>|null>(null)
  const root=useRef<HTMLElement>(null)
  const live=useRef({cursor,day,report});live.current={cursor,day,report}
  const open=useCallback((kind:Kind,id='new',selected?:string[])=>{
    const {cursor,day}=live.current
    if(cursor)setRequest({kind,id,day,cursor,ids:selected})
    setMenu(null)
  },[])
  const removeRow=useCallback((row:{id:string;kind:string})=>{
    const {cursor,day}=live.current
    if(cursor)setRequest({kind:['habit','todo'].includes(row.kind)?'routine':'event',id:row.id,day,cursor,deleting:true})
  },[])
  const openRow=useCallback((row:{kind:string;id:string})=>open(['habit','todo'].includes(row.kind)?'routine':'event',row.id),[open])
  const toggleDone=useCallback(async(row:{kind:string;id:string;done:number[]},dayIndex:number)=>{
    const {cursor,day,report}=live.current
    if(!cursor||pending.current)return
    const routine=['habit','todo'].includes(row.kind)
    const done=row.done.includes(dayIndex)
    const req:Request={kind:routine?'routine':'event',id:row.id,day,cursor}
    pending.current=true
    try{
      const result=routine?await save('completeRoutine',req,{day,done:!done})
        :await save('bulkEvents',req,{ids:[row.id],action:'complete',done:!done})
      return result.changed
    }catch(e){report(String(e))}finally{pending.current=false}
  },[])
  const clearSelection=useCallback(()=>setIds([]),[])
  useEffect(()=>{
    mounted.current=true
    return ()=>{
      mounted.current=false
      drag.current?.abort()
      activeGhost.current?.finish(false)
      activeGhost.current=null
      if(suppressTimer.current)clearTimeout(suppressTimer.current)
    }
  },[])
  useEffect(()=>{
    anchorId.current='';setIds(old=>old.length?[]:old);setMenu(null)
    if(drag.current&&!drag.current.signal.aborted){
      if(prevCursor.current&&(!cursor||!equal(prevCursor.current,cursor)))abortReason.current='stale'
      drag.current.abort()
      abortReason.current=''
    }
    prevCursor.current=cursor
  },[cursor?.session,cursor?.epoch,cursor?.seq,cursor?.revision?.generation,day,scope])
  useEffect(()=>{
    if(!ids.length||!root.current)return
    const selectors=ids.map(id=>'[data-entity="event"][data-record="'+CSS.escape(id)+'"]')
    const elements=root.current.querySelectorAll(selectors.join(','))
    elements.forEach(el=>el.setAttribute('data-multiple',''))
    return ()=>elements.forEach(el=>el.removeAttribute('data-multiple'))
  },[ids])
  const runHistory=useCallback(async(action:'undo'|'redo')=>{
    const {cursor,report}=live.current
    if(!cursor||pending.current)return
    pending.current=true
    try{const result=await history(action,cursor);report(result.changed?'':'暂无可执行的历史操作')}
    catch(e){report(String(e))}finally{pending.current=false}
  },[])
  useEffect(()=>{
    const key=(e:KeyboardEvent)=>{
      if(request||e.target instanceof Element&&e.target.closest('input,textarea,select,[contenteditable=true]'))return
      if(e.key==='Escape'){drag.current?.abort();setMenu(null);setIds([])}
      if(!window.calendarSettings&&(e.ctrlKey||e.metaKey)&&['z','y'].includes(e.key.toLowerCase())){
        e.preventDefault();void runHistory(e.shiftKey||e.key.toLowerCase()==='y'?'redo':'undo')
      }
    }
    window.addEventListener('keydown',key)
    return ()=>window.removeEventListener('keydown',key)
  },[request,runHistory])
  function toggle(id:string){anchorId.current=id;setIds(old=>old.includes(id)?old.filter(x=>x!==id):[...old,id])}
  function click(e:MouseEvent){
    if(suppress.current){suppress.current=false;e.preventDefault();e.stopPropagation();return}
    const row=target(e.target)
    if(row?.dataset.entity==='event'&&(e.ctrlKey||e.metaKey||e.shiftKey)){e.preventDefault();e.stopPropagation()
      const id=row.dataset.record!
      if(e.shiftKey){
        const container=row.closest('.axis,.flow,.agenda')??root.current
        const order=[...new Set(Array.from(container?.querySelectorAll<HTMLElement>('[data-entity="event"]')??[],el=>el.dataset.record!))]
        const dest=order.indexOf(id),source=order.indexOf(anchorId.current),start=source<0?dest:source
        const range=order.slice(Math.min(start,dest),Math.max(start,dest)+1)
        setIds(old=>[...new Set([...(e.ctrlKey||e.metaKey?old:[]),...range])])
        if(source<0)anchorId.current=id
      }else toggle(id)
    }else if(row){anchorId.current=row.dataset.record!;setIds([])}
    if(menu&&!((e.target as Element).closest('.record-menu')))setMenu(null)
  }
  useEffect(()=>{
    if(!menu)return
    menuRef.current?.querySelector<HTMLButtonElement>('[role="menuitem"]')?.focus()
    const closeOutside=(e:globalThis.MouseEvent)=>{
      if(menuRef.current&&e.target instanceof Node&&!menuRef.current.contains(e.target))setMenu(null)
    }
    const closeKey=(e:KeyboardEvent)=>{
      if(e.key==='Escape'){e.stopPropagation();setMenu(null)}
    }
    document.addEventListener('mousedown',closeOutside,true)
    document.addEventListener('click',closeOutside,true)
    window.addEventListener('keydown',closeKey,true)
    return ()=>{
      document.removeEventListener('mousedown',closeOutside,true)
      document.removeEventListener('click',closeOutside,true)
      window.removeEventListener('keydown',closeKey,true)
    }
  },[menu])
  function context(e:MouseEvent){
    const row=target(e.target);if(!row)return
    if(!cursor)return
    e.preventDefault()
    const x=Math.max(8,Math.min(e.clientX,window.innerWidth-172))
    const y=Math.max(8,Math.min(e.clientY,window.innerHeight-208))
    setMenu({request:{kind:row.dataset.entity as Kind,id:row.dataset.record!,day,cursor},done:row.dataset.done==='true',x,y})
  }
  function pointer(e:PointerEvent){
    const record=target(e.target)
    const emptyWeek=e.target instanceof Element?e.target.closest<HTMLElement>('.flow-week'):null
    const el=record??emptyWeek
    suppress.current=false
    if(suppressTimer.current){clearTimeout(suppressTimer.current);suppressTimer.current=null}
    if(!cursor||pending.current||(!el||record&&!record.dataset.schedule)||e.button!==0||e.ctrlKey||e.metaKey||e.shiftKey)return
    const start=cellAt(e.clientX,e.clientY)
    if(!start)return
    const anchor=start.cell.dataset.axisDay!
    const box=el.getBoundingClientRect(),origin=[e.clientX,e.clientY],id=e.pointerId
    const handle=e.target instanceof Element?e.target.closest<HTMLElement>('.flow-resize-edge,.axis-resize-edge'):null
    const edgePx=Math.min(6,Math.max(3,Math.floor(box.width*0.25)))
    const edge=el.dataset.start==='true'&&(handle?.classList.contains('is-start')||e.clientX-box.left<=edgePx)?'start':
      el.dataset.end==='true'&&(handle?.classList.contains('is-end')||box.right-e.clientX<=edgePx)?'end':'move'
    const source={kind:'event' as const,id:record?.dataset.record??'new',day,cursor}
    drag.current?.abort()
    const controller=new AbortController(), options={signal:controller.signal}
    drag.current=controller
    let active=false,last='',frame=0
    const capture=record??(e.target as Element)
    capture.setPointerCapture(id)
    let ghost:ReturnType<typeof scheduleGhost>|undefined
    let handlingRelease=false
    const show=(x:number,y:number)=>{
      if(!active&&Math.hypot(x-origin[0],y-origin[1])<5)return
      active=true
      const hit=cellAt(x,y)
      last=hit?hit.cell.dataset.axisDay!:''
      if(record){
        ghost??=(activeGhost.current=scheduleGhost(record,box,edge,origin,start.rect))
        ghost.move(x,y,hit||null)
      }else el.dataset.preview=last||'移出区域'
    }
    controller.signal.addEventListener('abort',()=>{
      cancelAnimationFrame(frame)
      if(!handlingRelease){
        const stale=active&&abortReason.current==='stale'
        ghost?.finish(false,stale?{rejected:true}:undefined)
        if(ghost&&activeGhost.current===ghost)activeGhost.current=null
        if(stale)live.current.report(scheduleErrorMessage(new Error('stale_cursor')))
      }
      suppress.current=active
      if(active){
        if(suppressTimer.current)clearTimeout(suppressTimer.current)
        suppressTimer.current=setTimeout(()=>{suppress.current=false;suppressTimer.current=null},0)
      }
      delete el.dataset.preview
      if(capture.hasPointerCapture(id))capture.releasePointerCapture(id)
    })
    window.addEventListener('pointermove',ev=>{if(ev.pointerId===id){cancelAnimationFrame(frame);frame=requestAnimationFrame(()=>show(ev.clientX,ev.clientY))}},options)
    window.addEventListener('pointerup',ev=>{
      if(ev.pointerId!==id)return
      show(ev.clientX,ev.clientY)
      const droppedOutside=active&&!last
      const moved=active&&!!last&&last!==anchor
      const cursorValid=!!(live.current.cursor&&equal(source.cursor,live.current.cursor))
      handlingRelease=!!(record&&active&&(droppedOutside||moved))
      controller.abort()
      if(record&&droppedOutside){
        ghost?.finish(false,{rejected:true})
        if(ghost&&activeGhost.current===ghost)activeGhost.current=null
        live.current.report('已移出可放置区域，已恢复原位。')
        return
      }
      if(!moved)return
      if(!cursorValid){
        if(record){
          ghost?.finish(false,{rejected:true})
          if(ghost&&activeGhost.current===ghost)activeGhost.current=null
          live.current.report(scheduleErrorMessage(new Error('stale_cursor')))
        }
        return
      }
      if(!record){
        const [first,end]=[anchor,last].sort()
        setRequest({...source,day:first,endDay:end})
        return
      }
      pending.current=true
      live.current.report('')
      ghost?.wait()
      void schedule(source,edge,anchor,last).then(changed=>{
        if(!mounted.current)return
        if(changed){
          live.current.report('')
          ghost?.finish(true)
        }else{
          ghost?.finish(false)
          live.current.report('排期未发生变化，已恢复原位。')
        }
      }).catch(error=>{
        if(!mounted.current)return
        ghost?.finish(false,{rejected:true})
        live.current.report(scheduleErrorMessage(error))
      }).finally(()=>{
        pending.current=false
        if(ghost&&activeGhost.current===ghost)activeGhost.current=null
      })
    },options)
    for(const name of ['pointercancel','blur'])window.addEventListener(name,()=>controller.abort(),options)
    document.addEventListener('visibilitychange',()=>{if(document.hidden)controller.abort()},options)
    capture.addEventListener('lostpointercapture',()=>controller.abort(),options)
  }
  async function shortcut(action:'complete'|'shift'){
    if(!menu||pending.current)return
    pending.current=true;setMenu(null)
    try{await save('bulkEvents',menu.request,{ids:[menu.request.id],action,...(action==='shift'?{days:1}:{done:!menu.done})})}
    catch(e){report(String(e))}finally{pending.current=false}
  }
  async function addQuick(title:string,options?:QuickAddOptions){
    if(!cursor||pending.current)return false
    pending.current=true
    try{await quickAdd(cursor,day,title,options);return true}catch(e){report(String(e));return false}
    finally{pending.current=false}
  }
  const tools=<div className="edit-tools"><button disabled={!cursor} onClick={()=>open('event')}>完整新增</button>
    <button disabled={!cursor} onClick={()=>open('routines')}>习惯清单</button><button disabled={!cursor} onClick={()=>open('categories')}>分类管理</button>
    <button disabled={!cursor} onClick={()=>void runHistory('undo')}>撤销</button><button disabled={!cursor} onClick={()=>void runHistory('redo')}>重做</button>
    {!!ids.length&&<><button onClick={()=>open('batch','new',ids)}>批量操作 ({ids.length})</button><button onClick={()=>setIds([])}>清除选择</button></>}</div>
  const overlay=<>{menu&&<div ref={menuRef} className="record-menu" role="menu" aria-label="事项操作" style={{left:menu.x,top:menu.y}}>
    <button type="button" role="menuitem" onClick={()=>{setRequest(menu.request);setMenu(null)}}>
      <span className="record-menu-item-main"><EditIcon size={13} className="record-menu-icon"/><span>编辑</span></span>
    </button>
    {menu.request.kind==='event'&&<><button type="button" role="menuitem" onClick={()=>void shortcut('complete')}>
      <span className="record-menu-item-main"><CheckIcon size={13} className="record-menu-icon"/><span>{menu.done?'取消完成':'标为完成'}</span></span>
    </button>
    {!menu.done&&<button type="button" role="menuitem" onClick={()=>void shortcut('shift')}>
      <span className="record-menu-item-main"><ClockIcon size={13} className="record-menu-icon"/><span>推迟一天</span></span>
    </button>}
    <button type="button" role="menuitem" data-selected={ids.includes(menu.request.id)?'true':undefined} onClick={()=>{toggle(menu.request.id);setMenu(null)}}>
      <span className="record-menu-item-main"><ListChecksIcon size={13} className="record-menu-icon"/><span>切换多选</span></span>
      {ids.includes(menu.request.id)&&<span className="record-menu-tag">已选</span>}
    </button></>}
    <hr/>
    <button type="button" role="menuitem" className="record-menu-danger" onClick={()=>{setRequest({...menu.request,deleting:true});setMenu(null)}}>
      <span className="record-menu-item-main"><TrashIcon size={13} className="record-menu-icon"/><span>删除…</span></span>
    </button>
    <button type="button" role="menuitem" onClick={()=>setMenu(null)}>
      <span className="record-menu-item-main"><CloseIcon size={13} className="record-menu-icon"/><span>关闭</span></span>
    </button></div>}
    {request&&<Suspense fallback={null}>{request.kind==='event'&&timeSession(request.cursor)?.readOnly===false?
      <TimeDialog key={request.id} request={request} close={()=>setRequest(null)}/>:
      <Editor key={request.kind+request.id} request={request} current={cursor} close={()=>setRequest(null)} open={open}/>}</Suspense>}</>
  return {root,runHistory,open,openRow,removeRow,toggleDone,selectedIds:ids,clearSelection,addQuick,tools,overlay,handlers:{onClickCapture:click,onDoubleClick:(e:MouseEvent)=>{
    const el=target(e.target)
    if(el?.dataset.schedule)open('event',el.dataset.record)
  },onContextMenu:context,onPointerDownCapture:pointer}}
}
