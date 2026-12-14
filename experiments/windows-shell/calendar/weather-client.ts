import type {WeatherAPI, WeatherCity, WeatherCondition, WeatherState} from './weather-api'

export const WEATHER_MAX_QUERY_CODEPOINTS = 64
export const WEATHER_INITIAL_REFRESH_DELAY_MS = 3000
export const WEATHER_SEARCH_COOLDOWN_MS = 2000
export const WEATHER_MIN_RETRY_GUARD_MS = 15000
export const WEATHER_MAX_TIMER_MS = 2147483647

export const WEATHER_CONDITION_LABELS: Record<WeatherCondition, string> = {
  clear: '晴',
  mostly_clear: '大部晴朗',
  partly_cloudy: '多云',
  overcast: '阴',
  fog: '雾',
  drizzle: '毛毛雨',
  freezing_rain: '冻雨',
  rain: '雨',
  snow: '雪',
  showers: '阵雨',
  thunderstorm: '雷暴',
}

const KNOWN_WEATHER_ERRORS = [
  'weather_invalid_choice',
  'weather_stale',
  'weather_busy',
  'weather_search_failed',
  'execution_uncertain',
  'backend_offline',
  'backend_exited',
  'unauthorized_frame',
  'invalid_params',
] as const

export type WeatherErrorCode = (typeof KNOWN_WEATHER_ERRORS)[number] | 'unknown'

export interface WeatherTimerHost {
  setTimer: (fn: () => void, ms: number) => unknown
  clearTimer: (handle: unknown) => void
}

export interface WeatherControllerOptions {
  api?: WeatherAPI
  timers?: WeatherTimerHost
  clock?: () => number
  initialDelayMs?: number
}

const DEFAULT_TIMERS: WeatherTimerHost = {
  setTimer: (fn, ms) => setTimeout(fn, ms),
  clearTimer: handle => clearTimeout(handle as ReturnType<typeof setTimeout>),
}

export type WeatherQueryValidation =
  | {ok: true; query: string; codePoints: number}
  | {ok: false; reason: 'empty' | 'too_long' | 'invalid_char'; message: string; codePoints: number}

export function countWeatherCodePoints(text: string): number {
  return [...text].length
}

export function hasInvalidWeatherChar(text: string): boolean {
  if (/[\u0000-\u001F\u007F-\u009F]/.test(text)) return true
  return /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/.test(text)
}

export function validateWeatherQuery(raw: string): WeatherQueryValidation {
  const trimmed = raw.trim()
  const codePoints = countWeatherCodePoints(trimmed)
  if (!trimmed) {
    return {ok: false, reason: 'empty', message: '请输入城市或地区名称', codePoints: 0}
  }
  if (hasInvalidWeatherChar(trimmed)) {
    return {ok: false, reason: 'invalid_char', message: '城市名称不能包含换行或控制字符', codePoints}
  }
  if (codePoints > WEATHER_MAX_QUERY_CODEPOINTS) {
    return {
      ok: false,
      reason: 'too_long',
      message: `城市关键词不能超过 ${WEATHER_MAX_QUERY_CODEPOINTS} 个字符（当前 ${codePoints}）`,
      codePoints,
    }
  }
  return {ok: true, query: trimmed, codePoints}
}

export function parseWeatherErrorCode(err: unknown): WeatherErrorCode {
  const raw = err instanceof Error ? err.message : typeof err === 'string' ? err : ''
  const stripped = raw
    .replace(/^Error invoking remote method '[^']+':\s*/i, '')
    .replace(/^Error:\s*/i, '')
    .trim()
  for (const code of KNOWN_WEATHER_ERRORS) {
    if (new RegExp(`\\b${code}\\b`).test(stripped)) return code
  }
  return 'unknown'
}

export function describeWeatherError(code: WeatherErrorCode): string {
  switch (code) {
    case 'weather_busy':
      return '搜索过于频繁或上一次请求尚未完成，请稍候再试。'
    case 'weather_search_failed':
      return '城市搜索失败（网络不可达或服务暂时不可用），请稍后重试。'
    case 'weather_invalid_choice':
      return '所选城市候选已失效，已重新读取当前状态，请重新搜索并确认。'
    case 'weather_stale':
      return '天气配置状态已更新（或档案已切换），已重新读取，请确认后再保存。'
    case 'execution_uncertain':
    case 'backend_offline':
    case 'backend_exited':
      return '保存或连接状态尚不确定（已停止自动重试），请先点击「刷新状态」核对当前天气开关。'
    case 'unauthorized_frame':
      return '当前窗口无权修改天气设置，请在独立设置中心操作。'
    case 'invalid_params':
      return '请求参数无效，请检查输入关键词后重试。'
    default:
      return '天气操作未能完成，请稍后重试。'
  }
}

export function formatWeatherCondition(condition: WeatherCondition, isDay = true): string {
  if (!isDay && condition === 'clear') return '晴夜'
  if (!isDay && condition === 'mostly_clear') return '大部晴夜'
  return WEATHER_CONDITION_LABELS[condition] ?? '天气'
}

export function formatWeatherObservedAt(observedAtSeconds: number, nowMs = Date.now()): string {
  if (!Number.isFinite(observedAtSeconds) || observedAtSeconds <= 0) return ''
  const dt = new Date(observedAtSeconds * 1000)
  if (Number.isNaN(dt.getTime())) return ''
  const now = new Date(nowMs)
  const hh = String(dt.getHours()).padStart(2, '0')
  const mm = String(dt.getMinutes()).padStart(2, '0')
  const sameDay =
    dt.getFullYear() === now.getFullYear() &&
    dt.getMonth() === now.getMonth() &&
    dt.getDate() === now.getDate()
  if (sameDay) return `${hh}:${mm}`
  return `${dt.getMonth() + 1}月${dt.getDate()}日 ${hh}:${mm}`
}

export function buildWeatherTooltip(state: Extract<WeatherState, {visible: true; status: 'ready'}>, nowMs = Date.now()): string {
  const cond = formatWeatherCondition(state.condition, state.isDay)
  const observed = formatWeatherObservedAt(state.observedAt, nowMs)
  const parts = [
    state.city || '当前城市',
    `${cond} ${state.temperature}°C`,
    observed ? `观测 ${observed}` : '',
    '数据来源 Open-Meteo (CC BY 4.0)',
  ].filter(Boolean)
  return parts.join(' · ')
}

export function formatWeatherCandidateLabel(city: WeatherCity): string {
  return [city.name, city.region, city.country].filter(Boolean).join(' · ')
}

function clampTimerDelay(ms: number): number {
  if (!Number.isFinite(ms)) return WEATHER_MIN_RETRY_GUARD_MS
  return Math.min(WEATHER_MAX_TIMER_MS, Math.max(100, Math.round(ms)))
}

export interface WeatherDisplaySnapshot {
  available: boolean
  loaded: boolean
  state: WeatherState | null
}

/**
 * Coordinates visible-only weather state reads, event subscriptions, initial
 * post-render refresh delay (~3s), and low-frequency retryAfter wakeups for
 * Compact and Global header capsules without blocking calendar interactions.
 */
export class WeatherDisplayController {
  private api: WeatherAPI | undefined
  private readonly timers: WeatherTimerHost
  private readonly clock: () => number
  private readonly initialDelayMs: number
  private readonly listeners = new Set<() => void>()

  private state: WeatherDisplaySnapshot
  private offChanged: (() => void) | null = null
  private timerHandle: unknown = null
  private disposed = false
  private started = false
  private visible = true
  private readSeq = 0
  private initialDelayCompleted = false
  private refreshedVersions = new Set<string>()
  private nextCheckAt: number | null = null

  constructor(options: WeatherControllerOptions = {}) {
    this.api = options.api ?? (typeof window !== 'undefined' ? window.calendarWeather : undefined)
    this.timers = options.timers ?? DEFAULT_TIMERS
    this.clock = options.clock ?? (() => Date.now())
    this.initialDelayMs = options.initialDelayMs ?? WEATHER_INITIAL_REFRESH_DELAY_MS
    this.state = {
      available: Boolean(this.api),
      loaded: false,
      state: null,
    }
  }

  getSnapshot(): WeatherDisplaySnapshot {
    return this.state
  }

  subscribe(listener: () => void): () => void {
    this.listeners.add(listener)
    return () => {
      this.listeners.delete(listener)
    }
  }

  private emit(): void {
    this.listeners.forEach(fn => fn())
  }

  private clearTimer(): void {
    if (this.timerHandle !== null) {
      this.timers.clearTimer(this.timerHandle)
      this.timerHandle = null
    }
  }

  start(initiallyVisible = true): void {
    if (this.disposed || this.started) return
    if (!this.api && typeof window !== 'undefined' && window.calendarWeather) {
      this.api = window.calendarWeather
      this.state = {...this.state, available: true}
    }
    this.started = true
    this.visible = initiallyVisible
    if (!this.api) return
    // Subscribe BEFORE initial read so background transitions are never missed.
    this.offChanged = this.api.onChanged(() => {
      void this.handleChanged()
    })
    if (this.visible) {
      void this.readState('mount')
    }
  }

  dispose(): void {
    if (this.disposed) return
    this.disposed = true
    this.clearTimer()
    this.offChanged?.()
    this.offChanged = null
    this.listeners.clear()
  }

  setVisible(nextVisible: boolean): void {
    if (this.disposed || !this.started) return
    if (nextVisible === this.visible) return
    this.visible = nextVisible
    if (!nextVisible) {
      // Never poll or trigger background weather refreshes while main view is hidden.
      this.clearTimer()
      return
    }
    if (this.api) {
      void this.readState('show')
    }
  }

  handleWakeFocus(): void {
    if (this.disposed || !this.started || !this.visible || !this.api) return
    if (!this.state.loaded || (this.nextCheckAt !== null && this.clock() >= this.nextCheckAt)) {
      void this.readState('wake')
    }
  }

  handleOnline(): void {
    if (this.disposed || !this.started || !this.visible || !this.api) return
    void this.readState('online')
  }

  private async handleChanged(): Promise<void> {
    if (this.disposed || !this.started || !this.api) return
    if (!this.visible) {
      // Keep snapshot fresh only when re-shown; clear timers cleanly while hidden.
      this.clearTimer()
      return
    }
    await this.readState('event')
  }

  private applyIncomingState(next: WeatherState, source: 'mount' | 'show' | 'wake' | 'online' | 'event' | 'timer' | 'refresh'): void {
    const prev = this.state.state
    if (prev && prev.version !== next.version) {
      this.refreshedVersions.clear()
      // Switching cities / rotating version counts as an explicit update; no 3s startup wait needed if visible.
      if (this.state.loaded) this.initialDelayCompleted = true
    }
    this.clearTimer()
    this.state = {
      available: true,
      loaded: true,
      state: next,
    }
    this.emit()

    if (!this.visible || this.disposed) return

    if (next.status === 'disabled') {
      this.nextCheckAt = null
      this.initialDelayCompleted = true
      return
    }

    if (next.status === 'loading') {
      this.nextCheckAt = null
      this.initialDelayCompleted = true
      return
    }

    if (next.status === 'ready' || next.status === 'offline') {
      this.initialDelayCompleted = true
      const delayMs = clampTimerDelay(Math.max(1, Math.ceil(next.retryAfter || 1)) * 1000)
      this.nextCheckAt = this.clock() + delayMs
      this.timerHandle = this.timers.setTimer(() => {
        this.timerHandle = null
        if (!this.disposed && this.visible) {
          void this.readState('timer')
        }
      }, delayMs)
      return
    }

    // next.status === 'due'
    this.nextCheckAt = null
    if (!this.initialDelayCompleted && (source === 'mount' || source === 'show')) {
      const delayMs = clampTimerDelay(this.initialDelayMs)
      this.nextCheckAt = this.clock() + delayMs
      this.timerHandle = this.timers.setTimer(() => {
        this.timerHandle = null
        this.initialDelayCompleted = true
        if (!this.disposed && this.visible) {
          void this.recheckThenRefreshDue()
        }
      }, delayMs)
      return
    }

    this.initialDelayCompleted = true
    if (this.refreshedVersions.has(next.version)) {
      // Prevent tight zero-delay refresh loops if backend still reports 'due' for the same version.
      const guardMs = WEATHER_MIN_RETRY_GUARD_MS
      this.nextCheckAt = this.clock() + guardMs
      this.timerHandle = this.timers.setTimer(() => {
        this.timerHandle = null
        if (!this.disposed && this.visible) {
          void this.readState('timer')
        }
      }, guardMs)
      return
    }
    void this.refreshVersion(next.version)
  }

  private async readState(source: 'mount' | 'show' | 'wake' | 'online' | 'event' | 'timer'): Promise<void> {
    if (this.disposed || !this.api) return
    const seq = ++this.readSeq
    try {
      const next = await this.api.weatherState()
      if (this.disposed || seq !== this.readSeq) return
      this.applyIncomingState(next, source)
    } catch {
      // Silent hide on backend errors; never surface error popups or calendar faults.
      if (this.disposed || seq !== this.readSeq) return
      this.clearTimer()
    }
  }

  private async recheckThenRefreshDue(): Promise<void> {
    if (this.disposed || !this.visible || !this.api) return
    const seq = ++this.readSeq
    try {
      const current = await this.api.weatherState()
      if (this.disposed || seq !== this.readSeq || !this.visible) return
      if (current.status !== 'due') {
        this.applyIncomingState(current, 'timer')
        return
      }
      await this.refreshVersion(current.version)
    } catch {
      if (!this.disposed && seq === this.readSeq) {
        this.clearTimer()
      }
    }
  }

  private async refreshVersion(version: string): Promise<void> {
    if (this.disposed || !this.visible || !this.api) return
    if (this.refreshedVersions.has(version)) return
    this.refreshedVersions.add(version)
    const seq = ++this.readSeq
    try {
      const next = await this.api.weatherRefresh({version})
      if (this.disposed || seq !== this.readSeq) return
      this.applyIncomingState(next, 'refresh')
    } catch (err) {
      if (this.disposed || seq !== this.readSeq) return
      const code = parseWeatherErrorCode(err)
      if (code === 'weather_stale') {
        void this.readState('event')
      }
    }
  }
}

export interface WeatherSettingsFeedback {
  kind: 'info' | 'ok' | 'error' | 'uncertain'
  code?: WeatherErrorCode
  message: string
}

export interface WeatherSettingsSnapshot {
  available: boolean
  canConfigure: boolean
  loaded: boolean
  loading: boolean
  state: WeatherState | null
  configuring: boolean
  query: string
  searching: boolean
  hasSearched: boolean
  saving: boolean
  candidates: readonly WeatherCity[]
  selectedChoice: string
  cooldownRemainingSec: number
  uncertain: boolean
  feedback: WeatherSettingsFeedback | null
}

/**
 * Manages weather configuration exclusively inside the standalone Settings
 * window via window.calendarWeather: privacy-gated opt-in search, candidate
 * disambiguation, stale-version recovery, 2s cooldown, and zero-lat/lon saves.
 */
export class WeatherSettingsController {
  private api: WeatherAPI | undefined
  private readonly timers: WeatherTimerHost
  private readonly clock: () => number
  private readonly listeners = new Set<() => void>()

  private state: WeatherSettingsSnapshot
  private offChanged: (() => void) | null = null
  private cooldownTimer: unknown = null
  private cooldownUntil = 0
  private readSeq = 0
  private searchSeq = 0
  private disposed = false

  constructor(options: WeatherControllerOptions = {}) {
    this.api = options.api ?? (typeof window !== 'undefined' ? window.calendarWeather : undefined)
    this.timers = options.timers ?? DEFAULT_TIMERS
    this.clock = options.clock ?? (() => Date.now())
    this.state = {
      available: Boolean(this.api),
      canConfigure: Boolean(this.api?.weatherSearch && this.api?.saveWeather),
      loaded: false,
      loading: false,
      state: null,
      configuring: false,
      query: '',
      searching: false,
      hasSearched: false,
      saving: false,
      candidates: [],
      selectedChoice: '',
      cooldownRemainingSec: 0,
      uncertain: false,
      feedback: null,
    }
  }

  getSnapshot(): WeatherSettingsSnapshot {
    return this.state
  }

  subscribe(listener: () => void): () => void {
    this.listeners.add(listener)
    return () => {
      this.listeners.delete(listener)
    }
  }

  private emit(): void {
    this.listeners.forEach(fn => fn())
  }

  private clearCooldownTimer(): void {
    if (this.cooldownTimer !== null) {
      this.timers.clearTimer(this.cooldownTimer)
      this.cooldownTimer = null
    }
  }

  private syncCooldown(): void {
    this.clearCooldownTimer()
    const remainingMs = Math.max(0, this.cooldownUntil - this.clock())
    const remainingSec = Math.ceil(remainingMs / 1000)
    if (remainingSec <= 0) {
      if (this.state.cooldownRemainingSec !== 0) {
        this.state = {...this.state, cooldownRemainingSec: 0}
        this.emit()
      }
      return
    }
    this.state = {...this.state, cooldownRemainingSec: remainingSec}
    this.emit()
    const nextTickMs = Math.max(100, remainingMs % 1000 || 1000)
    this.cooldownTimer = this.timers.setTimer(() => {
      this.cooldownTimer = null
      if (!this.disposed) this.syncCooldown()
    }, nextTickMs)
  }

  start(): void {
    if (this.disposed) return
    if (!this.api && typeof window !== 'undefined' && window.calendarWeather) {
      this.api = window.calendarWeather
      this.state = {
        ...this.state,
        available: true,
        canConfigure: Boolean(this.api.weatherSearch && this.api.saveWeather),
      }
    }
    if (!this.api) return
    if (!this.offChanged) {
      this.offChanged = this.api.onChanged(() => {
        void this.reload({silent: true})
      })
    }
    void this.reload()
  }

  dispose(): void {
    if (this.disposed) return
    this.disposed = true
    this.clearCooldownTimer()
    this.offChanged?.()
    this.offChanged = null
    this.listeners.clear()
  }

  async reload(opts: {silent?: boolean} = {}): Promise<boolean> {
    if (this.disposed || !this.api) return false
    const seq = ++this.readSeq
    if (!opts.silent) {
      this.state = {...this.state, loading: true}
      this.emit()
    }
    try {
      const next = await this.api.weatherState()
      if (this.disposed || seq !== this.readSeq) return false
      const versionChanged = Boolean(this.state.state && this.state.state.version !== next.version)
      this.searchSeq += versionChanged ? 1 : 0
      this.state = {
        ...this.state,
        loaded: true,
        loading: false,
        state: next,
        uncertain: opts.silent ? this.state.uncertain : false,
        candidates: versionChanged ? [] : this.state.candidates,
        selectedChoice: versionChanged ? '' : this.state.selectedChoice,
        hasSearched: versionChanged ? false : this.state.hasSearched,
        feedback: versionChanged && this.state.configuring && this.state.candidates.length > 0
          ? {kind: 'info', code: 'weather_stale', message: '天气状态已更新，请重新搜索并确认城市。'}
          : opts.silent
            ? this.state.feedback
            : null,
      }
      this.emit()
      return true
    } catch (err) {
      if (this.disposed || seq !== this.readSeq) return false
      const code = parseWeatherErrorCode(err)
      this.state = {
        ...this.state,
        loading: false,
        feedback: opts.silent ? this.state.feedback : {kind: 'error', code, message: describeWeatherError(code)},
      }
      this.emit()
      return false
    }
  }

  beginConfigure(): void {
    if (!this.state.canConfigure) return
    this.state = {
      ...this.state,
      configuring: true,
      candidates: [],
      selectedChoice: '',
      hasSearched: false,
      uncertain: false,
      feedback: null,
    }
    this.emit()
  }

  cancelConfigure(): void {
    this.searchSeq++
    this.state = {
      ...this.state,
      configuring: false,
      searching: false,
      candidates: [],
      selectedChoice: '',
      hasSearched: false,
      feedback: null,
    }
    this.emit()
  }

  setQuery(query: string): void {
    this.state = {
      ...this.state,
      query,
      feedback: this.state.feedback?.kind === 'error' ? null : this.state.feedback,
    }
    this.emit()
  }

  selectCandidate(choice: string): void {
    const exists = this.state.candidates.some(c => c.choice === choice)
    if (!exists) return
    this.state = {
      ...this.state,
      selectedChoice: choice,
      feedback: this.state.feedback?.kind === 'error' ? null : this.state.feedback,
    }
    this.emit()
  }

  async search(rawQuery = this.state.query): Promise<boolean> {
    if (this.disposed || !this.api?.weatherSearch || !this.state.canConfigure) return false
    if (this.state.searching || this.state.saving || this.state.uncertain) return false

    const validation = validateWeatherQuery(rawQuery)
    if (!validation.ok) {
      this.state = {
        ...this.state,
        feedback: {kind: 'error', message: validation.message},
      }
      this.emit()
      return false
    }

    const now = this.clock()
    if (now < this.cooldownUntil) {
      this.syncCooldown()
      this.state = {
        ...this.state,
        feedback: {kind: 'error', code: 'weather_busy', message: describeWeatherError('weather_busy')},
      }
      this.emit()
      return false
    }

    let currentState = this.state.state
    if (!currentState) {
      await this.reload()
      currentState = this.state.state
    }
    if (!currentState) return false

    const sSeq = ++this.searchSeq
    this.cooldownUntil = now + WEATHER_SEARCH_COOLDOWN_MS
    this.syncCooldown()
    // Starting a new search immediately invalidates previous candidate tokens.
    this.state = {
      ...this.state,
      searching: true,
      hasSearched: false,
      candidates: [],
      selectedChoice: '',
      feedback: null,
    }
    this.emit()

    try {
      const results = await this.api.weatherSearch({version: currentState.version, query: validation.query})
      if (this.disposed || sSeq !== this.searchSeq) return false
      this.state = {
        ...this.state,
        searching: false,
        hasSearched: true,
        candidates: results,
        selectedChoice: results.length === 1 ? results[0].choice : '',
        feedback: results.length === 0
          ? {kind: 'info', message: '未找到匹配的城市，请尝试更精确的名称、拼音或英文。'}
          : null,
      }
      this.emit()
      return true
    } catch (err) {
      if (this.disposed || sSeq !== this.searchSeq) return false
      const code = parseWeatherErrorCode(err)
      if (code === 'weather_stale') {
        await this.reload({silent: true})
      }
      this.state = {
        ...this.state,
        searching: false,
        candidates: [],
        selectedChoice: '',
        feedback: {kind: 'error', code, message: describeWeatherError(code)},
      }
      this.emit()
      return false
    }
  }

  async confirmSave(): Promise<boolean> {
    if (this.disposed || !this.api?.saveWeather || !this.state.canConfigure) return false
    if (this.state.saving || this.state.searching || this.state.uncertain) return false
    const currentState = this.state.state
    const choice = this.state.selectedChoice
    if (!currentState || !choice || !this.state.candidates.some(c => c.choice === choice)) {
      this.state = {
        ...this.state,
        feedback: {kind: 'error', message: '请先搜索并选择一个城市候选。'},
      }
      this.emit()
      return false
    }

    this.state = {...this.state, saving: true, feedback: null}
    this.emit()
    try {
      const next = await this.api.saveWeather({version: currentState.version, choice})
      if (this.disposed) return false
      this.searchSeq++
      this.state = {
        ...this.state,
        loaded: true,
        saving: false,
        configuring: false,
        candidates: [],
        selectedChoice: '',
        hasSearched: false,
        uncertain: false,
        state: next,
        feedback: {kind: 'ok', message: `已开启城市天气：${next.city || '已保存'}，正在同步最新实况。`},
      }
      this.emit()
      if (next.enabled && next.status === 'due') {
        void this.api.weatherRefresh({version: next.version}).then(refreshed => {
          if (this.disposed) return
          if (this.state.state?.version === refreshed.version) {
            this.state = {...this.state, state: refreshed}
            this.emit()
          }
        }).catch(() => {})
      }
      return true
    } catch (err) {
      if (this.disposed) return false
      const code = parseWeatherErrorCode(err)
      if (code === 'execution_uncertain' || code === 'backend_offline' || code === 'backend_exited') {
        this.state = {
          ...this.state,
          saving: false,
          candidates: [],
          selectedChoice: '',
          uncertain: true,
          feedback: {kind: 'uncertain', code, message: describeWeatherError(code)},
        }
        this.emit()
        return false
      }
      if (code === 'weather_stale' || code === 'weather_invalid_choice') {
        await this.reload({silent: true})
      }
      this.state = {
        ...this.state,
        saving: false,
        candidates: [],
        selectedChoice: '',
        hasSearched: false,
        feedback: {kind: 'error', code, message: describeWeatherError(code)},
      }
      this.emit()
      return false
    }
  }

  async disable(): Promise<boolean> {
    if (this.disposed || !this.api?.saveWeather || !this.state.canConfigure) return false
    if (this.state.saving || this.state.searching || this.state.uncertain) return false
    let currentState = this.state.state
    if (!currentState) {
      await this.reload()
      currentState = this.state.state
    }
    if (!currentState) return false

    this.state = {...this.state, saving: true, feedback: null}
    this.emit()
    try {
      const next = await this.api.saveWeather({version: currentState.version, choice: ''})
      if (this.disposed) return false
      this.searchSeq++
      this.state = {
        ...this.state,
        loaded: true,
        saving: false,
        configuring: false,
        candidates: [],
        selectedChoice: '',
        hasSearched: false,
        uncertain: false,
        state: next,
        feedback: {kind: 'ok', message: '已关闭天气胶囊，停止获取天气数据。'},
      }
      this.emit()
      return true
    } catch (err) {
      if (this.disposed) return false
      const code = parseWeatherErrorCode(err)
      if (code === 'execution_uncertain' || code === 'backend_offline' || code === 'backend_exited') {
        this.state = {
          ...this.state,
          saving: false,
          candidates: [],
          selectedChoice: '',
          uncertain: true,
          feedback: {kind: 'uncertain', code, message: describeWeatherError(code)},
        }
        this.emit()
        return false
      }
      if (code === 'weather_stale') {
        await this.reload({silent: true})
      }
      this.state = {
        ...this.state,
        saving: false,
        feedback: {kind: 'error', code, message: describeWeatherError(code)},
      }
      this.emit()
      return false
    }
  }
}
