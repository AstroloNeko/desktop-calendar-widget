import {motionMs} from './motion'
import {useEffect,useLayoutEffect,useReducer,useRef,useState} from 'react'
import {ChatClient} from './chat-client'
import './chat.css'
import {
  AlertTriangleIcon,
  CheckIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  ClockIcon,
  ExternalWindowIcon,
  InfoIcon,
  ListChecksIcon,
  PlusIcon,
  RefreshIcon,
  SendIcon,
  ShieldCheckIcon,
  SparklesIcon,
  TrashIcon,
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

const EXAMPLE_PROMPTS=[
  '查询今天的事项',
  '明天 15:00 新增评审会',
  '把本周五的汇报顺延到下周一',
] as const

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
  const inputRef=useRef<HTMLTextAreaElement>(null)
  const prevLogRef=useRef({sid:'',page:-1,count:0,lastId:''})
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
  useLayoutEffect(()=>{
    const el=log.current
    if(!el||!data)return
    const prev=prevLogRef.current
    const lastId=data.messages.at(-1)?.message_id??''
    const appended=prev.sid===data.sid&&prev.page===data.page&&prev.count>0&&data.messages.length>prev.count
    const delta=Math.min(2,Math.max(0,data.messages.length-prev.count))
    prevLogRef.current={sid:data.sid,page:data.page,count:data.messages.length,lastId}
    const move=!document.hidden&&!matchMedia('(prefers-reduced-motion: reduce)').matches
    if(!appended||!move||typeof el.scrollTo!=='function'){
      el.scrollTop=el.scrollHeight
    }else{
      el.scrollTo({top:el.scrollHeight,behavior:'smooth'})
    }
    if(!appended||!move||!delta)return
    const articles=Array.from(el.querySelectorAll<HTMLElement>('article')).slice(-delta)
    const style=getComputedStyle(el)
    const duration=motionMs(style.getPropertyValue('--motion-surface'))
    const easing=style.getPropertyValue('--motion-soft').trim()
    const shift=parseFloat(style.getPropertyValue('--motion-shift'))||0
    if(!duration||!easing)return
    const fadeDur=motionMs(style.getPropertyValue('--dur-normal'))||130
    const anims:Animation[]=[]
    for(const item of articles){
      if(!item.animate)continue
      anims.push(item.animate([{translate:`0px ${shift}px`},{translate:'0px 0px'}],{duration,easing}))
      anims.push(item.animate([{opacity:0.45},{opacity:1}],{duration:fadeDur,easing:'ease-out'}))
    }
    if(!anims.length)return
    const stop=()=>{
      document.removeEventListener('visibilitychange',stop)
      for(const a of anims)a.cancel()
    }
    document.addEventListener('visibilitychange',stop)
    anims[0].onfinish=stop
    return stop
  },[data?.sid,data?.page,data?.total,data?.version])

  async function send(){
    if(data&&text.trim()&&await client.send(text.trim())){
      drafts.delete(data.sid)
      if(client.data?.sid===data.sid)setText('')
    }
  }

  function fillPrompt(prompt:string){
    setText(prompt)
    if(data)drafts.set(data.sid,prompt)
    inputRef.current?.focus()
  }

  const disabled=client.busy||!data
  const standalone=Boolean(window.calendarAgent.standalone)
  const statusText=client.busy?'处理中…':statuses[data?.status??'']??data?.status??'连接中…'
  const tone=statusTone(client.busy,data?.status)
  const cardTone=card?(card.destructive&&card.status==='pending'?'danger':statusTone(false,card.status)):'neutral'
  const showCommittedUnverified=Boolean(data?.result.committed&&!data?.result.goal_satisfied&&data?.result.goal_satisfied!==false)
  const showReceiptRow=Boolean(data?.result.goal_satisfied||showCommittedUnverified||client.receipt)

  return (
    <section
      className="agent-chat"
      data-standalone={standalone?'true':undefined}
      aria-label="AI 助理"
      onKeyDown={e=>e.stopPropagation()}
    >
      <header className="agent-header">
        <span className="agent-brand">
          <span className="agent-brand-icon" aria-hidden="true">
            <SparklesIcon size={13}/>
          </span>
          <strong>AI 助理</strong>
        </span>
        <div className="agent-header-right">
          <span className="agent-status" role="status" data-tone={tone}>
            <span className="agent-status-dot" aria-hidden="true"/>
            <span>{statusText}</span>
          </span>
          {standalone&&(
            <button type="button" className="dialog-close" onClick={()=>window.close()}>关闭</button>
          )}
        </div>
      </header>

      <nav className="agent-toolbar" aria-label="会话操作">
        <select
          className="agent-session-select"
          aria-label="对话历史"
          value={data?.sid??''}
          disabled={disabled}
          onChange={e=>{setText('');void client.read(e.target.value,0)}}
        >
          {!data?.sessions.length&&<option value="">{data?'当前对话':'正在加载会话…'}</option>}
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
            <TrashIcon size={12}/>
            <span>清除对话</span>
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
            <AlertTriangleIcon size={14} className="agent-strip-icon"/>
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
            className="agent-tool-btn agent-pager-btn"
            disabled={disabled||(data.page+1)*20>=data.total}
            onClick={()=>void client.read(data.sid,data.page+1)}
          >
            <ChevronLeftIcon size={12}/>
            <span>更早消息</span>
          </button>
          <span className="agent-pager-meta tabular-nums">第 {data.page+1} 页 · 共 {data.total} 条</span>
          <button
            type="button"
            className="agent-tool-btn agent-pager-btn"
            disabled={disabled||!data.page}
            onClick={()=>void client.read(data.sid,data.page-1)}
          >
            <span>较新消息</span>
            <ChevronRightIcon size={12}/>
          </button>
        </nav>
      )}

      <div className="agent-log" ref={log} role="log">
        {!data&&(
          <div className="agent-empty agent-empty-connecting">
            <span className="agent-empty-icon"><SparklesIcon size={18}/></span>
            <p className="agent-empty-title">{client.error?'暂未连接到 AI 助理':'正在连接 AI 助理…'}</p>
            <p className="agent-empty-hint">
              {client.error?'请检查后端连接后，点击下方“重连 / 核对”恢复会话。':'正在同步对话历史与操作状态，请稍候。'}
            </p>
          </div>
        )}
        {data&&!data.messages.length&&(
          <div className="agent-empty">
            <span className="agent-empty-icon"><SparklesIcon size={18}/></span>
            <p className="agent-empty-title">向 AI 助理提问</p>
            <p className="agent-empty-hint">用自然语言查询日程、新建或调整事项，点击示例即可填入</p>
            <div className="agent-empty-prompts" role="group" aria-label="示例指令">
              {EXAMPLE_PROMPTS.map(prompt=>(
                <button
                  key={prompt}
                  type="button"
                  className="agent-prompt-chip"
                  disabled={disabled}
                  onClick={()=>fillPrompt(prompt)}
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        )}
        {data?.messages.map(m=>{
          const role=m.role==='user'?'user':'assistant'
          return (
            <article key={m.message_id} data-role={role}>
              <strong className="agent-role">
                {role==='assistant'&&<SparklesIcon size={11} className="agent-role-icon"/>}
                <span>{role==='user'?'你':'助理'}</span>
              </strong>
              <p className="agent-content">{m.content}</p>
            </article>
          )
        })}
      </div>

      {data?.feedback&&data.feedback!==data.messages.at(-1)?.content&&(
        <div className="agent-feedback" role="status">
          <InfoIcon size={13} className="agent-strip-icon"/>
          <span className="agent-feedback-text">{data.feedback}</span>
        </div>
      )}

      {data?.errorCode&&(
        <div className="agent-error-code tabular-nums">
          <AlertTriangleIcon size={12} className="agent-strip-icon"/>
          <span>错误码：{data.errorCode}</span>
        </div>
      )}

      {!!data?.candidates.length&&(
        <div className="agent-candidates" role="group" aria-label="候选项选择">
          <div className="agent-candidates-head">
            <span className="agent-candidates-label">请选择目标事项</span>
            <span className="agent-candidates-count tabular-nums">共 {data.candidates.length} 项</span>
          </div>
          <div className="agent-candidates-list">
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
                    {(scheduleText||c.done)&&(
                      <span className="agent-candidate-meta">
                        {scheduleText&&(
                          <span className="agent-candidate-time tabular-nums">
                            <ClockIcon size={11}/>
                            <span>{scheduleText}</span>
                          </span>
                        )}
                        {c.done&&(
                          <span className="agent-candidate-done">
                            <CheckIcon size={10}/>
                            <span>已完成</span>
                          </span>
                        )}
                      </span>
                    )}
                  </span>
                  <ChevronRightIcon size={12} className="agent-candidate-chevron"/>
                </button>
              )
            })}
          </div>
        </div>
      )}

      {card&&(
        <section
          className="agent-card"
          data-destructive={card.destructive?'true':'false'}
          aria-label={card.description}
        >
          <div className="agent-card-head">
            <span className="agent-card-title">
              {card.destructive
                ? <AlertTriangleIcon size={14} className="agent-card-warn-icon"/>
                : <ListChecksIcon size={14} className="agent-card-plan-icon"/>}
              <strong>{card.description}</strong>
            </span>
            <span className="agent-card-status" data-tone={cardTone}>
              {card.status==='succeeded'&&<CheckIcon size={10}/>}
              <span>{statuses[card.status]??card.status}</span>
            </span>
          </div>
          <div className="agent-card-body">
            {card.destructive&&card.status==='pending'&&(
              <div className="agent-danger-callout" role="note">
                <AlertTriangleIcon size={14} className="agent-strip-icon"/>
                <span>不可逆变更，确认后将直接修改或删除日程，请仔细核对以下明细。</span>
              </div>
            )}
            {card.lines.length>0&&(
              <ul className="agent-card-lines">
                {card.lines.map((line,i)=><li key={i}>{line}</li>)}
              </ul>
            )}
            <div className="agent-card-meta">
              <small className="agent-card-op tabular-nums">操作号 {card.operation_id}</small>
            </div>
          </div>
          {card.status==='pending'&&(
            <nav className="agent-card-actions">
              <button
                type="button"
                className={card.destructive?'agent-btn-danger':'agent-btn-primary'}
                disabled={disabled}
                onClick={()=>void client.decide(true)}
              >
                {card.destructive?<AlertTriangleIcon size={12}/>:<CheckIcon size={12}/>}
                <span>{card.confirmLabel}</span>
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
        </section>
      )}

      {showReceiptRow&&(
        <div className="agent-receipt-row">
          {data?.result.goal_satisfied?(
            <small className="agent-verified" data-tone="ok">
              <ShieldCheckIcon size={13}/>
              <span>业务回执已核验</span>
            </small>
          ):showCommittedUnverified?(
            <small className="agent-verified" data-tone="warn">
              <CheckIcon size={12}/>
              <span>操作已提交，待核验</span>
            </small>
          ):<span/>}
          {client.receipt&&(
            <button type="button" className="agent-tool-btn agent-btn-xs" onClick={()=>void client.inspectReceipt()}>
              <ShieldCheckIcon size={12}/>
              <span>核对操作回执</span>
            </button>
          )}
        </div>
      )}

      {client.error&&(
        <div className="agent-alert" role="alert">
          <span className="agent-alert-main">
            <AlertTriangleIcon size={14} className="agent-strip-icon"/>
            <span className="agent-alert-text">{client.error}</span>
          </span>
          <button type="button" className="agent-btn-quiet agent-btn-xs" onClick={()=>void client.connect()}>
            <RefreshIcon size={12}/>
            <span>重连 / 核对</span>
          </button>
        </div>
      )}

      <form className="agent-composer" onSubmit={e=>{e.preventDefault();void send()}}>
        <div className="agent-input-box" data-disabled={disabled?'true':undefined}>
          <textarea
            ref={inputRef}
            aria-label="给日历助理发消息"
            placeholder="输入指令，Enter 发送，Shift+Enter 换行…"
            maxLength={4000}
            rows={2}
            value={text}
            disabled={disabled}
            onChange={e=>{setText(e.target.value);if(data)drafts.set(data.sid,e.target.value)}}
            onKeyDown={e=>{
              if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing&&e.nativeEvent.keyCode!==229){
                e.preventDefault();void send()
              }
            }}
          />
          <div className="agent-composer-bar">
            <span className="agent-composer-hint">Enter 发送 · Shift+Enter 换行</span>
            <div className="agent-composer-right">
              {text.length>3200&&(
                <span className="agent-char-count tabular-nums">{text.length}/4000</span>
              )}
              <button type="submit" className="agent-send-btn" disabled={disabled||!text.trim()}>
                <SendIcon size={13}/>
                <span>发送</span>
              </button>
            </div>
          </div>
        </div>
      </form>
    </section>
  )
}
