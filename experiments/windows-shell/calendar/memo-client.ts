import type {Memo, MemoAPI, MemoReceipt, MemoResult, MemoState} from './memo-api'

export const MEMO_MAX_ITEMS = 200
export const MEMO_MAX_CODEPOINTS = 2000
export const MEMO_MAX_UTF16_LENGTH = 4000
export const MEMO_DEBOUNCE_MS = 1000

const KNOWN_ERROR_CODES = [
  'memo_operation_conflict',
  'memo_conflict',
  'memo_not_found',
  'memo_stale_session',
  'memo_limit',
  'memo_invalid_document',
  'memo_invalid',
  'memo_unavailable',
  'memo_storage_error',
  'execution_uncertain',
  'backend_offline',
  'backend_exited',
  'unauthorized_frame',
  'invalid_params',
] as const

export type MemoErrorCode = (typeof KNOWN_ERROR_CODES)[number] | 'unknown'

export type MemoSaveStatus =
  | 'idle'
  | 'unsaved'
  | 'saving'
  | 'saved'
  | 'blank'
  | 'error'
  | 'conflict'
  | 'uncertain'

export type MemoMode = 'list' | 'new' | 'edit'

export interface MemoDraft {
  target: 'new' | 'edit'
  id: string | null
  epoch: string
  text: string
  baseContent: string
  dirty: boolean
  composing: boolean
}

export interface PendingMemoOp {
  kind: 'create' | 'update' | 'delete'
  operation: string
  session: string
  epoch: string
  expectedRevision: number
  id: string | null
  sentContent: string | null
}

export interface IsolatedMemoDraft {
  text: string
  fromEpoch: string
  reason: string
}

export interface MemoFeedback {
  kind: 'info' | 'error' | 'conflict' | 'uncertain'
  code?: MemoErrorCode
  message: string
}

export interface MemoSnapshot {
  available: boolean
  expanded: boolean
  loaded: boolean
  loading: boolean
  session: string
  epoch: string
  revision: number
  items: readonly Memo[]
  mode: MemoMode
  activeId: string | null
  draft: MemoDraft | null
  isolatedDraft: IsolatedMemoDraft | null
  inFlight: PendingMemoOp | null
  uncertainOp: PendingMemoOp | null
  confirmDeleteId: string | null
  saveStatus: MemoSaveStatus
  feedback: MemoFeedback | null
  lastSavedAt: string | null
}

export type MemoContentValidation =
  | {ok: true; codePoints: number}
  | {ok: false; reason: 'blank' | 'too_long' | 'invalid_char'; message: string; codePoints: number}

export interface MemoTimerHost {
  setTimer: (fn: () => void, ms: number) => unknown
  clearTimer: (handle: unknown) => void
}

export interface MemoControllerOptions {
  api?: MemoAPI
  debounceMs?: number
  timers?: MemoTimerHost
  generateId?: () => string
}

export function countCodePoints(text: string): number {
  return [...text].length
}

export function hasLoneSurrogate(text: string): boolean {
  return /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/.test(text)
}

export function validateMemoContent(text: string): MemoContentValidation {
  const codePoints = countCodePoints(text)
  if (!text.trim()) {
    return {ok: false, reason: 'blank', message: '空白内容不会自动保存或删除', codePoints}
  }
  if (text.includes('\0') || hasLoneSurrogate(text)) {
    return {ok: false, reason: 'invalid_char', message: '包含不受支持的空字符或编码片段', codePoints}
  }
  if (codePoints > MEMO_MAX_CODEPOINTS || text.length > MEMO_MAX_UTF16_LENGTH) {
    return {
      ok: false,
      reason: 'too_long',
      message: `备忘正文不能超过 ${MEMO_MAX_CODEPOINTS} 个字符（当前 ${codePoints}）`,
      codePoints,
    }
  }
  return {ok: true, codePoints}
}

export function generateMemoOperationId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID().replaceAll('-', '')
  }
  const bytes = new Uint8Array(16)
  if (typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function') {
    crypto.getRandomValues(bytes)
  } else {
    for (let i = 0; i < bytes.length; i++) bytes[i] = Math.floor(Math.random() * 256)
  }
  return Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('')
}

export function parseMemoErrorCode(err: unknown): MemoErrorCode {
  const raw = err instanceof Error ? err.message : typeof err === 'string' ? err : ''
  const stripped = raw
    .replace(/^Error invoking remote method '[^']+':\s*/i, '')
    .replace(/^Error:\s*/i, '')
    .trim()
  for (const code of KNOWN_ERROR_CODES) {
    if (new RegExp(`\\b${code}\\b`).test(stripped)) return code
  }
  return 'unknown'
}

export function describeMemoError(code: MemoErrorCode): string {
  switch (code) {
    case 'memo_conflict':
    case 'memo_operation_conflict':
      return '备忘录已被其他改动更新，已保留你的草稿，请核对最新内容后再处理。'
    case 'memo_not_found':
      return '该条备忘录已不存在，已保留你的草稿，可另存为新备忘。'
    case 'memo_stale_session':
      return '会话或档案状态已更新，已刷新身份信息，请确认后再保存。'
    case 'memo_limit':
      return '已达到备忘录数量（200 条）或存储空间上限（256 KiB），请精简后重试。'
    case 'memo_invalid':
      return '备忘录内容不符合格式限制（非空白且不超过 2000 字符），请调整后重试。'
    case 'memo_invalid_document':
      return '备忘录存储数据校验异常，已保留当前界面状态以免覆盖原数据。'
    case 'memo_unavailable':
    case 'memo_storage_error':
      return '备忘录存储暂时不可用，已保留原列表与草稿。'
    case 'execution_uncertain':
    case 'backend_offline':
    case 'backend_exited':
      return '保存结果尚未确认（连接中断或响应超时），已暂停自动重试，请重连后核对保存状态。'
    case 'unauthorized_frame':
      return '当前窗口无权访问备忘录接口。'
    case 'invalid_params':
      return '请求参数无效，请检查内容后重试。'
    default:
      return '备忘录操作失败，请稍后核对列表与草稿状态。'
  }
}

export class MemoController {
  private api: MemoAPI | undefined
  private readonly debounceMs: number
  private readonly timers: MemoTimerHost
  private readonly generateId: () => string
  private readonly listeners = new Set<() => void>()

  private state: MemoSnapshot
  private timerHandle: unknown = null
  private readSeq = 0
  private queuedFlush = false

  constructor(options: MemoControllerOptions = {}) {
    this.api = options.api ?? (typeof window !== 'undefined' ? window.calendarMemos : undefined)
    this.debounceMs = options.debounceMs ?? MEMO_DEBOUNCE_MS
    this.timers = options.timers ?? {
      setTimer: (fn, ms) => setTimeout(fn, ms),
      clearTimer: handle => clearTimeout(handle as ReturnType<typeof setTimeout>),
    }
    this.generateId = options.generateId ?? generateMemoOperationId
    this.state = {
      available: Boolean(this.api),
      expanded: false,
      loaded: false,
      loading: false,
      session: '',
      epoch: '',
      revision: 0,
      items: [],
      mode: 'list',
      activeId: null,
      draft: null,
      isolatedDraft: null,
      inFlight: null,
      uncertainOp: null,
      confirmDeleteId: null,
      saveStatus: 'idle',
      feedback: null,
      lastSavedAt: null,
    }
  }

  getSnapshot(): MemoSnapshot {
    return this.state
  }

  subscribe(listener: () => void): () => void {
    this.listeners.add(listener)
    return () => {
      this.listeners.delete(listener)
    }
  }

  dispose(): void {
    this.cancelTimer()
  }

  private emit(): void {
    this.listeners.forEach(fn => fn())
  }

  private cancelTimer(): void {
    if (this.timerHandle !== null) {
      this.timers.clearTimer(this.timerHandle)
      this.timerHandle = null
    }
  }

  private scheduleDebounce(): void {
    this.cancelTimer()
    const draft = this.state.draft
    if (!draft || !draft.dirty || draft.composing) return
    if (this.state.uncertainOp || this.state.saveStatus === 'conflict') return
    if (!validateMemoContent(draft.text).ok) return
    this.timerHandle = this.timers.setTimer(() => {
      this.timerHandle = null
      void this.flushNow()
    }, this.debounceMs)
  }

  private setApiIfMissing(): void {
    if (!this.api && typeof window !== 'undefined' && window.calendarMemos) {
      this.api = window.calendarMemos
      this.state = {...this.state, available: true}
    }
  }

  async activate(): Promise<void> {
    this.setApiIfMissing()
    if (!this.api) return
    if (this.state.uncertainOp) {
      await this.verifyUncertain()
      return
    }
    if (this.state.expanded) {
      await this.loadState()
    }
  }

  async setExpanded(next: boolean): Promise<void> {
    this.setApiIfMissing()
    if (next === this.state.expanded) {
      if (next && !this.state.loaded) await this.loadState()
      return
    }
    if (!next) {
      this.cancelTimer()
      await this.flushNow()
      this.state = {...this.state, expanded: false, confirmDeleteId: null}
      this.emit()
      return
    }
    this.state = {...this.state, expanded: true}
    this.emit()
    if (this.state.uncertainOp) {
      await this.verifyUncertain()
    } else {
      await this.loadState()
    }
  }

  async loadState(preserveDraftOnError = true): Promise<boolean> {
    this.setApiIfMissing()
    if (!this.api) return false
    const seq = ++this.readSeq
    this.state = {...this.state, loading: true}
    this.emit()
    try {
      const nextState = await this.api.memoState()
      if (seq !== this.readSeq) return false
      this.applyLoadedState(nextState)
      return true
    } catch (err) {
      if (seq !== this.readSeq) return false
      const code = parseMemoErrorCode(err)
      // Never overwrite existing items with empty list on storage/document/offline error.
      this.state = {
        ...this.state,
        loading: false,
        saveStatus: this.state.uncertainOp
          ? 'uncertain'
          : preserveDraftOnError && this.state.draft?.dirty
            ? 'error'
            : this.state.saveStatus,
        feedback: {kind: 'error', code, message: describeMemoError(code)},
      }
      this.emit()
      return false
    }
  }

  private applyLoadedState(nextState: MemoState): void {
    const prevEpoch = this.state.epoch
    const epochChanged = Boolean(prevEpoch && nextState.epoch && prevEpoch !== nextState.epoch)
    let {draft, mode, activeId, isolatedDraft, uncertainOp, saveStatus, feedback} = this.state

    if (epochChanged) {
      const unsavedText =
        (draft && (draft.dirty || draft.text !== draft.baseContent) ? draft.text : '') ||
        (uncertainOp?.sentContent ?? '')
      if (unsavedText.trim()) {
        isolatedDraft = {
          text: unsavedText,
          fromEpoch: prevEpoch,
          reason: '档案已切换或恢复，原档案的未保存草稿已单独隔离展示，禁止自动跨档案写入。',
        }
      }
      this.cancelTimer()
      this.queuedFlush = false
      draft = null
      activeId = null
      mode = 'list'
      uncertainOp = null
      saveStatus = 'idle'
      feedback = isolatedDraft ? {kind: 'info', message: isolatedDraft.reason} : null
    } else if (draft && saveStatus !== 'conflict' && !uncertainOp) {
      // Preserve in-memory dirty draft; only keep edit target aligned with loaded identity.
      if (draft.target === 'edit' && draft.id) {
        const match = nextState.items.find(m => m.id === draft!.id)
        if (match) {
          draft = {...draft, epoch: nextState.epoch, baseContent: match.content, dirty: draft.text !== match.content}
        }
      } else {
        draft = {...draft, epoch: nextState.epoch}
      }
    }

    this.state = {
      ...this.state,
      loaded: true,
      loading: false,
      session: nextState.session,
      epoch: nextState.epoch,
      revision: nextState.revision,
      items: nextState.items,
      mode,
      activeId,
      draft,
      isolatedDraft,
      uncertainOp,
      saveStatus,
      feedback,
    }
    this.emit()
  }

  async startNew(): Promise<void> {
    this.setApiIfMissing()
    this.cancelTimer()
    if (this.state.draft?.dirty && !this.state.uncertainOp) {
      await this.flushNow()
      if (this.state.uncertainOp || this.state.saveStatus === 'conflict') return
    }
    this.state = {
      ...this.state,
      expanded: true,
      mode: 'new',
      activeId: null,
      confirmDeleteId: null,
      draft: {
        target: 'new',
        id: null,
        epoch: this.state.epoch,
        text: '',
        baseContent: '',
        dirty: false,
        composing: false,
      },
      saveStatus: 'idle',
      feedback: null,
    }
    this.emit()
    if (!this.state.loaded) {
      await this.loadState()
    }
  }

  async openMemo(id: string): Promise<void> {
    if (this.state.activeId === id && this.state.mode === 'edit' && this.state.draft) {
      if (!this.state.expanded) await this.setExpanded(true)
      return
    }
    this.cancelTimer()
    if (this.state.draft?.dirty && !this.state.uncertainOp) {
      await this.flushNow()
      if (this.state.uncertainOp || this.state.saveStatus === 'conflict') return
    }
    const target = this.state.items.find(m => m.id === id)
    if (!target) return
    this.state = {
      ...this.state,
      expanded: true,
      mode: 'edit',
      activeId: target.id,
      confirmDeleteId: null,
      draft: {
        target: 'edit',
        id: target.id,
        epoch: this.state.epoch,
        text: target.content,
        baseContent: target.content,
        dirty: false,
        composing: false,
      },
      saveStatus: 'idle',
      feedback: null,
    }
    this.emit()
  }

  async backToList(): Promise<void> {
    this.cancelTimer()
    if (this.state.draft?.dirty && !this.state.draft.composing && !this.state.uncertainOp && this.state.saveStatus !== 'conflict') {
      const check = validateMemoContent(this.state.draft.text)
      if (check.ok) {
        await this.flushNow()
        const after = this.getSnapshot()
        if (after.uncertainOp || after.saveStatus === 'conflict' || after.saveStatus === 'error') {
          return
        }
      }
    }
    this.state = {
      ...this.state,
      mode: 'list',
      activeId: null,
      draft: null,
      confirmDeleteId: null,
      saveStatus: this.state.uncertainOp ? 'uncertain' : 'idle',
      feedback: this.state.uncertainOp ? this.state.feedback : null,
    }
    this.emit()
  }

  updateDraft(text: string): void {
    const current = this.state.draft
    if (!current) return
    const dirty = text !== current.baseContent
    const nextDraft: MemoDraft = {...current, text, dirty}
    this.cancelTimer()

    if (!dirty) {
      this.state = {
        ...this.state,
        draft: nextDraft,
        saveStatus: this.state.uncertainOp ? 'uncertain' : this.state.saveStatus === 'conflict' ? 'conflict' : 'idle',
        feedback: this.state.saveStatus === 'conflict' || this.state.uncertainOp ? this.state.feedback : null,
      }
      this.emit()
      return
    }

    const check = validateMemoContent(text)
    if (!check.ok) {
      this.state = {
        ...this.state,
        draft: nextDraft,
        saveStatus: check.reason === 'blank' ? 'blank' : 'error',
        feedback: check.reason === 'blank' ? null : {kind: 'error', message: check.message},
      }
      this.emit()
      return
    }

    const preserveConflict = this.state.saveStatus === 'conflict'
    this.state = {
      ...this.state,
      draft: nextDraft,
      saveStatus: this.state.uncertainOp
        ? 'uncertain'
        : preserveConflict
          ? 'conflict'
          : this.state.inFlight
            ? 'saving'
            : 'unsaved',
      feedback: preserveConflict || this.state.uncertainOp ? this.state.feedback : null,
    }
    this.emit()
    if (!nextDraft.composing && !this.state.uncertainOp && !preserveConflict) {
      this.scheduleDebounce()
    }
  }

  setComposing(composing: boolean): void {
    const current = this.state.draft
    if (!current || current.composing === composing) return
    const nextDraft: MemoDraft = {...current, composing}
    this.state = {...this.state, draft: nextDraft}
    if (composing) {
      this.cancelTimer()
    } else if (nextDraft.dirty && validateMemoContent(nextDraft.text).ok && !this.state.uncertainOp && this.state.saveStatus !== 'conflict') {
      this.scheduleDebounce()
    }
    this.emit()
  }

  async flushNow(): Promise<boolean> {
    this.cancelTimer()
    this.setApiIfMissing()
    const draft = this.state.draft
    if (!this.api || !draft) return false
    if (!draft.dirty) return true
    if (draft.composing) return false
    if (this.state.uncertainOp || this.state.saveStatus === 'conflict') return false

    const check = validateMemoContent(draft.text)
    if (!check.ok) {
      this.state = {
        ...this.state,
        saveStatus: check.reason === 'blank' ? 'blank' : 'error',
        feedback: check.reason === 'blank' ? null : {kind: 'error', message: check.message},
      }
      this.emit()
      return false
    }

    if (this.state.inFlight) {
      this.queuedFlush = true
      return false
    }

    return this.executeDraftWrite(draft)
  }

  private async ensureSessionLoaded(): Promise<boolean> {
    if (this.state.session && this.state.epoch) return true
    return this.loadState(true)
  }

  private async executeDraftWrite(draft: MemoDraft): Promise<boolean> {
    if (!this.api) return false
    if (!(await this.ensureSessionLoaded())) return false
    const liveDraft = this.state.draft
    if (!liveDraft || !liveDraft.dirty || liveDraft.composing) return false
    if (this.state.uncertainOp) return false
    if (liveDraft.epoch && this.state.epoch && liveDraft.epoch !== this.state.epoch) return false

    const sentText = liveDraft.text
    const op: PendingMemoOp = {
      kind: liveDraft.target === 'new' || !liveDraft.id ? 'create' : 'update',
      operation: this.generateId(),
      session: this.state.session,
      epoch: this.state.epoch,
      expectedRevision: this.state.revision,
      id: liveDraft.target === 'edit' ? liveDraft.id : null,
      sentContent: sentText,
    }

    this.readSeq++
    this.queuedFlush = false
    this.state = {...this.state, inFlight: op, saveStatus: 'saving', feedback: null}
    this.emit()

    try {
      const res: MemoResult = op.kind === 'create'
        ? await this.api.memoCreate({
            session: op.session,
            epoch: op.epoch,
            operation: op.operation,
            expectedRevision: op.expectedRevision,
            content: sentText,
          })
        : await this.api.memoUpdate({
            session: op.session,
            epoch: op.epoch,
            operation: op.operation,
            expectedRevision: op.expectedRevision,
            id: op.id!,
            content: sentText,
          })
      await this.handleWriteSuccess(op, res)
      return true
    } catch (err) {
      await this.handleWriteFailure(op, err)
      return false
    }
  }

  private async handleWriteSuccess(op: PendingMemoOp, res: MemoResult): Promise<void> {
    const stillTyped = this.state.draft ? this.state.draft.text !== op.sentContent : false
    let nextDraft = this.state.draft
    let nextMode = this.state.mode
    let nextActiveId = this.state.activeId

    if (nextDraft && (nextDraft.target === 'new' || nextDraft.id === op.id)) {
      if (op.kind === 'create') {
        nextDraft = {
          ...nextDraft,
          target: 'edit',
          id: res.id,
          epoch: op.epoch,
          baseContent: op.sentContent ?? '',
          dirty: nextDraft.text !== (op.sentContent ?? ''),
        }
        nextMode = 'edit'
        nextActiveId = res.id
      } else {
        nextDraft = {
          ...nextDraft,
          epoch: op.epoch,
          baseContent: op.sentContent ?? '',
          dirty: nextDraft.text !== (op.sentContent ?? ''),
        }
      }
    }

    const suspiciousReceipt = res.replayed || res.revision !== res.committedRevision
    const nowIso = new Date().toISOString()
    let nextItems = [...this.state.items]
    if (op.kind === 'create' && !nextItems.some(m => m.id === res.id)) {
      nextItems.unshift({
        id: res.id,
        content: op.sentContent ?? '',
        created_at: nowIso,
        updated_at: nowIso,
      })
    } else if (op.kind === 'update') {
      nextItems = nextItems.map(m =>
        m.id === res.id ? {...m, content: op.sentContent ?? m.content, updated_at: nowIso} : m,
      )
    }

    this.state = {
      ...this.state,
      inFlight: null,
      revision: res.revision,
      items: nextItems,
      mode: nextMode,
      activeId: nextActiveId,
      draft: nextDraft,
      saveStatus: suspiciousReceipt
        ? 'conflict'
        : stillTyped || nextDraft?.dirty
          ? 'unsaved'
          : 'saved',
      lastSavedAt: nowIso,
      feedback: suspiciousReceipt
        ? {kind: 'conflict', message: '检测到历史回执或后续版本更新，正在核对最新备忘录列表。'}
        : null,
    }
    this.emit()

    // Re-read authoritative state when receipt isn't at head, on create/delete, or when idle after save,
    // without ever clobbering a newer in-memory draft typed during flight.
    if (suspiciousReceipt || op.kind === 'create' || (!this.queuedFlush && !nextDraft?.dirty)) {
      await this.confirmAfterWrite(op, res, suspiciousReceipt)
    }

    const postConfirm = this.getSnapshot()
    const latestDraft = postConfirm.draft
    if ((this.queuedFlush || (latestDraft?.dirty && !this.timerHandle)) &&
        latestDraft && !latestDraft.composing && !postConfirm.uncertainOp &&
        postConfirm.saveStatus !== 'conflict' && validateMemoContent(latestDraft.text).ok) {
      this.queuedFlush = false
      await this.executeDraftWrite(latestDraft)
    }
  }

  private async confirmAfterWrite(op: PendingMemoOp, res: MemoResult, suspiciousReceipt: boolean): Promise<void> {
    if (!this.api) return
    const seq = ++this.readSeq
    try {
      const serverState = await this.api.memoState()
      if (seq !== this.readSeq) return
      const prevEpoch = this.state.epoch
      if (prevEpoch && serverState.epoch && prevEpoch !== serverState.epoch) {
        this.applyLoadedState(serverState)
        return
      }
      const serverItem = serverState.items.find(m => m.id === res.id)
      const draft = this.state.draft
      const diverged = suspiciousReceipt && op.kind !== 'delete' && (!serverItem || serverItem.content !== op.sentContent)
      const updatedDraft = draft && draft.id === res.id && serverItem
        ? diverged
          ? {...draft, baseContent: serverItem.content, dirty: draft.text !== serverItem.content}
          : !draft.dirty
            ? {...draft, baseContent: serverItem.content, text: serverItem.content}
            : draft
        : draft
      this.state = {
        ...this.state,
        loaded: true,
        session: serverState.session,
        epoch: serverState.epoch,
        revision: serverState.revision,
        items: serverState.items,
        draft: updatedDraft,
        saveStatus: diverged
          ? 'conflict'
          : updatedDraft?.dirty
            ? 'unsaved'
            : this.state.saveStatus,
        feedback: diverged
          ? {kind: 'conflict', message: '远端备忘录内容已在其他位置更新，已保留你的草稿，请核对后操作。'}
          : this.state.feedback,
      }
      this.emit()
    } catch {
      // Keep the committed revision & optimistic item; never wipe items on post-write confirm read failure.
    }
  }

  private async handleWriteFailure(op: PendingMemoOp, err: unknown): Promise<void> {
    const code = parseMemoErrorCode(err)
    this.queuedFlush = false
    this.cancelTimer()

    if (this.state.uncertainOp && this.state.uncertainOp.operation === op.operation) {
      return
    }

    if (code === 'execution_uncertain' || code === 'backend_offline' || code === 'backend_exited') {
      this.state = {
        ...this.state,
        inFlight: null,
        uncertainOp: op,
        confirmDeleteId: null,
        saveStatus: 'uncertain',
        feedback: {kind: 'uncertain', code, message: describeMemoError(code)},
      }
      this.emit()
      return
    }

    if (code === 'memo_conflict' || code === 'memo_operation_conflict' || code === 'memo_not_found') {
      this.state = {
        ...this.state,
        inFlight: null,
        saveStatus: 'conflict',
        feedback: {kind: 'conflict', code, message: describeMemoError(code)},
      }
      this.emit()
      await this.refreshPreservingConflictDraft()
      return
    }

    if (code === 'memo_stale_session') {
      this.state = {
        ...this.state,
        inFlight: null,
        saveStatus: 'conflict',
        feedback: {kind: 'conflict', code, message: describeMemoError(code)},
      }
      this.emit()
      await this.loadState(true)
      return
    }

    this.state = {
      ...this.state,
      inFlight: null,
      saveStatus: 'error',
      feedback: {kind: 'error', code, message: describeMemoError(code)},
    }
    this.emit()
  }

  private async refreshPreservingConflictDraft(): Promise<void> {
    if (!this.api) return
    const seq = ++this.readSeq
    try {
      const serverState = await this.api.memoState()
      if (seq !== this.readSeq) return
      const prevEpoch = this.state.epoch
      if (prevEpoch && serverState.epoch && prevEpoch !== serverState.epoch) {
        this.applyLoadedState(serverState)
        return
      }
      this.state = {
        ...this.state,
        loaded: true,
        session: serverState.session,
        epoch: serverState.epoch,
        revision: serverState.revision,
        items: serverState.items,
      }
      this.emit()
    } catch {
      // Keep conflict state and draft intact when read also fails.
    }
  }

  async verifyUncertain(): Promise<void> {
    this.setApiIfMissing()
    const op = this.state.uncertainOp
    if (!this.api || !op) return
    const seq = ++this.readSeq
    this.state = {...this.state, loading: true}
    this.emit()
    try {
      const current = await this.api.memoState()
      if (seq !== this.readSeq) return
      if (current.epoch !== op.epoch) {
        this.applyLoadedState(current)
        return
      }
      const receipt: MemoReceipt = await this.api.memoReceipt({
        session: current.session,
        epoch: current.epoch,
        operation: op.operation,
      })
      if (seq !== this.readSeq) return
      const confirmed = await this.api.memoState()
      if (seq !== this.readSeq) return
      if (confirmed.epoch !== op.epoch) {
        this.applyLoadedState(confirmed)
        return
      }

      if (receipt.committedRevision !== null && receipt.id !== null) {
        const serverItem = confirmed.items.find(m => m.id === receipt.id)
        const atHead = receipt.revision === receipt.committedRevision
        const matchesSent = op.kind === 'delete'
          ? !serverItem
          : Boolean(serverItem && serverItem.content === op.sentContent)
        let draft = this.state.draft
        if (draft && op.kind === 'create' && draft.target === 'new') {
          draft = {
            ...draft,
            target: 'edit',
            id: receipt.id,
            epoch: confirmed.epoch,
            baseContent: serverItem?.content ?? op.sentContent ?? '',
            dirty: draft.text !== (op.sentContent ?? ''),
          }
        } else if (draft && op.kind === 'update' && draft.id === receipt.id) {
          draft = {
            ...draft,
            epoch: confirmed.epoch,
            baseContent: serverItem?.content ?? op.sentContent ?? '',
            dirty: draft.text !== (op.sentContent ?? ''),
          }
        }
        const needReview = !atHead || !matchesSent
        this.state = {
          ...this.state,
          loaded: true,
          loading: false,
          session: confirmed.session,
          epoch: confirmed.epoch,
          revision: confirmed.revision,
          items: confirmed.items,
          mode: op.kind === 'delete' ? 'list' : draft ? 'edit' : this.state.mode,
          activeId: op.kind === 'delete' ? null : draft?.id ?? this.state.activeId,
          draft: op.kind === 'delete' ? null : draft,
          uncertainOp: null,
          saveStatus: needReview ? 'conflict' : draft?.dirty ? 'unsaved' : 'saved',
          feedback: needReview
            ? {
                kind: 'conflict',
                message: `上次操作已提交（#${receipt.committedRevision}），但当前已有更新修订（#${receipt.revision}），请核对后再保存。`,
              }
            : {kind: 'info', message: '已核对：先前修改已安全保存。'},
        }
        this.emit()
        return
      }

      // committedRevision === null (uncommitted or evicted past 32-op ring)
      this.state = {
        ...this.state,
        loaded: true,
        loading: false,
        session: confirmed.session,
        epoch: confirmed.epoch,
        revision: confirmed.revision,
        items: confirmed.items,
        uncertainOp: null,
        saveStatus: this.state.draft ? 'conflict' : 'idle',
        feedback: {
          kind: 'conflict',
          message: '未找到最近 32 次内的提交回执，原改动可能未提交或已被新操作挤出回执窗口；已保留草稿，请核对最新列表。',
        },
      }
      this.emit()
    } catch (err) {
      if (seq !== this.readSeq) return
      const code = parseMemoErrorCode(err)
      this.state = {
        ...this.state,
        loading: false,
        saveStatus: 'uncertain',
        feedback: {kind: 'error', code, message: describeMemoError(code)},
      }
      this.emit()
    }
  }

  async overwriteAfterConflict(): Promise<boolean> {
    const draft = this.state.draft
    if (!draft) return false
    const nextDraft: MemoDraft = {...draft, dirty: true}
    this.state = {...this.state, draft: nextDraft, saveStatus: 'unsaved', feedback: null}
    this.emit()
    return this.executeDraftWrite(nextDraft)
  }

  async saveAsNewAfterNotFound(): Promise<boolean> {
    const draft = this.state.draft
    if (!draft) return false
    const nextDraft: MemoDraft = {
      ...draft,
      target: 'new',
      id: null,
      baseContent: '',
      dirty: true,
    }
    this.state = {
      ...this.state,
      mode: 'new',
      activeId: null,
      draft: nextDraft,
      saveStatus: 'unsaved',
      feedback: null,
    }
    this.emit()
    return this.executeDraftWrite(nextDraft)
  }

  discardDraftToServer(): void {
    this.cancelTimer()
    this.queuedFlush = false
    const draft = this.state.draft
    if (!draft) return
    if (draft.target === 'new' || !draft.id) {
      this.state = {
        ...this.state,
        mode: 'list',
        activeId: null,
        draft: null,
        uncertainOp: null,
        saveStatus: 'idle',
        feedback: null,
      }
      this.emit()
      return
    }
    const serverItem = this.state.items.find(m => m.id === draft.id)
    if (!serverItem) {
      this.state = {
        ...this.state,
        mode: 'list',
        activeId: null,
        draft: null,
        uncertainOp: null,
        saveStatus: 'idle',
        feedback: null,
      }
      this.emit()
      return
    }
    this.state = {
      ...this.state,
      draft: {
        ...draft,
        text: serverItem.content,
        baseContent: serverItem.content,
        dirty: false,
      },
      uncertainOp: null,
      saveStatus: 'idle',
      feedback: null,
    }
    this.emit()
  }

  dismissIsolatedDraft(): void {
    this.state = {...this.state, isolatedDraft: null, feedback: null}
    this.emit()
  }

  requestDelete(id: string): void {
    this.state = {...this.state, confirmDeleteId: id}
    this.emit()
  }

  cancelDelete(): void {
    if (!this.state.confirmDeleteId) return
    this.state = {...this.state, confirmDeleteId: null}
    this.emit()
  }

  async confirmDelete(id: string): Promise<boolean> {
    this.setApiIfMissing()
    if (!this.api || this.state.inFlight || this.state.uncertainOp) return false
    if (!(await this.ensureSessionLoaded())) return false

    const op: PendingMemoOp = {
      kind: 'delete',
      operation: this.generateId(),
      session: this.state.session,
      epoch: this.state.epoch,
      expectedRevision: this.state.revision,
      id,
      sentContent: null,
    }
    this.cancelTimer()
    this.readSeq++
    this.state = {...this.state, inFlight: op, confirmDeleteId: null, saveStatus: 'saving', feedback: null}
    this.emit()

    try {
      const res = await this.api.memoDelete({
        session: op.session,
        epoch: op.epoch,
        operation: op.operation,
        expectedRevision: op.expectedRevision,
        id,
      })
      const removingActive = this.state.activeId === id
      this.state = {
        ...this.state,
        inFlight: null,
        revision: res.revision,
        items: this.state.items.filter(m => m.id !== id),
        mode: removingActive ? 'list' : this.state.mode,
        activeId: removingActive ? null : this.state.activeId,
        draft: removingActive ? null : this.state.draft,
        saveStatus: 'saved',
        feedback: null,
      }
      this.emit()
      await this.confirmAfterWrite(op, res, res.replayed || res.revision !== res.committedRevision)
      return true
    } catch (err) {
      await this.handleWriteFailure(op, err)
      return false
    }
  }

  handleOffline(): void {
    this.cancelTimer()
    this.queuedFlush = false
    if (this.state.inFlight && !this.state.uncertainOp) {
      this.state = {
        ...this.state,
        uncertainOp: this.state.inFlight,
        inFlight: null,
        saveStatus: 'uncertain',
        feedback: {kind: 'uncertain', code: 'backend_offline', message: describeMemoError('backend_offline')},
      }
      this.emit()
    }
  }
}

let sharedController: MemoController | null = null

export function getSharedMemoController(): MemoController {
  if (!sharedController) {
    sharedController = new MemoController()
  }
  return sharedController
}

export function resetSharedMemoControllerForTests(): void {
  sharedController?.dispose()
  sharedController = null
}
