import {useEffect,useReducer,useRef,useState} from 'react'
import {ChatClient} from './chat-client'
import './chat.css'
import {
  AlertTriangleIcon,
  CheckIcon,
  ExternalWindowIcon,
  PlusIcon,
  SendIcon,
  SparklesIcon,
} from './icons'

const statuses:Record<string,string>={
  ok:'就绪',
  pending:'待确认',
  confirmation_required:'待确认',
  succeeded:'已执行',
  failed:'失败',
  expired:'已过期',
  cancelled:'已取消',
  uncertain:'执行结果未知',
  committed_unverified:'已提交，等待核验',
  clarification_required:'需要补充信息',
}

function statusTone(busy:boolean,status?:string):'busy'|'ok'|'warn'|'danger'|'neutral'{
  if(busy)return 'busy'
  if(status==='ok'||status==='succeeded')return 'ok'
  if(status==='pending'||status==='confirmation_required'||status==='clarification_required'||status==='committed_unverified')return 'warn'
  if(status==='failed'||status==='expired'||status==='uncertain')return 'danger'
  return 'neutral'
}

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
    if(data&&text.trim()&&await client.send(text.trim())){
      drafts.delete(data.sid)
      if(client.data?.sid===data.sid)setText('')
    }
  }

  const disabled=client.busy||!data
  const standalone=Boolean(window.calendarAgent.standalone)
  const statusText=client.busy?'处理中…':statuses[data?.status??'']??data?.status??'连接中…'
  const tone=statusTone(client.busy,data?.status)

  return (
    <section
      className="agent-chat"
      data-standalone={standalone?'true':undefined}
      aria-label="AI 助理"
      onKeyDown={e=>e.stopPropagation()}
    >
      <header className="agent-header">
        <span className="agent-brand">
          <SparklesIcon size={14} className="agent-brand-icon"/>
          <strong>AI 助理</strong>
        </span>
        <span className="agent-status" role="status" data-tone={tone}>{statusText}</span>
      </header>

      <nav className="agent-toolbar" aria-label="会话操作">
        <select
          className="agent-session-select"
          aria-label="对话历史"
          value={data?.sid??''}
          disabled={disabled}
          onChange={e=>{setText('');void client.read(e.target.value,0)}}
        >
          {data?.sessions.map(s=><option key={s.session_id} value={s.session_id}>{s.label}</option>)}
        </select>
        <div className="agent-toolbar-actions">
          <button
            type="button"
            className="agent-tool-btn"
            disabled={disabled}
            onClick={()=>void client.action('agentNew').then(ok=>{if(ok)setText('')})}
          >
            <PlusIcon size={12}/>
            <span>新对话</span>
          </button>
          <button
            type="button"
            className="agent-tool-btn"
            disabled={disabled}
            aria-pressed={clear}
            onClick={()=>askClear(!clear)}
          >
            清除对话
          </button>
          {!standalone&&(
            <button
              type="button"
              className="agent-tool-btn"
              disabled={disabled}
              title="在独立窗口中打开"
              onClick={()=>void client.openWindow()}
            >
              <ExternalWindowIcon size={12}/>
              <span>独立窗口</span>
            </button>
          )}
        </div>
      </nav>

      {clear&&(
        <div className="agent-clear-bar" role="region" aria-label="确认清除会话">
          <span className="agent-clear-msg">
            <AlertTriangleIcon size={13}/>
            <span>清除此会话及待确认操作？</span>
          </span>
          <div className="agent-clear-actions">
            <button
              type="button"
              className="agent-btn-danger agent-btn-xs"
              disabled={disabled}
              onClick={()=>void client.action('agentClear').then(ok=>{if(ok)setText('')})}
            >
              确认清除
            </button>
            <button type="button" className="agent-btn-quiet agent-btn-xs" onClick={()=>askClear(false)}>
              保留
            </button>
          </div>
        </div>
      )}

      {data&&data.total>20&&(
        <nav className="agent-pager" aria-label="消息分页">
          <button
            type="button"
            className="agent-tool-btn"
            disabled={disabled||(data.page+1)*20>=data.total}
            onClick={()=>void client.read(data.sid,data.page+1)}
          >
            更早消息
          </button>
          <span className="agent-pager-meta tabular-nums">第 {data.page+1} 页 · 共 {data.total} 条</span>
          <button
            type="button"
            className="agent-tool-btn"
            disabled={disabled||!data.page}
            onClick={()=>void client.read(data.sid,data.page-1)}
          >
            较新消息
          </button>
        </nav>
      )}

      <div className="agent-log" ref={log} role="log">
        {data&&!data.messages.length&&(
          <div className="agent-empty">
            <span className="agent-empty-icon"><SparklesIcon size={18}/></span>
            <p className="agent-empty-title">向 AI 助理提问</p>
            <p className="agent-empty-hint">例如：查询今天的事项、明天 15:00 新增评审会、把本周五的汇报顺延到下周一</p>
          </div>
        )}
        {data?.messages.map(m=>{
          const role=m.role==='user'?'user':'assistant'
          return (
            <article key={m.message_id} data-role={role}>
              <strong className="agent-role">{role==='user'?'你':'助理'}</strong>
              <p className="agent-content">{m.content}</p>
            </article>
          )
        })}
      </div>

      {data?.feedback&&data.feedback!==data.messages.at(-1)?.content&&(
        <p className="agent-feedback" role="status">{data.feedback}</p>
      )}

      {data?.errorCode&&(
        <small className="agent-error-code tabular-nums">错误码：{data.errorCode}</small>
      )}

      {!!data?.candidates.length&&(
        <div className="agent-candidates" role="group" aria-label="候选项选择">
          <span className="agent-candidates-label">请选择目标事项</span>
          {data.candidates.map((c,i)=>{
            const scheduleText=c.schedule??[c.date,c.end!==c.date&&c.end,c.time].filter(Boolean).join(' ')
            return (
              <button
                key={c.id??i}
                type="button"
                className="agent-candidate-btn"
                disabled={disabled||!c.id}
                onClick={()=>void client.action('agentSelect',{candidate:c.id})}
              >
                <span className="agent-candidate-index tabular-nums">{i+1}</span>
                <span className="agent-candidate-main">
                  <span className="agent-candidate-title">{c.title}</span>
                  {scheduleText&&<span className="agent-candidate-time tabular-nums">{scheduleText}</span>}
                </span>
              </button>
            )
          })}
        </div>
      )}

      {card&&(
        <section className="agent-card" data-destructive={card.destructive?'true':'false'}>
          <div className="agent-card-head">
            <span className="agent-card-title">
              {card.destructive&&<AlertTriangleIcon size={14} className="agent-card-warn-icon"/>}
              <strong>{card.description}</strong>
            </span>
            <span className="agent-card-status">{statuses[card.status]??card.status}</span>
          </div>
          <div className="agent-card-body">
            {card.lines.length>0&&(
              <ul className="agent-card-lines">
                {card.lines.map((line,i)=><li key={i}>{line}</li>)}
              </ul>
            )}
            <small className="agent-card-op tabular-nums">操作号 {card.operation_id}</small>
            {card.status==='pending'&&(
              <nav className="agent-card-actions">
                <button
                  type="button"
                  className={card.destructive?'agent-btn-danger':'agent-btn-primary'}
                  disabled={disabled}
                  onClick={()=>void client.decide(true)}
                >
                  {card.confirmLabel}
                </button>
                <button
                  type="button"
                  className="agent-btn-quiet"
                  disabled={disabled}
                  onClick={()=>void client.decide(false)}
                >
                  取消操作
                </button>
              </nav>
            )}
          </div>
        </section>
      )}

      {(data?.result.goal_satisfied||client.receipt)&&(
        <div className="agent-receipt-row">
          {data?.result.goal_satisfied&&(
            <small className="agent-verified"><CheckIcon size={12}/><span>业务回执已核验</span></small>
          )}
          {client.receipt&&(
            <button type="button" className="agent-tool-btn" onClick={()=>void client.inspectReceipt()}>
              核对操作回执
            </button>
          )}
        </div>
      )}

      {client.error&&(
        <div className="agent-alert" role="alert">
          <span className="agent-alert-text">{client.error}</span>
          <button type="button" className="agent-btn-quiet agent-btn-xs" onClick={()=>void client.connect()}>
            重连 / 核对
          </button>
        </div>
      )}

      <form className="agent-composer" onSubmit={e=>{e.preventDefault();void send()}}>
        <div className="agent-input-box">
          <textarea
            aria-label="给日历助理发消息"
            placeholder="输入指令，Enter 发送，Shift+Enter 换行…"
            maxLength={4000}
            rows={2}
            value={text}
            disabled={disabled}
            onChange={e=>{setText(e.target.value);if(data)drafts.set(data.sid,e.target.value)}}
            onKeyDown={e=>{
              if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){
                e.preventDefault();void send()
              }
            }}
          />
          <div className="agent-composer-bar">
            <span className="agent-composer-hint">Enter 发送 · Shift+Enter 换行</span>
            <button type="submit" className="agent-send-btn" disabled={disabled||!text.trim()}>
              <SendIcon size={13}/>
              <span>发送</span>
            </button>
          </div>
        </div>
      </form>
    </section>
  )
}
