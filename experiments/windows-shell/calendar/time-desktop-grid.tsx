import {useEffect,useLayoutEffect,useRef,useState,type ComponentProps} from 'react'
import {AlertTriangleIcon,CheckCircleIcon,CloseIcon} from './icons'
import {Grid} from './time-grid'
import {equal} from './model'
import {gestures} from './time-gesture'
import {submit,type Draft} from './time-editor-client'
import {animateCardSettle,formatElapsedDuration} from './time-motion'
import TimeDialog from './time-desktop-editor'
import './time-desktop-grid.css'

type Banner={id:number;text:string;tone:'success'|'warning'|'danger';autoDismiss:boolean}

export default function Interactive({refreshing,...props}:ComponentProps<typeof Grid>&{refreshing:boolean}){
  const {data,date,single,filters,focus}=props
  const host=useRef<HTMLDivElement>(null)
  const [editing,edit]=useState<{id:string;draft:Draft;cursor:typeof data.cursor}>()
  const [banner,setBanner]=useState<Banner|null>(null)
  const bannerSeq=useRef(0)
  const settledRef=useRef<{eventId:string;seq:number}|null>(null)
  const busy=useRef(false)
  const opSeq=useRef(0)
  const holdNodes=useRef<HTMLElement[]>([])
  const returnFocusRef=useRef<{eventId?:string;el:HTMLElement|null}|null>(null)
  const wasEditingRef=useRef(false)
  const clearHold=()=>{
    holdNodes.current.forEach(n=>n.remove())
    holdNodes.current=[]
  }
  const showBanner=(text:string,tone:Banner['tone'],autoDismiss:boolean)=>{
    const id=++bannerSeq.current
    setBanner({id,text,tone,autoDismiss})
  }
  useEffect(()=>{
    if(!banner||!banner.autoDismiss)return
    const timer=window.setTimeout(()=>{
      setBanner(cur=>cur?.id===banner.id?null:cur)
    },3000)
    return ()=>window.clearTimeout(timer)
  },[banner])
  useLayoutEffect(()=>{
    if(editing){
      wasEditingRef.current=true
      return
    }
    if(!wasEditingRef.current)return
    wasEditingRef.current=false
    const pending=returnFocusRef.current
    returnFocusRef.current=null
    const scope=host.current
    if(!scope||!pending)return
    if(pending.eventId){
      const cardId=typeof CSS!=='undefined'&&CSS.escape?CSS.escape(pending.eventId):pending.eventId
      const card=scope.querySelector<HTMLElement>(`.tg-card[data-event="${cardId}"]`)
      if(card){card.focus({preventScroll:true});return}
    }
    if(pending.el?.isConnected&&scope.contains(pending.el)){
      pending.el.focus({preventScroll:true});return
    }
    scope.querySelector<HTMLElement>('.tg-scroll')?.focus({preventScroll:true})
  },[editing])
  useEffect(()=>{
    if(!host.current||editing||refreshing)return
    let live=true
    const cursor=data.cursor
    const api=window.timeDesktop
    const dispose=gestures(host.current,data,async (proposal,drop)=>{
      if(busy.current||!live){clearHold();return}
      const op=++opSeq.current
      busy.current=true
      const activeEl=document.activeElement instanceof HTMLElement?document.activeElement:null
      try{
        const result=await api.grid({...proposal,cursor})
        if(!live||op!==opSeq.current||!equal(result.cursor,cursor))return
        const {draft}=result
        if(!drop||!proposal.target){
          clearHold()
          returnFocusRef.current={eventId:proposal.target?.eventId,el:activeEl}
          edit({id:proposal.target?.eventId??'new',draft,cursor})
          return
        }
        const eventId=proposal.target.eventId
        const preview=await api.preview!({eventId,cursor,draft})
        if(!live||op!==opSeq.current||!equal(preview.cursor,cursor))return
        const reply=await submit(api,cursor,eventId,draft,crypto.randomUUID())
        if(reply.result){
          const hasRisk=preview.late||preview.incomplete||preview.conflicts.length>0
          settledRef.current={eventId,seq:reply.result.cursor.seq}
          const text=['已调整，可撤销',preview.late?'超过截止时间':'',
            preview.incomplete?'冲突检查不完整':'',preview.conflicts.length?'与其他安排重叠':''].filter(Boolean).join(' · ')
          showBanner(text,hasRisk?'warning':'success',!hasRisk)
        }else{
          showBanner(reply.message,'danger',false)
        }
      }catch{
        if(op===opSeq.current){
          clearHold()
          showBanner('请核对最新日程，勿重复提交。','danger',false)
        }
      }
      finally{
        if(op===opSeq.current){
          clearHold()
          busy.current=false
        }
      }
    },{
      onCreateHold:(bounds,tracks)=>{
        clearHold()
        if(!bounds)return
        const dur=formatElapsedDuration((bounds.end-bounds.start)/60000)
        for(const el of tracks){
          const d=data.days.find(item=>item.date===el.dataset.date)
          if(!d)continue
          const s0=Date.parse(d.origin),e0=s0+d.minutes*60000
          if(bounds.end<=s0||bounds.start>=e0)continue
          const box=document.createElement('div')
          box.className='te-preview te-preview-hold'
          box.dataset.action='create'
          box.style.left='2px'
          box.style.width='calc(100% - 4px)'
          box.style.top=(Math.max(s0,bounds.start)-s0)/60000+'px'
          box.style.height=Math.max(12,(Math.min(e0,bounds.end)-Math.max(s0,bounds.start))/60000)+'px'
          const t=document.createElement('span')
          t.className='te-preview-time'
          t.textContent='新建 · '+dur
          box.append(t)
          el.append(box)
          holdNodes.current.push(box)
        }
      },
    })
    return ()=>{live=false;opSeq.current++;busy.current=false;clearHold();dispose()}
  },[data,date,single,filters,focus,editing,refreshing])
  useLayoutEffect(()=>{
    const pending=settledRef.current
    if(!pending||refreshing||!host.current)return
    if(data.cursor.seq<pending.seq)return
    settledRef.current=null
    return animateCardSettle(host.current,pending.eventId)
  },[data,refreshing])
  return <div ref={host} className="te-live-grid" aria-busy={refreshing}>
    {banner&&<div key={banner.id} className="te-grid-banner" data-tone={banner.tone} role="status">
      {banner.tone==='success'
        ? <CheckCircleIcon size={14} className="te-grid-banner-icon"/>
        : <AlertTriangleIcon size={14} className="te-grid-banner-icon"/>}
      <span className="te-grid-banner-text">{banner.text}</span>
      <button type="button" className="te-grid-banner-close" aria-label="关闭提示" title="关闭提示" onClick={()=>setBanner(null)}>
        <CloseIcon size={12}/>
      </button>
    </div>}
    <Grid {...props} interactive={!refreshing} refreshing={refreshing}/>
    {editing&&<TimeDialog request={{kind:'event',id:editing.id,day:date,cursor:editing.cursor}}
      initial={editing.draft} close={()=>edit(undefined)}/>}
  </div>
}
