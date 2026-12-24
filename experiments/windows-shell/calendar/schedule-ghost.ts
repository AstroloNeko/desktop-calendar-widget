import {motionMs} from './motion'
// Only the visible segment is a drag proxy. Python owns effective dates and lanes.
const clamp=(n:number,min:number,max:number)=>Math.max(min,Math.min(max,n))

export function scheduleGhost(source:HTMLElement,box:DOMRect,edge:string,[ox,oy]:number[],anchor:DOMRect){
  const host=source.closest('main')!
  const grid=source.closest('.flow-week,.axis')
  const scopeRoot=source.closest('.flow,.axis')
  const isTimeline=source.dataset.schedule==='timeline'
  const originWeekRect=!isTimeline?grid?.getBoundingClientRect()??null:null
  const recordId=source.dataset.record
  const siblings=scopeRoot&&recordId
    ?Array.from(scopeRoot.querySelectorAll<HTMLElement>('[data-schedule][data-record="'+CSS.escape(recordId)+'"]')).filter(el=>el!==source)
    :[]

  const card=document.createElement('div')
  card.className='schedule-ghost'
  card.setAttribute('aria-hidden','true')
  for(const attr of ['schedule','ink','done','start','end'] as const){
    const val=source.dataset[attr]
    if(val!==undefined)card.dataset[attr]=val
  }
  card.style.setProperty('--item-color',source.style.getPropertyValue('--item-color'))
  const title=document.createElement('span')
  title.textContent=source.querySelector('.flow-block-title,.axis-seg-label')?.textContent||source.title
  const label=document.createElement('b')
  card.append(title,label)
  host.append(card)
  source.dataset.lifted=''
  for(const el of siblings)el.dataset.liftedSibling=''

  let target:HTMLElement|undefined
  let landingX=box.left,landingY=box.top,dropY=box.top
  let finished=false

  function clearDragMarkers(){
    if(target)delete target.dataset.dropTarget
    target=undefined
    delete source.dataset.lifted
    for(const el of siblings)delete el.dataset.liftedSibling
  }
  function setPending(active:boolean){
    const targets=[source,...siblings]
    for(const el of targets){
      if(active)el.dataset.schedulePending=''
      else delete el.dataset.schedulePending
    }
  }

  return {
    move(x:number,y:number,hit:{cell:HTMLElement,rect:DOMRect}|null){
      if(finished)return
      if(target!==hit?.cell){
        if(target)delete target.dataset.dropTarget
        target=hit?.cell
        if(target)target.dataset.dropTarget=''
      }
      const day=target?.dataset.axisDay
      card.dataset.preview=day||'移出区域'
      label.textContent=day?({start:'起始',end:'结束',move:'移至'}[edge]+' '+day.slice(5)):'移出区域'

      const dx=x-ox
      let left=box.left+dx,width=box.width,top=isTimeline?box.top+clamp((y-oy)*0.15,-4,4):box.top+y-oy
      const stretch=edge!=='move'&&Boolean(hit&&grid?.contains(hit.cell))
      if(stretch&&hit){
        left=edge==='start'?Math.min(hit.rect.left,box.right-hit.rect.width):box.left
        width=edge==='end'?Math.max(hit.rect.width,hit.rect.right-left):box.right-left
        top=box.top
      }
      width=Math.min(width,innerWidth)
      left=clamp(left,0,Math.max(0,innerWidth-width))
      dropY=clamp(top,0,Math.max(0,innerHeight-box.height))

      if(stretch){
        landingX=left
        landingY=box.top
      }else if(isTimeline){
        landingX=hit?clamp(box.left+hit.rect.left-anchor.left,0,Math.max(0,innerWidth-width)):left
        landingY=box.top
      }else if(hit){
        const targetWeekRect=originWeekRect?hit.cell.closest('.flow-week')?.getBoundingClientRect()??null:null
        landingY=targetWeekRect&&originWeekRect
          ?clamp(targetWeekRect.top+(box.top-originWeekRect.top),0,Math.max(0,innerHeight-box.height))
          :dropY
        landingX=edge==='move'
          ?clamp(box.left+hit.rect.left-anchor.left,0,Math.max(0,innerWidth-width))
          :clamp(hit.rect.left,0,Math.max(0,innerWidth-width))
      }else{
        landingX=left
        landingY=dropY
      }

      const narrow=width<116
      card.style.height=box.height+'px'
      card.toggleAttribute('data-narrow',narrow)
      card.toggleAttribute('data-flip',narrow&&dropY+box.height+28>innerHeight)
      label.style.left=narrow?Math.max(4-left,Math.min(0,innerWidth-left-116))+'px':''
      card.style.width=width+'px'
      card.style.translate=left+'px '+dropY+'px'
    },
    wait(){
      if(finished)return
      clearDragMarkers()
      setPending(true)
      delete card.dataset.preview
      card.dataset.waiting=''
      label.textContent='校验中'
    },
    finish(changed:boolean,options?:{rejected?:boolean}){
      if(finished)return
      finished=true
      clearDragMarkers()
      setPending(false)
      delete card.dataset.preview
      delete card.dataset.waiting
      if(!card.isConnected||document.hidden||matchMedia('(prefers-reduced-motion: reduce)').matches||!card.style.translate){
        card.remove()
        return
      }
      if(options?.rejected){
        card.dataset.rejected='true'
        label.textContent='已恢复'
      }
      const dest=changed?landingX+'px '+landingY+'px':box.left+'px '+box.top+'px'
      const style=getComputedStyle(card)
      const easing=style.getPropertyValue('--motion-soft').trim()||'ease-out'
      const releaseMs=motionMs(style.getPropertyValue('--motion-release'))||560
      const duration=changed?Math.min(260,releaseMs):releaseMs
      const moveAnim=card.animate([{translate:card.style.translate},{translate:dest}],{duration,easing,fill:'forwards'})
      const fadeAnim=card.animate([{opacity:1},{opacity:0}],{duration,easing:'ease-in',fill:'forwards'})
      const cleanup=()=>{
        document.removeEventListener('visibilitychange',onHidden)
        card.remove()
      }
      const onHidden=()=>{
        if(!document.hidden)return
        moveAnim.cancel()
        fadeAnim.cancel()
        cleanup()
      }
      document.addEventListener('visibilitychange',onHidden)
      fadeAnim.onfinish=fadeAnim.oncancel=cleanup
    }
  }
}
