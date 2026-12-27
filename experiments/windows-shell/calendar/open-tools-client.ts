import type {
  OpenToolGrant,
  OpenToolGrantRequest,
  OpenToolKind,
  OpenToolRevokeResponse,
  OpenToolScope,
  OpenToolsAPI,
  OpenToolsState,
} from './open-tools-api'

export const OPEN_TOOL_MAX_GRANTS = 16
export const OPEN_TOOL_MAX_WRITES_PER_GRANT = 4096
export const OPEN_TOOL_LABEL_MAX = 48
export const OPEN_TOOL_LABEL_PATTERN = /^[A-Za-z0-9_ .-]{1,48}$/
export const DCAL_PATH_PLACEHOLDER = '<dcal.exe 绝对路径（由主程序提供）>'

export interface OpenToolScopeMeta {
  id: OpenToolScope
  label: string
  desc: string
  requiresRead: boolean
  needsNativeApproval: boolean
  isMemoCreateOnly?: boolean
}

export const OPEN_TOOL_SCOPES: readonly OpenToolScopeMeta[] = [
  {
    id: 'events.read',
    label: '读取日程与 DDL',
    desc: '允许查询日程区间、单条日程及 DDL 列表（只读）。',
    requiresRead: false,
    needsNativeApproval: false,
  },
  {
    id: 'categories.read',
    label: '读取工作分类',
    desc: '允许列出已有工作分类名称与颜色标识（只读）。',
    requiresRead: false,
    needsNativeApproval: false,
  },
  {
    id: 'events.create',
    label: '新增日程与 DDL',
    desc: '允许按规范字段新增日程或 DDL，消耗该授权的写入登记额度。',
    requiresRead: false,
    needsNativeApproval: false,
  },
  {
    id: 'events.update',
    label: '修改日程与 DDL',
    desc: '须同时具备「读取日程与 DDL」权限；每次修改须经由主窗口原生对话框确认。',
    requiresRead: true,
    needsNativeApproval: true,
  },
  {
    id: 'events.complete',
    label: '完成 / 取消完成事项',
    desc: '须同时具备「读取日程与 DDL」权限；每次完成状态变更须经由主窗口原生对话框确认。',
    requiresRead: true,
    needsNativeApproval: true,
  },
  {
    id: 'memos.create',
    label: '仅新增快捷备忘录',
    desc: '独立授权新增快捷备忘录；不可读取、搜索、修改或删除备忘录，且无事项级 Undo。',
    requiresRead: false,
    needsNativeApproval: false,
    isMemoCreateOnly: true,
  },
] as const

export function pairingScopes(access: OpenToolsState['timeAccess']): readonly OpenToolScopeMeta[] {
  if (!access) return OPEN_TOOL_SCOPES
  return OPEN_TOOL_SCOPES.filter(item => item.id !== 'events.complete' &&
    (access === 'readWrite' || item.id.endsWith('.read'))).map(item => {
    switch (item.id) {
      case 'events.read':
        return {...item, desc: '按日期范围查询日程、截止时间和冲突，每次最多 31 天。'}
      case 'events.create':
        return {...item, label: '新增精确时段', desc: '每次新增一个时段，须在桌面确认。', needsNativeApproval: true}
      case 'events.update':
        return {...item, label: '移动精确时段', desc: '仅适用于单时段事项。需读取日程并在桌面确认。'}
      default:
        return item
    }
  })
}

const SCOPE_ORDER: readonly OpenToolScope[] = OPEN_TOOL_SCOPES.map(s => s.id)
const READ_DEPENDENT_SCOPES: ReadonlySet<OpenToolScope> = new Set(['events.update', 'events.complete'])

export const CLI_EXIT_CODES: readonly {code: number; label: string; detail: string}[] = [
  {code: 0, label: '已完成 / 无变化', detail: '请求已核验完成，或返回幂等 unchanged 状态。'},
  {code: 1, label: '其他错误', detail: '未分类执行错误或响应校验失败。'},
  {code: 2, label: '参数或版本错误', detail: 'CLI 参数格式、协议版本或请求结构不合法。'},
  {code: 3, label: '权限或审批拒绝', detail: '未获对应 scope 授权，或原生审批被用户拒绝。'},
  {code: 4, label: '冲突 / 过期 / 未找到', detail: 'expectedRevision 过期、审批超时或目标不存在。'},
  {code: 5, label: '服务不可用 / 忙', detail: '客户端未运行、监听未启动或审批窗口正忙。'},
  {code: 6, label: '待审批', detail: '请求已提交并等待 Electron Main 原生对话框确认。'},
  {code: 7, label: '结果未知', detail: '网络断线或超时；仅用原 operationId 查询回执，禁止自动重发。'},
  {code: 8, label: '授权容量已满', detail: '该授权已达 4096 次写入登记上限，请先核对未决操作再轮换授权。'},
] as const

export type ApprovalSpecimenState =
  | 'pending'
  | 'committed'
  | 'denied'
  | 'cancelled'
  | 'expired'
  | 'unknown'

export interface ApprovalSpecimen {
  state: ApprovalSpecimenState
  statusLabel: string
  tone: 'warn' | 'ok' | 'danger' | 'neutral'
  sourceKind: OpenToolKind
  sourceLabel: string
  clientIdPrefix: string
  method: 'events_update' | 'events_complete'
  targetTitle: string
  targetId: string
  diffLines: readonly string[]
  ttlNote: string
  guidance: string
}

// Read-only gallery data for OI-4: Electron Main owns live approvals & tickets.
export const APPROVAL_SPECIMENS: readonly ApprovalSpecimen[] = [
  {
    state: 'pending',
    statusLabel: '待原生审批',
    tone: 'warn',
    sourceKind: 'mcp',
    sourceLabel: 'Claude Desktop MCP',
    clientIdPrefix: '9a4f…c821',
    method: 'events_update',
    targetTitle: 'Q4 架构评审会',
    targetId: 'evt-q4-review',
    diffLines: ['开始日期：2026-12-18 → 2026-12-19', '时间：14:00 → 16:00'],
    ttlNote: '单次原生对话框 120 秒内有效；并发弹框直接拒绝，未响应默认拒绝。',
    guidance: '请在 Electron 主窗口弹出的原生系统确认框中核对调用方、目标与字段差异。设置页仅作状态说明，不提供批准按钮。',
  },
  {
    state: 'committed',
    statusLabel: '已核验完成',
    tone: 'ok',
    sourceKind: 'cli',
    sourceLabel: 'local-sync-cli',
    clientIdPrefix: '4c12…77be',
    method: 'events_complete',
    targetTitle: '提交 OI-3 构建报告',
    targetId: 'evt-oi3-report',
    diffLines: ['完成状态：未完成 → 已完成'],
    ttlNote: '已在唯一 Business Executor 内按当前修订号提交，并同步通知桌面界面与提醒模块。',
    guidance: '仅 committed 状态表示存在本机提交证明；仍可使用操作回执号通过 operations_get 复核或进入撤销历史。',
  },
  {
    state: 'denied',
    statusLabel: '用户拒绝',
    tone: 'danger',
    sourceKind: 'mcp',
    sourceLabel: 'Claude Desktop MCP',
    clientIdPrefix: '9a4f…c821',
    method: 'events_update',
    targetTitle: 'Q4 架构评审会',
    targetId: 'evt-q4-review',
    diffLines: ['标题：Q4 架构评审会 → 取消会议'],
    ttlNote: '用户在原生对话框选择「拒绝」或关闭窗口，默认执行拒绝。',
    guidance: '未对数据库写入任何变更，原日历修订号与事项状态保持不变；外部 CLI 将以退出码 3 返回。',
  },
  {
    state: 'cancelled',
    statusLabel: '发起方取消',
    tone: 'neutral',
    sourceKind: 'cli',
    sourceLabel: 'schedule-helper',
    clientIdPrefix: '8b03…19da',
    method: 'events_update',
    targetTitle: '客户对账窗口',
    targetId: 'evt-reconcile',
    diffLines: ['时间：10:00 → 11:30'],
    ttlNote: '调用方在审批提交前通过 operations_cancel 撤销未决请求，或应用正在退出清理待办。',
    guidance: '未决请求已从内存队列移除。若审批已落地提交，cancelled 不会回滚已提交事务。',
  },
  {
    state: 'expired',
    statusLabel: '已过期（自动拒绝）',
    tone: 'warn',
    sourceKind: 'mcp',
    sourceLabel: 'Cursor Agent MCP',
    clientIdPrefix: '7e51…30aa',
    method: 'events_complete',
    targetTitle: '季度安全巡检',
    targetId: 'evt-sec-audit',
    diffLines: ['完成状态：未完成 → 已完成'],
    ttlNote: '超过 120 秒审批有效期，原生票据自动失效并按默认拒绝处理。',
    guidance: '旧票据与旧预期修订不可复用；如需继续，请先重新读取最新日程修订号并发起新请求。',
  },
  {
    state: 'unknown',
    statusLabel: '结果未知',
    tone: 'danger',
    sourceKind: 'cli',
    sourceLabel: 'local-sync-cli',
    clientIdPrefix: '4c12…77be',
    method: 'events_update',
    targetTitle: '财务月结提醒',
    targetId: 'evt-fin-close',
    diffLines: ['日期：2026-12-20 → 2026-12-21'],
    ttlNote: '请求中途遇到超时、断线、签名校验失败或客户端重启（无重启后未决证明）。',
    guidance: '禁止推断写入失败并生成新 operationId 重发！请使用原授权执行 operations get --operation-id <原ID> 核对真实状态。',
  },
] as const

export type LabelValidationResult =
  | {ok: true; label: string}
  | {ok: false; reason: 'empty' | 'too_long' | 'invalid_chars'; message: string}

export function validateGrantLabel(raw: string): LabelValidationResult {
  const trimmed = raw.trim()
  if (!trimmed) {
    return {ok: false, reason: 'empty', message: '请输入授权名称（1–48 个英文字符）'}
  }
  if (trimmed.length > OPEN_TOOL_LABEL_MAX) {
    return {
      ok: false,
      reason: 'too_long',
      message: `授权名称不能超过 ${OPEN_TOOL_LABEL_MAX} 个字符（当前 ${trimmed.length}）`,
    }
  }
  if (!OPEN_TOOL_LABEL_PATTERN.test(trimmed)) {
    return {
      ok: false,
      reason: 'invalid_chars',
      message: '名称仅支持英文字母、数字、下划线 _、空格、点 . 与连字符 -',
    }
  }
  return {ok: true, label: trimmed}
}

export function sortOpenToolScopes(scopes: Iterable<OpenToolScope>): OpenToolScope[] {
  const unique = new Set(scopes)
  return SCOPE_ORDER.filter(s => unique.has(s))
}

export function toggleOpenToolScope(
  current: readonly OpenToolScope[],
  target: OpenToolScope,
): {scopes: OpenToolScope[]; note: string | null} {
  const next = new Set(current)
  if (next.has(target)) {
    next.delete(target)
    if (target === 'events.read') {
      const removedDeps: OpenToolScope[] = []
      for (const dep of READ_DEPENDENT_SCOPES) {
        if (next.delete(dep)) removedDeps.push(dep)
      }
      if (removedDeps.length > 0) {
        return {
          scopes: sortOpenToolScopes(next),
          note: `已同步取消勾选「${removedDeps.join('、')}」，因其依赖「读取日程与 DDL」。`,
        }
      }
    }
    return {scopes: sortOpenToolScopes(next), note: null}
  }

  next.add(target)
  if (READ_DEPENDENT_SCOPES.has(target) && !next.has('events.read')) {
    next.add('events.read')
    return {
      scopes: sortOpenToolScopes(next),
      note: `已自动勾选「events.read」（${target} 须同时具备日程读取权限）。`,
    }
  }
  return {scopes: sortOpenToolScopes(next), note: null}
}

export function validateGrantDraft(
  draft: OpenToolGrantRequest,
  existingCount: number,
): {ok: true; normalized: OpenToolGrantRequest} | {ok: false; message: string} {
  if (existingCount >= OPEN_TOOL_MAX_GRANTS) {
    return {
      ok: false,
      message: `授权数量已达上限（${OPEN_TOOL_MAX_GRANTS} 份），请先撤销不再使用的授权。`,
    }
  }
  if (draft.kind !== 'cli' && draft.kind !== 'mcp') {
    return {ok: false, message: '请选择有效的接入类型（CLI 或 MCP）。'}
  }
  const labelCheck = validateGrantLabel(draft.label)
  if (!labelCheck.ok) {
    return {ok: false, message: labelCheck.message}
  }
  const scopes = sortOpenToolScopes(draft.scopes)
  if (scopes.length === 0) {
    return {ok: false, message: '请至少勾选一项最小权限（默认全部不勾选）。'}
  }
  if ((scopes.includes('events.update') || scopes.includes('events.complete')) && !scopes.includes('events.read')) {
    return {ok: false, message: '勾选「修改」或「完成」权限时，必须同时勾选「events.read」。'}
  }
  return {
    ok: true,
    normalized: {
      kind: draft.kind,
      label: labelCheck.label,
      scopes,
    },
  }
}

export function resolveDcalCommandPath(statePath?: string | null, apiPath?: string | null): string {
  const fromState = typeof statePath === 'string' ? statePath.trim() : ''
  if (fromState) return fromState
  const fromApi = typeof apiPath === 'string' ? apiPath.trim() : ''
  if (fromApi) return fromApi
  return DCAL_PATH_PLACEHOLDER
}

export function buildMcpConfigSnippet(grantId: string, dcalPath?: string | null, development=false): string {
  const command = resolveDcalCommandPath(dcalPath)
  return JSON.stringify(
    {
      mcpServers: {
        'desktop-calendar': {
          command,
          args: [...(development ? ['--dev-profile'] : []), '--client', grantId, 'mcp'],
        },
      },
    },
    null,
    2,
  )
}

export interface CliCommandExample {
  title: string
  command: string
  note?: string
}

export function buildCliExamples(
  grantId: string,
  scopes: readonly OpenToolScope[],
  dcalPath?: string | null,
  development=false,
  access?: OpenToolsState['timeAccess'],
): CliCommandExample[] {
  const exe = resolveDcalCommandPath(dcalPath)
  const quotedExe = "& '" + exe.replaceAll("'", "''") + "'"
  const base = `${quotedExe}${development?' --dev-profile':''} --client ${grantId} --json`
  const items: CliCommandExample[] = []

  if (access) {
    const span = `--start '{"local":"2027-01-04T10:00","zone":"Asia/Shanghai"}' --end '{"local":"2027-01-04T11:00","zone":"Asia/Shanghai"}'`
    if (scopes.includes('events.read')) {
      items.push({title: '查看时间接口能力', command: `${base} time capabilities`}, {
        title: '查询一周日程、截止时间和冲突',
        command: `${base} time range --start 2027-01-04 --stop 2027-01-11 --zone Asia/Shanghai`,
        note: '查询范围不含结束日。结果不完整时，请勿据此判断空闲。',
      })
    }
    if (access === 'readWrite' && scopes.includes('events.create')) {
      items.push({title: '申请新增精确时段（须桌面审批）',
        command: `${base} time create --title "项目例会" --availability busy ${span} --operation-id $operationId`})
    }
    if (access === 'readWrite' && scopes.includes('events.update')) {
      items.push({title: '申请移动单时段事项（须桌面审批）',
        command: `${base} time move --id $eventId --block-id $blockId --expected-revision $revision ${span} --operation-id $operationId`})
    }
  } else if (scopes.includes('events.read')) {
    items.push({
      title: '查询区间日程与 DDL',
      command: `${base} events list --start 2026-12-01 --end 2026-12-31`,
      note: '同窗口支持 ddl list；仅在具备 events.read 时可用。',
    })
  }
  if (scopes.includes('categories.read')) {
    items.push({
      title: '查询工作分类',
      command: `${base} categories list`,
    })
  }
  if (!access && scopes.includes('events.create')) {
    items.push({
      title: '新增日程（必须预先生成 32 位小写 hex operationId）',
      command: `${base} events create --title "项目例会" --date 2026-12-20 --time 15:00 --operation-id $operationId`,
    })
  }
  if (!access && scopes.includes('events.update')) {
    items.push({
      title: '修改日程（须触发原生对话框审批）',
      command: `${base} events update --id $eventId --expected-revision $revision --patch '{"time":"16:00"}' --operation-id $operationId`,
    })
  }
  if (!access && scopes.includes('events.complete')) {
    items.push({
      title: '标记完成事项（须触发原生对话框审批）',
      command: `${base} events complete --id $eventId --expected-revision $revision --operation-id $operationId`,
    })
  }
  if (access !== 'read' && scopes.includes('memos.create')) {
    items.push({
      title: '仅新增快捷备忘录（推荐 --content - 从 stdin 读 UTF-8）',
      command: `echo 待办摘录 | ${base} memos create --content - --operation-id $operationId`,
      note: '仅新增，不支持读取、搜索、修改或删除，且无事项级 Undo。',
    })
  }
  items.push({
    title: '结果未知或超时的唯一安全核对命令',
    command: `${base} operations get --operation-id $operationId`,
    note: '不可跨授权代查；不可自动更换新 operationId 重发。',
  })
  return items
}

export type OpenToolsErrorKind = 'offline' | 'unavailable' | 'listen_error' | 'unknown' | 'error'

export function classifyOpenToolsError(err: unknown): {kind: OpenToolsErrorKind; message: string} {
  const raw = err instanceof Error ? err.message : typeof err === 'string' ? err : ''
  const clean = raw
    .replace(/^Error invoking remote method '[^']+':\s*/i, '')
    .replace(/^Error:\s*/i, '')
    .trim()

  if (/\b(backend_offline|backend_exited|backend_stopping)\b/i.test(clean)) {
    return {kind: 'offline', message: '日历后端当前离线或已停止，外部授权暂不可读取或变更。'}
  }
  if (/\bconfiguration_unavailable\b/i.test(clean)) {
    return {
      kind: 'unavailable',
      message: '外部工具凭据台账不可用或校验失败（configuration_unavailable），请检查当前档案状态。',
    }
  }
  if (/\b(listen_failed|listening_failed|port_in_use)\b/i.test(clean)) {
    return {kind: 'listen_error', message: '本机回环监听启动异常，CLI 与 MCP 暂时无法连入。'}
  }
  if (/\b(execution_uncertain|timeout|ETIMEDOUT|ECONNRESET|aborted)\b/i.test(clean) || /超时|未知/.test(clean)) {
    return {
      kind: 'unknown',
      message: '请求超时或连接中断，提交结果未知（已停止自动重试）。请先点击「重新读取」核对真实状态。',
    }
  }
  if (/\bunauthorized_frame\b/i.test(clean)) {
    return {kind: 'error', message: '当前窗口上下文无权管理开放集成授权，请在独立设置中心操作。'}
  }
  if (/\binvalid_arguments\b/i.test(clean)) {
    return {kind: 'error', message: '请求参数未通过后端校验，请检查名称规则、权限依赖与授权上限（最多 16 份）。'}
  }
  if (/\bunknown_method\b/i.test(clean)) {
    return {kind: 'error', message: '后端暂不支持该集成方法。'}
  }
  return {kind: 'error', message: '开放集成操作未完成，请核对后端状态后手动重试。'}
}

export interface MockOpenToolsOptions {
  initialState?: Partial<OpenToolsState>
  offline?: boolean
  configurationUnavailable?: boolean
  revokeCleanupRequired?: boolean
  timeoutOnNextMutation?: boolean
}

export function createMockOpenToolsAPI(options: MockOpenToolsOptions = {}): OpenToolsAPI & {
  setFaults(patch: Partial<Omit<MockOpenToolsOptions, 'initialState'>>): void
  setState(patch: Partial<OpenToolsState>): void
} {
  let serial = 1
  const listeners = new Set<() => void>()
  let state: OpenToolsState = {
    agent: options.initialState?.agent ?? true,
    listening: options.initialState?.listening ?? false,
    grants: (options.initialState?.grants ?? []).map(g => ({...g, scopes: [...g.scopes]})),
    dcalPath: options.initialState?.dcalPath ?? null,
    listenError: options.initialState?.listenError ?? null,
  }
  let faults = {
    offline: Boolean(options.offline),
    configurationUnavailable: Boolean(options.configurationUnavailable),
    revokeCleanupRequired: Boolean(options.revokeCleanupRequired),
    timeoutOnNextMutation: Boolean(options.timeoutOnNextMutation),
  }

  const emit = () => {
    for (const cb of listeners) cb()
  }

  const guard = () => {
    if (faults.offline) throw new Error('backend_offline')
    if (faults.configurationUnavailable) throw new Error('configuration_unavailable')
  }

  const checkMutationTimeout = () => {
    if (faults.timeoutOnNextMutation) {
      faults.timeoutOnNextMutation = false
      throw new Error('execution_uncertain')
    }
  }

  return {
    async toolsState() {
      guard()
      return {
        agent: state.agent,
        listening: state.listening,
        dcalPath: state.dcalPath,
        listenError: state.listenError,
        grants: state.grants.map(g => ({...g, scopes: [...g.scopes]})),
      }
    },
    async toolsAgent({enabled}) {
      guard()
      checkMutationTimeout()
      if (typeof enabled !== 'boolean') throw new Error('invalid_arguments')
      state = {...state, agent: enabled}
      emit()
      return {ok: true}
    },
    async toolsGrant(req) {
      guard()
      checkMutationTimeout()
      const check = validateGrantDraft(req, state.grants.length)
      if (!check.ok) throw new Error('invalid_arguments')
      const hex = (serial++).toString(16).padStart(32, 'a')
      const grant: OpenToolGrant = {
        id: hex,
        kind: check.normalized.kind,
        label: check.normalized.label,
        scopes: [...check.normalized.scopes],
      }
      const nextGrants = [...state.grants, grant]
      state = {
        ...state,
        grants: nextGrants,
        listening: state.listenError ? false : nextGrants.length > 0,
      }
      emit()
      return {id: hex}
    },
    async toolsRevoke({id}) {
      guard()
      checkMutationTimeout()
      if (!state.grants.some(g => g.id === id)) throw new Error('invalid_arguments')
      const nextGrants = state.grants.filter(g => g.id !== id)
      state = {
        ...state,
        grants: nextGrants,
        listening: state.listenError ? false : nextGrants.length > 0,
      }
      emit()
      if (faults.revokeCleanupRequired) {
        return {id, revoked: true, cleanupRequired: true}
      }
      return {ok: true}
    },
    onChanged(cb) {
      listeners.add(cb)
      return () => {
        listeners.delete(cb)
      }
    },
    setFaults(patch) {
      faults = {...faults, ...patch}
      emit()
    },
    setState(patch) {
      state = {
        ...state,
        ...patch,
        grants: patch.grants ? patch.grants.map(g => ({...g, scopes: [...g.scopes]})) : state.grants,
      }
      emit()
    },
  }
}

export type OpenToolsStatusBadge =
  | 'unwired'
  | 'loading'
  | 'offline'
  | 'unavailable'
  | 'listen_error'
  | 'unpaired'
  | 'authorized'
  | 'unknown'

export interface OpenToolsFeedback {
  kind: 'ok' | 'warn' | 'error'
  message: string
}

export interface OpenToolsSnapshot {
  hasRealApi: boolean
  active: boolean
  loading: boolean
  busy: boolean
  status: OpenToolsStatusBadge
  state: OpenToolsState | null
  dcalPath: string | null
  feedback: OpenToolsFeedback | null
  lastCreated: OpenToolGrant | null
}

function deriveStatus(
  hasApi: boolean,
  loading: boolean,
  state: OpenToolsState | null,
  errorKind: OpenToolsErrorKind | null,
): OpenToolsStatusBadge {
  if (!hasApi) return 'unwired'
  if (!state && loading) return 'loading'
  if (errorKind === 'offline') return 'offline'
  if (errorKind === 'unavailable') return 'unavailable'
  if (errorKind === 'unknown') return 'unknown'
  if (errorKind === 'listen_error' || state?.listenError) return 'listen_error'
  if (!state) return 'offline'
  if (state.grants.length > 0 && !state.listening) return 'listen_error'
  if (state.grants.length > 0) return 'authorized'
  return 'unpaired'
}

export class OpenToolsController {
  private readonly realApi: OpenToolsAPI | undefined
  private snapshot: OpenToolsSnapshot
  private listeners = new Set<() => void>()
  private offChanged: (() => void) | null = null
  private disposed = false
  private readSeq = 0
  private lastErrorKind: OpenToolsErrorKind | null = null

  constructor(api?: OpenToolsAPI) {
    this.realApi = api ?? (typeof window !== 'undefined' ? window.calendarTools : undefined)
    this.snapshot = {
      hasRealApi: Boolean(this.realApi),
      active: Boolean(this.realApi),
      loading: false,
      busy: false,
      status: this.realApi ? 'loading' : 'unwired',
      state: null,
      dcalPath: this.realApi?.dcalPath ?? null,
      feedback: null,
      lastCreated: null,
    }
  }

  private currentApi(): OpenToolsAPI | undefined {
    return this.realApi
  }

  subscribe = (cb: () => void): (() => void) => {
    this.listeners.add(cb)
    return () => {
      this.listeners.delete(cb)
    }
  }

  getSnapshot = (): OpenToolsSnapshot => this.snapshot

  private update(patch: Partial<OpenToolsSnapshot>): void {
    const nextHasApi = Boolean(this.currentApi())
    const nextLoading = patch.loading ?? this.snapshot.loading
    const nextState = patch.state !== undefined ? patch.state : this.snapshot.state
    const nextStatus = deriveStatus(nextHasApi, nextLoading, nextState, this.lastErrorKind)
    this.snapshot = {
      ...this.snapshot,
      ...patch,
      active: nextHasApi,
      status: nextStatus,
    }
    for (const cb of this.listeners) cb()
  }

  private bindListener(): void {
    this.offChanged?.()
    this.offChanged = null
    const api = this.currentApi()
    if (!api?.onChanged) return
    this.offChanged = api.onChanged(() => {
      if (!this.disposed) void this.refresh(false)
    })
  }

  start(): void {
    if (this.disposed) return
    this.bindListener()
    if (this.currentApi()) {
      void this.refresh(true)
    }
  }

  dispose(): void {
    this.disposed = true
    this.readSeq++
    this.offChanged?.()
    this.offChanged = null
    this.listeners.clear()
  }

  async refresh(clearFeedback = false): Promise<void> {
    const api = this.currentApi()
    if (!api || this.disposed) return
    const seq = ++this.readSeq
    this.update({
      loading: true,
      ...(clearFeedback ? {feedback: null} : {}),
    })
    try {
      const next = await api.toolsState({})
      if (this.disposed || seq !== this.readSeq) return
      const effectiveError: OpenToolsErrorKind | null = next.listenError
        ? 'listen_error'
        : next.grants.length > 0 && !next.listening
          ? 'listen_error'
          : null
      this.lastErrorKind = effectiveError
      const knownIds = new Set(next.grants.map(g => g.id))
      const lastCreated =
        this.snapshot.lastCreated && knownIds.has(this.snapshot.lastCreated.id)
          ? this.snapshot.lastCreated
          : null
      this.update({
        loading: false,
        state: next,
        dcalPath: next.dcalPath ?? this.realApi?.dcalPath ?? null,
        lastCreated,
        ...(effectiveError === 'listen_error' && !this.snapshot.feedback
          ? {
              feedback: {
                kind: 'warn',
                message: next.listenError
                  ? `本机监听异常（${classifyOpenToolsError(next.listenError).message}）`
                  : '已存在有效授权，但本机共享监听尚未就绪；请重启或检查本机端口状态。',
              },
            }
          : {}),
      })
    } catch (err) {
      if (this.disposed || seq !== this.readSeq) return
      const info = classifyOpenToolsError(err)
      this.lastErrorKind = info.kind
      this.update({
        loading: false,
        feedback: {kind: info.kind === 'unknown' ? 'warn' : 'error', message: info.message},
      })
    }
  }

  async setAgentEnabled(enabled: boolean): Promise<boolean> {
    const api = this.currentApi()
    if (!api || this.snapshot.busy || this.disposed) return false
    this.lastErrorKind = null
    this.update({busy: true, feedback: null})
    try {
      const res = await api.toolsAgent({enabled})
      if (this.disposed) return false
      if (!res?.ok) {
        this.lastErrorKind = 'error'
        this.update({
          busy: false,
          feedback: {kind: 'error', message: '内置 Agent 开关未能应用，请重新读取当前状态。'},
        })
        return false
      }
      await this.refresh(false)
      if (!this.disposed) {
        this.update({
          busy: false,
          feedback: {
            kind: 'ok',
            message: enabled
              ? '已启用内置 Agent 对话与模型推理。'
              : '已关闭内置 Agent 推理；QQ 确定性查询、提醒及已授权 CLI/MCP 工具继续运行。',
          },
        })
      }
      return true
    } catch (err) {
      if (this.disposed) return false
      const info = classifyOpenToolsError(err)
      this.lastErrorKind = info.kind
      this.update({
        busy: false,
        feedback: {kind: info.kind === 'unknown' ? 'warn' : 'error', message: info.message},
      })
      return false
    }
  }

  async createGrant(draft: OpenToolGrantRequest): Promise<OpenToolGrant | null> {
    const api = this.currentApi()
    if (!api || this.snapshot.busy || this.disposed) return null
    const existingCount = this.snapshot.state?.grants.length ?? 0
    const check = validateGrantDraft(draft, existingCount)
    if (!check.ok) {
      this.update({feedback: {kind: 'error', message: check.message}})
      return null
    }
    this.lastErrorKind = null
    this.update({busy: true, feedback: null})
    try {
      const res = await api.toolsGrant(check.normalized)
      if (this.disposed) return null
      const created: OpenToolGrant = {
        id: res.id,
        kind: check.normalized.kind,
        label: check.normalized.label,
        scopes: [...check.normalized.scopes],
      }
      await this.refresh(false)
      if (!this.disposed) {
        this.update({
          busy: false,
          lastCreated: created,
          feedback: {
            kind: 'ok',
            message: `已创建 ${created.kind.toUpperCase()} 授权「${created.label}」，请按下方说明配置客户端。`,
          },
        })
      }
      return created
    } catch (err) {
      if (this.disposed) return null
      const info = classifyOpenToolsError(err)
      this.lastErrorKind = info.kind
      this.update({
        busy: false,
        feedback: {kind: info.kind === 'unknown' ? 'warn' : 'error', message: info.message},
      })
      return null
    }
  }

  async revokeGrant(id: string): Promise<boolean> {
    const api = this.currentApi()
    if (!api || this.snapshot.busy || this.disposed) return false
    this.lastErrorKind = null
    this.update({busy: true, feedback: null})
    try {
      const res = await api.toolsRevoke({id})
      if (this.disposed) return false
      const cleanupRequired =
        typeof res === 'object' &&
        res !== null &&
        'cleanupRequired' in res &&
        res.cleanupRequired === true
      await this.refresh(false)
      if (!this.disposed) {
        this.update({
          busy: false,
          lastCreated: this.snapshot.lastCreated?.id === id ? null : this.snapshot.lastCreated,
          feedback: cleanupRequired
            ? {
                kind: 'warn',
                message:
                  '授权权限已在内存与台账中立即失效；但旧 DPAPI 凭据文件清理失败（cleanupRequired），建议退出日历后清理孤立凭据文件。',
              }
            : {
                kind: 'ok',
                message: '已撤销该授权，所有未决操作已失效（已提交的事务不会回滚）。',
              },
        })
      }
      return true
    } catch (err) {
      if (this.disposed) return false
      const info = classifyOpenToolsError(err)
      this.lastErrorKind = info.kind
      this.update({
        busy: false,
        feedback: {kind: info.kind === 'unknown' ? 'warn' : 'error', message: info.message},
      })
      return false
    }
  }

  clearFeedback(): void {
    this.update({feedback: null})
  }
}
