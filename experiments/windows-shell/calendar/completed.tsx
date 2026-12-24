import {motionMs} from './motion'
import {useCallback,useLayoutEffect,useMemo,useRef,useState} from 'react'
import type {Row} from './model'
import {CheckCircleIcon} from './icons'
import './completed.css'

type Toggle=(row:Row,index:number)=>Promise<boolean|undefined>
type Flight={row:Row;box:DOMRect;host:HTMLElement;accepted:boolean}

function fly({row,box,host}:Flight,goal:HTMLElement,release:()=>void){
  if(document.hidden||matchMedia('(prefers-reduced-motion: reduce)').matches)return
  const dest=goal.getBoundingClientRect()
  if(!dest.width||!box.width)return
  const style=getComputedStyle(goal)
  const duration=motionMs(style.getPropertyValue('--motion-dialog'))
  if(!duration)return
  const easeScene=style.getPropertyValue('--scene-ease').trim()||'cubic-bezier(.2,.78,.2,1)'
  const easeSoft=style.getPropertyValue('--motion-soft').trim()||'ease-out'
  const dx=dest.left+dest.width/2-box.left-box.width/2
  const dy=dest.top+dest.height/2-box.top-box.height/2
  const card=document.createElement('div')
  card.className='done-flight'
  card.setAttribute('aria-hidden','true')
  card.textContent='✓  '+row.title
  const line=document.createElement('i')
  card.append(line)
  Object.assign(card.style,{left:box.left+'px',top:box.top+'px',width:box.width+'px',height:box.height+'px'})
  card.style.setProperty('--item-color',row.color)
  host.append(card)
  line.animate([{scale:'0 1'},{scale:'1 1'}],{duration:duration*.145,delay:duration*.025,fill:'both',easing:'cubic-bezier(.22,.8,.3,1)'})
  const motion=card.animate([
    {transform:'none'},{transform:'translate(-4%,2%) rotate(-2deg)',offset:.16},
    {transform:'translate('+dx*.7+'px,'+dy*.32+'px) scale(.68) rotate(6deg)',offset:.62,opacity:.92},
    {transform:'translate('+dx+'px,'+dy+'px) scale(.08)',opacity:0}
  ],{duration:duration*.69,delay:duration*.21,easing:easeScene,fill:'both'})
  const pulse=goal.animate([{scale:'1'},{scale:'1.12',offset:.3},{scale:'1'}],{duration:duration*.46,delay:duration*.77,easing:easeSoft})
  const remove=()=>{
    document.removeEventListener('visibilitychange',stop)
    card.remove()
    release()
  }
  const stop=()=>{motion.cancel();pulse.cancel();remove()}
  document.addEventListener('visibilitychange',stop)
  motion.onfinish=remove
  return stop
}

// A local receipt and its projected completion can arrive in either order.
export function useCompleted(rows:Row[],index:number,scope:string,toggle:Toggle){
  const groups=useMemo(()=>{
    const active:Row[]=[],done:Row[]=[]
    for(const row of rows)(row.done.includes(index)?done:active).push(row)
    return {active,done}
  },[rows,index])
  // Keep one non-interactive slot until the visual handoff finishes. Never
  // delay the write or put the removed row back into the calendar model.
  const [slot,hold]=useState<{pending:Flight;at:number;scope:string}|null>(null)
  const reserved=slot?.scope===scope&&groups.done.some(r=>r.id===slot.pending.row.id&&r.kind===slot.pending.row.kind)?slot:null
  const active=useMemo(()=>{
    if(!reserved)return groups.active
    const list=groups.active.slice()
    list.splice(reserved.at,0,reserved.pending.row)
    return list
  },[reserved,groups.active])
  const intent=useRef<Flight|null>(null)
  const projected=useRef(groups.done)
  const flight=useRef<{row:Row;stop:()=>void}|null>(null)
  const expiry=useRef<number|undefined>(undefined)
  const play=useCallback(()=>{
    const pending=intent.current
    if(!pending?.accepted||!projected.current.some(r=>r.id===pending.row.id&&r.kind===pending.row.kind))return
    intent.current=null
    clearTimeout(expiry.current)
    const goal=pending.host.querySelector<HTMLElement>('[data-done-target]')
    const release=()=>hold(old=>old?.pending===pending?null:old)
    flight.current?.stop()
    const stop=goal&&fly(pending,goal,release)
    flight.current=stop?{row:pending.row,stop}:null
    if(!stop)release()
  },[])
  useLayoutEffect(()=>()=>{
    intent.current=null
    clearTimeout(expiry.current)
    flight.current?.stop()
    flight.current=null
  },[scope])
  useLayoutEffect(()=>{
    projected.current=groups.done
    const current=flight.current
    if(current&&!groups.done.some(r=>r.id===current.row.id&&r.kind===current.row.kind)){
      current.stop()
      flight.current=null
    }
    play()
  },[groups.done,play])
  const check=useCallback(async(row:Row,i:number,button:HTMLButtonElement)=>{
    const host=button.closest('main'),card=button.closest('article')
    if(!host||!card||row.done.includes(i)){await toggle(row,i);return}
    const pending:Flight={row,host,box:card.getBoundingClientRect(),accepted:false}
    if(intent.current&&!intent.current.accepted)return
    flight.current?.stop()
    flight.current=null
    intent.current=pending
    hold({pending,at:Math.max(0,groups.active.indexOf(row)),scope})
    const accepted=await toggle(row,i)
    if(intent.current!==pending)return
    if(!accepted){intent.current=null;hold(null);return}
    pending.accepted=true
    play()
    // A late resync must not celebrate an unrelated external update.
    if(intent.current===pending){
      clearTimeout(expiry.current)
      expiry.current=window.setTimeout(()=>{if(intent.current===pending){intent.current=null;hold(null)}},2000)
    }
  },[toggle,play,groups.active,scope])
  return {active,done:groups.done,check,reserved:reserved?.pending.row,reservedHeight:reserved?.pending.box.height}
}

export function CompletedShelf({rows,index,toggle,edit,compact=false}:{
  rows:Row[];index:number;toggle:Toggle;edit:(row:Row)=>void;compact?:boolean
}){
  const [page,setPage]=useState(0)
  const size=compact?12:4,last=Math.max(0,Math.ceil(rows.length/size)-1),p=Math.min(page,last)
  if(!compact&&!rows.length)return null
  return <section className="done-shelf" aria-label="已完成事项">
    <div className="done-bar">
      <strong data-done-target="">已完成 {rows.length}</strong>
      {last>0&&<>
        <button type="button" disabled={!p} onClick={()=>setPage(p-1)} aria-label="上一页已完成事项">‹</button>
        <span>{p+1} / {last+1}</span>
        <button type="button" disabled={p===last} onClick={()=>setPage(p+1)} aria-label="下一页已完成事项">›</button>
      </>}
    </div>
    {!rows.length&&<p>当天暂无已完成事项</p>}
    <div className="done-grid">
      {rows.slice(p*size,p*size+size).map(row=>{
        const routine=['habit','todo'].includes(row.kind)
        return <div key={Number(routine)+row.id} data-record={row.id} data-entity={routine?'routine':'event'} data-done="true">
          <button type="button" role="checkbox" aria-checked="true" aria-label={'取消完成 '+row.title} title="取消完成" onClick={()=>void toggle(row,index)}><CheckCircleIcon size={14}/></button>
          <button type="button" title={row.title+' · 编辑'} onClick={()=>edit(row)}>{row.title}</button>
        </div>
      })}
    </div>
  </section>
}
