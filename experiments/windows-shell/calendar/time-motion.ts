import {motionMs} from './motion'

export type ColumnRect={left:number;width:number}

export function canMove(){
  return typeof window!=='undefined'&&typeof document!=='undefined'&&
    !document.hidden&&!window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

export function formatElapsedDuration(minutes:number){
  const total=Math.max(0,Math.round(minutes))
  const h=Math.floor(total/60),m=total%60
  if(!h)return m+' 分钟'
  if(!m)return h+' 小时'
  return h+' 小时 '+m+' 分钟'
}

function readMotionTokens(el:HTMLElement){
  const style=getComputedStyle(el)
  return {
    surface:motionMs(style.getPropertyValue('--motion-surface'))||motionMs('660ms'),
    release:motionMs(style.getPropertyValue('--motion-release'))||motionMs('560ms'),
    fade:motionMs(style.getPropertyValue('--dur-normal'))||130,
    panel:motionMs(style.getPropertyValue('--dur-panel'))||220,
    easing:style.getPropertyValue('--motion-soft').trim()||'ease-out',
    enter:style.getPropertyValue('--ease-enter').trim()||'cubic-bezier(0.16, 1, 0.3, 1)',
    shift:parseFloat(style.getPropertyValue('--motion-shift'))||8,
  }
}

function trackViewportMotion(root:HTMLElement){
  const flights:Animation[]=[]
  const stop=()=>{
    document.removeEventListener('visibilitychange',stop)
    for(const a of flights)a.cancel()
    flights.length=0
  }
  const add=(anim:Animation|undefined)=>{
    if(!anim)return
    if(!flights.length)document.addEventListener('visibilitychange',stop)
    flights.push(anim)
  }
  const watchLast=(anim:Animation|undefined)=>{
    if(anim)anim.onfinish=stop
  }
  return {add,watchLast,stop,root}
}

// Keep the left time axis anchored while date headers, banners and time tracks move smoothly.
export function animateDirectionalSlide(root:HTMLElement,dir:1|-1):()=>void{
  if(!canMove())return ()=>{}
  const scene=document.documentElement.dataset.scene
  if(scene?.startsWith('month-')||scene==='forward'||scene==='back')return ()=>{}
  const tokens=readMotionTokens(root)
  if(!tokens.surface||!tokens.easing)return ()=>{}
  const group=trackViewportMotion(root)
  const slide=(els:NodeListOf<HTMLElement>|HTMLElement[],dist:number,fadeFrom:number)=>{
    let last:Animation|undefined
    for(const el of els){
      if(!el.animate)continue
      last=el.animate([
        {translate:`${dir*dist}px 0px`},
        {translate:'0px 0px'},
      ],{duration:tokens.surface,easing:tokens.easing})
      group.add(last)
      if(fadeFrom<1){
        group.add(el.animate([{opacity:fadeFrom},{opacity:1}],{duration:tokens.fade,easing:'ease-out'}))
      }
    }
    return last
  }
  const title=root.querySelectorAll<HTMLElement>('.tg-tools-meta strong')
  const days=root.querySelectorAll<HTMLElement>('.tg-day-main')
  const chips=root.querySelectorAll<HTMLElement>('.tg-chip')
  const tracks=root.querySelectorAll<HTMLElement>('.tg-track')
  slide(title,tokens.shift*1.6,0.65)
  slide(days,tokens.shift*2.4,0.6)
  if(chips.length<=8)slide(chips,tokens.shift*2.8,0.6)
  const primary=slide(tracks,tokens.shift*3.2,0.58)
  group.watchLast(primary)
  return group.stop
}

export function animateModeMorph(
  root:HTMLElement,
  toSingle:boolean,
  fromRect:ColumnRect|null,
  targetDate:string,
):()=>void{
  if(!canMove())return ()=>{}
  const scene=document.documentElement.dataset.scene
  if(scene==='forward'||scene==='back')return ()=>{}
  const tokens=readMotionTokens(root)
  if(!tokens.surface||!tokens.easing)return ()=>{}
  const group=trackViewportMotion(root)

  if(toSingle){
    const track=root.querySelector<HTMLElement>('.tg-track')
    const dayMain=root.querySelector<HTMLElement>('.tg-day-main')
    const rail=root.querySelector<HTMLElement>('.tg-rail')
    if(!track||!track.animate)return ()=>{}
    const toRect=track.getBoundingClientRect()
    let leftInset=0,rightInset=0,dx=0
    if(fromRect&&toRect.width>fromRect.width&&fromRect.width>0){
      leftInset=Math.max(0,Math.min(toRect.width-24,fromRect.left-toRect.left))
      rightInset=Math.max(0,Math.min(toRect.width-leftInset-24,toRect.right-(fromRect.left+fromRect.width)))
      dx=(fromRect.left+fromRect.width/2)-(toRect.left+toRect.width/2)
    }else{
      leftInset=Math.round(toRect.width*0.18)
      rightInset=leftInset
    }
    const main=track.animate([
      {
        clipPath:`inset(0px ${rightInset}px 0px ${leftInset}px round 8px)`,
        translate:`${Math.round(dx*0.24)}px 0px`,
        opacity:0.86,
      },
      {
        clipPath:'inset(0px 0px 0px 0px round 0px)',
        translate:'0px 0px',
        opacity:1,
      },
    ],{duration:tokens.surface,easing:tokens.enter})
    group.add(main)
    if(dayMain?.animate){
      group.add(dayMain.animate([
        {translate:`${Math.round(dx*0.55)}px 0px`,opacity:0.7},
        {translate:'0px 0px',opacity:1},
      ],{duration:tokens.surface,easing:tokens.easing}))
    }
    if(rail?.animate){
      group.add(rail.animate([{opacity:0.72},{opacity:1}],{duration:tokens.fade,easing:'ease-out'}))
    }
    group.watchLast(main)
    return group.stop
  }

  // Returning to Week view: settle focused column from viewport center while siblings unfurl outward
  const tracks=Array.from(root.querySelectorAll<HTMLElement>('.tg-track'))
  const dayBtns=Array.from(root.querySelectorAll<HTMLElement>('.tg-day'))
  const targetIdx=Math.max(0,dayBtns.findIndex(b=>b.getAttribute('aria-current')==='date'))
  const targetTrack=tracks[targetIdx]
  if(!targetTrack||!targetTrack.animate)return ()=>{}
  let centerShift=0
  if(fromRect){
    const targetRect=targetTrack.getBoundingClientRect()
    centerShift=(fromRect.left+fromRect.width/2)-(targetRect.left+targetRect.width/2)
  }
  let primary:Animation|undefined
  tracks.forEach((track,i)=>{
    if(!track.animate)return
    if(i===targetIdx){
      primary=track.animate([
        {translate:`${Math.round(centerShift*0.32)}px 0px`,opacity:0.9},
        {translate:'0px 0px',opacity:1},
      ],{duration:tokens.surface,easing:tokens.easing})
      group.add(primary)
      return
    }
    const sign=i<targetIdx?1:-1
    const dist=Math.min(34,16+Math.abs(i-targetIdx)*4)
    const anim=track.animate([
      {translate:`${sign*dist}px 0px`,opacity:0.35},
      {translate:'0px 0px',opacity:1},
    ],{duration:tokens.surface,easing:tokens.easing})
    group.add(anim)
    if(!primary)primary=anim
  })
  dayBtns.forEach((btn,i)=>{
    const inner=btn.querySelector<HTMLElement>('.tg-day-main')
    if(!inner?.animate)return
    if(i===targetIdx){
      group.add(inner.animate([
        {translate:`${Math.round(centerShift*0.42)}px 0px`},
        {translate:'0px 0px'},
      ],{duration:tokens.surface,easing:tokens.easing}))
      return
    }
    const sign=i<targetIdx?1:-1
    group.add(inner.animate([
      {translate:`${sign*16}px 0px`,opacity:0.4},
      {translate:'0px 0px',opacity:1},
    ],{duration:tokens.surface,easing:tokens.easing}))
  })
  const chips=root.querySelectorAll<HTMLElement>('.tg-chip')
  if(chips.length<=8){
    for(const chip of chips){
      if(!chip.animate)continue
      group.add(chip.animate([{opacity:0.55},{opacity:1}],{duration:tokens.fade,easing:'ease-out'}))
    }
  }
  if(!targetDate&&!primary)return ()=>{}
  group.watchLast(primary)
  return group.stop
}

export function animateRailResize(rail:HTMLElement,prevHeight:number):()=>void{
  if(!canMove()||!rail.animate||prevHeight<=0)return ()=>{}
  const nextHeight=rail.getBoundingClientRect().height
  if(Math.abs(nextHeight-prevHeight)<2)return ()=>{}
  const tokens=readMotionTokens(rail)
  rail.style.overflow='hidden'
  const anim=rail.animate([
    {height:prevHeight+'px'},
    {height:nextHeight+'px'},
  ],{duration:tokens.panel,easing:tokens.enter})
  const cleanup=()=>{
    rail.style.removeProperty('overflow')
  }
  anim.onfinish=cleanup
  anim.oncancel=cleanup
  return ()=>{
    anim.cancel()
    cleanup()
  }
}

export function animateCardSettle(host:HTMLElement,eventId:string):()=>void{
  if(!canMove()||!eventId)return ()=>{}
  const cards=Array.from(host.querySelectorAll<HTMLElement>('.tg-card[data-event]'))
    .filter(el=>el.dataset.event===eventId)
  if(!cards.length)return ()=>{}
  const tokens=readMotionTokens(host)
  const group=trackViewportMotion(host)
  let last:Animation|undefined
  for(const card of cards){
    if(!card.animate)continue
    last=card.animate([
      {scale:0.985,filter:'brightness(1.06)'},
      {scale:1,filter:'brightness(1)'},
    ],{duration:tokens.release,easing:tokens.easing})
    group.add(last)
  }
  group.watchLast(last)
  return group.stop
}
