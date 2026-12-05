import {useEffect,useRef,useState} from 'react'
import {settingsClient as client,type SettingsState,type Fields} from './settings-client'
import './settings.css'
import {ChevronDownIcon,RefreshIcon,SettingsIcon} from './icons'

const TABS=['外观','日期','提醒','AI','远程','数据','帮助'] as const

const localLabels:Record<string,string>={
  search:'搜索 / 命令',
  primary:'打开当天 / 新建',
  today:'回到今天',
  toggle_view:'切换视图',
  undo:'撤销',
  redo:'重做',
  previous_month:'上月',
  next_month:'下月',
  left_day:'前一天',
  right_day:'后一天',
  up_week:'上一周',
  down_week:'下一周',
  save_editor:'保存编辑',
  save_event:'保存事项',
}

const OPTION_ITEMS:Record<string,[string,string][]>={
  theme:[['modern','现代 Modern'],['slate','岩灰 Slate']],
  opacity:[['1','100%（不透明）'],['0.97','97%（微透）'],['0.92','92%（轻透）']],
  window_mode:[['desktop','桌面层（自动沉底）'],['pinned','始终置顶']],
  general_days:[['0','当天（0 天）'],['1','提前 1 天'],['3','提前 3 天']],
  ddl_days:[['0','当天（0 天）'],['1','提前 1 天'],['3','提前 3 天']],
  remote_safety_check_minutes:[['0','关闭'],['10','每 10 分钟'],['30','每 30 分钟'],['60','每 60 分钟']],
}

const DAY_STATUS_LABELS:Record<string,string>={normal:'正常',leave:'请假',holiday:'假日'}

const BRIEF_CONTENT_ITEMS:[string,string][]=[
  ['timed','当天定时事项'],
  ['untimed','全天或无具体时间'],
  ['unfinished','其余当天未完成事项'],
  ['upcoming','近期未完成 DDL'],
  ['overdue','已逾期 DDL'],
  ['completion','晚间完成统计'],
  ['send_empty','无事项时仍发送'],
]

function collect(form:HTMLFormElement,values:object,prefix=''){
  const result:Fields={}
  for(const [k,v] of Object.entries(values)){
    const el=form.elements.namedItem(prefix+k) as HTMLInputElement|null
    if(el)result[k]=typeof v==='boolean'?el.checked:typeof v==='number'?Number(el.value):el.value.trim()
  }
  return result
}

function SelectField({name,label,value,optionKey}:{name:string;label:string;value:string|number|boolean|undefined;optionKey:string}){
  const strVal=String(value??'')
  const items=OPTION_ITEMS[optionKey]??[]
  const hasCurrent=items.some(([val])=>val===strVal)
  return (
    <label className="setting-row">
      <span className="setting-label">{label}</span>
      <select className="setting-select" name={name} defaultValue={strVal}>
        {!hasCurrent&&strVal&&<option value={strVal}>{strVal}</option>}
        {items.map(([val,text])=><option key={val} value={val}>{text}</option>)}
      </select>
    </label>
  )
}

function CheckField({name,label,checked}:{name:string;label:string;checked:boolean}){
  return (
    <label className="setting-check">
      <input name={name} type="checkbox" defaultChecked={checked}/>
      <span>{label}</span>
    </label>
  )
}

function reminderTone(status:string,snoozed:boolean):'danger'|'warn'|'ok'|'neutral'{
  if(snoozed)return 'warn'
  if(/失败|已错过|停止|不确定|拒收|限流/.test(status))return 'danger'
  if(/已到|待处理|已结束|取消/.test(status))return 'warn'
  if(/已提交|成功/.test(status))return 'ok'
  return 'neutral'
}

function isAttentionStatus(status:string):boolean{
  return /已到|已错过|失败|停止|不确定|已结束|限流|拒收|取消/.test(status)
}

type BriefPreviewData={slot:string;at:string;count:number;titles:string[];progress:string}
type DeliveryResult={channel:string;status:string;detail:string}

export default function Settings({close,date}:{close:()=>void;date:string}){
  const [state,set]=useState<SettingsState>(),[tab,pick]=useState('外观'),[message,notice]=useState(''),[busy,wait]=useState(false)
  const [day,setDay]=useState<Awaited<ReturnType<typeof client.day>>>(),[end,setEnd]=useState(date),[dayChoice,chooseDay]=useState('')
  const [rows,showRows]=useState<Awaited<ReturnType<typeof client.reminders>>>()
  const [page,setPage]=useState(0),[history,setHistory]=useState<Awaited<ReturnType<typeof client.remoteHistory>>>([])
  const [release,setRelease]=useState<Awaited<ReturnType<typeof client.releases>>>()
  const [remoteStatus,status]=useState('')
  const [briefPreview,setBriefPreview]=useState<BriefPreviewData|null>(null)
  const [deliveryResults,setDeliveryResults]=useState<DeliveryResult[]|null>(null)
  const box=useRef<HTMLDialogElement>(null),active=useRef(false),locked=useRef(false)

  useEffect(()=>{
    if(tab!=='日期')return
    let live=true
    client.day(date).then(value=>{if(live){setDay(value);chooseDay(value.status)}}).catch(e=>{if(live)notice(String(e))})
    return ()=>{live=false}
  },[date,tab])

  useEffect(()=>{
    active.current=true;box.current?.showModal()
    client.read().then(s=>{if(active.current)set(s)}).catch(e=>{if(active.current)notice(String(e))})
    return ()=>{active.current=false}
  },[])

  useEffect(()=>{
    if(tab!=='远程')return
    let live=true
    const off=window.calendarSettings.onRemote(data=>{if(live)status(data.status)})
    return ()=>{live=false;off()}
  },[tab])

  async function run(task:()=>Promise<unknown>,success='已保存'){
    if(locked.current)return
    locked.current=true;wait(true);notice('')
    try{
      const result=await task()
      if(active.current){
        if(result&&typeof result==='object'&&'version' in result){
          set(result as SettingsState);setHistory([]);showRows(undefined);status('');setBriefPreview(null);setDeliveryResults(null)
        }
        notice(result===false?'操作未执行':success)
      }
    }catch(e){
      if(active.current)notice(String(e))
    }finally{
      locked.current=false;if(active.current)wait(false)
    }
  }

  function loadPage(n:number){
    return run(async()=>{const result=await client.reminders(n);if(active.current){showRows(result);setPage(n)}},'已读取提醒状态')
  }

  const v=state
  const brief=v?.reminders.brief
  const reminderRows=rows?.rows??[]
  const snoozedCount=reminderRows.filter(r=>r.snoozed).length
  const attentionCount=reminderRows.filter(r=>!r.snoozed&&isAttentionStatus(r.status)).length
  const upcomingCount=Math.max(0,reminderRows.length-snoozedCount-attentionCount)
  const canSave=Boolean(v&&tab!=='数据'&&tab!=='帮助')

  return (
    <dialog className="settings-center" ref={box} aria-label="设置中心" onCancel={close}>
      <header className="settings-header">
        <div className="settings-title-group">
          <span className="settings-title-icon"><SettingsIcon size={16}/></span>
          <div>
            <h2>设置中心</h2>
            <p className="settings-subtitle">外观偏好、日程提醒、AI 助理与档案维护</p>
          </div>
        </div>
        <button type="button" className="dialog-close" onClick={close}>关闭</button>
      </header>

      <nav className="settings-tabs" aria-label="设置分类">
        {TABS.map(t=>(
          <button
            key={t}
            type="button"
            className="settings-tab"
            aria-pressed={tab===t}
            onClick={()=>{pick(t);notice('')}}
          >
            {t}
          </button>
        ))}
      </nav>

      {!v&&(
        <div className="settings-body settings-loading">正在读取设置…</div>
      )}

      {v&&(
        <form
          id="settings-form"
          key={tab+v.version}
          className="settings-form"
          onSubmit={e=>{
            e.preventDefault()
            const form=e.currentTarget
            if(tab==='日期'&&day){
              void run(async()=>{
                const changed=await client.setDay(date,end,dayChoice,day.cursor)
                if(active.current)setDay(await client.day(date))
                return changed
              })
            }
            if(tab==='外观'){
              void run(()=>client.save('saveAppearance',v.version,{
                ...collect(form,v.appearance),
                keyboard_hotkeys:collect(form,v.appearance.keyboard_hotkeys,'key-'),
              }))
            }
            if(tab==='提醒'){
              const fields=collect(form,v.reminders)
              const briefFields=brief?collect(form,brief,'brief-'):{}
              const risk=!!(fields.qq||briefFields.qq||(v.reminders.private&&!fields.private))
              if(risk&&!confirm('这些设置可能向已绑定的 QQ 通道发送私人日历内容。授权保存？'))return
              void run(()=>client.save('saveReminders',v.version,{...fields,brief:briefFields,authorized:risk}))
            }
            if(tab==='AI'){
              const input=form.elements.namedItem('secret') as HTMLInputElement
              const patch=collect(form,v.provider)
              if(input.value)patch.api_key=input.value
              input.value=''
              void run(()=>client.save('saveProvider',v.version,patch))
            }
            if(tab==='远程'){
              const patch=collect(form,v.remote)
              const token=form.elements.namedItem('workerToken') as HTMLInputElement
              const url=(form.elements.namedItem('url') as HTMLInputElement).value.trim()
              if(url!==v.remote.remote_url)patch.remote_url=url
              if(token.value)patch.remote_token=token.value
              token.value=''
              void run(()=>client.save('saveRemote',v.version,patch))
            }
          }}
        >
          <div className="settings-scroll">
            <fieldset className="settings-fieldset" disabled={busy}>
              <div className="settings-body">

              {tab==='外观'&&(
                <>
                  <div className="bento-grid-2">
                    <section className="bento-card">
                      <div className="bento-card-head">
                        <h3>主题与窗口外观</h3>
                      </div>
                      <SelectField name="theme" label="主题" value={v.appearance.theme} optionKey="theme"/>
                      <SelectField name="opacity" label="窗口透明度" value={v.appearance.opacity} optionKey="opacity"/>
                      <SelectField name="window_mode" label="紧凑窗口模式" value={v.appearance.window_mode} optionKey="window_mode"/>
                      <hr className="bento-divider"/>
                      <div className="check-stack">
                        <CheckField name="agenda_open" label="展开紧凑日程区" checked={Boolean(v.appearance.agenda_open)}/>
                        <CheckField name="show_holidays" label="显示节假日与常用节日" checked={Boolean(v.appearance.show_holidays)}/>
                        <CheckField name="global_pinned" label="Global 工作台置顶" checked={Boolean(v.appearance.global_pinned)}/>
                      </div>
                    </section>

                    <section className="bento-card">
                      <div className="bento-card-head">
                        <h3>全局快捷键</h3>
                      </div>
                      <p className="bento-desc">在任意桌面窗口呼出工作台或 AI 助理。</p>
                      <label className="setting-stack-field">
                        <span className="setting-label">Global 快捷键</span>
                        <input
                          className="setting-input tabular-nums"
                          name="global_view_hotkey"
                          type="text"
                          defaultValue={String(v.appearance.global_view_hotkey??'')}
                        />
                      </label>
                      <label className="setting-stack-field">
                        <span className="setting-label">助理快捷键</span>
                        <input
                          className="setting-input tabular-nums"
                          name="assistant_hotkey"
                          type="text"
                          defaultValue={String(v.appearance.assistant_hotkey??'')}
                        />
                      </label>
                      {v.registered&&(
                        <div className="status-chip-row">
                          <span className="status-pill tabular-nums" data-tone={v.registered.global?'ok':'neutral'}>
                            Global · {v.registered.global||'未注册'}
                          </span>
                          <span className="status-pill tabular-nums" data-tone={v.registered.assistant?'ok':'neutral'}>
                            助理 · {v.registered.assistant||'未注册'}
                          </span>
                        </div>
                      )}
                    </section>
                  </div>

                  <details className="bento-card bento-details">
                    <summary className="bento-details-summary">
                      <span className="bento-details-title">
                        <ChevronDownIcon size={14} className="bento-chevron"/>
                        <span>本地快捷键</span>
                      </span>
                      <span className="bento-details-hint">应用窗口聚焦时生效</span>
                    </summary>
                    <div className="hotkey-grid">
                      {Object.entries(v.appearance.keyboard_hotkeys).map(([k,val])=>(
                        <label key={k} className="setting-row hotkey-row">
                          <span className="setting-label">{localLabels[k]??k}</span>
                          <input
                            className="setting-input setting-input-sm tabular-nums"
                            name={'key-'+k}
                            type="text"
                            defaultValue={String(val)}
                          />
                        </label>
                      ))}
                    </div>
                  </details>
                </>
              )}

              {tab==='日期'&&(
                <section className="bento-card">
                  <div className="bento-card-head">
                    <h3>日期状态标记</h3>
                    <span className="status-pill tabular-nums" data-tone={dayChoice==='holiday'?'danger':dayChoice==='leave'?'warn':'neutral'}>
                      当前状态 · {DAY_STATUS_LABELS[dayChoice]||dayChoice||'读取中'}
                    </span>
                  </div>
                  <p className="bento-desc">将选定日期范围标记为请假或假日，用于月历高亮与「跳过非工作日」计算。</p>
                  <div className="date-range-grid">
                    <div className="setting-stack-field">
                      <span className="setting-label">起始日期</span>
                      <div className="readonly-value tabular-nums">{date}</div>
                    </div>
                    <label className="setting-stack-field">
                      <span className="setting-label">结束日期</span>
                      <input
                        className="setting-input tabular-nums"
                        type="date"
                        min={date}
                        value={end}
                        onChange={e=>setEnd(e.target.value)}
                      />
                    </label>
                    <label className="setting-stack-field">
                      <span className="setting-label">日期状态</span>
                      <select
                        className="setting-select setting-select-full"
                        value={dayChoice}
                        onChange={e=>chooseDay(e.target.value)}
                      >
                        <option value="normal">正常</option>
                        <option value="leave">请假</option>
                        <option value="holiday">假日</option>
                      </select>
                    </label>
                  </div>
                </section>
              )}

              {tab==='提醒'&&(
                <>
                  <div className="bento-grid-2">
                    <section className="bento-card">
                      <div className="bento-card-head">
                        <h3>日程提醒规则</h3>
                      </div>
                      <CheckField name="enabled" label="启用默认即时提醒" checked={Boolean(v.reminders.enabled)}/>
                      <label className="setting-row">
                        <span className="setting-label">默认提醒时间</span>
                        <input
                          className="setting-input setting-input-time tabular-nums"
                          name="time"
                          type="time"
                          defaultValue={String(v.reminders.time??'09:00')}
                        />
                      </label>
                      <SelectField name="general_days" label="一般 / 紧急提前" value={v.reminders.general_days} optionKey="general_days"/>
                      <SelectField name="ddl_days" label="DDL / 末日 DDL 提前" value={v.reminders.ddl_days} optionKey="ddl_days"/>
                      <p className="bento-desc">仅控制使用默认规则的事项，单事项自定义规则独立生效。</p>
                    </section>

                    <section className="bento-card">
                      <div className="bento-card-head">
                        <h3>通知通道与聚合</h3>
                      </div>
                      <div className="check-stack">
                        <CheckField name="windows" label="Windows 系统通知" checked={Boolean(v.reminders.windows)}/>
                        <CheckField name="qq" label="QQ 主动推送" checked={Boolean(v.reminders.qq)}/>
                      </div>
                      <hr className="bento-divider"/>
                      <div className="check-stack">
                        <CheckField name="aggregate" label="合并同一分钟触发的同类提醒" checked={Boolean(v.reminders.aggregate)}/>
                        <CheckField name="merge_backlog" label="恢复运行时合并积压提醒" checked={Boolean(v.reminders.merge_backlog)}/>
                        <CheckField name="private" label="隐私保护：隐藏通知事项标题及详情" checked={Boolean(v.reminders.private)}/>
                      </div>
                    </section>
                  </div>

                  {brief&&(
                    <div className="bento-grid-2">
                      <section className="bento-card">
                        <div className="bento-card-head">
                          <h3>早晚每日简报</h3>
                        </div>
                        <div className="brief-slots-grid">
                          <div className="brief-slot-box">
                            <CheckField name="brief-enabled" label="晨间简报" checked={Boolean(brief.enabled)}/>
                            <input
                              className="setting-input setting-input-time tabular-nums"
                              aria-label="晨间简报时间"
                              name="brief-time"
                              type="time"
                              defaultValue={String(brief.time??'08:30')}
                            />
                          </div>
                          <div className="brief-slot-box">
                            <CheckField name="brief-evening_enabled" label="晚间简报" checked={Boolean(brief.evening_enabled)}/>
                            <input
                              className="setting-input setting-input-time tabular-nums"
                              aria-label="晚间简报时间"
                              name="brief-evening_time"
                              type="time"
                              defaultValue={String(brief.evening_time??'20:30')}
                            />
                          </div>
                        </div>

                        <span className="bento-subhead">简报内容</span>
                        <div className="brief-checks-grid">
                          {BRIEF_CONTENT_ITEMS.filter(([k])=>k in brief).map(([k,label])=>(
                            <CheckField key={k} name={'brief-'+k} label={label} checked={Boolean(brief[k])}/>
                          ))}
                        </div>

                        <label className="setting-row">
                          <span className="setting-label">DDL 展望天数</span>
                          <input
                            className="setting-input setting-input-num tabular-nums"
                            name="brief-days"
                            type="number"
                            min={1}
                            max={30}
                            defaultValue={String(brief.days??3)}
                          />
                        </label>

                        <hr className="bento-divider"/>
                        <div className="brief-channels-row">
                          <span className="setting-label">简报通道</span>
                          <div className="inline-checks">
                            <CheckField name="brief-windows" label="Windows" checked={Boolean(brief.windows)}/>
                            <CheckField name="brief-qq" label="QQ" checked={Boolean(brief.qq)}/>
                          </div>
                        </div>
                      </section>

                      <section className="bento-card">
                        <div className="bento-card-head">
                          <h3>简报实时预览</h3>
                        </div>
                        <div className="action-row">
                          {(['morning','evening'] as const).map(slot=>(
                            <button
                              type="button"
                              key={slot}
                              className="btn-secondary btn-sm"
                              onClick={async e=>{
                                const form=e.currentTarget.form!
                                const briefPatch=collect(form,brief,'brief-')
                                const priv=(form.elements.namedItem('private') as HTMLInputElement).checked
                                try{
                                  const r=await client.preview(slot,briefPatch,priv)
                                  if(active.current){
                                    setBriefPreview({slot,...r})
                                    notice([r.at,r.count+' 项',r.progress,...r.titles].filter(Boolean).join(' · '))
                                  }
                                }catch(error){
                                  if(active.current)notice(String(error))
                                }
                              }}
                            >
                              {slot==='morning'?'预览晨间简报':'预览晚间简报'}
                            </button>
                          ))}
                        </div>
                        <div className="brief-preview-box">
                          {briefPreview?(
                            <>
                              <div className="brief-preview-head">
                                <strong>{briefPreview.slot==='morning'?'晨间简报预览':'晚间简报预览'}</strong>
                                <span className="status-pill tabular-nums" data-tone="accent">{briefPreview.count} 项</span>
                              </div>
                              <div className="brief-preview-meta tabular-nums">
                                <span>{briefPreview.at.replace('T',' ')}</span>
                                {briefPreview.progress&&<span>· {briefPreview.progress}</span>}
                              </div>
                              {briefPreview.titles.length>0?(
                                <ul className="brief-preview-list">
                                  {briefPreview.titles.map((t,i)=><li key={i}>{t}</li>)}
                                </ul>
                              ):(
                                <p className="bento-desc">当前预览时段暂无安排。</p>
                              )}
                            </>
                          ):(
                            <p className="brief-preview-empty">点击上方按钮，按当前勾选内容实时预览晨间或晚间简报。</p>
                          )}
                        </div>
                      </section>
                    </div>
                  )}

                  <section className="bento-card">
                    <div className="bento-card-head">
                      <h3>通道试发与回执</h3>
                    </div>
                    <div className="delivery-toolbar">
                      <select className="setting-select" name="deliverySlot" aria-label="试发内容">
                        <option value="test">通道测试</option>
                        <option value="morning">晨间简报</option>
                        <option value="evening">晚间简报</option>
                      </select>
                      {(['windows','qq'] as const).map(channel=>(
                        <button
                          type="button"
                          key={channel}
                          className="btn-secondary btn-sm"
                          onClick={e=>{
                            const form=e.currentTarget.form!
                            const slot=(form.elements.namedItem('deliverySlot') as HTMLSelectElement).value
                            if(channel==='qq'&&!confirm('向当前绑定的 QQ 通道发送所选测试内容？'))return
                            void run(
                              ()=>client.delivery(
                                slot,
                                channel,
                                v.version,
                                brief?collect(form,brief,'brief-'):{},
                                (form.elements.namedItem('private') as HTMLInputElement).checked
                              ),
                              '已提交测试，可查看投递结果'
                            )
                          }}
                        >
                          试发 {channel==='windows'?'Windows 替身通知':'QQ'}
                        </button>
                      ))}
                      <button
                        type="button"
                        className="btn-secondary btn-sm"
                        onClick={async()=>{
                          try{
                            const results=await client.deliveries()
                            if(active.current){
                              setDeliveryResults(results)
                              notice(results.map(r=>[r.channel,r.status,r.detail].join(' ')).join(' · ')||'暂无试发')
                            }
                          }catch(e){
                            if(active.current)notice(String(e))
                          }
                        }}
                      >
                        查看试发结果
                      </button>
                    </div>
                    {deliveryResults!==null&&(
                      <div className="delivery-results">
                        {deliveryResults.length>0?deliveryResults.map((r,i)=>(
                          <div key={i} className="delivery-row">
                            <span className="status-pill" data-tone="accent">{r.channel}</span>
                            <span className="status-pill" data-tone={/失败|错误/.test(r.status)?'danger':/成功|已提交/.test(r.status)?'ok':'neutral'}>
                              {r.status}
                            </span>
                            <span className="delivery-detail">{r.detail}</span>
                          </div>
                        )):<p className="bento-desc">暂无试发记录。</p>}
                      </div>
                    )}
                  </section>

                  <section className="bento-card">
                    <div className="bento-card-head">
                      <div className="bento-head-left">
                        <h3>提醒计划明细</h3>
                        {rows&&<span className="status-pill tabular-nums" data-tone="neutral">共 {rows.total} 条</span>}
                      </div>
                      <button type="button" className="btn-secondary btn-sm" onClick={()=>void loadPage(0)}>
                        <RefreshIcon size={12}/>
                        <span>查看提醒状态</span>
                      </button>
                    </div>

                    {rows?(
                      <>
                        <div className="metric-strip">
                          <div className="metric-tile" data-tone={attentionCount>0?'danger':'neutral'}>
                            <strong className="tabular-nums">{attentionCount}</strong>
                            <span>需要处理</span>
                          </div>
                          <div className="metric-tile" data-tone={snoozedCount>0?'warn':'neutral'}>
                            <strong className="tabular-nums">{snoozedCount}</strong>
                            <span>已稍后提醒</span>
                          </div>
                          <div className="metric-tile" data-tone="accent">
                            <strong className="tabular-nums">{upcomingCount}</strong>
                            <span>即将提醒</span>
                          </div>
                        </div>

                        {reminderRows.length>0?(
                          <div className="reminder-table-wrap">
                            <table className="reminder-table">
                              <thead>
                                <tr>
                                  <th>事项</th>
                                  <th>提醒状态</th>
                                  <th>计划时间</th>
                                  <th>Windows</th>
                                  <th>QQ</th>
                                  <th>操作</th>
                                </tr>
                              </thead>
                              <tbody>
                                {reminderRows.map((r,i)=>(
                                  <tr key={r.id+':'+r.plan+':'+i}>
                                    <td>
                                      <div className="reminder-title">{r.title}</div>
                                      {r.detail&&<div className="reminder-detail">{r.detail}</div>}
                                    </td>
                                    <td>
                                      <span className="status-pill" data-tone={reminderTone(r.status,r.snoozed)}>
                                        {r.status}
                                      </span>
                                    </td>
                                    <td className="tabular-nums reminder-when">{r.when.replace('T',' ')}</td>
                                    <td className="reminder-chan">{r.windows}</td>
                                    <td className="reminder-chan">{r.qq}</td>
                                    <td>
                                      {r.snoozed?(
                                        <button
                                          type="button"
                                          className="btn-secondary btn-xs"
                                          onClick={()=>void run(async()=>{
                                            const changed=await client.cancelSnooze(r.id,r.plan,rows.cursor)
                                            if(active.current)showRows(await client.reminders(page))
                                            return changed
                                          },'已取消稍后提醒')}
                                        >
                                          取消稍后提醒
                                        </button>
                                      ):<span className="reminder-dash">—</span>}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        ):(
                          <p className="bento-desc">当前页暂无提醒计划。</p>
                        )}

                        <nav className="settings-pager" aria-label="提醒计划分页">
                          <button type="button" className="btn-secondary btn-xs" disabled={!page} onClick={()=>void loadPage(page-1)}>上一页</button>
                          <span className="pager-text tabular-nums">第 {page+1} / {Math.max(1,Math.ceil(rows.total/50))} 页</span>
                          <button type="button" className="btn-secondary btn-xs" disabled={(page+1)*50>=rows.total} onClick={()=>void loadPage(page+1)}>下一页</button>
                        </nav>
                      </>
                    ):(
                      <p className="bento-desc">点击「查看提醒状态」读取当前调度计划、渠道回执与稍后提醒条目。</p>
                    )}
                  </section>
                </>
              )}

              {tab==='AI'&&(
                <>
                  <div className="status-banner">
                    <span
                      className="status-pill"
                      data-tone={v.provider.httpRunning?'ok':v.provider.http_enabled?'warn':'neutral'}
                    >
                      本机 API · {v.provider.httpRunning?'运行中':v.provider.http_enabled?'未启动，请检查端口':'已关闭'}
                    </span>
                    <span className="status-pill" data-tone={v.provider.hasKey?'ok':'neutral'}>
                      模型密钥 · {v.provider.hasKey?'已配置':'尚未配置'}
                    </span>
                  </div>

                  <div className="bento-grid-2">
                    <section className="bento-card">
                      <div className="bento-card-head">
                        <h3>远程模型配置</h3>
                      </div>
                      <p className="bento-desc">仅发送必要消息及查询到的日历片段，不会上传完整档案。</p>
                      <label className="setting-stack-field">
                        <span className="setting-label">模型 HTTPS 地址</span>
                        <input
                          className="setting-input"
                          name="endpoint"
                          type="text"
                          defaultValue={String(v.provider.endpoint??'')}
                        />
                      </label>
                      <div className="field-inline-2">
                        <label className="setting-stack-field">
                          <span className="setting-label">模型名称</span>
                          <input
                            className="setting-input"
                            name="model"
                            type="text"
                            defaultValue={String(v.provider.model??'')}
                          />
                        </label>
                        <label className="setting-stack-field">
                          <span className="setting-label">超时秒数</span>
                          <input
                            className="setting-input tabular-nums"
                            name="timeout"
                            type="number"
                            defaultValue={String(v.provider.timeout??30)}
                          />
                        </label>
                      </div>
                      <label className="setting-stack-field">
                        <span className="setting-label">API Key（{v.provider.hasKey?'已配置，留空保留':'尚未配置'}）</span>
                        <input
                          className="setting-input"
                          type="password"
                          name="secret"
                          autoComplete="new-password"
                          maxLength={2048}
                          placeholder={v.provider.hasKey?'留空保留已有密钥':'输入模型服务 API Key'}
                        />
                      </label>
                      <CheckField name="consent" label="允许将消息发送至模型服务" checked={Boolean(v.provider.consent)}/>
                    </section>

                    <section className="bento-card">
                      <div className="bento-card-head">
                        <h3>本机 API 与操作</h3>
                      </div>
                      <CheckField name="http_enabled" label="启用本机 API" checked={Boolean(v.provider.http_enabled)}/>
                      <label className="setting-row">
                        <span className="setting-label">本机 API 端口</span>
                        <input
                          className="setting-input setting-input-num tabular-nums"
                          name="port"
                          type="number"
                          defaultValue={String(v.provider.port??'')}
                        />
                      </label>
                      <hr className="bento-divider"/>
                      <span className="bento-subhead">连通性与密钥管理</span>
                      <div className="action-grid-2">
                        <button type="button" className="btn-secondary btn-sm" onClick={()=>void run(client.checkProvider,'已收到模型响应')}>
                          测试已保存配置
                        </button>
                        <button type="button" className="btn-secondary btn-sm" onClick={()=>void run(client.copyToken,'本机 API Token 已复制')}>
                          复制本机 Token
                        </button>
                        <button type="button" className="btn-secondary btn-sm" onClick={()=>void run(()=>client.save('saveProvider',v.version,{api_key:''}),'已移除密钥')}>
                          移除密钥
                        </button>
                        <button
                          type="button"
                          className="btn-danger-ghost btn-sm"
                          onClick={()=>{if(confirm('重置 AI 配置、清除模型密钥并关闭远程服务？'))void run(()=>client.clearProvider(v.version),'已重置 AI 配置')}}
                        >
                          清除 AI 设置
                        </button>
                      </div>
                    </section>
                  </div>
                </>
              )}

              {tab==='远程'&&(
                <>
                  <section className="bento-card remote-summary-card">
                    <div className="bento-card-head">
                      <div className="bento-head-left">
                        <h3>连接状态</h3>
                        <span className="status-pill" data-tone={v.remote.bound?'ok':'neutral'}>
                          {v.remote.bound?'已绑定':'未绑定'}
                        </span>
                      </div>
                      {v.remote.bound&&v.remote.remote_display_name&&(
                        <span className="remote-account-name">{String(v.remote.remote_display_name)}</span>
                      )}
                    </div>
                    <p className="remote-live-status">{remoteStatus||String(v.remote.status||'暂无远程状态')}</p>
                  </section>

                  <div className="bento-grid-2">
                    <section className="bento-card">
                      <div className="bento-card-head">
                        <h3>远程服务设置</h3>
                      </div>
                      <CheckField name="remote_enabled" label="启用远程服务" checked={Boolean(v.remote.remote_enabled)}/>
                      <SelectField
                        name="remote_safety_check_minutes"
                        label="兜底检查间隔（分钟）"
                        value={v.remote.remote_safety_check_minutes}
                        optionKey="remote_safety_check_minutes"
                      />
                      <label className="setting-stack-field">
                        <span className="setting-label">服务地址</span>
                        <input
                          className="setting-input"
                          name="url"
                          type="text"
                          defaultValue={String(v.remote.remote_url??'')}
                          placeholder="https://..."
                        />
                      </label>
                      <label className="setting-stack-field">
                        <span className="setting-label">手动 Worker Token（留空保留）</span>
                        <input
                          className="setting-input"
                          type="password"
                          name="workerToken"
                          autoComplete="new-password"
                          placeholder="留空保留当前凭证"
                        />
                      </label>
                    </section>

                    <section className="bento-card">
                      <div className="bento-card-head">
                        <h3>设备绑定与诊断</h3>
                      </div>
                      <label className="setting-stack-field">
                        <span className="setting-label">设备绑定码</span>
                        <input
                          className="setting-input tabular-nums"
                          name="code"
                          type="text"
                          autoComplete="off"
                          placeholder="输入客户端激活码"
                        />
                      </label>
                      <div className="action-row">
                        <button
                          type="button"
                          className="btn-primary btn-sm"
                          onClick={e=>{
                            const form=e.currentTarget.form!
                            const url=(form.elements.namedItem('url') as HTMLInputElement).value
                            const code=form.elements.namedItem('code') as HTMLInputElement
                            const value=code.value
                            code.value=''
                            void run(()=>client.bind(v.version,url,value),'绑定完成')
                          }}
                        >
                          绑定
                        </button>
                        <button
                          type="button"
                          className="btn-danger-ghost btn-sm"
                          disabled={!v.remote.bound}
                          onClick={()=>{if(confirm('解绑并停止当前设备的远程服务？'))void run(()=>client.unbind(v.version),'已解绑')}}
                        >
                          解绑
                        </button>
                      </div>
                      <hr className="bento-divider"/>
                      <span className="bento-subhead">队列与连通性诊断</span>
                      <div className="action-row">
                        <button type="button" className="btn-secondary btn-sm" onClick={()=>void run(client.checkRemote,'已请求连接检查')}>
                          立即检查队列
                        </button>
                        <button
                          type="button"
                          className="btn-secondary btn-sm"
                          onClick={e=>{
                            const url=(e.currentTarget.form!.elements.namedItem('url') as HTMLInputElement).value
                            void run(async()=>{if(!await client.health(url))throw Error('公共健康检查失败')},'公共健康检查通过')
                          }}
                        >
                          测试连接
                        </button>
                        <button
                          type="button"
                          className="btn-secondary btn-sm"
                          onClick={()=>void run(async()=>{const h=await client.remoteHistory();if(active.current)setHistory(h)},'已读取当前绑定的处理历史')}
                        >
                          最近处理
                        </button>
                      </div>
                    </section>
                  </div>

                  {history.length>0&&(
                    <section className="bento-card">
                      <div className="bento-card-head">
                        <h3>最近远程处理记录</h3>
                        <span className="status-pill tabular-nums" data-tone="neutral">{history.length} 条</span>
                      </div>
                      <div className="history-list">
                        {history.map((r,i)=>(
                          <div key={i} className="history-row">
                            <span className="status-pill" data-tone="accent">{r.channel}</span>
                            <span className="status-pill" data-tone={/失败|错误/.test(r.result)?'danger':/成功|完成/.test(r.result)?'ok':'neutral'}>
                              {r.result}
                            </span>
                            <span className="history-meta">{r.upload}</span>
                            <span className="history-meta">{r.notification}</span>
                          </div>
                        ))}
                      </div>
                    </section>
                  )}
                </>
              )}

              {tab==='数据'&&(
                <section className="bento-card">
                  <div className="bento-card-head">
                    <h3>数据存储与备份</h3>
                    <span className="status-pill" data-tone={v.storage==='SQLite'?'ok':'warn'}>
                      当前存储 · {v.storage}
                    </span>
                  </div>
                  <p className="bento-desc">建议定期创建备份。执行恢复或导入前系统会自动核验文件并保护当前档案。</p>
                  <div className="action-row">
                    {([
                      ['backup','创建备份'],
                      ...(v.storage==='JSON'
                        ?[['upgrade','升级到 SQLite']]
                        :[['restore','恢复备份'],['import','导入旧 JSON']]),
                    ] as [string,string][]).map(([action,text])=>(
                      <button
                        type="button"
                        key={action}
                        className={action==='backup'||action==='upgrade'?'btn-primary btn-sm':'btn-secondary btn-sm'}
                        onClick={()=>void run(()=>client.file(action),'文件操作已完成')}
                      >
                        {text}
                      </button>
                    ))}
                  </div>
                </section>
              )}

              {tab==='帮助'&&(
                <>
                  <section className="bento-card">
                    <div className="bento-card-head">
                      <h3>快捷操作指南</h3>
                    </div>
                    <ul className="help-list">
                      <li>在「搜索 / 命令」中输入事项名称或 <code>YYYY-MM-DD</code> 日期，也可快速浏览未来 7 天与全部 DDL。</li>
                      <li>月度排期（Flow）与时间轴（Timeline）支持直接拖动事项或首尾端点调整排期，按 <code>Esc</code> 取消拖动。</li>
                      <li>按住 <code>Ctrl</code> 点击可多选事项，按住 <code>Shift</code> 可连选区间，右键打开快捷菜单。</li>
                      <li>全局与应用内本地快捷键均可在「外观」页查看或自定义。</li>
                    </ul>
                  </section>

                  <section className="bento-card">
                    <div className="bento-card-head">
                      <h3>版本与更新日志</h3>
                      <button
                        type="button"
                        className="btn-secondary btn-sm"
                        onClick={()=>void run(async()=>{const r=await client.releases('current');if(active.current)setRelease(r)},'已读取本地更新记录')}
                      >
                        版本与更新日志
                      </button>
                    </div>
                    {release&&(
                      <div className="release-viewer">
                        <select
                          className="setting-select"
                          aria-label="版本"
                          value={release.current}
                          onChange={e=>{
                            const ver=e.target.value
                            void run(async()=>{const r=await client.releases(ver);if(active.current)setRelease(r)},'已读取')
                          }}
                        >
                          {release.versions.map(ver=><option key={ver} value={ver}>{ver}</option>)}
                        </select>
                        <pre className="release-notes">{release.notes}</pre>
                      </div>
                    )}
                  </section>
                </>
              )}

              </div>
            </fieldset>
          </div>
        </form>
      )}

      <footer className="settings-footer">
        <output
          role="status"
          aria-live="polite"
          className="settings-status"
          data-tone={/失败|错误|无效|变化|未启动|未执行/.test(message)?'danger':/已保存|已完成|通过|已复制|已读取|已重新读取|已取消|已移除|已重置|绑定完成|已解绑/.test(message)?'ok':undefined}
        >{message}</output>
        <div className="settings-footer-actions">
          <button
            type="button"
            className="btn-secondary"
            disabled={busy}
            onClick={()=>void run(client.read,'已重新读取')}
          >
            重新读取
          </button>
          {canSave&&(
            <button
              type="submit"
              form="settings-form"
              className="btn-primary"
              disabled={busy}
            >
              保存当前页
            </button>
          )}
        </div>
      </footer>
    </dialog>
  )
}
