import type {RangeData} from './time-grid-model'
import {applySlotStyle} from './slot-palette'
import {formatElapsedDuration} from './time-motion'

type Bounds={start:number;end:number}
type Action='move'|'start'|'end'|'create'
type Target={eventId:string;blockId:string;scope:'event';occurrenceId:null}
export type Proposal=Bounds & {target:Target|null}
export type GestureHooks={
  onCreateHold?:(bounds:Bounds|null,tracks:HTMLElement[])=>void
}
const minute=60000,step=15*minute

// Snap the displacement, not the stored endpoints. A 09:07 item keeps its seven minutes.
export function propose(action:Action,old:Bounds,from:number,to:number):Bounds|null{
  if(action==='create'){
    const start=Math.min(from,to)
    return {start,end:Math.max(start+step,from,to)}
  }
  const delta=to-from
  const start=old.start+(action==='end'?0:delta)
  const end=old.end+(action==='start'?0:delta)
  return end>start?{start,end}:null
}

export function gestures(host:HTMLElement,data:RangeData,submit:(p:Proposal,drop?:boolean)=>void,hooks?:GestureHooks){
  const tracks=Array.from(host.querySelectorAll<HTMLElement>('.tg-track')).map(el=>{
    const day=data.days.find(d=>d.date===el.dataset.date)!
    const start=Date.parse(day.origin)
    return {el,start,end:start+day.minutes*minute,minutes:day.minutes}
  })
  const signal=new AbortController()
  const options={signal:signal.signal}
  let cancel:(()=>void)|undefined
  function source(card:HTMLElement){
    const entry=data.events.find(e=>e.eventId===card.dataset.event&&!e.occurrenceId)
    if(!entry||entry.blocks.length!==1||entry.anchorKind)return
    const block=entry.blocks[0]
    const target:Target={eventId:entry.eventId,blockId:block.blockId,scope:'event',occurrenceId:null}
    return {target,start:Date.parse(block.start.instant),end:Date.parse(block.end.instant)}
  }
  host.addEventListener('keydown',e=>{
    if(e.key==='Escape'){cancel?.();return}
    if(cancel||e.repeat||!(e.target instanceof HTMLElement)||!e.target.dataset.event)return
    const old=source(e.target)
    if(!old)return
    if(e.key==='Enter'){e.preventDefault();submit(old);return}
    if(!['ArrowUp','ArrowDown'].includes(e.key)||e.ctrlKey||e.metaKey)return
    e.preventDefault()
    const next=propose(e.shiftKey?'end':e.altKey?'start':'move',old,0,e.key==='ArrowUp'?-step:step)
    if(next)submit({...next,target:old.target})
  },options)
  host.addEventListener('pointerdown',e=>{
    if(cancel||e.button!==0||!e.isPrimary||!(e.target instanceof HTMLElement))return
    const track=e.target.closest<HTMLElement>('.tg-track')
    if(!track)return
    const card=e.target.closest<HTMLElement>('.tg-card')
    const old=card?source(card):undefined
    if(card&&!old)return
    const grip=e.target.dataset.grip
    const action:Action=!card?'create':grip==='start'||grip==='end'?grip:'move'
    const point=(ev:PointerEvent)=>{
      const hit=document.elementFromPoint(ev.clientX,ev.clientY)?.closest('.tg-track')
      const col=tracks.find(t=>t.el===hit)
      if(!col)return
      const rect=col.el.getBoundingClientRect()
      const raw=col.start+(ev.clientY-rect.top)/rect.height*(col.end-col.start)
      return Math.min(col.end,col.start+Math.round((raw-col.start)/step)*step)
    }
    const origin=point(e)
    if(origin===undefined)return
    const from=origin
    e.preventDefault()
    track.setPointerCapture(e.pointerId)
    const abort=new AbortController()
    const opts={signal:abort.signal}
    const cardEntry=old?data.events.find(ev=>ev.eventId===old.target.eventId&&!ev.occurrenceId):undefined
    const grabbed=old?Array.from(host.querySelectorAll<HTMLElement>('.tg-card')).filter(el=>el.dataset.event===old.target.eventId):[]
    grabbed.forEach(el=>el.setAttribute('data-grabbed','true'))
    const originCardRect=card?{left:card.style.left,width:card.style.width}:null
    const ghosts=tracks.map(({el})=>{
      const box=document.createElement('div')
      box.className='te-preview'
      box.dataset.action=action
      applySlotStyle(box.style,cardEntry?.color,'--slot')
      box.hidden=true
      const timeEl=document.createElement('span')
      timeEl.className='te-preview-time'
      const titleEl=document.createElement('span')
      titleEl.className='te-preview-title'
      box.append(timeEl,titleEl)
      el.append(box)
      return {box,timeEl,titleEl}
    })
    const tip=document.createElement('div')
    tip.className='te-drag-tip'
    tip.hidden=true
    const format=new Intl.DateTimeFormat('zh-CN',{timeZone:data.zone,hour:'2-digit',minute:'2-digit',hourCycle:'h23'})
    let moved=false
    let previewShown=false
    let previous:number|undefined
    let latestTo:number|undefined
    let next:Bounds|null=null
    function update(ev:PointerEvent){
      const movedNow=moved||Math.hypot(ev.clientX-e.clientX,ev.clientY-e.clientY)>4
      const to=point(ev)
      if(previous===to&&moved===movedNow)return next
      moved=movedNow
      previous=to
      latestTo=to
      next=to===undefined?null:propose(action,old??{start:from,end:from},from,to)
      if(!moved){
        ghosts.forEach(({box})=>{box.hidden=true})
        tip.hidden=true
        return next
      }
      if(!previewShown){
        previewShown=true
        grabbed.forEach(el=>el.setAttribute('data-drag-origin','true'))
      }
      const durText=next?formatElapsedDuration((next.end-next.start)/minute):''
      const activeTracks=next?tracks.filter(({start,end})=>next!.end>start&&next!.start<end):[]
      const crossDay=activeTracks.length>1
      const lastActive=activeTracks[activeTracks.length-1]
      const fullEndLabel=next?((!crossDay&&lastActive&&next.end>=lastActive.end)?'24:00':format.format(next.end)):''
      const fullSpan=next?format.format(next.start)+' – '+fullEndLabel:''
      let activeIndices:number[]=[]
      tracks.forEach(({el,start,end},i)=>{
        const {box,timeEl,titleEl}=ghosts[i]
        box.hidden=!next||next.end<=start||next.start>=end
        if(!next||box.hidden)return
        activeIndices.push(i)
        const topPx=(Math.max(start,next.start)-start)/minute
        const heightPx=(Math.min(end,next.end)-Math.max(start,next.start))/minute
        const keepLane=!!originCardRect&&(action==='start'||action==='end'||el===track)
        if(keepLane&&originCardRect){
          box.style.left=originCardRect.left||'0%'
          box.style.width=originCardRect.width||'calc(100% - 3px)'
        }else{
          box.style.left='2px'
          box.style.width='calc(100% - 4px)'
        }
        box.style.top=topPx+'px'
        box.style.height=Math.max(2,heightPx)+'px'
        const hasBefore=next.start<start,hasAfter=next.end>end
        if(hasBefore)box.dataset.before='true'
        else delete box.dataset.before
        if(hasAfter)box.dataset.after='true'
        else delete box.dataset.after
        const endSlice=next.end>=end?'24:00':format.format(next.end)
        const sliceTime=(hasBefore?'续 · ':'')+format.format(Math.max(start,next.start))+' – '+endSlice+(hasAfter?' ↗':'')
        timeEl.textContent=sliceTime+' · '+durText
        titleEl.textContent=heightPx>=38?(cardEntry?.title||(action==='create'?'新建安排':'')):''
      })
      if(next&&activeIndices.length>0&&(action!=='move'||next.end-next.start<40*minute)){
        const upward=action==='start'||(action==='create'&&(latestTo??from)<from)
        const tipIdx=upward?activeIndices[0]:activeIndices[activeIndices.length-1]
        const tipTrack=tracks[tipIdx]
        const tipTop=(Math.max(tipTrack.start,next.start)-tipTrack.start)/minute
        const tipBottom=(Math.min(tipTrack.end,next.end)-tipTrack.start)/minute
        const anchorAbove=upward||tipBottom>tipTrack.minutes-34
        tip.textContent=fullSpan+' · '+durText+(crossDay?' · 跨日':'')
        if(tipIdx===tracks.length-1&&tracks.length>1)tip.dataset.edge='end'
        else delete tip.dataset.edge
        tip.style.top=(anchorAbove?Math.max(4,tipTop-28):Math.min(tipTrack.minutes-26,tipBottom+6))+'px'
        tip.hidden=false
        if(tip.parentElement!==tipTrack.el)tipTrack.el.append(tip)
      }else{
        tip.hidden=true
      }
      return next
    }
    cancel=()=>{
      abort.abort()
      grabbed.forEach(el=>{
        el.removeAttribute('data-grabbed')
        el.removeAttribute('data-drag-origin')
      })
      ghosts.forEach(({box})=>box.remove())
      tip.remove()
      cancel=undefined
      if(track.hasPointerCapture(e.pointerId))track.releasePointerCapture(e.pointerId)
    }
    window.addEventListener('blur',cancel,opts)
    window.addEventListener('keydown',k=>{if(k.key==='Escape')cancel?.()},opts)
    track.addEventListener('lostpointercapture',cancel,opts)
    track.addEventListener('pointercancel',cancel,opts)
    track.addEventListener('pointermove',ev=>{if(ev.pointerId===e.pointerId)update(ev)},opts)
    track.addEventListener('pointerup',ev=>{
      if(ev.pointerId!==e.pointerId)return
      const final=update(ev)
      const didMove=moved
      cancel?.()
      if(!final)return
      if(!didMove){if(old)submit(old);return}
      if(old&&old.start===final.start&&old.end===final.end)return
      if(!old)hooks?.onCreateHold?.(final,tracks.map(t=>t.el))
      submit({...final,target:old?.target??null},!!old)
    },opts)
  },options)
  return ()=>{cancel?.();signal.abort()}
}
