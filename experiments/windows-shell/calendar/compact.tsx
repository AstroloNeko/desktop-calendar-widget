import {useEffect,useState,type ReactNode} from 'react'
import type {CompactInfo,DeadlineGroup} from './model'

interface Layer {pinned:boolean;autoLower:boolean}
declare global {
  interface Window {
    compactShell?:{act(action:string):void;onLayer(listener:(s:Layer)=>void):()=>void}
  }
}

export function useCompactInfo(version:number,connected:boolean){
  const [info,setInfo]=useState<CompactInfo|null>(null)
  const [error,setError]=useState('')
  useEffect(()=>{
    if(!window.compactShell || !connected){setInfo(null);return}
    let active=true,timer:ReturnType<typeof setTimeout>
    async function read(){
      try{
        const value=await window.bridge.compactInfo()
        if(!active)return
        setInfo(value);setError('')
        if(value.nextBoundary)timer=setTimeout(read,Math.min(2147483647,Math.max(100,value.nextBoundary-Date.now()+50)))
      }catch(e){if(active){setInfo(null);setError(String(e))}}
    }
    void read()
    return ()=>{active=false;clearTimeout(timer)}
  },[version,connected])
  return {info,error}
}

export function IconButton({label,onClick,children}:{label:string;onClick:()=>void;children:ReactNode}){
  return <button type="button" title={label} aria-label={label} onClick={onClick}>{children}</button>
}

export function WindowMenu({theme,changeTheme,pin,opacity}:{theme:string;changeTheme:()=>void;pin:()=>void;opacity:()=>void}){
  const [layer,setLayer]=useState<Layer>({pinned:false,autoLower:true})
  useEffect(()=>window.compactShell?.onLayer(setLayer),[])
  const act=(action:string)=>window.compactShell?.act(action)
  return <details className="window-menu"><summary title="窗口菜单" aria-label="窗口菜单">···</summary>
    <div><button onClick={changeTheme}>主题 · {theme==='modern'?'Modern':'Slate'}</button><button onClick={()=>act('switch')}>打开 Global 工作台</button>
    <button aria-pressed={layer.pinned} onClick={pin}>{layer.pinned?'取消置顶':'置顶'}</button>
    <button disabled={layer.pinned} onClick={()=>act('auto-lower')}>{layer.autoLower?'切换为普通窗口':'启用桌面归位'}</button>
    <button onClick={opacity}>切换透明度</button><button onClick={()=>act('backend')}>后端诊断</button>
    <button onClick={()=>act('chat')}>独立 AI 助理</button><button onClick={()=>act('quit')}>退出</button></div></details>
}

export function Deadlines({group,title,edit}:{group?:DeadlineGroup;title:string;edit:(row:{id:string;kind:string})=>void}){
  if(!group?.total)return null
  return <section className="deadlines"><h3>{title} <small>{group.total}</small></h3>
    {group.rows.map(r=><div key={r.id} style={{borderColor:r.color}}><button onClick={()=>edit({id:r.id,kind:'ddl'})}>{r.title}</button>
      <time dateTime={r.end}>{r.end.slice(5).replace('T',' ')}</time></div>)}</section>
}
