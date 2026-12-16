import {useEffect,useRef,useState,useSyncExternalStore} from 'react'
import {
  AlertTriangleIcon,
  ChevronDownIcon,
  CopyIcon,
  PlugIcon,
  PlusIcon,
  RefreshIcon,
  ShieldCheckIcon,
  SparklesIcon,
  TerminalIcon,
  TrashIcon,
} from './icons'
import type {OpenToolGrant,OpenToolKind,OpenToolScope} from './open-tools-api'
import {
  APPROVAL_SPECIMENS,
  CLI_EXIT_CODES,
  OPEN_TOOL_LABEL_MAX,
  OPEN_TOOL_MAX_GRANTS,
  OPEN_TOOL_MAX_WRITES_PER_GRANT,
  OPEN_TOOL_SCOPES,
  OpenToolsController,
  buildCliExamples,
  buildMcpConfigSnippet,
  resolveDcalCommandPath,
  toggleOpenToolScope,
  validateGrantLabel,
  type ApprovalSpecimenState,
  type OpenToolsSnapshot,
} from './open-tools-client'
import './open-tools.css'

export interface OpenToolsSettingsPanelProps {
  standalone:boolean
  controller?:OpenToolsController
  initialShowPairing?:boolean
}

const STATUS_PILL_MAP:Record<
  OpenToolsSnapshot['status'],
  {tone:'ok'|'accent'|'warn'|'danger'|'neutral';text:string}
>={
  unwired:{tone:'warn',text:'Main / Preload 接口待接入'},
  loading:{tone:'accent',text:'正在读取授权状态…'},
  offline:{tone:'danger',text:'后端离线'},
  unavailable:{tone:'danger',text:'凭据台账不可用'},
  listen_error:{tone:'warn',text:'监听异常'},
  unpaired:{tone:'neutral',text:'未授权（不监听）'},
  authorized:{tone:'ok',text:'已授权'},
  unknown:{tone:'warn',text:'上次操作结果未知'},
}

async function copyPlainText(text:string):Promise<boolean>{
  if(typeof navigator==='undefined'||!navigator.clipboard?.writeText)return false
  try{
    await navigator.clipboard.writeText(text)
    return true
  }catch{
    return false
  }
}

export function OpenToolsSettingsPanel({
  standalone,
  controller,
  initialShowPairing=false,
}:OpenToolsSettingsPanelProps){
  const [owned]=useState(()=>controller?null:new OpenToolsController())
  const active=controller??owned!

  const snap=useSyncExternalStore(
    cb=>active.subscribe(cb),
    ()=>active.getSnapshot(),
    ()=>active.getSnapshot(),
  )

  const [pairingOpen,setPairingOpen]=useState(initialShowPairing)
  const [draftKind,setDraftKind]=useState<OpenToolKind>('mcp')
  const [draftLabel,setDraftLabel]=useState('')
  const [draftScopes,setDraftScopes]=useState<OpenToolScope[]>([])
  const [scopeNote,setScopeNote]=useState<string|null>(null)
  const [expandedGuideId,setExpandedGuideId]=useState<string|null>(null)
  const [revokingId,setRevokingId]=useState<string|null>(null)
  const [copyNotice,setCopyNotice]=useState<string|null>(null)
  const [specimenState,setSpecimenState]=useState<ApprovalSpecimenState>('pending')

  const addBtnRef=useRef<HTMLButtonElement>(null)
  const labelInputRef=useRef<HTMLInputElement>(null)
  const revokeTriggerRefs=useRef<Map<string,HTMLButtonElement>>(new Map())
  const revokeCancelRef=useRef<HTMLButtonElement>(null)

  useEffect(()=>{
    if(!owned)return
    owned.start()
    return ()=>{
      owned.dispose()
    }
  },[owned])

  useEffect(()=>{
    if(pairingOpen){
      requestAnimationFrame(()=>{
        labelInputRef.current?.focus()
      })
    }
  },[pairingOpen])

  useEffect(()=>{
    if(revokingId){
      requestAnimationFrame(()=>{
        revokeCancelRef.current?.focus()
      })
    }
  },[revokingId])

  useEffect(()=>{
    if(snap.lastCreated){
      setExpandedGuideId(snap.lastCreated.id)
    }
  },[snap.lastCreated?.id])

  const state=snap.state
  const grants=state?.grants??[]
  const mcpGrants=grants.filter(g=>g.kind==='mcp')
  const cliGrants=grants.filter(g=>g.kind==='cli')
  const canMutate=standalone&&snap.active&&!snap.loading&&!snap.busy&&Boolean(state)
  const atLimit=grants.length>=OPEN_TOOL_MAX_GRANTS
  const resolvedDcal=resolveDcalCommandPath(snap.dcalPath)
  const statusPill=STATUS_PILL_MAP[snap.status]
  const labelCheck=validateGrantLabel(draftLabel)
  const memoChecked=draftScopes.includes('memos.create')

  const specimen=
    APPROVAL_SPECIMENS.find(item=>item.state===specimenState)??APPROVAL_SPECIMENS[0]

  const openPairing=()=>{
    setDraftKind('mcp')
    setDraftLabel('')
    setDraftScopes([])
    setScopeNote(null)
    active.clearFeedback()
    setPairingOpen(true)
  }

  const closePairing=()=>{
    setPairingOpen(false)
    setScopeNote(null)
    requestAnimationFrame(()=>{
      addBtnRef.current?.focus()
    })
  }

  const handleCopy=async (text:string,successMsg:string)=>{
    const ok=await copyPlainText(text)
    setCopyNotice(ok?successMsg:'当前环境不支持自动剪贴板，请手动选中上方文本复制。')
  }

  const renderGuide=(grant:OpenToolGrant)=>{
    if(grant.kind==='mcp'){
      const snippet=buildMcpConfigSnippet(grant.id,snap.dcalPath)
      return (
        <div className="ot-snippet-box" aria-label={`MCP 接入配置 ${grant.label}`}>
          <div className="ot-snippet-head">
            <span>MCP Stdio 配置（不包含密钥，直接复制至宿主配置文件 mcpServers）</span>
            <button
              type="button"
              className="btn-secondary btn-xs"
              onClick={()=>void handleCopy(snippet,'已复制 MCP 配置示例')}
            >
              <CopyIcon size={11}/>
              <span>复制 JSON</span>
            </button>
          </div>
          <pre className="ot-code">{snippet}</pre>
          <p className="bento-desc">
            仅传递客户端授权 ID；本机端口与受 DPAPI 保护的凭据由 dcal.exe 自动从当前用户配置目录读取。
            {!snap.dcalPath&&' 当前未注入 dcal.exe 绝对路径，请先等待主程序提供实际路径后再填入宿主配置。'}
          </p>
        </div>
      )
    }

    const examples=buildCliExamples(grant.id,grant.scopes,snap.dcalPath)
    return (
      <div className="ot-snippet-box" aria-label={`CLI 调用示例 ${grant.label}`}>
        <div className="ot-snippet-head">
          <span>CLI 命令示例（程序路径：{resolvedDcal}）</span>
          <button
            type="button"
            className="btn-secondary btn-xs"
            onClick={()=>void handleCopy(examples.map(e=>e.command).join('\n'),'已复制 CLI 命令示例')}
          >
            <CopyIcon size={11}/>
            <span>复制全部命令</span>
          </button>
        </div>
        {examples.map(item=>(
          <div key={item.title} className="ot-cli-item">
            <div className="ot-cli-item-head">
              <span>{item.title}</span>
              <button
                type="button"
                className="btn-secondary btn-xs"
                onClick={()=>void handleCopy(item.command,`已复制「${item.title}」`)}
              >
                <CopyIcon size={10}/>
                <span>复制</span>
              </button>
            </div>
            <pre className="ot-code">{item.command}</pre>
            {item.note&&<span className="bento-desc">{item.note}</span>}
          </div>
        ))}
      </div>
    )
  }

  const renderGrantGroup=(
    kind:OpenToolKind,
    title:string,
    emptyText:string,
    items:OpenToolGrant[],
  )=>(
    <div className="ot-group-list" role="region" aria-label={title}>
      <div className="ot-group-head">
        <span className="ot-group-title">
          {kind==='mcp'?<PlugIcon size={13}/>:<TerminalIcon size={13}/>}
          <span>{title}</span>
        </span>
        <span className="bento-details-hint tabular-nums">{items.length} 份</span>
      </div>

      {items.length===0?(
        <div className="ot-empty-box">{emptyText}</div>
      ):(
        items.map(grant=>{
          const guideOpen=expandedGuideId===grant.id
          const confirmingRevoke=revokingId===grant.id
          return (
            <div key={grant.id} className="ot-grant-card">
              <div className="ot-grant-top">
                <div className="ot-grant-identity">
                  <div className="ot-grant-title-row">
                    <strong className="ot-grant-label">{grant.label}</strong>
                    <span className="status-pill" data-tone="neutral">{grant.kind.toUpperCase()}</span>
                  </div>
                  <span className="ot-grant-id tabular-nums" title={grant.id}>
                    授权 ID：{grant.id}
                  </span>
                </div>

                <div className="ot-grant-actions">
                  <button
                    type="button"
                    className="btn-secondary btn-xs"
                    onClick={()=>void handleCopy(grant.id,'已复制授权 ID')}
                  >
                    <CopyIcon size={11}/>
                    <span>复制 ID</span>
                  </button>
                  <button
                    type="button"
                    className="btn-secondary btn-xs"
                    aria-expanded={guideOpen}
                    onClick={()=>setExpandedGuideId(guideOpen?null:grant.id)}
                  >
                    <span>{guideOpen?'收起接入':'接入说明'}</span>
                  </button>
                  {standalone&&(
                    <button
                      ref={el=>{
                        if(el)revokeTriggerRefs.current.set(grant.id,el)
                        else revokeTriggerRefs.current.delete(grant.id)
                      }}
                      type="button"
                      className="btn-danger-ghost btn-xs"
                      disabled={!canMutate||confirmingRevoke}
                      onClick={()=>{
                        active.clearFeedback()
                        setRevokingId(grant.id)
                      }}
                    >
                      <TrashIcon size={11}/>
                      <span>撤销</span>
                    </button>
                  )}
                </div>
              </div>

              <div className="ot-scope-chips" aria-label="已授予权限">
                {grant.scopes.map(sc=>{
                  const meta=OPEN_TOOL_SCOPES.find(s=>s.id===sc)
                  const tagKind=meta?.isMemoCreateOnly
                    ?'memo'
                    :meta?.needsNativeApproval
                      ?'approval'
                      :undefined
                  return (
                    <span key={sc} className="ot-scope-chip" data-kind={tagKind}>
                      <span>{meta?.label??sc}</span>
                      {meta?.isMemoCreateOnly&&<span>（仅新增 · 无 Undo）</span>}
                      {meta?.needsNativeApproval&&<span>（原生审批）</span>}
                    </span>
                  )
                })}
              </div>

              {confirmingRevoke&&(
                <div className="danger-confirm-bar" role="alert">
                  <span className="danger-confirm-prompt">
                    <AlertTriangleIcon size={14}/>
                    <span>
                      确认撤销「{grant.label}」？生效后该客户端所有在途待办及回执查询立即失效（已提交的事务不会回滚），且旧凭据无法再接入。
                    </span>
                  </span>
                  <div className="danger-confirm-actions">
                    <button
                      ref={revokeCancelRef}
                      type="button"
                      className="btn-secondary btn-xs"
                      disabled={snap.busy}
                      onClick={()=>{
                        setRevokingId(null)
                        requestAnimationFrame(()=>{
                          revokeTriggerRefs.current.get(grant.id)?.focus()
                        })
                      }}
                    >
                      取消
                    </button>
                    <button
                      type="button"
                      className="btn-danger-solid btn-xs"
                      disabled={snap.busy}
                      onClick={()=>{
                        const targetId=grant.id
                        setRevokingId(null)
                        void active.revokeGrant(targetId)
                      }}
                    >
                      确认撤销
                    </button>
                  </div>
                </div>
              )}

              {guideOpen&&renderGuide(grant)}
            </div>
          )
        })
      )}
    </div>
  )

  return (
    <div className="ot-root">
      {/* 1. Connection & Built-in Agent Overview */}
      <section className="bento-card" aria-label="开放集成总览与内置 Agent 开关">
        <div className="bento-card-head">
          <div className="bento-head-left">
            <h3>运行状态与内置推理开关</h3>
            <span className="status-pill tabular-nums" data-tone={statusPill.tone} role="status">
              {statusPill.text}
            </span>
            {snap.demoMode&&(
              <span className="status-pill" data-tone="warn">模拟预览中</span>
            )}
          </div>
          <div className="ot-callout-actions">
            {snap.active&&(
              <button
                type="button"
                className="btn-secondary btn-xs"
                disabled={snap.loading||snap.busy}
                onClick={()=>void active.refresh(true)}
              >
                <RefreshIcon size={11}/>
                <span>重新读取</span>
              </button>
            )}
            {snap.demoMode&&(
              <button
                type="button"
                className="btn-secondary btn-xs"
                onClick={()=>{
                  setPairingOpen(false)
                  setRevokingId(null)
                  active.exitDemoMode()
                }}
              >
                退出模拟
              </button>
            )}
          </div>
        </div>

        {!snap.hasRealApi&&!snap.demoMode&&(
          <div className="ot-callout" data-tone="warn" role="status">
            <div className="ot-callout-main">
              <AlertTriangleIcon size={15}/>
              <span>
                当前 Main / Preload 尚未暴露受控 <code>window.calendarTools</code> 接口（待 Astra OI-5 接入 <code>toolsState</code> / <code>toolsAgent</code> / <code>toolsGrant</code> / <code>toolsRevoke</code> 与 <code>dcalPath</code>）。
                界面不直接访问回环 HTTP、本地 DPAPI 文件或任何原生审批决定接口。
              </span>
            </div>
            {standalone&&(
              <div className="ot-callout-actions">
                <button
                  type="button"
                  className="btn-primary btn-xs"
                  onClick={()=>active.enterDemoMode()}
                >
                  启用离线模拟演示
                </button>
              </div>
            )}
          </div>
        )}

        {!standalone&&snap.hasRealApi&&(
          <p className="bento-desc">请在独立设置中心窗口中启用内置开关、配对 CLI/MCP 或撤销授权。</p>
        )}

        {snap.feedback&&(
          <div
            className="ot-callout"
            data-tone={snap.feedback.kind==='error'?'danger':snap.feedback.kind==='warn'?'warn':'ok'}
            role={snap.feedback.kind==='error'?'alert':'status'}
          >
            <div className="ot-callout-main">
              <AlertTriangleIcon size={14}/>
              <span>{snap.feedback.message}</span>
            </div>
            <div className="ot-callout-actions">
              <button
                type="button"
                className="btn-secondary btn-xs"
                onClick={()=>active.clearFeedback()}
              >
                知道了
              </button>
            </div>
          </div>
        )}

        {copyNotice&&(
          <div className="ot-callout" data-tone="info" role="status">
            <div className="ot-callout-main">
              <span>{copyNotice}</span>
            </div>
            <div className="ot-callout-actions">
              <button
                type="button"
                className="btn-secondary btn-xs"
                onClick={()=>setCopyNotice(null)}
              >
                关闭
              </button>
            </div>
          </div>
        )}

        <div className="ot-agent-row">
          <div className="ot-agent-copy">
            <strong>
              <SparklesIcon size={13}/> 内置 Calendar Agent 推理开关
            </strong>
            <span>
              独立控制桌面对话与聊天 HTTP 的模型推理。关闭后仍保留 QQ 确定性快捷查询、系统提醒及已授权 CLI / MCP（外部调用 0 次内部 LLM 调用）。
            </span>
          </div>
          <button
            type="button"
            role="switch"
            className="ot-switch-btn"
            aria-checked={Boolean(state?.agent)}
            aria-label="切换内置 Calendar Agent 推理开关"
            disabled={!canMutate}
            onClick={()=>{
              if(state)void active.setAgentEnabled(!state.agent)
            }}
          >
            <span className="ot-switch-track" aria-hidden="true">
              <span className="ot-switch-thumb"/>
            </span>
            <span>{state?(state.agent?'已启用':'已关闭'):'--'}</span>
          </button>
        </div>

        <div className="status-banner tabular-nums">
          <span className="status-pill" data-tone={state?.listening?'ok':'neutral'}>
            共享本机监听 · {state?(state.listening?'监听中':'未监听'):'--'}
          </span>
          <span className="status-pill" data-tone={atLimit?'warn':'neutral'}>
            有效授权 · {state?`${grants.length} / ${OPEN_TOOL_MAX_GRANTS}`:'--'}
          </span>
        </div>

        <p className="bento-desc">
          「共享本机监听」仅表示本机 127.0.0.1 工具网关是否运行（无授权时默认关闭；无独立 MCP 总开关），不能用来判断第三方 MCP 宿主当前是否在线。若要暂停特定宿主接入，请直接撤销其对应授权。
        </p>
      </section>

      {/* 2. Grants Management & Pairing */}
      <section className="bento-card" aria-label="CLI 与 MCP 授权管理">
        <div className="bento-card-head">
          <div className="bento-head-left">
            <h3>客户端授权列表（CLI / MCP）</h3>
            <span className="bento-details-hint tabular-nums">
              每授权上限 {OPEN_TOOL_MAX_WRITES_PER_GRANT} 次写入登记
            </span>
          </div>
          {standalone&&(
            <button
              ref={addBtnRef}
              type="button"
              className="btn-primary btn-xs"
              disabled={!canMutate||atLimit||pairingOpen}
              title={atLimit?`已达 ${OPEN_TOOL_MAX_GRANTS} 份授权上限，请先撤销旧授权`:undefined}
              onClick={openPairing}
            >
              <PlusIcon size={11}/>
              <span>{atLimit?'已达上限 (16/16)':'新建授权'}</span>
            </button>
          )}
        </div>

        <div className="security-hint">
          <ShieldCheckIcon size={14}/>
          <span>
            最小权限且互不混用：禁止复制内部聊天 Token 充当工具授权；每个授权最多记录 {OPEN_TOOL_MAX_WRITES_PER_GRANT} 条写入防重放回执，轮换前请先核对未决操作并撤销旧授权后再重新配对。
          </span>
        </div>

        {pairingOpen&&(
          <div
            className="ot-pairing-panel"
            role="region"
            aria-label="新建开放集成授权"
            onKeyDown={e=>{
              if(e.key==='Escape'){
                e.stopPropagation()
                closePairing()
              }
            }}
          >
            <div className="bento-card-head">
              <span className="bento-subhead">新增 CLI 或 MCP 授权（默认全不勾选权限）</span>
              <div className="ot-kind-switch" role="group" aria-label="选择客户端类型">
                <button
                  type="button"
                  className="ot-kind-btn"
                  aria-pressed={draftKind==='mcp'}
                  onClick={()=>setDraftKind('mcp')}
                >
                  MCP Server
                </button>
                <button
                  type="button"
                  className="ot-kind-btn"
                  aria-pressed={draftKind==='cli'}
                  onClick={()=>setDraftKind('cli')}
                >
                  CLI（dcal）
                </button>
              </div>
            </div>

            <label className="setting-stack-field">
              <span className="setting-label">
                授权名称（{draftLabel.trim().length}/{OPEN_TOOL_LABEL_MAX}，限字母数字、下划线、空格、点或连字符）
              </span>
              <input
                ref={labelInputRef}
                type="text"
                className="setting-input"
                maxLength={OPEN_TOOL_LABEL_MAX}
                value={draftLabel}
                placeholder={draftKind==='mcp'?'例如 claude-desktop':'例如 my-schedule-cli'}
                onChange={e=>setDraftLabel(e.target.value)}
              />
              {draftLabel.length>0&&!labelCheck.ok&&(
                <span className="bento-desc" role="alert">{labelCheck.message}</span>
              )}
            </label>

            <div className="ot-scope-grid" role="group" aria-label="选择最小权限范围">
              {OPEN_TOOL_SCOPES.map(item=>{
                const checked=draftScopes.includes(item.id)
                return (
                  <label
                    key={item.id}
                    className="ot-scope-option"
                    data-checked={checked?'true':undefined}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={()=>{
                        const next=toggleOpenToolScope(draftScopes,item.id)
                        setDraftScopes(next.scopes)
                        setScopeNote(next.note)
                      }}
                    />
                    <span className="ot-scope-copy">
                      <span className="ot-scope-title">
                        <span>{item.label}</span>
                        <code>{item.id}</code>
                      </span>
                      <span className="ot-scope-desc">{item.desc}</span>
                    </span>
                  </label>
                )
              })}
            </div>

            {scopeNote&&(
              <div className="ot-callout" data-tone="info" role="status">
                <div className="ot-callout-main">
                  <span>{scopeNote}</span>
                </div>
              </div>
            )}

            {memoChecked&&(
              <div className="ot-callout" data-tone="warn" role="status">
                <div className="ot-callout-main">
                  <AlertTriangleIcon size={14}/>
                  <span>
                    备忘录隐私边界（已勾选 <code>memos.create</code>）：仅允许外部通过独立授权新增快捷备忘录，不开放正文读取、搜索、修改与删除能力，且无事项级 Undo；仅返回新建 ID，Global 刷新列表后可见。
                  </span>
                </div>
              </div>
            )}

            <div className="ot-callout-actions">
              <button
                type="button"
                className="btn-primary btn-xs"
                disabled={!canMutate||!labelCheck.ok||draftScopes.length===0}
                onClick={()=>{
                  void active.createGrant({
                    kind:draftKind,
                    label:draftLabel,
                    scopes:draftScopes,
                  }).then(created=>{
                    if(created){
                      setPairingOpen(false)
                      setDraftLabel('')
                      setDraftScopes([])
                      setScopeNote(null)
                    }
                  })
                }}
              >
                生成授权并保存
              </button>
              <button
                type="button"
                className="btn-secondary btn-xs"
                disabled={snap.busy}
                onClick={closePairing}
              >
                取消
              </button>
            </div>
          </div>
        )}

        {renderGrantGroup(
          'mcp',
          'MCP Server 授权（Stdio 宿主）',
          '暂无 MCP Server 授权，点击右上角「新建授权」为 AI 宿主生成最小权限配置。',
          mcpGrants,
        )}

        {renderGrantGroup(
          'cli',
          '命令行 CLI 授权（dcal.exe）',
          '暂无 CLI 授权，点击右上角「新建授权」为本机脚本或终端工具分配独立授权。',
          cliGrants,
        )}
      </section>

      {/* 3. Read-Only Native Approval & Lifecycle Showcase */}
      <details className="bento-card bento-details">
        <summary className="bento-details-summary">
          <span className="bento-details-title">
            <ChevronDownIcon size={14} className="bento-chevron"/>
            <span>高风险写入与原生审批流程展示（只读说明）</span>
          </span>
          <span className="bento-details-hint">由主窗口原生对话框把关 · 默认拒绝</span>
        </summary>

        <div className="bento-details-body">
          <div className="ot-callout" data-tone="info">
            <div className="ot-callout-main">
              <ShieldCheckIcon size={14}/>
              <span>
                <code>events.update</code> 与 <code>events.complete</code> 强制由 Electron 主进程原生确认框裁决（单次票据 120 秒有效、超时默认拒绝、拒绝并发弹窗）。设置页不持有审批票据，也不开放任何批准按钮或审批裁决接口。
              </span>
            </div>
          </div>

          <div className="ot-approval-tabs" role="tablist" aria-label="审批状态示例">
            {APPROVAL_SPECIMENS.map(item=>(
              <button
                key={item.state}
                type="button"
                role="tab"
                aria-selected={specimen.state===item.state}
                className="date-pill-btn"
                aria-pressed={specimen.state===item.state}
                onClick={()=>setSpecimenState(item.state)}
              >
                {item.statusLabel}
              </button>
            ))}
          </div>

          <div className="ot-approval-card" role="tabpanel" aria-label={specimen.statusLabel}>
            <div className="ot-approval-head">
              <strong>{specimen.method} → {specimen.targetTitle}</strong>
              <span className="status-pill" data-tone={specimen.tone}>{specimen.statusLabel}</span>
            </div>

            <dl className="ot-approval-kv">
              <div className="ot-approval-row">
                <dt>请求来源</dt>
                <dd>{specimen.sourceKind.toUpperCase()} · {specimen.sourceLabel}（{specimen.clientIdPrefix}）</dd>
              </div>
              <div className="ot-approval-row">
                <dt>目标事项 ID</dt>
                <dd className="tabular-nums">{specimen.targetId}</dd>
              </div>
              <div className="ot-approval-row">
                <dt>时效与规则</dt>
                <dd>{specimen.ttlNote}</dd>
              </div>
            </dl>

            <ul className="ot-approval-diff">
              {specimen.diffLines.map(line=><li key={line}>{line}</li>)}
            </ul>

            <p className="bento-desc">{specimen.guidance}</p>
          </div>

          <span className="bento-subhead">dcal.exe CLI 返回退出码与状态核对参考</span>
          <ul className="ot-exit-list">
            {CLI_EXIT_CODES.map(entry=>(
              <li key={entry.code} className="ot-exit-item tabular-nums">
                <strong>退出码 {entry.code} · {entry.label}</strong>
                <div>{entry.detail}</div>
              </li>
            ))}
          </ul>
        </div>
      </details>
    </div>
  )
}
