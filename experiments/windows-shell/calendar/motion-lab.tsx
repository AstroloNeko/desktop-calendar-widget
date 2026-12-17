import {useEffect,useRef,useState,type CSSProperties} from 'react'
import {IconButton} from './compact'
import {springCurve,softPlus,relaxed,chosenSpring} from './motion'
import {CompletionLab} from './completion-lab'
import {SelectionSlide} from './selection-slide'
import './motion-lab.css'

const presets=[
  {name:'轻快',k:1600,z:.88},
  {name:'柔弹',k:1100,z:.74},
  {name:'平稳',k:820,z:1},
  softPlus,relaxed,chosenSpring
]
export function Preview({close,inline=false}:{close:()=>void;inline?:boolean}){
  const dialog=useRef<HTMLDialogElement>(null)
  const [completion,setCompletion]=useState(false)
  const [show,setShow]=useState(true)
  const [tune,setTune]=useState<typeof presets[number]>(chosenSpring)
  const [shift,setShift]=useState(chosenSpring.shift)
  const [scale,setScale]=useState(chosenSpring.scale)
  const [mass,setMass]=useState(chosenSpring.mass)
  const [reduced,reduce]=useState(false)
  useEffect(()=>{
    const el=dialog.current!
    const mq=matchMedia('(prefers-reduced-motion: reduce)')
    const sync=()=>reduce(mq.matches)
    sync()
    mq.addEventListener('change',sync)
    if(!inline)el.showModal()
    return ()=>{mq.removeEventListener('change',sync);if(!inline)el.close()}
  },[inline])
  const curve=springCurve(tune.k,tune.z,mass)
  const style={'--lab-time':curve.duration+'ms','--lab-curve':curve.easing,
    '--lab-offset':shift+'px','--lab-press':scale/100} as CSSProperties
  function slider(name:string,value:number,min:number,max:number,step:number,set:(v:number)=>void){
    return <label>{name}<input type="range" style={{'--progress':(value-min)*100/(max-min)+'%'} as CSSProperties} min={min} max={max} step={step} value={value}
      onChange={e=>set(e.currentTarget.valueAsNumber)}/><output>{value}</output></label>
  }
  const controls=<>
    <div className="spring-presets">{presets.map(p=><button key={p.name} aria-pressed={p===tune} onClick={()=>{
      setTune(p)
      if('mass' in p){setMass(p.mass);setShift(p.shift);setScale(p.scale)}
      else{setMass(1);setShift(8);setScale(96)}
    }}>{p.name}</button>)}</div>
    {slider('刚度',tune.k,200,2000,20,k=>setTune({...tune,k}))}
    {slider('阻尼比',tune.z,.55,1,.01,z=>setTune({...tune,z}))}
    {slider('质量',mass,.5,2,.1,setMass)}
    {slider('位移',shift,0,24,1,setShift)}
    {slider('按压 %',scale,90,100,1,setScale)}
    <p>{reduced?'系统已减少动态效果':curve.duration+' ms · 过冲 '+curve.overshoot+'%'}</p>
    <IconButton label="切换预览" pressed={show} onClick={()=>setShow(!show)}>按压或连续点击反向</IconButton>
    <section data-open={show} aria-hidden={!show}>周会准备 · 14:00</section>
  </>
  const demo=<CompletionLab duration={curve.duration} easing={curve.easing} reduced={reduced}/>
  if(inline)return <div className="lab-pair" style={style}>
    <div className="motion-lab"><header><strong>弹簧调节</strong><button onClick={close}>重置参数</button></header>{controls}</div>
    <div className="motion-lab"><header><strong>完成反馈</strong><small>点击方案播放</small></header>{demo}</div>
  </div>
  return <dialog aria-label="动效实验台" className="motion-lab" style={style} ref={dialog} onClose={close}>
    <header><strong>动效实验台</strong><button onClick={close}>关闭</button></header>
    <nav className="lab-tabs" aria-label="实验项目">
      <button aria-pressed={!completion} onClick={()=>setCompletion(false)}>弹簧调节</button>
      <button aria-pressed={completion} onClick={()=>setCompletion(true)}>完成反馈</button>
      <SelectionSlide value={completion}/>
    </nav>
    {completion?demo:controls}
  </dialog>
}
export default function MotionLab(){
  const [open,set]=useState(false)
  useEffect(()=>{
    function key(e:KeyboardEvent){
      if(e.code!=='KeyM'||!e.ctrlKey||!e.altKey||!e.shiftKey||e.repeat||e.defaultPrevented)return
      if(!open&&document.querySelector('dialog[open]'))return
      e.preventDefault()
      set(!open)
    }
    window.addEventListener('keydown',key)
    return ()=>window.removeEventListener('keydown',key)
  },[open])
  return open?<Preview close={()=>set(false)}/>:null
}
