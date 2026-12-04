import {lazy,Suspense,useState,type ReactNode} from 'react'
const Settings=lazy(()=>import('./settings'))
export function SettingsEntry({date,renderTrigger}:{date:string;renderTrigger?:(open:()=>void)=>ReactNode}){
  const [opened,open]=useState(false)
  return <>{renderTrigger?renderTrigger(()=>open(true)):<button onClick={()=>open(true)}>设置</button>}{opened&&<Suspense fallback={null}><Settings date={date} close={()=>open(false)}/></Suspense>}</>
}
