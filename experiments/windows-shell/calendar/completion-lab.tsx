import {useLayoutEffect,useRef,useState} from 'react'

const choices=[
  ['A','一笔勾销'],['B','滑入收纳'],['C','撕开'],['D','粉碎'],['A+B','划去再收纳']
] as const
type Effect=typeof choices[number][0]
type Timing={duration:number;easing:string;reduced:boolean}

// The two torn edges share a seam. Shards share grid vertices so the card
// remains intact until the burst. Never clone a live agenda or its controls.
function fragments(effect:Effect){
  if(effect==='C'){
    const seam='49% 0%,53% 17%,47% 31%,51% 48%,46% 61%,52% 76%,48% 100%'
    return [-1,1].map(side=>{
      const edge=side<0?0:100
      return {clip:`polygon(${edge}% 0%,${seam},${edge}% 100%)`,x:side*64,y:82,angle:side*28}
    })
  }
  if(effect!=='D')return []
  function point(x:number,y:number){
    return [(x*20+(x%5?(y%2?4:-4):0)),y*100/3+(y%3?(x%2?8:-8):0)].map(n=>n+'%').join(' ')
  }
  return Array.from({length:15},(_,i)=>{
    const x=i%5,y=Math.floor(i/5)
    const corners=[point(x,y),point(x+1,y),point(x+1,y+1),point(x,y+1)]
    return {clip:'polygon('+corners.join(',')+')',x:(x-2)*44+(i%2?14:-14),
      y:(y-1)*68+(i%3-1)*16,angle:(i%2?1:-1)*(25+i*6)}
  })
}

function Sample(){
  return <span className="demo-card">
    <span className="demo-check">✓</span>
    <span><strong>完成实验报告</strong><small>14:00 · 工作</small></span>
    <i className="demo-strike"/>
  </span>
}

export function CompletionLab({duration,easing,reduced}:Timing){
  const [effect,select]=useState<Effect>('A+B')
  const [run,replay]=useState<Pick<Timing,'duration'|'easing'>|null>(null)
  const scene=useRef<HTMLDivElement>(null)
  function play(next:Effect){select(next);replay({duration,easing})}
  useLayoutEffect(()=>{
    const root=scene.current!
    const card=root.querySelector<HTMLElement>('.demo-source')!
    const face=card.firstElementChild as HTMLElement
    const bin=root.querySelector<HTMLElement>('.demo-bin')!
    const next=root.querySelector<HTMLElement>('.demo-next')!
    const pieces=root.querySelector<HTMLElement>('.demo-pieces')!
    const animations:Animation[]=[]
    const clear=()=>{
      animations.forEach(a=>a.cancel())
      pieces.replaceChildren()
    }
    if(!run)return
    const {duration,easing}=run
    root.dataset.phase='playing'
    const finish=()=>{root.dataset.phase='done';clear()}
    if(reduced||matchMedia('(prefers-reduced-motion: reduce)').matches){finish();return}
    const animate=(target:Element,frames:Keyframe[],length:number,delay=0,curve='ease-out',fill:FillMode='both')=>{
      const animation=target.animate(frames,{duration:length*duration,delay:delay*duration,easing:curve,fill})
      animations.push(animation)
      return animation
    }
    const from=card.getBoundingClientRect(),to=bin.getBoundingClientRect()
    const dx=to.left+to.width/2-from.left-from.width/2
    const dy=to.top+to.height/2-from.top-from.height/2
    const gap=next.getBoundingClientRect().top-from.top
    const strike=effect==='A'||effect==='A+B'
    const fly=effect==='B'||effect==='A+B'
    const delay=strike ? .37 : .15
    animate(face.querySelector('.demo-check')!,[{scale:'.65'},{scale:'1'}],.57,0,easing)
    if(strike)animate(face.querySelector('i')!,[{scale:'0 1'},{scale:'1 1'}],.32,.06)
    if(fly){
      animate(face,[
        {transform:'none'}, {transform:'translate(-4%, 2%) rotate(-2deg)',offset:.16},
        {transform:`translate(${dx*.7}px,${dy*.32}px) scale(.68) rotate(6deg)`,offset:.62,opacity:.92},
        {transform:`translate(${dx}px,${dy}px) scale(.08)`,opacity:0}
      ],.69,delay,'ease-in-out')
    }else if(effect!=='A'){
      const tear=effect==='C'
      const split=tear ? .22 : .32
      animate(face,tear?[{scale:'1'},{scale:'1.03 .96'},{scale:'1'}]:
        [0,-1,1,-1,1,0].map(n=>({transform:`translateX(${n*3}px) rotate(${n}deg)`})),split)
      animate(face,[{opacity:0},{opacity:0}],.01,split,'linear','forwards')
      for(const {clip,x,y,angle} of fragments(effect)){
        const piece=face.cloneNode(true) as HTMLElement
        piece.style.clipPath=clip
        pieces.append(piece)
        animate(piece,[
          {opacity:0,offset:0},{opacity:1,transform:'none',offset:.001},
          {transform:`translate(${x*.55}px,${tear?-10:y*.68}px) rotate(${angle*.35}deg)`,offset:.44,opacity:1},
          {transform:`translate(${x}px,${y}px) rotate(${angle}deg) scale(${tear ? .84 : .4})`,opacity:0}
        ],.72,split,'ease-in')
      }
    }
    if(effect!=='A')animate(next,[{transform:'none'},{transform:`translateY(-${gap}px)`}],.85,delay+.3,easing)
    const arrival=fly ? delay+.62 : .55
    animate(bin,[{scale:'1'},{scale:'1.16',offset:.3},{scale:'1'}],.46,arrival)
    animate(bin.querySelector('b')!,[{opacity:1},{opacity:0}],.09,arrival)
    animate(bin.querySelector('b:last-child')!,[{opacity:0},{opacity:1}],.09,arrival)
    const last=animations.reduce((a,b)=>Number(a.effect!.getComputedTiming().endTime)>Number(b.effect!.getComputedTiming().endTime)?a:b)
    last.onfinish=finish
    const hide=()=>{if(document.hidden)finish()}
    document.addEventListener('visibilitychange',hide)
    return ()=>{
      last.onfinish=null
      document.removeEventListener('visibilitychange',hide)
      clear()
      delete root.dataset.phase
    }
  },[run,effect,reduced])
  return <div className="completion-lab">
    <div className="demo-options">
      {choices.map(([id,name])=><button key={id} aria-pressed={effect===id} onClick={()=>play(id)}>{id} · {name}</button>)}
    </div>
    <div ref={scene} data-effect={effect} className="demo-scene">
      <header>今日安排<span className="demo-bin">✓ 已完成 <b>0</b><b>1</b></span></header>
      <div className="demo-list">
        <button className="demo-source" aria-label="模拟完成实验报告" onClick={()=>play(effect)}><Sample/></button>
        <div className="demo-pieces" aria-hidden="true"/>
        <div className="demo-card demo-next"><span className="demo-check"/><span>阅读 20 分钟<small>20:30 · 生活</small></span></div>
      </div>
    </div>
    <footer><button onClick={()=>replay(null)}>复位</button><button onClick={()=>play(effect)}>播放 {effect}</button></footer>
    <small>{reduced?'系统已减少动态效果，直接显示结果。':'点选方案即可播放，可连续切换。'}仅模拟，不改日历。</small>
  </div>
}
