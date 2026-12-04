import {useEffect,useRef,useState,type ReactNode} from 'react'
import './settings.css'
import {equal,type Cursor} from './model'

type Group='search'|'ddl'|'week'
const tiers={overdue:'已逾期',due_soon:'24 小时内',future:'后续',completed:'已完成'}
type Result={tier?:keyof typeof tiers;kind:string;id:string;title:string;date:string}
type Page={rows:Result[];more:boolean;cursor:Cursor}
export type CommandTarget=(result:Result)=>void
export function CommandPanel({cursor,activate,shortcut='Ctrl+K',renderTrigger}:{cursor?:Cursor;activate:CommandTarget;shortcut?:string;renderTrigger?:(open:(group:Group)=>void)=>ReactNode}){
  const [group,setGroup]=useState<Group|null>(null),[text,setText]=useState(''),[page,setPage]=useState(0)
  const [found,show]=useState<Page>(),[error,report]=useState('')
  const dialog=useRef<HTMLDialogElement>(null),input=useRef<HTMLInputElement>(null)
  const session=cursor?.session,seq=cursor?.seq
  function open(value:Group){setGroup(value);setPage(0);setText('');show(undefined);report('')}
  useEffect(()=>{
    const key=(event:KeyboardEvent)=>{
      if(document.querySelector('dialog[open]')||event.target instanceof Element&&event.target.closest('.agent-chat'))return
      const combo=[event.ctrlKey?'Ctrl':'',event.altKey?'Alt':'',event.shiftKey?'Shift':'',event.key.toUpperCase()].filter(Boolean).join('+')
      if(shortcut.split(', ').includes(combo)){event.preventDefault();open('search')}
    }
    const command=()=>open('search')
    window.addEventListener('calendar-search',command)
    if(!window.calendarSettings)window.addEventListener('keydown',key)
    return ()=>{window.removeEventListener('calendar-search',command);window.removeEventListener('keydown',key)}
  },[shortcut])
  useEffect(()=>{if(group&&!dialog.current?.open)dialog.current?.showModal();if(group==='search')input.current?.focus()},[group])
  useEffect(()=>{
    if(!group||!session)return
    let live=true
    const timer=setTimeout(()=>{
      const api=window.bridge as typeof window.bridge & {commandSearch(p:{group:Group;text:string;page:string}):Promise<Page>}
      api.commandSearch({group,text:text.trim(),page:String(page)}).then(v=>{if(live){show(v);report('')}}).catch(e=>{if(live)report(String(e))})
    },text?120:0)
    return ()=>{live=false;clearTimeout(timer)}
  },[group,text,page,session,seq])
  const current=cursor&&found&&equal(cursor,found.cursor)?found:undefined
  return <>{renderTrigger?renderTrigger(open):<button onClick={()=>open('search')}>搜索 / 命令</button>}{group&&<dialog ref={dialog} className="settings-center" onCancel={()=>setGroup(null)}>
    <nav>{(['search','week','ddl'] as const).map((g,i)=><button key={g} onClick={()=>open(g)}>{['搜索','未来 7 天','全部 DDL'][i]}</button>)}<button onClick={()=>setGroup(null)}>关闭</button></nav>
    {group==='search'&&<input ref={input} aria-label="搜索事项、日期或命令" maxLength={200} value={text} onChange={e=>{show(undefined);setText(e.target.value)}}/>}
    <div>{current?.rows.map(r=><p key={r.kind+r.id}><button onClick={()=>{
      if(r.kind==='command'&&r.id==='ddl'){open('ddl');return}
      if(r.kind==='command'&&r.id==='date'){setText('');input.current?.focus();report('请输入 YYYY-MM-DD');return}
      setGroup(null);activate(r)
    }}>{r.tier&&tiers[r.tier]+' · '}{r.title}　{r.date}</button></p>)}</div>
    {group!=='search'&&<nav><button disabled={!page} onClick={()=>setPage(page-1)}>上一页</button><button disabled={!current?.more} onClick={()=>setPage(page+1)}>下一页</button></nav>}
    <output>{error||(!current?.rows.length?'暂无结果':'')}</output></dialog>}</>
}
