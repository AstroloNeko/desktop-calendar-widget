import {useLayoutEffect,useRef} from 'react'
import {motionMs,slideFrames} from './motion'

// Borrow the selected button's surface only while travelling. At rest the real
// button owns all styling, including density, material and responsive changes.
export function SelectionSlide({value}:{value:string|boolean}){
  const marker=useRef<HTMLSpanElement>(null)
  const previous=useRef<HTMLElement|null>(null)
  const stop=useRef<(()=>void)|null>(null)
  useLayoutEffect(()=>()=>stop.current?.(),[])
  useLayoutEffect(()=>{
    const el=marker.current!,group=el.parentElement!
    const next=group.querySelector<HTMLElement>(':scope > button:is([aria-pressed=true],[aria-selected=true])')
    const old=previous.current
    previous.current=next
    // Read the live interpolated position before cancelling an interrupted trip.
    const from=(stop.current?el:old)?.getBoundingClientRect()
    stop.current?.()
    if(!next||!from?.width||!el.animate||document.hidden||
      matchMedia('(prefers-reduced-motion: reduce)').matches)return
    const to=next.getBoundingClientRect()
    if(!to.width||!to.height)return
    const style=getComputedStyle(next)
    const duration=motionMs(style.getPropertyValue('--motion-surface'))
    const easing=style.getPropertyValue('--motion-soft').trim()
    if(!duration||!easing)return
    Object.assign(el.style,{
      left:next.offsetLeft+'px',top:next.offsetTop+'px',
      width:next.offsetWidth+'px',height:next.offsetHeight+'px',
      border:style.border,borderRadius:style.borderRadius,
      background:style.backgroundColor,boxShadow:style.boxShadow
    })
    group.dataset.sliding=''
    const frames=slideFrames(from,el.getBoundingClientRect(),group.getBoundingClientRect())
    const flight=el.animate(frames,{duration,easing})
    // View snapshots can wait for a projection. Start both surfaces together.
    const scene=document.documentElement.dataset.scene
    const paired=scene==='forward'||scene==='back'||scene==='to-chat'||scene==='to-day'
    const transition=(document as Document & {activeViewTransition?:ViewTransition}).activeViewTransition
    if(paired&&transition){
      flight.pause()
      const start=()=>{if(stop.current===finish)flight.play()}
      void transition.ready.then(start,start)
    }
    const finish=()=>{
      if(stop.current!==finish)return
      stop.current=null
      delete group.dataset.sliding
      flight.cancel()
      observer.disconnect()
      document.removeEventListener('visibilitychange',finish)
    }
    const observer=new ResizeObserver(()=>{
      if(next.offsetWidth!==el.offsetWidth||next.offsetHeight!==el.offsetHeight||
          next.offsetLeft!==el.offsetLeft||next.offsetTop!==el.offsetTop)finish()
    })
    observer.observe(group)
    observer.observe(next)
    stop.current=finish
    document.addEventListener('visibilitychange',finish)
    flight.onfinish=finish
    flight.oncancel=finish
  },[value])
  return <span aria-hidden="true" className="selection-slide" ref={marker}/>
}
