import {motionMs} from './motion'
// Only the visible segment is a drag proxy. Python owns effective dates and lanes.
export function scheduleGhost(source:HTMLElement,box:DOMRect,edge:string,[ox,oy]:number[],anchor:DOMRect){
  const host=source.closest('main')!
  const grid=source.closest('.flow-week,.axis')
  const card=document.createElement('div')
  card.className='schedule-ghost'
  card.setAttribute('aria-hidden','true')
  card.style.setProperty('--item-color',source.style.getPropertyValue('--item-color'))
  const title=document.createElement('span')
  title.textContent=source.querySelector('.flow-block-title,.axis-seg-label')?.textContent||source.title
  const label=document.createElement('b')
  card.append(title,label)
  host.append(card)
  source.dataset.lifted=''
  let target:HTMLElement|undefined
  let landing=box.left,dropY=box.top
  function clear(){
    if(target)delete target.dataset.dropTarget
    delete source.dataset.lifted
  }
  return {
    move(x:number,y:number,hit:{cell:HTMLElement,rect:DOMRect}|null){
      if(target!==hit?.cell){
        if(target)delete target.dataset.dropTarget
        target=hit?.cell
        if(target)target.dataset.dropTarget=''
      }
      const day=target?.dataset.axisDay
      card.dataset.preview=day||'移出区域'
      label.textContent=day?({start:'起始',end:'结束',move:'移至'}[edge]+' '+day.slice(5)):'移出区域'
      const dx=x-ox
      let left=box.left+dx,width=box.width,top=box.top+y-oy
      const stretch=edge!=='move'&&hit&&grid?.contains(hit.cell)
      if(stretch){
        left=edge==='start'?Math.min(hit.rect.left,box.right-hit.rect.width):box.left
        width=edge==='end'?Math.max(hit.rect.width,hit.rect.right-left):box.right-left
        top=box.top
      }
      width=Math.min(width,innerWidth)
      left=Math.max(0,Math.min(left,innerWidth-width))
      landing=hit&&!stretch?Math.max(0,Math.min(innerWidth-width,box.left+hit.rect.left-anchor.left)):left
      card.style.height=box.height+'px'
      card.toggleAttribute('data-narrow',width<110)
      label.style.left=Math.min(0,innerWidth-left-110)+'px'
      card.style.width=width+'px'
      dropY=Math.max(0,Math.min(innerHeight-box.height,top))
      card.style.translate=left+'px '+dropY+'px'
    },
    wait(){
      clear()
      delete card.dataset.preview
      label.textContent='校验中'
    },
    finish(changed:boolean){
      clear()
      delete card.dataset.preview
      if(!card.isConnected||document.hidden||matchMedia('(prefers-reduced-motion: reduce)').matches){
        card.remove()
        return
      }
      const dest=changed?landing+'px '+dropY+'px':box.left+'px '+box.top+'px'
      const style=getComputedStyle(card)
      const duration=motionMs(style.getPropertyValue('--motion-release'))||560
      card.animate([{translate:card.style.translate},{translate:dest}],
        {duration,easing:style.getPropertyValue('--motion-soft').trim()||'ease-out'})
      const animation=card.animate([{opacity:1},{opacity:0}],{duration,easing:'ease-in'})
      animation.onfinish=animation.oncancel=()=>card.remove()
    }
  }
}
