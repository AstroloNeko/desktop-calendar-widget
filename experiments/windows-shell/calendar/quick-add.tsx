import {SelectionSlide} from './selection-slide'
import {
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type FormEvent,
  type KeyboardEvent,
} from 'react'
import type {QuickAddOptions} from './editor-client'
import {
  BoltIcon,
  CheckIcon,
  MoreHorizontalIcon,
  PlusIcon,
} from './icons'
import {
  PRESET_QUICK_COLORS,
  QUICK_KIND_LABELS,
  buildQuickAddPayload,
  compactMaxInlineDots,
  createInitialQuickAddState,
  isImeComposingKeyEvent,
  postSubmitQuickState,
  resolveEffectiveColor,
  selectCategoryDot,
  selectCustomColor,
  selectKindOption,
  toggleDdlKind,
  visibleCategoryDots,
  type CompactDensity,
  type QuickAddState,
  type QuickCategory,
} from './quick-add-model'
import './quick-add.css'

function shortCnDate(d: string): string {
  const m = Number(d.slice(5, 7))
  const day = Number(d.slice(8, 10))
  return m && day ? `${m}月${day}日` : d
}

export interface QuickAddBarProps {
  variant: 'compact' | 'global'
  density?: CompactDensity
  date: string
  title: string
  onTitleChange: (next: string) => void
  categories: readonly QuickCategory[]
  disabled?: boolean
  onSubmit: (title: string, options: QuickAddOptions) => Promise<boolean>
  onManageCategories?: () => void
}

export function QuickAddBar({
  variant,
  density = 'standard',
  date,
  title,
  onTitleChange,
  categories,
  disabled = false,
  onSubmit,
  onManageCategories,
}: QuickAddBarProps) {
  const [draft, setDraft] = useState<QuickAddState>(() => createInitialQuickAddState())
  const [popoverOpen, setPopoverOpen] = useState<'none' | 'options' | 'categories'>('none')
  const [submitting, setSubmitting] = useState(false)

  const rootRef = useRef<HTMLFormElement>(null)
  const submitLockRef = useRef(false)
  const composingRef = useRef(false)
  const blockComposeEnterRef = useRef(false)

  const maxInline = variant === 'global' ? 5 : compactMaxInlineDots(density)
  const {inline, overflow, overflowActive} = visibleCategoryDots(categories, draft.categoryId, maxInline)
  const effective = resolveEffectiveColor(draft, categories)

  useEffect(() => {
    setPopoverOpen('none')
  }, [date])

  useEffect(() => {
    if (popoverOpen === 'none') return
    const onPointerDown = (e: PointerEvent) => {
      if (e.target instanceof Node && rootRef.current && !rootRef.current.contains(e.target)) {
        setPopoverOpen('none')
      }
    }
    const onKeyDown = (e: globalThis.KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation()
        setPopoverOpen('none')
      }
    }
    document.addEventListener('pointerdown', onPointerDown)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('pointerdown', onPointerDown)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [popoverOpen])

  const handleInputKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Escape' && popoverOpen !== 'none') {
      e.preventDefault()
      setPopoverOpen('none')
      return
    }
    if (isImeComposingKeyEvent(composingRef.current, e.nativeEvent, e.key)) {
      blockComposeEnterRef.current = true
      queueMicrotask(() => {
        blockComposeEnterRef.current = false
      })
    }
  }

  const handleStripKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
    const buttons = Array.from(e.currentTarget.querySelectorAll<HTMLButtonElement>('button:not(:disabled)'))
    const idx = buttons.indexOf(document.activeElement as HTMLButtonElement)
    if (idx < 0 || buttons.length < 2) return
    e.preventDefault()
    const next = (idx + (e.key === 'ArrowRight' ? 1 : -1) + buttons.length) % buttons.length
    buttons[next]?.focus()
  }

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    if (composingRef.current || blockComposeEnterRef.current) return
    const trimmed = title.trim()
    if (!trimmed || disabled || submitLockRef.current) return
    submitLockRef.current = true
    setSubmitting(true)
    setPopoverOpen('none')
    const snapshot = draft
    try {
      const ok = await onSubmit(trimmed, buildQuickAddPayload(snapshot))
      if (ok) {
        onTitleChange('')
        setDraft(prev => postSubmitQuickState(prev, true))
      }
    } finally {
      submitLockRef.current = false
      setSubmitting(false)
    }
  }

  const ddlCancelTarget = draft.lastNonDdlKind === 'urgent' ? '紧急' : '普通'
  const ddlButtonTitle = draft.kind === 'ddl'
    ? `取消 DDL（恢复为${ddlCancelTarget}）`
    : '设为 DDL 截止事项'

  const optsButtonTitle = [
    `类型：${QUICK_KIND_LABELS.find(x => x.id === draft.kind)?.label ?? '普通'}`,
    effective.activeCategory ? `分类：${effective.activeCategory.name}` : '未分类',
    effective.mode === 'custom' ? `自定义颜色 ${effective.color}` : effective.mode === 'inherit' ? '跟随分类颜色' : '默认颜色',
  ].join(' · ')

  const categoryStrip = categories.length > 0 && (
    <div
      className="quick-cat-strip"
      role="group"
      aria-label="快捷分类选择"
      onKeyDown={handleStripKeyDown}
    >
      {inline.map(cat => {
        const selected = draft.categoryId === cat.id
        return (
          <button
            key={cat.id}
            type="button"
            className="quick-cat-dot"
            aria-label={selected ? `已选分类：${cat.name}（点击取消）` : `选择分类：${cat.name}`}
            aria-pressed={selected}
            title={selected ? `${cat.name}（已选 · 点击恢复未分类）` : cat.name}
            style={{'--cat-color': cat.color} as CSSProperties}
            onClick={() => setDraft(s => selectCategoryDot(s, cat.id))}
          >
            <span className="quick-cat-swatch" aria-hidden="true">
              {selected && <CheckIcon size={8} className="quick-cat-check"/>}
            </span>
          </button>
        )
      })}
      {overflow.length > 0 && (
        <button
          type="button"
          className="quick-cat-more"
          data-active={overflowActive ? 'true' : undefined}
          aria-expanded={popoverOpen === 'categories'}
          aria-haspopup="dialog"
          aria-label={overflowActive
            ? `已选分类：${overflowActive.name}，查看全部 ${categories.length} 个分类`
            : `更多分类（还有 ${overflow.length} 个）`}
          title={overflowActive
            ? `已选分类：${overflowActive.name} · 查看全部 ${categories.length} 个分类`
            : `更多分类（共 ${categories.length} 个）`}
          style={overflowActive ? ({'--cat-color': overflowActive.color} as CSSProperties) : undefined}
          onClick={() => setPopoverOpen(p => p === 'categories' ? 'none' : 'categories')}
        >
          {overflowActive && <i className="quick-cat-more-dot" aria-hidden="true"/>}
          <span className="tabular-nums">+{overflow.length}</span>
        </button>
      )}
    </div>
  )

  const staleNotice = effective.staleCategory && (
    <button
      type="button"
      className="quick-stale-pill"
      title="原选分类已被删除，点击恢复未分类"
      aria-label="原选分类已被删除，点击恢复未分类"
      onClick={() => setDraft(s => selectCategoryDot(s, null))}
    >
      <span>{variant === 'compact' ? '失效 ×' : '分类失效 ×'}</span>
    </button>
  )

  const ddlToggleButton = (
    <button
      type="button"
      className="quick-ddl-toggle"
      aria-pressed={draft.kind === 'ddl'}
      title={ddlButtonTitle}
      aria-label={draft.kind === 'ddl' ? 'DDL 已启用，点击取消' : '切换为 DDL 截止事项'}
      onClick={() => setDraft(s => toggleDdlKind(s))}
    >
      <span className="quick-ddl-diamond" aria-hidden="true">◆</span>
      <span>DDL</span>
    </button>
  )

  const optionsTriggerButton = (
    <button
      type="button"
      className="quick-opts-btn"
      data-kind={draft.kind}
      data-custom-color={draft.customColor ? 'true' : undefined}
      aria-expanded={popoverOpen === 'options'}
      aria-haspopup="dialog"
      aria-label={`快捷添加选项：${optsButtonTitle}`}
      title={optsButtonTitle}
      style={{'--item-color': effective.color} as CSSProperties}
      onClick={() => setPopoverOpen(p => p === 'options' ? 'none' : 'options')}
    >
      {Boolean(draft.customColor) && <i className="quick-opts-dot" aria-hidden="true"/>}
      {draft.kind === 'urgent'
        ? <span className="quick-opts-urgent">急</span>
        : <MoreHorizontalIcon size={13}/>}
    </button>
  )

  const popover = popoverOpen !== 'none' && (
    <div
      className="quick-popover quick-add-popover"
      role="dialog"
      aria-label={popoverOpen === 'categories' ? '选择分类' : '快捷添加选项'}
    >
      <div className="quick-popover-section">
        <div className="quick-popover-head">
          <span className="quick-popover-label">事项类型</span>
          {draft.kind === 'urgent' && <span className="quick-popover-hint quick-hint-urgent">紧急优先</span>}
        </div>
        <div className="quick-add-segmented" role="group" aria-label="事项类型">
          {QUICK_KIND_LABELS.map(item => (
            <button
              key={item.id}
              type="button"
              aria-pressed={draft.kind === item.id}
              data-kind={item.id}
              onClick={() => setDraft(s => selectKindOption(s, item.id))}
            >
              {item.label}
            </button>
          ))}
          <SelectionSlide value={draft.kind}/>
        </div>
      </div>

      <div className="quick-popover-section">
        <div className="quick-popover-head">
          <span className="quick-popover-label">分类归属</span>
          <div className="quick-popover-meta">
            {draft.categoryId !== null && (
              <button
                type="button"
                className="quick-popover-clear"
                onClick={() => setDraft(s => selectCategoryDot(s, null))}
              >
                清除分类
              </button>
            )}
            {onManageCategories && (
              <button
                type="button"
                className="quick-popover-manage"
                onClick={() => {
                  setPopoverOpen('none')
                  onManageCategories()
                }}
              >
                管理
              </button>
            )}
          </div>
        </div>

        {effective.staleCategory && (
          <div className="quick-stale-banner">
            <span>所选分类已删除，请重新选择或设为未分类。</span>
            <button type="button" onClick={() => setDraft(s => selectCategoryDot(s, null))}>恢复未分类</button>
          </div>
        )}

        {categories.length === 0 ? (
          <div className="quick-cat-empty">
            <span>暂无分类</span>
            {onManageCategories && (
              <button
                type="button"
                className="quick-popover-manage"
                onClick={() => {
                  setPopoverOpen('none')
                  onManageCategories()
                }}
              >
                新建分类
              </button>
            )}
          </div>
        ) : (
          <div className="quick-cat-list" role="group" aria-label="全部分类列表">
            <button
              type="button"
              className="quick-cat-item"
              aria-pressed={draft.categoryId === null && !effective.staleCategory}
              onClick={() => setDraft(s => selectCategoryDot(s, null))}
            >
              <span className="quick-cat-item-dot quick-cat-item-none" aria-hidden="true"/>
              <span className="quick-cat-item-name">未分类</span>
              {draft.categoryId === null && <CheckIcon size={11} className="quick-cat-item-check"/>}
            </button>
            {categories.map(cat => {
              const selected = draft.categoryId === cat.id
              return (
                <button
                  key={cat.id}
                  type="button"
                  className="quick-cat-item"
                  aria-pressed={selected}
                  title={cat.name}
                  style={{'--cat-color': cat.color} as CSSProperties}
                  onClick={() => setDraft(s => selectCategoryDot(s, cat.id))}
                >
                  <span className="quick-cat-item-dot" aria-hidden="true"/>
                  <span className="quick-cat-item-name">{cat.name}</span>
                  {selected && <CheckIcon size={11} className="quick-cat-item-check"/>}
                </button>
              )
            })}
          </div>
        )}
      </div>

      <div className="quick-popover-section">
        <div className="quick-popover-head">
          <span className="quick-popover-label">标记颜色</span>
          <button
            type="button"
            className="quick-popover-clear"
            aria-pressed={draft.customColor === null}
            onClick={() => setDraft(s => selectCustomColor(s, null))}
          >
            {effective.activeCategory ? '跟随分类色' : '默认海盐蓝'}
          </button>
        </div>
        <div className="quick-add-swatches">
          {PRESET_QUICK_COLORS.map(hex => (
            <button
              key={hex}
              type="button"
              className="quick-swatch-btn"
              aria-label={`选择自定义颜色 ${hex}`}
              aria-pressed={draft.customColor?.toLowerCase() === hex}
              style={{'--item-color': hex} as CSSProperties}
              onClick={() => setDraft(s => selectCustomColor(s, hex))}
            />
          ))}
          <label className="quick-swatch-custom" title="自定义颜色">
            <input
              type="color"
              aria-label="自定义事项颜色"
              value={effective.color}
              onChange={e => setDraft(s => selectCustomColor(s, e.target.value))}
            />
            <span>+</span>
          </label>
        </div>
      </div>
    </div>
  )

  const submitDisabled = disabled || submitting || !title.trim()

  if (variant === 'global') {
    return (
      <form
        ref={rootRef}
        className="side-quick-add quick-add-global"
        data-kind={draft.kind}
        data-ddl={draft.kind === 'ddl' ? 'true' : undefined}
        onSubmit={handleSubmit}
      >
        <div className="side-quick-head">
          <span className="quick-add-label tabular-nums">快速添加 · {shortCnDate(date)}</span>
          {effective.activeCategory && (
            <span
              className="quick-active-tag"
              style={{'--cat-color': effective.activeCategory.color} as CSSProperties}
              title={effective.activeCategory.name}
            >
              <i className="quick-active-dot" aria-hidden="true"/>
              <span>{effective.activeCategory.name}</span>
            </span>
          )}
          {staleNotice}
        </div>
        <div className="quick-add-row">
          <input
            name="globalQuickTitle"
            value={title}
            maxLength={200}
            autoComplete="off"
            aria-label="事项标题"
            onChange={e => onTitleChange(e.target.value)}
            onKeyDown={handleInputKeyDown}
            onCompositionStart={() => {
              composingRef.current = true
            }}
            onCompositionEnd={() => {
              composingRef.current = false
              blockComposeEnterRef.current = true
              queueMicrotask(() => {
                blockComposeEnterRef.current = false
              })
            }}
            placeholder="输入事项标题后回车…"
          />
          <button type="submit" className="btn-primary-sm" disabled={submitDisabled}>
            {submitting ? '保存中' : '快速添加'}
          </button>
        </div>
        <div className="quick-add-controls" aria-label="快捷分类与类型">
          <div className="quick-add-controls-cats">
            {categories.length > 0
              ? categoryStrip
              : <span className="quick-cat-none-hint">未设分类</span>}
          </div>
          <div className="quick-add-actions">
            {ddlToggleButton}
            {optionsTriggerButton}
          </div>
        </div>
        {popover}
      </form>
    )
  }

  return (
    <form
      ref={rootRef}
      className="quick-add quick-add-compact"
      data-kind={draft.kind}
      data-ddl={draft.kind === 'ddl' ? 'true' : undefined}
      onSubmit={handleSubmit}
    >
      <BoltIcon size={density === 'compact' ? 13 : 14} className="quick-bolt"/>
      <input
        name="quickTitle"
        autoComplete="off"
        aria-label="事项标题"
        placeholder="快速记录日程，回车保存…"
        maxLength={200}
        value={title}
        onChange={e => onTitleChange(e.target.value)}
        onKeyDown={handleInputKeyDown}
        onCompositionStart={() => {
          composingRef.current = true
        }}
        onCompositionEnd={() => {
          composingRef.current = false
          blockComposeEnterRef.current = true
          queueMicrotask(() => {
            blockComposeEnterRef.current = false
          })
        }}
      />
      {staleNotice}
      {ddlToggleButton}
      {categoryStrip}
      {optionsTriggerButton}
      <button
        type="submit"
        className="quick-submit"
        title="快速添加"
        aria-label="新增事项"
        disabled={submitDisabled}
      >
        <PlusIcon size={14}/>
      </button>
      {popover}
    </form>
  )
}
