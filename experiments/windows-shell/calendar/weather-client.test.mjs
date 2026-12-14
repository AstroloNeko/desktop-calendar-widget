import test from 'node:test'
import assert from 'node:assert/strict'
import {createElement} from 'react'
import {renderToStaticMarkup} from 'react-dom/server'
import {createServer} from 'vite'
import {
  WEATHER_CONDITION_LABELS,
  WEATHER_MAX_QUERY_CODEPOINTS,
  WeatherDisplayController,
  WeatherSettingsController,
  countWeatherCodePoints,
  describeWeatherError,
  parseWeatherErrorCode,
  validateWeatherQuery,
} from './weather-client.ts'

function makeFakeTimers() {
  let nextId = 1
  const queue = new Map()
  let now = 1_700_000_000_000
  return {
    clock: () => now,
    timers: {
      setTimer: (fn, ms) => {
        const id = nextId++
        queue.set(id, {fn, at: now + ms})
        return id
      },
      clearTimer: handle => {
        queue.delete(handle)
      },
    },
    pendingDelays: () => [...queue.values()].map(x => x.at - now),
    pendingCount: () => queue.size,
    async advanceBy(ms) {
      const target = now + ms
      while (true) {
        const due = [...queue.entries()]
          .filter(([, entry]) => entry.at <= target)
          .sort((a, b) => a[1].at - b[1].at)
        if (due.length === 0) break
        const [id, entry] = due[0]
        queue.delete(id)
        now = entry.at
        entry.fn()
        await Promise.resolve()
        await Promise.resolve()
        await Promise.resolve()
      }
      now = target
    },
  }
}

function deferred() {
  let resolve
  let reject
  const promise = new Promise((res, rej) => {
    resolve = res
    reject = rej
  })
  return {promise, resolve, reject}
}

const VER_1 = '1'.repeat(32)
const VER_2 = '2'.repeat(32)
const CHOICE_SH = 'a'.repeat(32)
const CHOICE_BJ = 'b'.repeat(32)

test('weather query validation enforces 1-64 printable codepoints and error redaction', () => {
  assert.equal(validateWeatherQuery('   ').ok, false)
  assert.equal(validateWeatherQuery('上海\n浦东').ok, false)
  assert.equal(validateWeatherQuery('北京\0').ok, false)
  assert.equal(validateWeatherQuery('上海\uD800').ok, false)

  const exact64 = '晴'.repeat(WEATHER_MAX_QUERY_CODEPOINTS)
  assert.equal(countWeatherCodePoints(exact64), 64)
  assert.equal(validateWeatherQuery(`  ${exact64}  `).ok, true)

  const over65 = '晴'.repeat(65)
  assert.equal(validateWeatherQuery(over65).ok, false)

  assert.equal(
    parseWeatherErrorCode(new Error("Error invoking remote method 'bridge-weatherSearch': Error: weather_busy")),
    'weather_busy',
  )
  assert.equal(parseWeatherErrorCode(new Error('Error: weather_search_failed')), 'weather_search_failed')
  assert.equal(parseWeatherErrorCode(new Error('Error: weather_invalid_choice')), 'weather_invalid_choice')
  assert.equal(parseWeatherErrorCode(new Error('Error: weather_stale')), 'weather_stale')
  assert.equal(parseWeatherErrorCode(new Error('Error: execution_uncertain')), 'execution_uncertain')
  assert.equal(parseWeatherErrorCode(new Error('https://api.open-meteo.com/v1/forecast?lat=31.23')), 'unknown')
  assert.doesNotMatch(describeWeatherError('unknown'), /https|lat=31\.23/)
})

test('disabled weather does zero refresh/timer work and zero-API instance stays silent', async () => {
  const fake = makeFakeTimers()
  const noApi = new WeatherDisplayController({timers: fake.timers, clock: fake.clock})
  noApi.start()
  assert.equal(noApi.getSnapshot().available, false)
  assert.equal(fake.pendingCount(), 0)
  noApi.dispose()

  let refreshes = 0
  let listeners = 0
  const api = {
    weatherState: async () => ({version: VER_1, enabled: false, visible: false, status: 'disabled', city: '', retryAfter: 0}),
    weatherRefresh: async () => {
      refreshes++
      throw new Error('must not refresh when disabled')
    },
    onChanged: () => {
      listeners++
      return () => {
        listeners--
      }
    },
  }
  const ctrl = new WeatherDisplayController({api, timers: fake.timers, clock: fake.clock})
  ctrl.start(true)
  await fake.advanceBy(10000)
  assert.equal(ctrl.getSnapshot().loaded, true)
  assert.equal(ctrl.getSnapshot().state?.status, 'disabled')
  assert.equal(refreshes, 0)
  assert.equal(fake.pendingCount(), 0)
  assert.equal(listeners, 1)
  ctrl.dispose()
  assert.equal(listeners, 0)
})

test('3s startup refresh, subscribe-before-read, late loading guard, retryAfter schedule, offline hide, hide/dispose cleanup', async () => {
  const fake = makeFakeTimers()
  let emitChange = () => {}
  let listenerCount = 0
  const events = []
  let current = {version: VER_1, enabled: true, visible: false, status: 'due', city: '上海', retryAfter: 0}
  let refreshCount = 0
  const firstRead = deferred()
  let readNum = 0

  const api = {
    weatherState: async () => {
      readNum++
      events.push('weatherState#' + readNum)
      if (readNum === 1) return firstRead.promise
      return current
    },
    weatherRefresh: async p => {
      refreshCount++
      events.push('weatherRefresh#' + p.version)
      current = {version: p.version, enabled: true, visible: false, status: 'loading', city: '上海', retryAfter: 0}
      return current
    },
    onChanged: cb => {
      events.push('onChanged:subscribe')
      listenerCount++
      emitChange = cb
      return () => {
        listenerCount--
      }
    },
  }

  const ctrl = new WeatherDisplayController({api, timers: fake.timers, clock: fake.clock, initialDelayMs: 3000})
  ctrl.start(true)
  assert.equal(events[0], 'onChanged:subscribe', 'Must subscribe before first read')

  firstRead.resolve({version: VER_1, enabled: true, visible: false, status: 'due', city: '上海', retryAfter: 0})
  for (let i = 0; i < 6; i++) await Promise.resolve()

  // Must wait ~3s before calling weatherRefresh
  assert.deepEqual(fake.pendingDelays(), [3000])
  await fake.advanceBy(2999)
  assert.equal(refreshCount, 0)

  await fake.advanceBy(1)
  for (let i = 0; i < 6; i++) await Promise.resolve()
  assert.equal(refreshCount, 1)
  assert.equal(ctrl.getSnapshot().state?.status, 'loading')
  // Loading waits passively on onChanged (no polling timer)
  assert.equal(fake.pendingCount(), 0)

  // Simulate ready payload arriving via onChanged; schedule single retryAfter check
  current = {
    version: VER_1,
    enabled: true,
    visible: true,
    status: 'ready',
    city: '上海',
    temperature: 14,
    condition: 'clear',
    isDay: true,
    observedAt: Math.floor(fake.clock() / 1000) - 60,
    retryAfter: 1800,
  }
  emitChange()
  for (let i = 0; i < 6; i++) await Promise.resolve()
  assert.equal(ctrl.getSnapshot().state?.status, 'ready')
  assert.deepEqual(fake.pendingDelays(), [1800 * 1000])

  // Window focus while cache is fresh emits ZERO IPC
  const readsBeforeFocus = readNum
  ctrl.handleWakeFocus()
  assert.equal(readNum, readsBeforeFocus)

  // Hiding cancels scheduled timer -> zero refreshes while hidden
  ctrl.setVisible(false)
  assert.equal(fake.pendingCount(), 0)
  await fake.advanceBy(2000 * 1000)
  assert.equal(readNum, readsBeforeFocus)

  // Showing when expired re-reads weatherState first -> if due, refreshes
  current = {version: VER_2, enabled: true, visible: false, status: 'due', city: '北京', retryAfter: 0}
  ctrl.setVisible(true)
  for (let i = 0; i < 8; i++) await Promise.resolve()
  assert.equal(readNum, readsBeforeFocus + 1)
  assert.equal(refreshCount, 2)

  // Test out-of-order protection: slow loading read must NOT overwrite fast ready read
  const slowLoading = deferred()
  api.weatherState = async () => slowLoading.promise
  emitChange() // triggers slow read
  api.weatherState = async () => ({
    version: VER_2,
    enabled: true,
    visible: true,
    status: 'ready',
    city: '北京',
    temperature: -5,
    condition: 'snow',
    isDay: false,
    observedAt: Math.floor(fake.clock() / 1000),
    retryAfter: 1200,
  })
  emitChange() // newer read resolves immediately with ready
  for (let i = 0; i < 6; i++) await Promise.resolve()
  assert.equal(ctrl.getSnapshot().state?.status, 'ready')
  slowLoading.resolve({version: VER_2, enabled: true, visible: false, status: 'loading', city: '北京', retryAfter: 0})
  for (let i = 0; i < 6; i++) await Promise.resolve()
  assert.equal(ctrl.getSnapshot().state?.status, 'ready', 'Late loading response must never overwrite ready')

  // Offline hides silently and schedules single backoff check
  api.weatherState = async () => ({version: VER_2, enabled: true, visible: false, status: 'offline', city: '北京', retryAfter: 300})
  emitChange()
  for (let i = 0; i < 6; i++) await Promise.resolve()
  assert.equal(ctrl.getSnapshot().state?.visible, false)
  assert.deepEqual(fake.pendingDelays(), [300 * 1000])

  // Dispose cleans listener and pending timer
  ctrl.dispose()
  assert.equal(listenerCount, 0)
  assert.equal(fake.pendingCount(), 0)
})

test('settings controller handles opt-in, 2s cooldown, candidate invalidation, save/disable, stale & uncertain errors', async () => {
  const fake = makeFakeTimers()
  let version = VER_1
  let city = ''
  let searchMode = 'ok'
  let saveMode = 'ok'
  const searchCalls = []
  const saveCalls = []
  let listeners = 0
  let emitChange = () => {}

  const api = {
    weatherState: async () => ({
      version,
      enabled: Boolean(city),
      visible: false,
      status: city ? 'due' : 'disabled',
      city,
      retryAfter: 0,
    }),
    weatherRefresh: async p => ({
      version: p.version,
      enabled: Boolean(city),
      visible: false,
      status: city ? 'loading' : 'disabled',
      city,
      retryAfter: 0,
    }),
    onChanged: cb => {
      listeners++
      emitChange = cb
      return () => {
        listeners--
      }
    },
    weatherSearch: async p => {
      searchCalls.push(p)
      if (searchMode === 'busy') throw new Error('Error: weather_busy')
      if (searchMode === 'fail') throw new Error('Error: weather_search_failed')
      if (p.query === '上海') {
        return [
          {choice: CHOICE_SH, name: '上海', region: '上海市', country: 'CN'},
          {choice: CHOICE_BJ, name: '上海站示例', region: '上海市', country: 'CN'},
        ]
      }
      return []
    },
    saveWeather: async p => {
      saveCalls.push(p)
      if (saveMode === 'invalid_choice') throw new Error('Error: weather_invalid_choice')
      if (saveMode === 'uncertain') throw new Error('Error: execution_uncertain')
      version = VER_2
      city = p.choice ? '上海' : ''
      return {version, enabled: Boolean(city), visible: false, status: city ? 'due' : 'disabled', city, retryAfter: 0}
    },
  }

  const s = new WeatherSettingsController({api, timers: fake.timers, clock: fake.clock})
  s.start()
  await Promise.resolve()
  await Promise.resolve()

  // Toggling on performs zero network calls
  s.beginConfigure()
  assert.equal(s.getSnapshot().configuring, true)
  assert.equal(searchCalls.length, 0)

  // Search respects validation + disambiguation + exact payload keys
  assert.equal(await s.search('   '), false)
  assert.equal(searchCalls.length, 0)
  assert.equal(await s.search('上海'), true)
  assert.deepEqual(Object.keys(searchCalls[0]).sort(), ['query', 'version'])
  assert.equal(s.getSnapshot().candidates.length, 2)
  assert.equal(s.getSnapshot().selectedChoice, '')

  // Searching within 2s is rejected without calling backend again
  assert.equal(s.getSnapshot().cooldownRemainingSec, 2)
  assert.equal(await s.search('无城市'), false)
  assert.equal(searchCalls.length, 1)
  assert.equal(s.getSnapshot().feedback?.code, 'weather_busy')

  // Selecting invalidated candidate after version jump resets selection
  s.selectCandidate(CHOICE_SH)
  assert.equal(s.getSnapshot().selectedChoice, CHOICE_SH)
  version = '3'.repeat(32)
  emitChange()
  await Promise.resolve()
  await Promise.resolve()
  assert.equal(s.getSnapshot().candidates.length, 0)
  assert.equal(s.getSnapshot().selectedChoice, '')
  assert.equal(s.getSnapshot().feedback?.code, 'weather_stale')

  // Advance cooldown -> search -> invalid_choice recovery -> search -> confirmSave (only choice token, zero coords)
  await fake.advanceBy(2000)
  assert.equal(s.getSnapshot().cooldownRemainingSec, 0)
  assert.equal(await s.search('上海'), true)
  s.selectCandidate(CHOICE_SH)

  saveMode = 'invalid_choice'
  assert.equal(await s.confirmSave(), false)
  assert.equal(s.getSnapshot().feedback?.code, 'weather_invalid_choice')
  assert.equal(s.getSnapshot().candidates.length, 0)

  await fake.advanceBy(2000)
  assert.equal(await s.search('上海'), true)
  s.selectCandidate(CHOICE_SH)
  saveMode = 'ok'
  assert.equal(await s.confirmSave(), true)
  assert.deepEqual(Object.keys(saveCalls.at(-1)).sort(), ['choice', 'version'])
  assert.equal(saveCalls.at(-1).choice, CHOICE_SH)
  assert.equal(s.getSnapshot().configuring, false)
  assert.equal(s.getSnapshot().state?.enabled, true)

  // Execution uncertain halts replay and requires reload
  await fake.advanceBy(2000)
  s.beginConfigure()
  assert.equal(await s.search('上海'), true)
  s.selectCandidate(CHOICE_SH)
  saveMode = 'uncertain'
  assert.equal(await s.confirmSave(), false)
  assert.equal(s.getSnapshot().uncertain, true)
  assert.equal(await s.disable(), false, 'Must refuse further saves while uncertain until reload')

  saveMode = 'ok'
  await s.reload()
  assert.equal(s.getSnapshot().uncertain, false)
  assert.equal(await s.disable(), true)
  assert.equal(saveCalls.at(-1).choice, '')

  s.dispose()
  assert.equal(listeners, 0)
  assert.equal(fake.pendingCount(), 0)
})

test('WeatherCapsule & WeatherSettingsCard SSR render all 11 conditions, extreme temps, privacy & attribution with zero external links', async t => {
  const server = await createServer({
    root: import.meta.dirname,
    server: {middlewareMode: true, hmr: false},
    optimizeDeps: {noDiscovery: true, include: []},
    appType: 'custom',
  })
  t.after(() => server.close())
  const {WeatherCapsule} = await server.ssrLoadModule('/weather-capsule.tsx')
  const {WeatherSettingsCard} = await server.ssrLoadModule('/weather-settings.tsx')

  const conditions = Object.keys(WEATHER_CONDITION_LABELS)
  for (const cond of conditions) {
    for (const isDay of [true, false]) {
      const ctrl = new WeatherDisplayController({
        api: {
          weatherState: async () => ({
            version: VER_1,
            enabled: true,
            visible: true,
            status: 'ready',
            city: '乌鲁木齐',
            temperature: cond === 'freezing_rain' ? -38 : 45,
            condition: cond,
            isDay,
            observedAt: 1734230400,
            retryAfter: 1800,
          }),
          weatherRefresh: async () => { throw new Error('unused') },
          onChanged: () => () => {},
        },
      })
      ctrl.start(true)
      await Promise.resolve()

      const compactHtml = renderToStaticMarkup(createElement(WeatherCapsule, {variant: 'compact', controller: ctrl}))
      assert.match(compactHtml, /class="weather-capsule"/)
      assert.match(compactHtml, /data-variant="compact"/)
      assert.doesNotMatch(compactHtml, /class="weather-city"/)
      assert.match(compactHtml, cond === 'freezing_rain' ? /-38°C/ : /45°C/)
      assert.match(compactHtml, /Open-Meteo \(CC BY 4\.0\)/)

      const globalHtml = renderToStaticMarkup(createElement(WeatherCapsule, {variant: 'global', controller: ctrl}))
      assert.match(globalHtml, /class="weather-city">乌鲁木齐</)
      ctrl.dispose()
    }
  }

  // Disabled / offline renders literally empty
  const hiddenCtrl = new WeatherDisplayController({
    api: {
      weatherState: async () => ({version: VER_1, enabled: true, visible: false, status: 'offline', city: '上海', retryAfter: 300}),
      weatherRefresh: async () => { throw new Error('unused') },
      onChanged: () => () => {},
    },
  })
  hiddenCtrl.start(true)
  await Promise.resolve()
  assert.equal(renderToStaticMarkup(createElement(WeatherCapsule, {variant: 'compact', controller: hiddenCtrl})), '')
  hiddenCtrl.dispose()

  // Settings card SSR checks privacy + attribution + zero clickable <a href>
  const fake = makeFakeTimers()
  const settingsCtrl = new WeatherSettingsController({
    api: {
      weatherState: async () => ({version: VER_1, enabled: false, visible: false, status: 'disabled', city: '', retryAfter: 0}),
      weatherRefresh: async () => { throw new Error('unused') },
      onChanged: () => () => {},
      weatherSearch: async () => [{choice: CHOICE_SH, name: '上海', region: '上海市', country: 'CN'}],
      saveWeather: async () => { throw new Error('unused') },
    },
    timers: fake.timers,
    clock: fake.clock,
  })
  settingsCtrl.start()
  await Promise.resolve()
  await Promise.resolve()
  settingsCtrl.beginConfigure()
  await settingsCtrl.search('上海')

  const settingsHtml = renderToStaticMarkup(createElement(WeatherSettingsCard, {standalone: true, controller: settingsCtrl}))
  assert.match(settingsHtml, /Open-Meteo/)
  assert.match(settingsHtml, /CC BY 4\.0/)
  assert.match(settingsHtml, /GeoNames/)
  assert.match(settingsHtml, /联网与隐私说明/)
  assert.match(settingsHtml, /上海/)
  assert.match(settingsHtml, /确认开启/)
  assert.doesNotMatch(settingsHtml, /<a\b/i, 'Attribution must remain plain selectable text without opening external URLs')

  const readonlyHtml = renderToStaticMarkup(createElement(WeatherSettingsCard, {standalone: false, controller: settingsCtrl}))
  assert.match(readonlyHtml, /请在独立设置中心窗口中启用、搜索并切换天气城市/)
  settingsCtrl.dispose()
})
