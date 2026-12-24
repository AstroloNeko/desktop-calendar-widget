import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {mkdtemp,readFile,rm} from 'node:fs/promises'
import http from 'node:http'
import os from 'node:os'
import {join} from 'node:path'
import test from 'node:test'
import {build} from 'vite'

const root = import.meta.dirname
const chromePath = process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const pause = ms => new Promise(resolve => setTimeout(resolve, ms))

async function buildWorkspaceHarness() {
  const virtualEntry = join(root, '__te_ui_3_workspace_test__.tsx')
  const cssFiles = [
    'tailwind.css',
    'tokens.css',
    'modern.css',
    'interaction.css',
    'workspace.css',
  ].map(f => join(root, f).replace(/\\/g, '/'))

  const source = `
import {createElement} from 'react'
import {createRoot} from 'react-dom/client'
${cssFiles.map(p => `import ${JSON.stringify(p)}`).join('\n')}

const cursor = {session: 't3', seq: 1, epoch: 'e3', revision: {session: 'r', generation: 1, epoch: 'e3', handle: 'h'}}
const zone = 'Asia/Shanghai'
const ticks = Array.from({length: 24}, (_, i) => String(i).padStart(2, '0') + ':00')
const shift = (iso, delta) => {
  const dt = new Date(iso + 'T12:00:00Z')
  dt.setUTCDate(dt.getUTCDate() + delta)
  return dt.toISOString().slice(0, 10)
}
const days42 = date => {
  const first = date.slice(0, 7) + '-01'
  const dt = new Date(first + 'T12:00:00Z')
  const monday = (dt.getUTCDay() + 6) % 7
  return Array.from({length: 42}, (_, i) => shift(first, i - monday))
}
const makeFlowSchedule = (monthDate, itemId, title) => {
  const firstDay = monthDate.slice(0, 7) + '-01'
  const days = days42(firstDay)
  const item = {
    id: itemId, title, color: '#4f46e5', kind: 'general', done: false,
    start: days[8], end: days[10], effectiveDays: 3, category: null, ddl: null,
    notes: '', segments: [[days[8], days[10]]],
  }
  return {
    cursor, days: days.slice(0, 28), dayLabels: {}, total: 1, unfinished: 1, deadlines: 0, page: 0,
    weeks: Array.from({length: 5}, (_, index) => ({
      index, version: 1, days: days.slice(index * 7, index * 7 + 7),
      hidden: [0,0,0,0,0,0,0], risk: [],
      blocks: index === 1 ? [{item, left: 1, right: 3, lane: 0, start: days[8], before: false, after: false, ddl: null}] : [],
    })),
  }
}

window.__te3 = {
  workspaceResolve: null,
  workspaceReject: null,
  holdWorkspace: false,
  pickCalls: 0,
  scenes: [],
  chatState: {
    busy: false, sid: 's1', epoch: 'e3', version: '1', page: 0, total: 2, status: 'ok',
    feedback: '', sessions: [{session_id: 's1', label: '当前对话'}, {session_id: 's2', label: '昨日会话'}],
    messages: [
      {message_id: 'm1', role: 'user', content: '查今天安排'},
      {message_id: 'm2', role: 'assistant', content: '今天共有两项安排。'},
    ],
    candidates: [], card: null, result: {},
  },
  chatNotify: () => {},
  memos: [
    {id: 'memo-1', content: '核对实验室试剂余量', created_at: '2027-01-27T08:00:00Z', updated_at: '2027-01-27T09:15:00Z'},
    {id: 'memo-2', content: '补充周五组会汇报图', created_at: '2027-01-27T08:30:00Z', updated_at: '2027-01-27T10:00:00Z'},
  ],
  memoRev: 1,
}

const origStartVT = document.startViewTransition?.bind(document)
if (origStartVT) {
  document.startViewTransition = function(cb) {
    window.__te3.scenes.push(document.documentElement.dataset.scene || '')
    return origStartVT(cb)
  }
}

window.calendarAgent = {
  standalone: false,
  changed: fn => { window.__te3.chatNotify = fn; return () => {} },
  open: async () => {},
  agentState: async ({sid}) => {
    if (sid === 's2') {
      return {
        busy: false, sid: 's2', epoch: 'e3', version: '9', page: 0, total: 2, status: 'ok',
        feedback: '', sessions: window.__te3.chatState.sessions,
        messages: [
          {message_id: 's2m1', role: 'user', content: '上一条历史'},
          {message_id: 's2m2', role: 'assistant', content: '已加载历史。'},
        ],
        candidates: [], card: null, result: {},
      }
    }
    return window.__te3.chatState
  },
  agentSend: async ({message}) => {
    const cur = window.__te3.chatState
    cur.version = String(Number(cur.version) + 1)
    cur.messages = [
      ...cur.messages,
      {message_id: 'm-' + (cur.messages.length + 1), role: 'user', content: message},
      {message_id: 'm-' + (cur.messages.length + 2), role: 'assistant', content: '收到：' + message},
    ]
    cur.total = cur.messages.length
    cur.card = {
      destructive: false, confirmLabel: '确认调整', operation_id: 'op-te3',
      revision: 2, status: 'pending', description: '移动评审时间', lines: ['明天 15:00'],
    }
    return cur
  },
  agentNew: async () => window.__te3.chatState,
  agentClear: async () => window.__te3.chatState,
  agentSelect: async () => window.__te3.chatState,
  agentConfirm: async () => window.__te3.chatState,
  agentCancel: async () => window.__te3.chatState,
  agentResult: async () => ({known: true, status: 'ok'}),
}

window.calendarMemos = {
  memoState: async () => ({session: 't3', epoch: 'e3', revision: window.__te3.memoRev, items: window.__te3.memos}),
  memoCreate: async ({content}) => {
    window.__te3.memoRev++
    const item = {id: 'memo-new', content, created_at: '2027-01-27T11:00:00Z', updated_at: '2027-01-27T11:00:00Z'}
    window.__te3.memos = [item, ...window.__te3.memos]
    return {id: item.id, committedRevision: window.__te3.memoRev, revision: window.__te3.memoRev, replayed: false}
  },
  memoUpdate: async ({id, content}) => {
    window.__te3.memoRev++
    window.__te3.memos = window.__te3.memos.map(m => m.id === id ? {...m, content} : m)
    return {id, committedRevision: window.__te3.memoRev, revision: window.__te3.memoRev, replayed: false}
  },
  memoDelete: async ({id}) => {
    window.__te3.memoRev++
    window.__te3.memos = window.__te3.memos.filter(m => m.id !== id)
    return {id, committedRevision: window.__te3.memoRev, revision: window.__te3.memoRev, replayed: false}
  },
  memoReceipt: async () => ({revision: window.__te3.memoRev, id: null, committedRevision: null}),
}

window.timeDesktop = {
  read: async () => { throw Error('unused') },
  preview: async () => ({cursor, late: false, incomplete: false, conflicts: [], count: 0}),
  save: async () => { throw Error('unused') },
  grid: async () => { throw Error('unused') },
  remove: async () => { throw Error('unused') },
}

window.bridge = {
  fixtureDate: '2027-01-27',
  connect: async () => ({contract: 2}),
  changed: () => () => {},
  offline: () => () => {},
  renderMonth: async ({date}) => {
    const days = days42(date)
    return {
      cursor, days, rows: [], next: null, dots: days.map(() => []),
      dayStates: days.map(d => {
        const dow = new Date(d + 'T12:00:00Z').getUTCDay()
        return {custom: 'normal', weekend: dow === 0 || dow === 6, holidayKind: null, holidayLabel: ''}
      }),
      metrics: {scans: 0, expansions: 0, projections: 0, backendMs: 0},
    }
  },
  renderEvent: async () => ({cursor, row: null, positions: {}, metrics: {scans: 0, expansions: 0, projections: 0, backendMs: 0}}),
  workspaceState: async () => ({mode: 'flow', theme: 'slate', width: 280, opened: true, categories: []}),
  workspace: async ({date, mode}) => {
    if (window.__te3.holdWorkspace) {
      return await new Promise((resolve, reject) => {
        window.__te3.workspaceResolve = resolve
        window.__te3.workspaceReject = reject
      })
    }
    const isFeb = date.startsWith('2027-02')
    const data = makeFlowSchedule(date, isFeb ? 'ev-feb' : 'ev-jan', isFeb ? '二月实验周' : '一月测试排期')
    return mode === 'timeline' ? {...data, rows: [data.weeks[1].blocks[0].item]} : data
  },
  timeRange: async ({fromDate}) => {
    const days = Array.from({length: 7}, (_, i) => {
      const date = shift(fromDate, i)
      const origin = new Date(Date.parse(date + 'T00:00:00+08:00')).toISOString().replace('.000Z', '+00:00')
      return {date, minutes: 1440, origin, ticks, items: [], anchors: [], deadlines: [], points: [], slices: []}
    })
    return {contract: 2, cursor, zone, days, events: [], incomplete: false, warnings: [], conflicts: []}
  },
  setDisplay: async () => true,
  setSidebar: async () => true,
  commandSearch: async () => ({cursor, rows: [], more: false}),
  compactInfo: async () => ({theme: 'slate', agendaOpen: true, pinned: {total: 0, rows: []}, regular: {total: 0, rows: []}, nextBoundary: null}),
}

const Workspace = (await import('./workspace')).default
createRoot(document.getElementById('root')!).render(createElement(Workspace))
`

  const res = await build({
    root,
    mode: 'te8',
    logLevel: 'error',
    plugins: [{
      name: 'te-ui-3-harness',
      enforce: 'pre',
      resolveId(id) { if (id === virtualEntry) return id },
      load(id) { if (id === virtualEntry) return source },
    }],
    build: {write: false, cssCodeSplit: false, rolldownOptions: {input: virtualEntry}},
  })
  const jsAsset = res.output.find(a => a.type === 'chunk' && a.isEntry)
  const cssAsset = res.output.find(a => a.type === 'asset' && a.fileName.endsWith('.css'))
  assert.ok(jsAsset && cssAsset)
  const chunks = new Map(res.output.filter(a => a.type === 'chunk').map(a => ['/' + a.fileName, a.code]))
  const extraCss = new Map(res.output.filter(a => a.type === 'asset' && a.fileName.endsWith('.css')).map(a => ['/' + a.fileName, a.source]))
  const html = `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><style>${cssAsset.source}</style></head><body><div id="root"></div><script type="module" src="/${jsAsset.fileName}"></script></body></html>`
  return {html, chunks, extraCss}
}

test('TE-UI-3 cross-view spatial continuity, Flow retained frame & range pick, Chat & Memo transitions', async t => {
  const {html, chunks, extraCss} = await buildWorkspaceHarness()
  const tempDir = await mkdtemp(join(os.tmpdir(), 'te-ui-3-chrome-'))
  const server = http.createServer((req, res) => {
    const code = chunks.get(req.url)
    if (code !== undefined) {
      res.writeHead(200, {'Content-Type': 'application/javascript; charset=utf-8'})
      res.end(code)
      return
    }
    const css = extraCss.get(req.url)
    if (css !== undefined) {
      res.writeHead(200, {'Content-Type': 'text/css; charset=utf-8'})
      res.end(css)
      return
    }
    res.writeHead(200, {'Content-Type': 'text/html; charset=utf-8'})
    res.end(html)
  })
  let child, ws, closed
  t.after(async () => {
    try { if (ws?.readyState === 1) ws.send(JSON.stringify({id: 99999, method: 'Browser.close'})) } catch {}
    if (child && child.exitCode === null) {
      const k = setTimeout(() => child.kill(), 4000)
      await closed?.catch(() => {})
      clearTimeout(k)
    }
    ws?.close()
    await new Promise(r => server.close(r))
    await rm(tempDir, {recursive: true, force: true, maxRetries: 5, retryDelay: 200}).catch(() => {})
  })

  server.listen(0, '127.0.0.1')
  await once(server, 'listening')
  const port = server.address().port
  child = spawn(chromePath, [
    '--headless', '--no-first-run', '--disable-extensions', '--disable-background-networking',
    '--remote-debugging-port=0', '--user-data-dir=' + tempDir, 'about:blank',
  ], {windowsHide: true, stdio: 'ignore'})
  closed = once(child, 'close')
  let devPort
  for (let n = 0; n < 150 && !devPort; n++) {
    try { devPort = Number((await readFile(join(tempDir, 'DevToolsActivePort'), 'utf8')).split('\n')[0]) }
    catch { await pause(100) }
  }
  assert.ok(devPort, 'Headless Chrome DevTools port unavailable')
  const targets = await (await fetch(`http://127.0.0.1:${devPort}/json/list`)).json()
  ws = new WebSocket(targets.find(item => item.type === 'page').webSocketDebuggerUrl)
  await once(ws, 'open')
  let serial = 0
  const pending = new Map()
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++serial
    pending.set(id, {resolve, reject})
    ws.send(JSON.stringify({id, method, params}))
  })
  ws.addEventListener('message', ev => {
    const msg = JSON.parse(ev.data)
    if (!msg.id) return
    const slot = pending.get(msg.id)
    if (!slot) return
    pending.delete(msg.id)
    if (msg.error) slot.reject(new Error(`${msg.error.message} (${msg.error.code})`))
    else slot.resolve(msg.result)
  })
  const evaluate = async expression => {
    const out = await send('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true})
    if (out.exceptionDetails) throw new Error(out.exceptionDetails.exception?.description || out.exceptionDetails.text)
    return out.result.value
  }

  await send('Page.enable')
  await send('Emulation.setDeviceMetricsOverride', {width: 1280, height: 820, deviceScaleFactor: 1, mobile: false})
  await send('Page.navigate', {url: `http://127.0.0.1:${port}/`})
  let ready = false
  for (let i = 0; i < 80; i++) {
    if (await evaluate('!!document.querySelector(".flow-block") && !!document.querySelector(".memo-panel")')) {
      ready = true
      break
    }
    await pause(50)
  }
  assert.equal(ready, true, 'Workspace did not mount Flow and Memo panel')

  // 1. Flow async refresh retained read-only frame & zero loading flash, plus clean failure state
  await evaluate(`window.__te3.holdWorkspace = true; document.querySelector('[aria-label="下月"]').click(); true`)
  for (let i = 0; i < 40; i++) {
    if (await evaluate(`!!document.querySelector('.work-center[data-refreshing="true"]')`)) break
    await pause(25)
  }
  await pause(40)
  const refreshingState = await evaluate(`(() => {
    const wc = document.querySelector('.work-center');
    const flow = wc.querySelector('.flow');
    const block = wc.querySelector('.flow-block');
    return {
      refreshing: wc.getAttribute('data-refreshing'),
      busy: wc.getAttribute('aria-busy'),
      hasLoading: !!wc.querySelector('.work-loading'),
      loadingText: wc.querySelector('.work-loading')?.textContent || '',
      title: document.querySelector('.month-trigger-btn h1')?.textContent || '',
      alert: document.querySelector('.statusbar-alert')?.textContent || '',
      flowStillMounted: !!flow,
      flowOpacity: Number(getComputedStyle(flow).opacity),
      flowPointerEvents: getComputedStyle(flow).pointerEvents,
      hasCssRule: Array.from(document.styleSheets).some(s => Array.from(s.cssRules || []).some(r => String(r.selectorText).includes('data-refreshing'))),
      vtActive: !!document.documentElement.dataset.scene,
      staleDataRecordCount: wc.querySelectorAll('[data-record],[data-schedule],[data-axis-day]').length,
      blockTabIndex: block?.getAttribute('tabindex'),
    };
  })()`)
  assert.equal(refreshingState.refreshing, 'true', JSON.stringify(refreshingState))
  assert.equal(refreshingState.busy, 'true', JSON.stringify(refreshingState))
  assert.equal(refreshingState.hasLoading, false, 'Retained Flow frame must prevent work-loading flash: ' + JSON.stringify(refreshingState))
  assert.equal(refreshingState.flowStillMounted, true, JSON.stringify(refreshingState))
  assert.ok(refreshingState.flowOpacity < 0.9, `Expected dimmed retained opacity, got ${JSON.stringify(refreshingState)}`)
  assert.equal(refreshingState.flowPointerEvents, 'none', 'Retained Flow frame must disable pointer events')
  assert.equal(refreshingState.staleDataRecordCount, 0, 'Retained Flow frame must strip interactive data-* attributes')
  assert.equal(refreshingState.blockTabIndex, '-1')

  // Resolve February and verify clean interactive restoration
  await evaluate(`window.__te3.holdWorkspace = false; window.__te3.workspaceResolve?.({
    cursor: {session: 't3', seq: 1, epoch: 'e3', revision: {session: 'r', generation: 1, epoch: 'e3', handle: 'h'}},
    days: [], dayLabels: {}, total: 1, unfinished: 1, deadlines: 0, page: 0,
    weeks: document.querySelectorAll('.flow-week').length ? [{
      index: 0, version: 1,
      days: ['2027-02-01','2027-02-02','2027-02-03','2027-02-04','2027-02-05','2027-02-06','2027-02-07'],
      hidden: [0,0,0,0,0,0,0], risk: [],
      blocks: [{
        item: {id: 'ev-feb', title: '二月实验周', color: '#4f46e5', kind: 'general', done: false, start: '2027-02-02', end: '2027-02-04', effectiveDays: 3, category: null, ddl: null, notes: '', segments: [['2027-02-02','2027-02-04']]},
        left: 1, right: 3, lane: 0, start: '2027-02-02', before: false, after: false, ddl: null,
      }],
    }] : [],
  }); true`)
  await pause(120)
  const resolvedState = await evaluate(`(() => ({
    refreshing: document.querySelector('.work-center').getAttribute('data-refreshing'),
    hasFeb: document.body.innerText.includes('二月实验周'),
    interactiveCount: document.querySelectorAll('.work-center [data-axis-day]').length,
  }))()`)
  assert.equal(resolvedState.refreshing, null)
  assert.equal(resolvedState.hasFeb, true)
  assert.ok(resolvedState.interactiveCount > 0)

  // Real async error clears retained frame and shows alert/loading
  await evaluate(`window.__te3.workspaceResolve = null; window.__te3.workspaceReject = null; window.__te3.holdWorkspace = true; document.querySelector('[aria-label="上月"]').click(); true`)
  for (let i = 0; i < 40; i++) {
    if (await evaluate(`typeof window.__te3.workspaceReject === 'function'`)) break
    await pause(20)
  }
  await evaluate(`window.__te3.holdWorkspace = false; window.__te3.workspaceReject?.(new Error('network_down')); true`)
  await pause(260)
  const errUi = await evaluate(`({
    hasLoading: !!document.querySelector('.work-center .work-loading'),
    loadingText: document.querySelector('.work-center .work-loading')?.textContent || '',
    alertText: document.querySelector('.statusbar-alert')?.textContent || '',
    hasRefreshing: document.querySelector('.work-center')?.getAttribute('data-refreshing'),
  })`)
  assert.equal(errUi.hasLoading && errUi.alertText.includes('network_down'), true,
    'Real workspace failure must clear retained frame and show error message: ' + JSON.stringify(errUi))
  await evaluate(`document.querySelector('.statusbar-alert button')?.click(); true`)
  await pause(100)

  // 2. Flow blank-area cross-day selection visual highlight & cleanup
  await evaluate(`(() => {
    const weeks = Array.from(document.querySelectorAll('.flow-week'));
    const w = weeks[2];
    const cells = Array.from(w.querySelectorAll('.flow-date'));
    const startCell = cells[2];
    startCell.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true, button: 0, clientX: 1, clientY: 1}));
    w.dataset.preview = cells[4].dataset.axisDay;
  })(); true`)
  await pause(40)
  const spanFwd = await evaluate(`(() => {
    const w = document.querySelectorAll('.flow-week')[2];
    return {
      picked: w.querySelectorAll('.flow-date[data-range-pick="true"]').length,
      startEdge: w.querySelector('.flow-date[data-range-edge="start"]')?.dataset.axisDay,
      endEdge: w.querySelector('.flow-date[data-range-edge="end"]')?.dataset.axisDay,
      label: w.dataset.rangeLabel || '',
    };
  })()`)
  assert.equal(spanFwd.picked, 3)
  assert.ok(spanFwd.startEdge && spanFwd.endEdge && spanFwd.startEdge < spanFwd.endEdge)
  assert.match(spanFwd.label, /新建 .*3 天/)

  await evaluate(`(() => {
    const w = document.querySelectorAll('.flow-week')[2];
    w.dataset.preview = '移出区域';
  })(); true`)
  await pause(30)
  assert.equal(await evaluate(`document.querySelectorAll('.flow-date[data-range-pick="true"]').length`), 0)
  await evaluate(`(() => {
    const w = document.querySelectorAll('.flow-week')[2];
    delete w.dataset.preview;
    window.dispatchEvent(new PointerEvent('pointerup', {bubbles: true}));
  })(); true`)
  await pause(30)

  // 3. Global Day/Week cross-month navigation triggers title-next/title-prev (never month-next on .work-center)
  await evaluate(`document.querySelector('.flow-date[data-axis-day="2027-01-27"]')?.click(); true`)
  await pause(40)
  await evaluate(`window.__te3.scenes = []; document.querySelector('.view-tab')?.click(); true`)
  for (let i = 0; i < 40; i++) {
    if (await evaluate(`!!document.querySelector('.time-grid')`)) break
    await pause(40)
  }
  await pause(120)
  await evaluate(`window.__te3.scenes = []; document.querySelector('[aria-label="下周"]').click(); true`)
  for (let i = 0; i < 40; i++) {
    if (await evaluate(`document.querySelector('.month-trigger-btn h1')?.textContent?.includes('2月')`)) break
    await pause(30)
  }
  await pause(80)
  await evaluate(`document.querySelector('[aria-label="上周"]').click(); true`)
  for (let i = 0; i < 40; i++) {
    if (await evaluate(`document.querySelector('.month-trigger-btn h1')?.textContent?.includes('1月')`)) break
    await pause(30)
  }
  await pause(80)
  const crossMonthScenes = await evaluate(`({
    scenes: window.__te3.scenes,
    title: document.querySelector('.month-trigger-btn h1')?.textContent,
    hasGrid: !!document.querySelector('.time-grid'),
  })`)
  assert.equal(crossMonthScenes.hasGrid, true)
  assert.ok(crossMonthScenes.scenes.includes('title-next'), `Expected title-next scene on Jan->Feb week nav, got ${JSON.stringify(crossMonthScenes.scenes)}`)
  assert.ok(crossMonthScenes.scenes.includes('title-prev'), `Expected title-prev scene on Feb->Jan week nav, got ${JSON.stringify(crossMonthScenes.scenes)}`)
  assert.ok(!crossMonthScenes.scenes.includes('month-next') && !crossMonthScenes.scenes.includes('month-prev'),
    `Day/Week nav must never trigger full .work-center month transition: ${JSON.stringify(crossMonthScenes.scenes)}`)

  // 4. QuickMemoPanel list <-> editor WAAPI transition & prefers-reduced-motion compliance
  await evaluate(`document.querySelector('.memo-head-toggle')?.click(); true`)
  await pause(60)
  await evaluate(`document.querySelector('.memo-item-main')?.click(); true`)
  await pause(40)
  const memoEditAnims = await evaluate(`document.getAnimations().filter(a => a.effect?.target?.classList?.contains('memo-editor')).length`)
  assert.ok(memoEditAnims >= 1, `Expected directional WAAPI slide on .memo-editor, got ${memoEditAnims}`)
  await pause(30)
  await evaluate(`document.querySelector('.memo-back-btn')?.click(); true`)
  await pause(40)
  const memoBackAnims = await evaluate(`document.getAnimations().filter(a => a.effect?.target?.classList?.contains('memo-list-wrap')).length`)
  assert.ok(memoBackAnims >= 1, `Expected directional WAAPI slide on .memo-list-wrap, got ${memoBackAnims}`)

  // 5. Chat tab: initial mount has no bubble burst; new message animates; session switch has zero bubble burst
  await evaluate(`document.querySelectorAll('.side-tabs button')[1]?.click(); true`)
  for (let i = 0; i < 40; i++) {
    if (await evaluate(`document.querySelectorAll('.agent-log article').length === 2`)) break
    await pause(40)
  }
  await pause(40)
  const initChatAnims = await evaluate(`document.getAnimations().filter(a => a.effect?.target?.tagName === 'ARTICLE').length`)
  assert.equal(initChatAnims, 0, 'Initial chat load must not animate existing history articles')

  await evaluate(`(() => {
    const ta = document.querySelector('.agent-input-box textarea');
    const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
    setter.call(ta, '明天安排评审');
    ta.dispatchEvent(new Event('input', {bubbles: true}));
  })(); true`)
  await pause(20)
  await evaluate(`document.querySelector('.agent-send-btn')?.click(); true`)
  await pause(50)
  const sendState = await evaluate(`(() => {
    const animTargets = document.getAnimations().filter(a => a.effect?.target?.tagName === 'ARTICLE').map(a => a.effect.target);
    const uniqueNewArticles = new Set(animTargets).size;
    return {
      totalArticles: document.querySelectorAll('.agent-log article').length,
      uniqueAnimated: uniqueNewArticles,
      hasCard: !!document.querySelector('.agent-card'),
    };
  })()`)
  assert.equal(sendState.totalArticles, 4)
  assert.equal(sendState.uniqueAnimated, 2, 'Only the 2 newly appended articles should animate')
  assert.equal(sendState.hasCard, true)

  await evaluate(`(() => {
    const sel = document.querySelector('.agent-session-select');
    sel.value = 's2';
    sel.dispatchEvent(new Event('change', {bubbles: true}));
  })(); true`)
  await pause(40)
  const switchAnims = await evaluate(`document.getAnimations().filter(a => a.effect?.target?.tagName === 'ARTICLE').length`)
  assert.equal(switchAnims, 0, 'Switching chat session must not animate loaded session history')

  // Reduced motion stops all WAAPI transitions
  await send('Emulation.setEmulatedMedia', {features: [{name: 'prefers-reduced-motion', value: 'reduce'}]})
  await evaluate(`Promise.allSettled(document.getAnimations().map(a => a.finished))`)
  await evaluate(`document.querySelector('.memo-item-main')?.click(); document.querySelector('[aria-label="下周"]')?.click(); true`)
  await pause(40)
  const reducedAnims = await evaluate(`document.getAnimations().map(a => a.animationName || a.id || a.effect?.target?.className)`)
  assert.deepEqual(reducedAnims, [], 'prefers-reduced-motion must run zero animations across TE-UI-3 panels')
})
