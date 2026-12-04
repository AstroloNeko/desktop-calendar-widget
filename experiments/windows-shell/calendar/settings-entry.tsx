import {lazy,Suspense,useState} from 'react'
const Settings=lazy(()=>import('./settings'))
export function SettingsEntry({date}:{date:string}){
  const [opened,open]=useState(false)
  return <><button onClick={()=>open(true)}>设置</button>{opened&&<Suspense fallback={null}><Settings date={date} close={()=>open(false)}/></Suspense>}</>
}
