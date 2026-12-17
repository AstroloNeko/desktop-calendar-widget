import {Component,createRef,useLayoutEffect,useRef,type ReactNode,type RefObject} from 'react'
import {flushSync} from 'react-dom'
import {motionMs} from './motion'
import type {Mode} from './workspace-model'
import type {Row} from './model'

const order={calendar:0,flow:1,timeline:2}
const canMove=()=>!document.hidden&&!matchMedia('(prefers-reduced-motion: reduce)').matches

// Finite compositor work only. Never keep an outgoing view, focus target or
// subscription mounted for an exit animation.
function motionGroup(host:HTMLElement){
  const style=getComputedStyle(host)
  const duration=motionMs(style.getPropertyValue('--motion-surface'))
  const easing=style.getPropertyValue('--motion-soft').trim()
  const shift=parseFloat(style.getPropertyValue('--motion-shift'))||0
  const flights:Animation[]=[]
  const stop=()=>{
    document.removeEventListener('visibilitychange',stop)
    for(const a of flights)a.cancel()
    flights.length=0
  }
  function move(el:HTMLElement,x:number,y:number,fade=true,pixels=false){
    if(!duration||!easing||!el.animate)return
    const a=el.animate([
      {translate:`${x*shift}px ${pixels?y:y*shift}px`},
      {translate:'0px 0px'}
    ],{duration,easing})
    if(!flights.length)document.addEventListener('visibilitychange',stop)
    flights.push(a)
    if(fade)flights.push(el.animate([{opacity:.55},{opacity:1}],{
      duration:motionMs(style.getPropertyValue('--dur-normal')),easing:'ease-out'
    }))
    a.onfinish=stop
  }
  return {move,stop}
}

export function useCalendarMotion(root:RefObject<HTMLElement|null>,month:string,date:string,
  mode:Mode='calendar',page=0){
  const last=useRef({month,mode,page})
  useLayoutEffect(()=>{
    // While a query is pending preserve the last *displayed* direction.
    if(!month)return
    const prev=last.current
    last.current={month,mode,page}
    const delta=order[mode]-order[prev.mode]||month.localeCompare(prev.month)||page-prev.page
    if(!prev.month||!delta||!canMove()||prev.mode!==mode)return
    if(document.documentElement.dataset.scene?.startsWith('month-'))return
    const surface=root.current?.querySelector<HTMLElement>('.work-center > :is(.grid,.flow,.axis-scroll),.compact-calendar-card > .grid')
    if(!surface)return
    const motion=motionGroup(surface)
    motion.move(surface,Math.sign(delta)*2,0)
    return motion.stop
  },[root,month,mode,page])

  const priorDay=useRef(date)
  useLayoutEffect(()=>{
    const before=priorDay.current
    priorDay.current=date
    if(!before||date===before||!canMove())return
    const list=root.current?.querySelector<HTMLElement>('.agenda')
    if(!list)return
    const motion=motionGroup(list)
    motion.move(list,0,date>before?1:-1)
    return motion.stop
  },[root,date])
}

export function usePanelMotion(layout:RefObject<HTMLElement|null>,left:boolean){
  const previous=useRef(left)
  useLayoutEffect(()=>{
    const before=previous.current
    previous.current=left
    const box=layout.current
    if(!box||!canMove()||before===left||matchMedia('(max-width:980px)').matches)return
    const motion=motionGroup(box)

    const center=box.querySelector<HTMLElement>('.work-main')
    // React commits the final grid immediately. Ease the newly exposed area
    // without interpolating grid tracks or writing the sidebar preference again.
    if(center)motion.move(center,left?-2:2,0,false)
    return motion.stop
  },[layout,left])
}

type AgendaProps={date:string;page:number;rows:Row[];children:ReactNode}
type Snapshot=Map<HTMLElement,number>
// Capture the old positions before React moves keyed rows. The DOM contains
// only one page (16 cards); no geometry reads on day mount or selection.
export class AgendaSurface extends Component<AgendaProps,{},Snapshot|null>{
  private host=createRef<HTMLElement>()
  private stop?:()=>void
  getSnapshotBeforeUpdate(prev:AgendaProps){
    if(!canMove()||prev.page!==this.props.page||prev.rows===this.props.rows)return null
    const start=prev.page*16
    const visible=prev.rows.slice(start,start+16)
    const current=this.props.rows.slice(start,start+16)
    if(visible.length===current.length&&visible.every((r,i)=>r.id===current[i].id&&r.kind===current[i].kind))return null
    const snapshot:Snapshot=new Map()
    for(const el of this.host.current!.querySelectorAll<HTMLElement>('article[data-record]'))
      snapshot.set(el,el.getBoundingClientRect().top)
    return snapshot
  }
  componentDidUpdate(prev:AgendaProps,_state:unknown,old:Snapshot|null){
    if(!old&&prev.page===this.props.page)return
    this.stop?.()
    if(!canMove())return
    const host=this.host.current!
    const motion=motionGroup(host)
    this.stop=motion.stop
    if(!old){
      motion.move(host,0,Math.sign(this.props.page-prev.page))
      return
    }
    const cards=Array.from(host.querySelectorAll<HTMLElement>('article[data-record]'),el=>({
      el,top:el.getBoundingClientRect().top,prior:old.get(el)
    }))
    for(const {el,top,prior} of cards){
      if(prior===undefined)motion.move(el,0,1)
      else if(Math.abs(prior-top)>1)motion.move(el,0,prior-top,false,true)
    }
  }
  componentWillUnmount(){this.stop?.()}
  render(){
    return <section className="agenda" ref={this.host} aria-label={this.props.date+' 日程列表'}>
      {this.props.children}
    </section>
  }
}


// Capture only the outgoing surface as pixels. The old view unmounts normally;
// slow projections must never freeze input waiting on a backend response.
export function useSurfaceTransition(mode:Mode,ready:boolean,month:string){
  const current=useRef<ViewTransition|null>(null)
  const from=useRef<string|null>(null)
  const resume=useRef<(()=>void)|null>(null)
  useLayoutEffect(()=>{if(ready)resume.current?.()},[mode,ready,month])
  useLayoutEffect(()=>{
    const stop=()=>{resume.current?.();current.current?.skipTransition()}
    document.addEventListener('visibilitychange',stop)
    return ()=>{document.removeEventListener('visibilitychange',stop);stop()}
  },[])
  return (next:Mode|'open'|'close'|{month:string},update:()=>void)=>{
    const paging=typeof next==='object'
    if(paging&&(!ready||next.month===month)){update();return}
    // A reversal swaps the two snapshots. Mirror the elapsed time on the
    // symmetric page curve so both surfaces continue at their current offsets.
    let delay=0
    if(current.current&&(paging?next.month:next)===from.current){
      const entering=document.getAnimations().find(a=>a instanceof CSSAnimation&&a.animationName==='page-enter')
      const timing=entering?.effect?.getComputedTiming()
      if(timing&&typeof timing.duration==='number'&&typeof timing.localTime==='number')
        delay=Math.min(0,timing.localTime-(timing.delay??0)-timing.duration)
    }
    resume.current?.()
    current.current?.skipTransition()
    if(!canMove()||!document.startViewTransition){update();return}
    const root=document.documentElement
    const panel=next==='open'||next==='close'
    from.current=panel?null:paging?month:mode
    root.style.setProperty('--page-delay',delay+'ms')
    root.dataset.scene=panel?next:paging?(next.month>month?'month-next':'month-prev')
      :order[next]>order[mode]?'forward':'back'
    const transition=document.startViewTransition(()=>{
      if(panel||current.current!==transition){flushSync(update);return}
      return new Promise<void>(resolve=>{
        const finish=()=>{clearTimeout(timer);resume.current=null;resolve()}
        const timer=window.setTimeout(finish,200)
        resume.current=finish
        flushSync(update)
      })
    })
    current.current=transition
    void transition.ready.catch(()=>{}) // interrupted or unavailable snapshot
    const clear=()=>{
      if(current.current===transition){
        current.current=null
        delete root.dataset.scene
        root.style.removeProperty('--page-delay')
      }
    }
    void transition.finished.then(clear,clear)
  }
}
