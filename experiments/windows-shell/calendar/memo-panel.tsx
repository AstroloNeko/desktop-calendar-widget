import {motionMs} from './motion'
import {Component, createRef, type ReactNode, useEffect, useLayoutEffect, useRef, useSyncExternalStore, useState} from 'react'
import {
  ChevronDownIcon,
  ChevronLeftIcon,
  MemoNoteIcon,
  PlusIcon,
  TrashIcon,
} from './icons'
import {
  MEMO_MAX_CODEPOINTS,
  countCodePoints,
  validateMemoContent,
  type MemoController,
  type MemoSnapshot,
} from './memo-client'
import './memo-panel.css'

export interface QuickMemoPanelProps {
  controller: MemoController
  forceExpanded?: boolean
  variant?: 'sidebar' | 'popover'
}

export const MEMO_COLLAPSED_PREVIEW_LIMIT = 3

export function formatCollapsedMemoPreview(content: string): string {
  return content.replace(/\s*\r?\n+\s*/g, ' ').trim()
}

export function formatMemoTimestamp(iso: string): string {
  const dt = new Date(iso)
  if (Number.isNaN(dt.getTime())) return ''
  const now = new Date()
  const sameDay =
    dt.getFullYear() === now.getFullYear() &&
    dt.getMonth() === now.getMonth() &&
    dt.getDate() === now.getDate()
  const hh = String(dt.getHours()).padStart(2, '0')
  const mm = String(dt.getMinutes()).padStart(2, '0')
  if (sameDay) return `${hh}:${mm}`
  const m = String(dt.getMonth() + 1).padStart(2, '0')
  const d = String(dt.getDate()).padStart(2, '0')
  return `${m}/${d} ${hh}:${mm}`
}

export function getMemoStatusLabel(snap: MemoSnapshot): string {
  if (snap.loading && !snap.inFlight) return '读取中…'
  switch (snap.saveStatus) {
    case 'saving':
      return '保存中…'
    case 'unsaved':
      return '未保存'
    case 'saved':
      return '已保存'
    case 'blank':
      return '空白不保存'
    case 'conflict':
      return '需核对'
    case 'uncertain':
      return '待确认'
    case 'error':
      return '保存异常'
    default:
      return ''
  }
}

// Capture geometry only when the controller actually commits the fold (after
// a possible draft flush). No second copy of the editor or its subscriptions.
class MemoSurface extends Component<{
  expanded:boolean; variant:'sidebar'|'popover'; status:string; children:ReactNode
}> {
  private host=createRef<HTMLElement>()
  private flight?:Animation
  private stop=()=>{
    this.flight?.cancel()
    this.flight=undefined
    document.removeEventListener('visibilitychange',this.stop)
  }
  getSnapshotBeforeUpdate(prev:Readonly<typeof this.props>){
    if(prev.expanded===this.props.expanded||this.props.variant!=='sidebar')return null
    return this.host.current?.getBoundingClientRect().height??null
  }
  componentDidUpdate(_prev:Readonly<typeof this.props>,_state:unknown,from:number|null){
    if(from===null)return
    this.stop()
    const panel=this.host.current
    if(!from||!panel?.animate||document.hidden||matchMedia('(prefers-reduced-motion: reduce)').matches)return
    const to=panel.getBoundingClientRect().height
    const duration=motionMs(getComputedStyle(panel).getPropertyValue('--motion-release'))
    if(!duration||!to||Math.abs(to-from)<1)return
    const size=(h:number)=>({minHeight:h+'px',maxHeight:h+'px',overflow:'clip'})
    this.flight=panel.animate([size(from),size(to)],{duration,easing:getComputedStyle(panel).getPropertyValue('--scene-ease').trim()||'ease-out'})
    document.addEventListener('visibilitychange',this.stop)
    this.flight.onfinish=this.stop
  }
  componentWillUnmount(){this.stop()}
  render(){
    const {variant,expanded,status,children}=this.props
    return <section ref={this.host} className="memo-panel" data-variant={variant}
      data-expanded={String(expanded)} data-status={status} aria-label="快捷备忘录">
      {children}
    </section>
  }
}

export function QuickMemoPanel({
  controller,
  forceExpanded = false,
  variant = 'sidebar',
}: QuickMemoPanelProps) {
  const snap = useSyncExternalStore(
    cb => controller.subscribe(cb),
    () => controller.getSnapshot(),
    () => controller.getSnapshot(),
  )
  const [copiedIso, setCopiedIso] = useState(false)
  const bodyRef = useRef<HTMLDivElement>(null)
  const prevModeRef = useRef(snap.mode)

  useEffect(() => {
    void controller.activate()
    if (forceExpanded && !controller.getSnapshot().expanded) {
      void controller.setExpanded(true)
    }
    const onVisibility = () => {
      if (document.visibilityState === 'hidden') {
        void controller.flushNow()
      }
    }
    const onFlush = () => {
      void controller.flushNow()
    }
    const offMemo = window.calendarMemos?.onExternalCreate?.(() => {
      const state = controller.getSnapshot()
      if (!state.inFlight && !state.uncertainOp && !state.draft?.dirty && !state.draft?.composing)
        void controller.loadState()
    })
    const offOffline = window.bridge?.offline?.(() => controller.handleOffline())
    document.addEventListener('visibilitychange', onVisibility)
    window.addEventListener('pagehide', onFlush)
    window.addEventListener('blur', onFlush)
    return () => {
      document.removeEventListener('visibilitychange', onVisibility)
      window.removeEventListener('pagehide', onFlush)
      window.removeEventListener('blur', onFlush)
      offMemo?.()
      offOffline?.()
    }
  }, [controller, forceExpanded])

  const expanded = forceExpanded || snap.expanded
  useLayoutEffect(() => {
    const prev = prevModeRef.current
    prevModeRef.current = snap.mode
    const wasList = prev === 'list'
    const isList = snap.mode === 'list'
    if (!expanded || wasList === isList || document.hidden || matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const target = bodyRef.current?.querySelector<HTMLElement>(isList ? '.memo-list-wrap' : '.memo-editor')
    if (!target?.animate) return
    const style = getComputedStyle(target)
    const duration = motionMs(style.getPropertyValue('--motion-surface'))
    const easing = style.getPropertyValue('--motion-soft').trim()
    const shift = parseFloat(style.getPropertyValue('--motion-shift')) || 0
    if (!duration || !easing) return
    const dir = isList ? -1 : 1
    const move = target.animate([{translate: `${dir * shift * 2}px 0px`}, {translate: '0px 0px'}], {duration, easing})
    const fade = target.animate([{opacity: 0.55}, {opacity: 1}], {
      duration: motionMs(style.getPropertyValue('--dur-normal')) || 130,
      easing: 'ease-out',
    })
    const stop = () => {
      document.removeEventListener('visibilitychange', stop)
      move.cancel()
      fade.cancel()
    }
    document.addEventListener('visibilitychange', stop)
    move.onfinish = stop
    return stop
  }, [snap.mode, expanded])
  const previewItems = snap.items.slice(0, MEMO_COLLAPSED_PREVIEW_LIMIT)
  const statusText = getMemoStatusLabel(snap)
  const hasAttentionDot = Boolean(
    snap.draft?.dirty || snap.uncertainOp || snap.isolatedDraft || snap.saveStatus === 'conflict' || snap.saveStatus === 'error',
  )

  const draftText = snap.draft?.text ?? ''
  const codePoints = countCodePoints(draftText)
  const validation = validateMemoContent(draftText)
  const canSaveNow = Boolean(
    snap.draft?.dirty &&
    !snap.draft.composing &&
    !snap.inFlight &&
    !snap.uncertainOp &&
    snap.saveStatus !== 'conflict' &&
    validation.ok,
  )

  const copyIsolatedDraft = async () => {
    if (!snap.isolatedDraft) return
    try {
      await navigator.clipboard?.writeText(snap.isolatedDraft.text)
      setCopiedIso(true)
      setTimeout(() => setCopiedIso(false), 1500)
    } catch {
      // Clipboard may be unavailable cleanly without side effects
    }
  }

  return (
    <MemoSurface variant={variant} expanded={expanded} status={snap.saveStatus}>
      <div className="memo-head">
        {variant === 'sidebar' ? (
          <button
            type="button"
            className="memo-head-toggle"
            aria-expanded={expanded}
            aria-label={expanded ? '收起快捷备忘录' : '展开快捷备忘录'}
            title={expanded ? '收起快捷备忘录' : '展开快捷备忘录'}
            onClick={() => void controller.setExpanded(!expanded)}
          >
            <MemoNoteIcon size={13} className="memo-head-icon"/>
            <span className="memo-head-title">快捷备忘录</span>
            {hasAttentionDot && <i className="memo-attention-dot" aria-hidden="true"/>}
            {snap.loaded && (
              <span className="memo-head-count tabular-nums">{snap.items.length}</span>
            )}
            <ChevronDownIcon size={11} className="memo-head-chevron"/>
          </button>
        ) : (
          <div className="memo-head-static">
            <MemoNoteIcon size={13} className="memo-head-icon"/>
            <span className="memo-head-title">快捷备忘录</span>
            {snap.loaded && (
              <span className="memo-head-count tabular-nums">{snap.items.length}</span>
            )}
          </div>
        )}
        <button
          type="button"
          className="memo-new-btn"
          title="新建备忘录"
          aria-label="新建备忘录"
          onClick={() => void controller.startNew()}
        >
          <PlusIcon size={12}/>
        </button>
      </div>

      {!expanded && variant === 'sidebar' && (
        <div className="memo-collapsed-preview">
          {snap.loading && !snap.loaded && snap.items.length === 0 ? (
            <p className="memo-preview-hint">正在读取备忘…</p>
          ) : previewItems.length > 0 ? (
            <>
              <div className="memo-preview-list" role="list" aria-label="最新备忘预览">
                {previewItems.map(item => (
                  <button
                    key={item.id}
                    type="button"
                    role="listitem"
                    className="memo-preview-row"
                    title={item.content}
                    onClick={() => void controller.openMemo(item.id)}
                  >
                    <span className="memo-preview-bullet" aria-hidden="true">•</span>
                    <span className="memo-preview-text">{formatCollapsedMemoPreview(item.content)}</span>
                  </button>
                ))}
              </div>
              {snap.items.length > previewItems.length && (
                <button
                  type="button"
                  className="memo-preview-more tabular-nums"
                  onClick={() => void controller.setExpanded(true)}
                >
                  展开全部 {snap.items.length} 条 ›
                </button>
              )}
            </>
          ) : snap.feedback?.kind === 'error' ? (
            <button
              type="button"
              className="memo-preview-error"
              onClick={() => void controller.setExpanded(true)}
            >
              备忘读取异常，点击查看 ›
            </button>
          ) : (
            <button
              type="button"
              className="memo-preview-empty"
              onClick={() => void controller.startNew()}
            >
              点击 + 记下灵感或临时待办…
            </button>
          )}
        </div>
      )}

      {expanded && (
        <div className="memo-body" ref={bodyRef}>
          {snap.isolatedDraft && (
            <div className="memo-banner memo-banner-info" role="status">
              <p className="memo-banner-msg">{snap.isolatedDraft.reason}</p>
              <pre className="memo-isolated-text">{snap.isolatedDraft.text}</pre>
              <div className="memo-banner-actions">
                <button type="button" onClick={() => void copyIsolatedDraft()}>
                  {copiedIso ? '已复制' : '复制草稿'}
                </button>
                <button type="button" onClick={() => controller.dismissIsolatedDraft()}>知道了</button>
              </div>
            </div>
          )}

          {snap.feedback && (
            <div
              className={`memo-banner memo-banner-${snap.feedback.kind}`}
              role={snap.feedback.kind === 'error' || snap.feedback.kind === 'conflict' || snap.feedback.kind === 'uncertain' ? 'alert' : 'status'}
            >
              <p className="memo-banner-msg">{snap.feedback.message}</p>
              {snap.saveStatus === 'uncertain' && snap.uncertainOp && (
                <div className="memo-banner-actions">
                  <button type="button" className="memo-banner-primary" disabled={snap.loading} onClick={() => void controller.verifyUncertain()}>
                    核对保存状态
                  </button>
                </div>
              )}
              {snap.saveStatus === 'conflict' && (
                <div className="memo-banner-actions">
                  {snap.feedback.code === 'memo_not_found' ? (
                    <button type="button" className="memo-banner-primary" disabled={Boolean(snap.inFlight) || !validation.ok} onClick={() => void controller.saveAsNewAfterNotFound()}>
                      另存为新备忘
                    </button>
                  ) : snap.draft && validation.ok ? (
                    <button type="button" className="memo-banner-primary" disabled={Boolean(snap.inFlight)} onClick={() => void controller.overwriteAfterConflict()}>
                      覆盖保存
                    </button>
                  ) : null}
                  <button type="button" onClick={() => controller.discardDraftToServer()}>
                    {snap.draft?.target === 'new' || snap.feedback.code === 'memo_not_found' ? '返回列表' : '使用最新内容'}
                  </button>
                </div>
              )}
              {snap.feedback.kind === 'error' && !snap.loaded && (
                <div className="memo-banner-actions">
                  <button type="button" onClick={() => void controller.loadState()}>重试读取</button>
                </div>
              )}
            </div>
          )}

          {snap.mode === 'list' ? (
            <div className="memo-list-wrap">
              {snap.loading && !snap.loaded ? (
                <p className="memo-empty-hint">正在读取备忘录…</p>
              ) : snap.items.length === 0 ? (
                <div className="memo-empty">
                  <p className="memo-empty-hint">记下临时待办或零碎想法</p>
                  <button type="button" className="memo-empty-btn" onClick={() => void controller.startNew()}>
                    <PlusIcon size={12}/>新建备忘
                  </button>
                </div>
              ) : (
                <div className="memo-list" role="list" aria-label="备忘录列表">
                  {snap.items.map(item => {
                    const confirming = snap.confirmDeleteId === item.id
                    return (
                      <div
                        key={item.id}
                        role="listitem"
                        className="memo-item"
                        data-confirm={confirming ? 'true' : undefined}
                      >
                        <button
                          type="button"
                          className="memo-item-main"
                          onClick={() => void controller.openMemo(item.id)}
                        >
                          <span className="memo-item-preview">{item.content}</span>
                          <span className="memo-item-meta tabular-nums">{formatMemoTimestamp(item.updated_at)}</span>
                        </button>
                        {confirming ? (
                          <div className="memo-confirm-bar">
                            <span className="memo-confirm-label">确认删除？</span>
                            <button
                              type="button"
                              className="memo-confirm-del"
                              disabled={Boolean(snap.inFlight)}
                              onClick={() => void controller.confirmDelete(item.id)}
                            >删除</button>
                            <button
                              type="button"
                              className="memo-confirm-cancel"
                              onClick={() => controller.cancelDelete()}
                            >取消</button>
                          </div>
                        ) : (
                          <button
                            type="button"
                            className="memo-item-del"
                            title="删除备忘录"
                            aria-label="删除备忘录"
                            disabled={Boolean(snap.inFlight) || Boolean(snap.uncertainOp)}
                            onClick={() => controller.requestDelete(item.id)}
                          >
                            <TrashIcon size={12}/>
                          </button>
                        )}
                      </div>
                    )
                  })}
                </div>
              )}
            </div>
          ) : (
            <div className="memo-editor">
              <div className="memo-editor-bar">
                <button
                  type="button"
                  className="memo-back-btn"
                  onClick={() => void controller.backToList()}
                >
                  <ChevronLeftIcon size={12}/>列表
                </button>
                {statusText && (
                  <span className="memo-status" data-status={snap.saveStatus}>{statusText}</span>
                )}
              </div>
              <textarea
                className="memo-textarea"
                aria-label="备忘录正文"
                placeholder="输入纯文本备忘录…（Ctrl+Enter 立即保存）"
                rows={4}
                value={draftText}
                onChange={e => controller.updateDraft(e.target.value)}
                onCompositionStart={() => controller.setComposing(true)}
                onCompositionEnd={() => controller.setComposing(false)}
                onKeyDown={e => {
                  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
                    e.preventDefault()
                    void controller.flushNow()
                  } else if (e.key === 'Escape') {
                    e.preventDefault()
                    e.stopPropagation()
                    void controller.backToList()
                  }
                }}
              />
              <div className="memo-editor-foot">
                <span
                  className="memo-counter tabular-nums"
                  data-over={codePoints > MEMO_MAX_CODEPOINTS ? 'true' : undefined}
                >
                  {codePoints}/{MEMO_MAX_CODEPOINTS}
                </span>
                <div className="memo-editor-actions">
                  {snap.draft?.target === 'edit' && snap.draft.id && (
                    <button
                      type="button"
                      className="memo-editor-del"
                      title="删除此备忘"
                      aria-label="删除此备忘"
                      disabled={Boolean(snap.inFlight) || Boolean(snap.uncertainOp)}
                      onClick={() => {
                        const targetId = snap.draft?.id
                        if (!targetId) return
                        if (snap.confirmDeleteId === targetId) {
                          void controller.confirmDelete(targetId)
                        } else {
                          controller.requestDelete(targetId)
                        }
                      }}
                    >
                      {snap.confirmDeleteId === snap.draft.id ? '确认删除' : <TrashIcon size={12}/>}
                    </button>
                  )}
                  <button
                    type="button"
                    className="memo-save-btn"
                    disabled={!canSaveNow}
                    onClick={() => void controller.flushNow()}
                  >
                    保存
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </MemoSurface>
  )
}
