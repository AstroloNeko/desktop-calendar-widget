import {useEffect,useReducer,useRef,useState} from 'react'
import {ChatClient} from './chat-client'
import './chat.css'

const statuses:Record<string,string>={ok:'就绪',pending:'待确认',confirmation_required:'待确认',succeeded:'已执行',
  failed:'失败',expired:'已过期',cancelled:'已取消',uncertain:'执行结果未知',committed_unverified:'已提交，等待核验',
  clarification_required:'需要补充信息'}
const drafts=new Map<string,string>()
export default function Chat(){
  const [,refresh]=useReducer(n=>n+1,0)
  const [client]=useState(()=>new ChatClient(window.calendarAgent,window.bridge,refresh,sessionStorage.getItem('agent-session')||'latest'))
  const [text,setText]=useState(''),[clear,askClear]=useState(false)
  const log=useRef<HTMLDivElement>(null)
  useEffect(()=>{client.mount();return ()=>client.dispose()},[client])
  const data=client.data, card=data?.card
  useEffect(()=>{
    if(data){
      sessionStorage.setItem('agent-session',data.sid)
      setText(drafts.get(data.sid)??'')
      const sessions=new Set(data.sessions.map(s=>s.session_id))
      for(const sid of drafts.keys())if(!sessions.has(sid))drafts.delete(sid)
    }
  },[data?.sid])
  useEffect(()=>{askClear(false)},[data?.sid,data?.version])
  useEffect(()=>{if(log.current)log.current.scrollTop=log.current.scrollHeight},[data?.sid,data?.page,data?.total,data?.version])
  async function send(){
    if(data&&text.trim()&&await client.send(text.trim())){drafts.delete(data.sid);if(client.data?.sid===data.sid)setText('')}
  }
  const disabled=client.busy||!data
  return <section className="agent-chat" aria-label="AI 助理" onKeyDown={e=>e.stopPropagation()}>
    <header><strong>AI 助理</strong><span role="status">{client.busy?'处理中…':statuses[data?.status??'']??data?.status}</span></header>
    <nav><select aria-label="对话历史" value={data?.sid??''} disabled={disabled} onChange={e=>{setText('');void client.read(e.target.value,0)}}>
      {data?.sessions.map(s=><option key={s.session_id} value={s.session_id}>{s.label}</option>)}</select>
      <button disabled={disabled} onClick={()=>void client.action('agentNew').then(ok=>{if(ok)setText('')})}>新对话</button>
      <button disabled={disabled} onClick={()=>askClear(!clear)}>清除对话</button>
      {!window.calendarAgent.standalone&&<button disabled={disabled} onClick={()=>void client.openWindow()}>独立窗口</button>}</nav>
    {clear&&<p>清除此会话及待确认操作？ <button disabled={disabled} onClick={()=>void client.action('agentClear').then(ok=>{if(ok)setText('')})}>确认清除</button>
      <button onClick={()=>askClear(false)}>保留</button></p>}
    {data&&data.total>20&&<nav><button disabled={disabled||(data.page+1)*20>=data.total} onClick={()=>void client.read(data.sid,data.page+1)}>更早消息</button>
      <button disabled={disabled||!data.page} onClick={()=>void client.read(data.sid,data.page-1)}>较新消息</button></nav>}
    <div className="agent-log" ref={log} role="log">{data?.messages.map(m=><article key={m.message_id}><strong>{m.role==='user'?'你':'助理'}</strong>
      <p>{m.content}</p></article>)}</div>
    {data?.feedback&&data.feedback!==data.messages.at(-1)?.content&&<p role="status">{data.feedback}</p>}
    {data?.errorCode&&<small>{data.errorCode}</small>}
    {!!data?.candidates.length&&<div className="agent-candidates">{data.candidates.map((c,i)=><button key={c.id??i} disabled={disabled||!c.id}
      onClick={()=>void client.action('agentSelect',{candidate:c.id})}>{i+1}. {c.title} · {c.schedule??[c.date,c.end!==c.date&&c.end,c.time].filter(Boolean).join(' ')}</button>)}</div>}
    {card&&<section className="agent-card"><strong>{card.description} · {statuses[card.status]??card.status}</strong>
      {card.lines.map((line,i)=><p key={i}>{line}</p>)}<small>操作号 {card.operation_id}</small>
      {card.status==='pending'&&<nav><button disabled={disabled} onClick={()=>void client.decide(true)}>{card.stage==='awaiting_final_confirmation'?'最终确认删除':'确认执行'}</button>
        <button disabled={disabled} onClick={()=>void client.decide(false)}>取消操作</button></nav>}</section>}
    {data?.result.goal_satisfied&&<small>业务回执已核验</small>}
    {client.receipt&&<button onClick={()=>void client.inspectReceipt()}>核对操作回执</button>}
    {client.error&&<p role="alert">{client.error} <button onClick={()=>void client.connect()}>重连 / 核对</button></p>}
    <form onSubmit={e=>{e.preventDefault();void send()}}><textarea aria-label="给日历助理发消息" maxLength={4000} value={text} disabled={disabled}
      onChange={e=>{setText(e.target.value);if(data)drafts.set(data.sid,e.target.value)}} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();void send()}}}/>
      <button disabled={disabled||!text.trim()}>发送</button></form></section>
}
