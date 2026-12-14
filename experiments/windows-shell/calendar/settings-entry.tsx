import {lazy,Suspense,useState,type ReactNode} from 'react'
const Settings=lazy(()=>import('./settings'))
export function SettingsEntry({date,open:controlledOpen,onOpenChange,renderTrigger}:{
  date:string
  open?:boolean
  onOpenChange?:(open:boolean)=>void
  renderTrigger?:(open:()=>void)=>ReactNode
}){
  const [innerOpen,setInnerOpen]=useState(false)
  const opened=controlledOpen!==undefined?controlledOpen:innerOpen
  const setOpened=(next:boolean)=>{
    if(controlledOpen===undefined)setInnerOpen(next)
    onOpenChange?.(next)
  }
  return <>
    {renderTrigger?renderTrigger(()=>setOpened(true)):<button type="button" onClick={()=>setOpened(true)}>设置</button>}
    {opened&&<Suspense fallback={null}><Settings date={date} close={()=>setOpened(false)}/></Suspense>}
  </>
}
